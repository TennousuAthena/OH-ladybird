// SPDX-License-Identifier: BSD-2-Clause
#include "OhosSkiaBackendContext.h"
#include "ServicePolicy.h"
#include "OhosSharedWindow.h"
#include "OhosSharedImageFrame.h"
#if __has_include(<Compositor/PaintingSurface.h>)
#    include <Compositor/PaintingSurface.h>
#else
#    include <LibGfx/PaintingSurface.h>
#endif
#include <LibCore/Timer.h>
#include <AK/ByteString.h>
#include <AK/NeverDestroyed.h>
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <EGL/eglext_angle.h>
#include <GLES3/gl3.h>
#include <native_buffer/native_buffer.h>
#include <core/SkCanvas.h>
#include <core/SkColorSpace.h>
#include <core/SkData.h>
#include <core/SkPaint.h>
#include <core/SkSurface.h>
#include <gpu/ganesh/GrBackendSurface.h>
#include <gpu/ganesh/GrContextOptions.h>
#include <gpu/ganesh/gl/GrGLBackendSurface.h>
#include <gpu/ganesh/GrDirectContext.h>
#include <gpu/ganesh/SkSurfaceGanesh.h>
#include <gpu/ganesh/gl/GrGLAssembleInterface.h>
#include <gpu/ganesh/gl/GrGLDirectContext.h>
#include <gpu/ganesh/gl/GrGLInterface.h>
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <dirent.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <map>
#include <mutex>
#include <pthread.h>
#include <string>
#include <string_view>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include <unordered_map>
#include <vector>

namespace Gfx {
using namespace Ladybird::OHOS;

static uint64_t now_us()
{
    timespec value {};
    clock_gettime(CLOCK_MONOTONIC, &value);
    return static_cast<uint64_t>(value.tv_sec) * 1000000 + value.tv_nsec / 1000;
}

struct PaintingTiming {
    uint64_t start { 0 }, submits { 0 }, submit_us { 0 }, readbacks { 0 }, readback_us { 0 }, bytes { 0 };
    uint64_t gpu_surfaces { 0 }, cpu_surfaces { 0 }, switches { 0 }, failed_reads { 0 };
    unsigned reports { 0 };
};
static thread_local PaintingTiming s_timing;

static void report_timing_if_needed(uint64_t now)
{
    auto& t = s_timing;
    if (!t.start) t.start = now;
    if (now - t.start < 5000000 || t.reports >= 10) return;
    auto text = ByteString::formatted(
        "PERF SkiaGpu count={} elapsedUs={} submitTotalUs={} readbackCount={} readbackTotalUs={} bytes={} gpuSurfaces={} cpuSurfaces={} contextSwitches={} failedReads={}",
        t.submits, now - t.start, t.submit_us, t.readbacks, t.readback_us, t.bytes,
        t.gpu_surfaces, t.cpu_surfaces, t.switches, t.failed_reads);
    LadybirdReportPaintingDiagnostic(text.characters());
    auto reports = t.reports + 1;
    t = {};
    t.start = now;
    t.reports = reports;
}

void record_ohos_skia_surface(bool gpu)
{
    if (!LadybirdPaintingMetricsEnabled()) return;
    if (gpu) ++s_timing.gpu_surfaces;
    else ++s_timing.cpu_surfaces;
}

OhosSkiaReadbackTiming::OhosSkiaReadbackTiming(bool gpu, uint64_t bytes)
    : m_bytes(bytes)
{
    if (gpu && LadybirdPaintingMetricsEnabled() && s_timing.reports < 10) m_start = now_us();
}

OhosSkiaReadbackTiming::~OhosSkiaReadbackTiming()
{
    if (!m_start) return;
    auto now = now_us();
    ++s_timing.readbacks;
    s_timing.readback_us += now - m_start;
    s_timing.bytes += m_bytes;
    if (!m_success) ++s_timing.failed_reads;
    report_timing_if_needed(now);
}

// Load either system EGL/GLES directly (when WebGL is off, bypassing ANGLE's
// GLES-over-GLES CPU layer) or the separately named packaged ANGLE libraries
// (when WebGL is enabled or as automatic fallback). Handles stay alive for
// process lifetime because Skia stores resolved function pointers.
struct NativeApi {
    bool is_native_system { false };
    void* egl { nullptr };
    void* gles { nullptr };
    bool blob_cache_registered { false };

    static void* open_library(char const* primary, char const* fallback = nullptr)
    {
        if (auto* handle = dlopen(primary, RTLD_NOW | RTLD_LOCAL))
            return handle;
        return fallback ? dlopen(fallback, RTLD_NOW | RTLD_LOCAL) : nullptr;
    }

    NativeApi(char const* egl_library, char const* gles_library, bool native_system,
        char const* egl_fallback = nullptr, char const* gles_fallback = nullptr)
        : is_native_system(native_system)
        , egl(open_library(egl_library, egl_fallback))
        , gles(open_library(gles_library, gles_fallback))
    {
    }

#define OHOS_EGL_PROC(name) decltype(&::egl##name) name { egl ? reinterpret_cast<decltype(&::egl##name)>(dlsym(egl, "egl" #name)) : nullptr }
    OHOS_EGL_PROC(GetDisplay);
    OHOS_EGL_PROC(GetPlatformDisplay);
    OHOS_EGL_PROC(Initialize);
    OHOS_EGL_PROC(BindAPI);
    OHOS_EGL_PROC(ChooseConfig);
    OHOS_EGL_PROC(CreatePbufferSurface);
    OHOS_EGL_PROC(CreateWindowSurface);
    OHOS_EGL_PROC(SwapBuffers);
    OHOS_EGL_PROC(SwapInterval);
    OHOS_EGL_PROC(QuerySurface);
    OHOS_EGL_PROC(CreateContext);
    OHOS_EGL_PROC(DestroyContext);
    OHOS_EGL_PROC(DestroySurface);
    OHOS_EGL_PROC(MakeCurrent);
    OHOS_EGL_PROC(GetCurrentContext);
    OHOS_EGL_PROC(GetCurrentDisplay);
    OHOS_EGL_PROC(GetCurrentSurface);
    OHOS_EGL_PROC(GetError);
    OHOS_EGL_PROC(GetProcAddress);
#undef OHOS_EGL_PROC
#define OHOS_GL_PROC(name) decltype(&::gl##name) gl_##name { resolve_gl<decltype(&::gl##name)>("gl" #name) }
    template<typename Fn>
    Fn resolve_gl(char const* name) const
    {
        if (gles) {
            if (auto* p = dlsym(gles, name))
                return reinterpret_cast<Fn>(p);
        }
        return GetProcAddress ? reinterpret_cast<Fn>(GetProcAddress(name)) : nullptr;
    }
    OHOS_GL_PROC(CreateShader);
    OHOS_GL_PROC(ShaderSource);
    OHOS_GL_PROC(CompileShader);
    OHOS_GL_PROC(GetShaderiv);
    OHOS_GL_PROC(DeleteShader);
    OHOS_GL_PROC(CreateProgram);
    OHOS_GL_PROC(AttachShader);
    OHOS_GL_PROC(BindAttribLocation);
    OHOS_GL_PROC(LinkProgram);
    OHOS_GL_PROC(GetProgramiv);
    OHOS_GL_PROC(DeleteProgram);
    OHOS_GL_PROC(GetUniformLocation);
    OHOS_GL_PROC(UseProgram);
    OHOS_GL_PROC(GenBuffers);
    OHOS_GL_PROC(BindBuffer);
    OHOS_GL_PROC(BufferData);
    OHOS_GL_PROC(DeleteBuffers);
    OHOS_GL_PROC(EnableVertexAttribArray);
    OHOS_GL_PROC(VertexAttribPointer);
    OHOS_GL_PROC(ActiveTexture);
    OHOS_GL_PROC(BindTexture);
    OHOS_GL_PROC(GenTextures);
    OHOS_GL_PROC(TexImage2D);
    OHOS_GL_PROC(TexParameteri);
    OHOS_GL_PROC(DeleteTextures);
    OHOS_GL_PROC(Uniform1i);
    OHOS_GL_PROC(Uniform1f);
    OHOS_GL_PROC(Uniform2f);
    OHOS_GL_PROC(Viewport);
    OHOS_GL_PROC(Disable);
    OHOS_GL_PROC(DrawArrays);
    OHOS_GL_PROC(Flush);
    OHOS_GL_PROC(FenceSync);
    OHOS_GL_PROC(WaitSync);
    OHOS_GL_PROC(DeleteSync);
    OHOS_GL_PROC(GenSamplers);
    OHOS_GL_PROC(SamplerParameteri);
    OHOS_GL_PROC(BindSampler);
    OHOS_GL_PROC(DeleteSamplers);
    OHOS_GL_PROC(GenFramebuffers);
    OHOS_GL_PROC(BindFramebuffer);
    OHOS_GL_PROC(FramebufferTexture2D);
    OHOS_GL_PROC(CheckFramebufferStatus);
    OHOS_GL_PROC(DeleteFramebuffers);
    OHOS_GL_PROC(ReadPixels);
    OHOS_GL_PROC(GetString);
#undef OHOS_GL_PROC

    bool valid() const
    {
        bool has_display_entry = is_native_system ? (GetDisplay != nullptr) : (GetPlatformDisplay != nullptr);
        return egl && gles && has_display_entry && Initialize && BindAPI && ChooseConfig && CreatePbufferSurface
            && CreateContext && DestroyContext && DestroySurface && MakeCurrent && GetCurrentContext
            && GetCurrentDisplay && GetCurrentSurface && GetError && GetProcAddress;
    }
    bool presenter_gl_valid() const
    {
        return CreateWindowSurface && SwapBuffers && gl_CreateShader && gl_ShaderSource && gl_CompileShader
            && gl_GetShaderiv && gl_DeleteShader && gl_CreateProgram && gl_AttachShader && gl_BindAttribLocation
            && gl_LinkProgram && gl_GetProgramiv && gl_DeleteProgram && gl_GetUniformLocation && gl_UseProgram
            && gl_GenBuffers && gl_BindBuffer && gl_BufferData && gl_DeleteBuffers && gl_EnableVertexAttribArray
            && gl_VertexAttribPointer && gl_ActiveTexture && gl_BindTexture && gl_GenTextures && gl_TexImage2D
            && gl_TexParameteri && gl_DeleteTextures && gl_Uniform1i && gl_Uniform1f && gl_Uniform2f
            && gl_Viewport && gl_Disable && gl_DrawArrays && gl_Flush && gl_GenFramebuffers && gl_BindFramebuffer
            && gl_FramebufferTexture2D && gl_CheckFramebufferStatus && gl_DeleteFramebuffers && gl_ReadPixels;
    }
    static GrGLFuncPtr resolve(void* opaque, char const name[])
    {
        auto& api = *static_cast<NativeApi*>(opaque);
        if (auto pointer = dlsym(api.gles, name)) return reinterpret_cast<GrGLFuncPtr>(pointer);
        return reinterpret_cast<GrGLFuncPtr>(api.GetProcAddress(name));
    }
};

class OhosShaderDiskCache final : public GrContextOptions::PersistentCache {
public:
    OhosShaderDiskCache()
    {
        init_dir_locked();
    }

    void configure(char const* loader, char const* renderer, char const* gl_version)
    {
        std::lock_guard<std::mutex> lock(m_mutex);
        std::string identity;
        identity.reserve(128);
        identity.append("v1|");
        identity.append(loader ? loader : "unknown");
        identity.push_back('|');
        append_clamped(identity, renderer ? renderer : "unknown", 192);
        identity.push_back('|');
        append_clamped(identity, gl_version ? gl_version : "unknown", 192);
        identity.push_back('|');
        m_namespace_prefix = std::move(identity);
    }

    bool disk_enabled() const
    {
        std::lock_guard<std::mutex> lock(m_mutex);
        return m_disk_enabled;
    }

    sk_sp<SkData> load(SkData const& key) override
    {
        if (!key.data() || key.size() == 0 || key.size() > kMaxKeyBytes)
            return nullptr;
        std::string value;
        if (!lookup("skia:", key.data(), key.size(), value))
            return nullptr;
        return SkData::MakeWithCopy(value.data(), value.size());
    }

    void store(SkData const& key, SkData const& data) override
    {
        store_bytes("skia:", key.data(), key.size(), data.data(), data.size());
    }

    void store(SkData const& key, SkData const& data, SkString const&) override
    {
        store_bytes("skia:", key.data(), key.size(), data.data(), data.size());
    }

    static OhosShaderDiskCache& the()
    {
        static NeverDestroyed<OhosShaderDiskCache> cache;
        return *cache;
    }

    static void egl_set_blob(void const* key, EGLsizeiANDROID key_size, void const* value, EGLsizeiANDROID value_size)
    {
        if (!key || key_size <= 0 || !value || value_size <= 0)
            return;
        the().store_bytes("egl-blob:", key, static_cast<size_t>(key_size), value, static_cast<size_t>(value_size));
    }

    static EGLsizeiANDROID egl_get_blob(void const* key, EGLsizeiANDROID key_size, void* value, EGLsizeiANDROID value_size)
    {
        if (!key || key_size <= 0 || value_size < 0)
            return 0;
        std::string stored;
        if (!the().lookup("egl-blob:", key, static_cast<size_t>(key_size), stored))
            return 0;
        if (value && stored.size() <= static_cast<size_t>(value_size))
            std::memcpy(value, stored.data(), stored.size());
        return static_cast<EGLsizeiANDROID>(stored.size());
    }

private:
    static constexpr uint32_t kCacheMagic = 0x4F485343u;
    static constexpr size_t kMaxEntries = 512;
    static constexpr size_t kMaxTotalBytes = 32 * 1024 * 1024;
    static constexpr size_t kMaxSingleEntryBytes = 4 * 1024 * 1024;
    static constexpr size_t kMaxKeyBytes = 64 * 1024;

    static void append_clamped(std::string& dst, char const* src, size_t max_len)
    {
        size_t len = std::strlen(src);
        if (len > max_len)
            len = max_len;
        dst.append(src, len);
    }

    static bool is_cache_filename(char const* name)
    {
        size_t len = std::strlen(name);
        if (len != 32)
            return false;
        for (size_t i = 0; i < len; ++i) {
            char ch = name[i];
            bool hex = (ch >= '0' && ch <= '9') || (ch >= 'a' && ch <= 'f');
            if (!hex)
                return false;
        }
        return true;
    }

    static std::string hash_key_hex(std::string_view key)
    {
        uint64_t hash_lo = 14695981039346656037ULL;
        uint64_t hash_hi = 0x9e3779b97f4a7c15ULL ^ 14695981039346656037ULL;
        for (unsigned char byte : key) {
            hash_lo ^= byte;
            hash_lo *= 1099511628211ULL;
            hash_hi ^= static_cast<uint64_t>(byte) + 0x517cc1b727220a95ULL + (hash_hi << 6) + (hash_hi >> 2);
            hash_hi *= 1099511628211ULL;
        }
        auto mix = [](uint64_t value) {
            value ^= value >> 30;
            value *= 0xbf58476d1ce4e5b9ULL;
            value ^= value >> 27;
            value *= 0x94d049bb133111ebULL;
            value ^= value >> 31;
            return value;
        };
        char hex[33];
        std::snprintf(hex, sizeof(hex), "%016llx%016llx",
            static_cast<unsigned long long>(mix(hash_lo)),
            static_cast<unsigned long long>(mix(hash_hi)));
        return std::string(hex, 32);
    }

    static bool write_all(int fd, void const* data, size_t size)
    {
        auto const* ptr = static_cast<uint8_t const*>(data);
        size_t written = 0;
        while (written < size) {
            ssize_t result = ::write(fd, ptr + written, size - written);
            if (result < 0) {
                if (errno == EINTR)
                    continue;
                return false;
            }
            if (result == 0)
                return false;
            written += static_cast<size_t>(result);
        }
        return true;
    }

    static bool read_all(int fd, void* data, size_t size)
    {
        auto* ptr = static_cast<uint8_t*>(data);
        size_t total = 0;
        while (total < size) {
            ssize_t result = ::read(fd, ptr + total, size - total);
            if (result < 0) {
                if (errno == EINTR)
                    continue;
                return false;
            }
            if (result == 0)
                return false;
            total += static_cast<size_t>(result);
        }
        return true;
    }

    void init_dir_locked()
    {
        char const* xdg = std::getenv("XDG_CACHE_HOME");
        std::string base = (xdg && xdg[0] != '\0') ? std::string(xdg) : std::string("/data/storage/el2/base/cache");
        while (base.size() > 1 && base.back() == '/')
            base.pop_back();
        struct stat base_st {};
        if (::stat(base.c_str(), &base_st) != 0 || !S_ISDIR(base_st.st_mode)) {
            if (::mkdir(base.c_str(), 0700) != 0 && errno != EEXIST) {
                m_disk_enabled = false;
                return;
            }
        }
        std::string dir = base + "/skia-shaders";
        struct stat st {};
        if (::stat(dir.c_str(), &st) != 0 || !S_ISDIR(st.st_mode)) {
            if (::mkdir(dir.c_str(), 0700) != 0 && errno != EEXIST) {
                m_disk_enabled = false;
                return;
            }
        }
        if (::stat(dir.c_str(), &st) != 0 || !S_ISDIR(st.st_mode) || ::access(dir.c_str(), R_OK | W_OK | X_OK) != 0) {
            m_disk_enabled = false;
            return;
        }
        m_dir = std::move(dir);
        m_disk_enabled = true;
        rescan_disk_locked();
    }

    void rescan_disk_locked()
    {
        m_disk_entries = 0;
        m_disk_bytes = 0;
        DIR* dir = ::opendir(m_dir.c_str());
        if (!dir) {
            m_disk_enabled = false;
            return;
        }
        while (dirent* entry = ::readdir(dir)) {
            if (!is_cache_filename(entry->d_name))
                continue;
            std::string path = m_dir + "/" + entry->d_name;
            struct stat st {};
            if (::stat(path.c_str(), &st) == 0 && S_ISREG(st.st_mode) && st.st_size > 0) {
                ++m_disk_entries;
                m_disk_bytes += static_cast<size_t>(st.st_size);
            }
        }
        ::closedir(dir);
    }

    void prune_disk_if_needed_locked(size_t incoming_bytes)
    {
        if (m_disk_entries < kMaxEntries && m_disk_bytes + incoming_bytes <= kMaxTotalBytes)
            return;
        struct DiskFile {
            std::string path;
            time_t mtime { 0 };
            size_t size { 0 };
        };
        std::vector<DiskFile> files;
        DIR* dir = ::opendir(m_dir.c_str());
        if (!dir)
            return;
        size_t total_bytes = 0;
        while (dirent* entry = ::readdir(dir)) {
            if (!is_cache_filename(entry->d_name))
                continue;
            std::string path = m_dir + "/" + entry->d_name;
            struct stat st {};
            if (::stat(path.c_str(), &st) == 0 && S_ISREG(st.st_mode) && st.st_size > 0) {
                size_t file_size = static_cast<size_t>(st.st_size);
                total_bytes += file_size;
                files.push_back(DiskFile { std::move(path), st.st_mtime, file_size });
            }
        }
        ::closedir(dir);
        m_disk_entries = files.size();
        m_disk_bytes = total_bytes;
        if (m_disk_entries < kMaxEntries && m_disk_bytes + incoming_bytes <= kMaxTotalBytes)
            return;
        std::sort(files.begin(), files.end(), [](DiskFile const& lhs, DiskFile const& rhs) {
            return lhs.mtime < rhs.mtime;
        });
        size_t const target_entries = (kMaxEntries * 3) / 4;
        size_t const target_bytes = (kMaxTotalBytes * 3) / 4;
        for (auto const& file : files) {
            if (m_disk_entries < target_entries && m_disk_bytes + incoming_bytes <= target_bytes)
                break;
            if (::unlink(file.path.c_str()) == 0) {
                if (m_disk_entries > 0)
                    --m_disk_entries;
                m_disk_bytes = m_disk_bytes > file.size ? (m_disk_bytes - file.size) : 0;
            }
        }
    }

    std::string build_full_key_locked(char const* domain, void const* raw_key, size_t raw_key_size) const
    {
        size_t domain_len = std::strlen(domain);
        std::string full_key;
        full_key.reserve(m_namespace_prefix.size() + domain_len + raw_key_size);
        full_key.append(m_namespace_prefix);
        full_key.append(domain, domain_len);
        full_key.append(static_cast<char const*>(raw_key), raw_key_size);
        return full_key;
    }

    void insert_memory_locked(std::string const& full_key, std::string value)
    {
        auto existing = m_memory_cache.find(full_key);
        if (existing != m_memory_cache.end()) {
            m_memory_bytes = m_memory_bytes > existing->second.size() ? (m_memory_bytes - existing->second.size()) : 0;
            m_memory_bytes += value.size();
            existing->second = std::move(value);
            return;
        }
        if (m_memory_cache.size() >= kMaxEntries || m_memory_bytes + value.size() > kMaxTotalBytes) {
            m_memory_cache.clear();
            m_memory_bytes = 0;
        }
        m_memory_bytes += value.size();
        m_memory_cache.emplace(full_key, std::move(value));
    }

    bool lookup(char const* domain, void const* raw_key, size_t raw_key_size, std::string& out_value)
    {
        if (!raw_key || raw_key_size == 0 || raw_key_size > kMaxKeyBytes)
            return false;
        std::lock_guard<std::mutex> lock(m_mutex);
        std::string full_key = build_full_key_locked(domain, raw_key, raw_key_size);
        if (auto it = m_memory_cache.find(full_key); it != m_memory_cache.end()) {
            out_value = it->second;
            return true;
        }
        if (!m_disk_enabled)
            return false;
        std::string path = m_dir + "/" + hash_key_hex(full_key);
        int fd = ::open(path.c_str(), O_RDONLY | O_CLOEXEC);
        if (fd < 0)
            return false;
        struct stat st {};
        bool ok = ::fstat(fd, &st) == 0 && S_ISREG(st.st_mode) && st.st_size >= 8
            && static_cast<size_t>(st.st_size) <= 8 + full_key.size() + kMaxSingleEntryBytes;
        std::vector<uint8_t> buffer;
        if (ok) {
            buffer.resize(static_cast<size_t>(st.st_size));
            ok = read_all(fd, buffer.data(), buffer.size());
        }
        ::close(fd);
        if (!ok)
            return false;
        uint32_t header[2] {};
        std::memcpy(header, buffer.data(), sizeof(header));
        uint32_t magic = header[0];
        uint32_t stored_key_len = header[1];
        if (magic != kCacheMagic || stored_key_len != full_key.size() || buffer.size() <= 8 + stored_key_len)
            return false;
        if (std::memcmp(buffer.data() + 8, full_key.data(), stored_key_len) != 0)
            return false;
        size_t value_offset = 8 + stored_key_len;
        size_t value_len = buffer.size() - value_offset;
        out_value.assign(reinterpret_cast<char const*>(buffer.data() + value_offset), value_len);
        insert_memory_locked(full_key, out_value);
        return true;
    }

    void store_bytes(char const* domain, void const* raw_key, size_t raw_key_size, void const* value, size_t value_size)
    {
        if (!raw_key || raw_key_size == 0 || raw_key_size > kMaxKeyBytes
            || !value || value_size == 0 || value_size > kMaxSingleEntryBytes)
            return;
        std::lock_guard<std::mutex> lock(m_mutex);
        std::string full_key = build_full_key_locked(domain, raw_key, raw_key_size);
        if (full_key.size() > kMaxKeyBytes + 512)
            return;
        insert_memory_locked(full_key, std::string(static_cast<char const*>(value), value_size));
        if (!m_disk_enabled)
            return;
        size_t total_file_bytes = 8 + full_key.size() + value_size;
        prune_disk_if_needed_locked(total_file_bytes);
        if (m_disk_entries >= kMaxEntries || m_disk_bytes + total_file_bytes > kMaxTotalBytes)
            return;
        std::string final_path = m_dir + "/" + hash_key_hex(full_key);
        struct stat existing_st {};
        bool existed = (::stat(final_path.c_str(), &existing_st) == 0 && S_ISREG(existing_st.st_mode));
        size_t old_size = existed && existing_st.st_size > 0 ? static_cast<size_t>(existing_st.st_size) : 0;
        uint64_t seq = ++m_write_seq;
        std::string tmp_path = m_dir + "/.tmp." + std::to_string(static_cast<long>(::getpid())) + "." + std::to_string(seq);
        int fd = ::open(tmp_path.c_str(), O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0600);
        if (fd < 0)
            return;
        uint32_t header[2] { kCacheMagic, static_cast<uint32_t>(full_key.size()) };
        bool wrote = write_all(fd, header, sizeof(header))
            && write_all(fd, full_key.data(), full_key.size())
            && write_all(fd, value, value_size);
        bool closed = (::close(fd) == 0);
        if (wrote && closed && ::rename(tmp_path.c_str(), final_path.c_str()) == 0) {
            if (existed) {
                m_disk_bytes = m_disk_bytes > old_size ? (m_disk_bytes - old_size) : 0;
            } else {
                ++m_disk_entries;
            }
            m_disk_bytes += total_file_bytes;
        } else {
            ::unlink(tmp_path.c_str());
        }
    }

    mutable std::mutex m_mutex;
    std::string m_dir;
    std::string m_namespace_prefix { "v1|unknown|unknown|unknown|" };
    std::unordered_map<std::string, std::string> m_memory_cache;
    size_t m_memory_bytes { 0 };
    size_t m_disk_entries { 0 };
    size_t m_disk_bytes { 0 };
    uint64_t m_write_seq { 0 };
    bool m_disk_enabled { false };
};

struct NativeWindowOptApi {
    void* library { dlopen("libnative_window.so", RTLD_NOW | RTLD_LOCAL) };
    decltype(&::OH_NativeWindow_NativeWindowHandleOpt) handle_opt {
        library ? reinterpret_cast<decltype(&::OH_NativeWindow_NativeWindowHandleOpt)>(dlsym(library, "OH_NativeWindow_NativeWindowHandleOpt")) : nullptr
    };
};
static NativeWindowOptApi& native_window_opt_api()
{
    static NativeWindowOptApi api;
    return api;
}

static GLuint compile_shader(NativeApi const& api, GLenum type, char const* source)
{
    GLuint shader = api.gl_CreateShader(type);
    if (!shader) return 0;
    api.gl_ShaderSource(shader, 1, &source, nullptr);
    api.gl_CompileShader(shader);
    GLint compiled = 0;
    api.gl_GetShaderiv(shader, GL_COMPILE_STATUS, &compiled);
    if (!compiled) {
        api.gl_DeleteShader(shader);
        return 0;
    }
    return shader;
}

class OhosSkiaBackendContext;
static thread_local OhosSkiaBackendContext const* s_bound_skia_context { nullptr };

class OhosSkiaBackendContext final : public SkiaBackendContext {
public:
    struct PresenterConfig {
        EGLContext context { EGL_NO_CONTEXT };
        EGLSurface pbuffer { EGL_NO_SURFACE };
        GLuint program { 0 };
        GLuint vbo { 0 };
        GLuint sampler { 0 };
        GLint u_uv_scale { -1 };
        GLint u_flip_y { -1 };
        GLint u_swap_rb { -1 };
        float flip_y { 1.0f };
        float swap_rb { 0.0f };
        bool ready { false };
    };

    OhosSkiaBackendContext(NativeApi& api, EGLDisplay display, EGLConfig config, EGLSurface surface, EGLContext egl_context,
        sk_sp<GrDirectContext> context, PresenterConfig presenter)
        : m_api(api), m_display(display), m_config(config), m_surface(surface), m_egl_context(egl_context)
        , m_context(move(context)), m_presenter(presenter), m_thread(pthread_self())
    { }

    ~OhosSkiaBackendContext() override
    {
        if (s_bound_skia_context == this)
            s_bound_skia_context = nullptr;
        if (m_window_cleanup) { m_window_cleanup->stop(); m_window_cleanup = nullptr; }
        if (!make_current()) m_context->abandonContext();
        for (auto const& [_, entry] : m_windows)
            Ladybird::OHOS::shared_producer_surface_destroyed(m_api.DestroySurface(m_display, entry.surface) == EGL_TRUE);
        m_windows.clear();
        if (m_presenter.context != EGL_NO_CONTEXT) {
            s_bound_skia_context = nullptr;
            if (m_presenter.pbuffer != EGL_NO_SURFACE
                && m_api.MakeCurrent(m_display, m_presenter.pbuffer, m_presenter.pbuffer, m_presenter.context) == EGL_TRUE) {
                if (m_presenter.sampler && m_api.gl_DeleteSamplers) m_api.gl_DeleteSamplers(1, &m_presenter.sampler);
                if (m_presenter.vbo) m_api.gl_DeleteBuffers(1, &m_presenter.vbo);
                if (m_presenter.program) m_api.gl_DeleteProgram(m_presenter.program);
            }
            if (m_api.GetCurrentContext() == m_presenter.context)
                m_api.MakeCurrent(m_display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
            m_api.DestroyContext(m_display, m_presenter.context);
            if (m_presenter.pbuffer != EGL_NO_SURFACE)
                m_api.DestroySurface(m_display, m_presenter.pbuffer);
        }
        m_context.reset();
        if (s_bound_skia_context == this)
            s_bound_skia_context = nullptr;
        if (m_api.GetCurrentContext() == m_egl_context)
            m_api.MakeCurrent(m_display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        auto context_destroyed = m_api.DestroyContext(m_display, m_egl_context) == EGL_TRUE;
        auto surface_destroyed = m_api.DestroySurface(m_display, m_surface) == EGL_TRUE;
        if (LadybirdPaintingMetricsEnabled()) {
            LadybirdReportPaintingDiagnostic(context_destroyed && surface_destroyed
                ? "SkiaGpu lifecycleDestroy=PASS" : "SkiaGpu lifecycleDestroy=FAIL");
        }
        // The default EGLDisplay is also used by Qt / ANGLE. Do not terminate it.
    }

    GrDirectContext* sk_context() const override
    {
        if (!make_current()) fail_runtime("EGL-make-current");
        if (LadybirdPageGpuFault() == 2 && now_us() - m_created_us >= 20000000) {
            m_context->abandonContext();
            fail_runtime("diagnostic-context-loss");
        }
        if (m_context->abandoned()) fail_runtime("Ganesh-context-lost");
        return m_context.get();
    }

    MetalContext& metal_context() override { VERIFY_NOT_REACHED(); }
    VulkanContext const& vulkan_context() override { VERIFY_NOT_REACHED(); }

    bool present_shared_window(PaintingSurface& source, std::shared_ptr<SharedNativeWindow> const& window,
        int32_t painted_width, int32_t painted_height)
    {
        if (!m_window_cleanup) {
            m_window_cleanup = Core::Timer::create_repeating(AK::Duration::from_milliseconds(1000), [this] { retire_shared_windows(); });
            m_window_cleanup->start();
        }
        (void)sk_context();
        retire_shared_windows();
        if (!m_presenter.ready || !window || window->retired.load())
            return false;

        int32_t const tex_w = source.size().width();
        int32_t const tex_h = source.size().height();
        int32_t const draw_w = painted_width > 0 ? std::min(painted_width, tex_w) : tex_w;
        int32_t const draw_h = painted_height > 0 ? std::min(painted_height, tex_h) : tex_h;
        if (tex_w <= 0 || tex_h <= 0 || draw_w <= 0 || draw_h <= 0)
            return false;

        // Zero-copy handle to Skia's already-flushed GL texture (no makeImageSnapshot copy).
        auto backend_tex = SkSurfaces::GetBackendTexture(&source.sk_surface(), SkSurfaces::BackendHandleAccess::kFlushRead);
        GrGLTextureInfo gl_info {};
        if (!backend_tex.isValid() || !GrBackendTextures::GetGLTextureInfo(backend_tex, &gl_info)
            || gl_info.fID == 0 || gl_info.fTarget != GL_TEXTURE_2D)
            return false;

        // GPU-side ordering barrier from Skia's m_egl_context to m_presenter.context (0 CPU stall).
        GLsync fence = m_api.gl_FenceSync && m_api.gl_WaitSync && m_api.gl_DeleteSync
            ? m_api.gl_FenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0) : nullptr;
        m_api.gl_Flush();

        auto& opt_api = native_window_opt_api();
        if (!opt_api.handle_opt) {
            if (fence) m_api.gl_DeleteSync(fence);
            return sharing_failure("native-window-api");
        }

        bool needs_geometry_check = false;
        auto found = m_windows.find(window.get());
        if (found == m_windows.end()) {
            if (!configure_native_window(opt_api.handle_opt, window->window, draw_w, draw_h, /*initial=*/true)) {
                if (fence) m_api.gl_DeleteSync(fence);
                return sharing_failure("native-window-configuration");
            }
            auto surface = m_api.CreateWindowSurface(m_display, m_config, reinterpret_cast<EGLNativeWindowType>(window->window), nullptr);
            if (surface == EGL_NO_SURFACE) {
                if (fence) m_api.gl_DeleteSync(fence);
                return sharing_failure("ANGLE-window-surface");
            }
            found = m_windows.emplace(window.get(), WindowEntry { window, surface, draw_w, draw_h, false }).first;
            Ladybird::OHOS::shared_producer_surface_created();
            needs_geometry_check = true;
        } else if (found->second.width != draw_w || found->second.height != draw_h) {
            if (!configure_native_window(opt_api.handle_opt, window->window, draw_w, draw_h, /*initial=*/false)) {
                if (fence) m_api.gl_DeleteSync(fence);
                return sharing_failure("native-window-resize");
            }
            found->second.width = draw_w;
            found->second.height = draw_h;
            needs_geometry_check = true;
        }

        auto& entry = found->second;
        // Switch ONLY to the dedicated shared presenter context — Skia's m_egl_context state
        // is completely untouched, eliminating BOTH context->resetContext() calls!
        s_bound_skia_context = nullptr;
        if (!m_api.MakeCurrent(m_display, entry.surface, entry.surface, m_presenter.context)) {
            if (fence) m_api.gl_DeleteSync(fence);
            if (!make_current()) fail_runtime("shared-window-restore-context");
            return sharing_failure("ANGLE-window-make-current");
        }

        // If ANGLE cached the previous buffer geometry on resize, recreate the window surface once.
        if (needs_geometry_check && m_api.QuerySurface) {
            EGLint cur_w = 0, cur_h = 0;
            if (m_api.QuerySurface(m_display, entry.surface, EGL_WIDTH, &cur_w) == EGL_TRUE
                && m_api.QuerySurface(m_display, entry.surface, EGL_HEIGHT, &cur_h) == EGL_TRUE
                && (cur_w != draw_w || cur_h != draw_h)) {
                m_api.MakeCurrent(m_display, m_presenter.pbuffer, m_presenter.pbuffer, m_presenter.context);
                Ladybird::OHOS::shared_producer_surface_destroyed(m_api.DestroySurface(m_display, entry.surface) == EGL_TRUE);
                entry.surface = m_api.CreateWindowSurface(m_display, m_config, reinterpret_cast<EGLNativeWindowType>(window->window), nullptr);
                entry.swap_interval_set = false;
                if (entry.surface == EGL_NO_SURFACE) {
                    m_windows.erase(found);
                    if (fence) m_api.gl_DeleteSync(fence);
                    if (!make_current()) fail_runtime("shared-window-restore-context");
                    return sharing_failure("ANGLE-window-surface-resize");
                }
                Ladybird::OHOS::shared_producer_surface_created();
                if (!m_api.MakeCurrent(m_display, entry.surface, entry.surface, m_presenter.context)) {
                    if (fence) m_api.gl_DeleteSync(fence);
                    if (!make_current()) fail_runtime("shared-window-restore-context");
                    return sharing_failure("ANGLE-window-make-current-resize");
                }
            }
        }

        if (!entry.swap_interval_set && m_api.SwapInterval) {
            // Never stall the Compositor main thread inside eglSwapBuffers; OhosNativeVSyncScheduler paces frames.
            m_api.SwapInterval(m_display, 0);
            entry.swap_interval_set = true;
        }

        if (fence) {
            m_api.gl_WaitSync(fence, 0, GL_TIMEOUT_IGNORED);
            m_api.gl_DeleteSync(fence);
        }

        m_api.gl_Viewport(0, 0, draw_w, draw_h);
        m_api.gl_BindTexture(GL_TEXTURE_2D, gl_info.fID);
        m_api.gl_Uniform2f(m_presenter.u_uv_scale,
            static_cast<float>(draw_w) / static_cast<float>(tex_w),
            static_cast<float>(draw_h) / static_cast<float>(tex_h));
        m_api.gl_DrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        bool success = m_api.SwapBuffers(m_display, entry.surface) == EGL_TRUE;
        m_api.gl_BindTexture(GL_TEXTURE_2D, 0);

        // GPU-side read-completion barrier so Skia's context cannot overwrite this backing texture
        // before the presenter blit finishes sampling it, even with immediate early frame handoff.
        GLsync read_fence = m_api.gl_FenceSync && m_api.gl_WaitSync && m_api.gl_DeleteSync
            ? m_api.gl_FenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0) : nullptr;
        if (read_fence) m_api.gl_Flush();

        if (!make_current()) {
            if (read_fence) m_api.gl_DeleteSync(read_fence);
            fail_runtime("shared-window-restore-context");
        }
        if (read_fence) {
            m_api.gl_WaitSync(read_fence, 0, GL_TIMEOUT_IGNORED);
            m_api.gl_DeleteSync(read_fence);
        }
        if (!success) return window->retired.load() ? false : sharing_failure("GLES-window-swap");
        if (++m_shared_frames <= 3) {
            auto detail = ByteString::formatted(
                "SkiaGpu directPresent=OK frame={} painted={}x{} surface={}x{} resetContext=0 readbackBytes=0",
                m_shared_frames, draw_w, draw_h, tex_w, tex_h);
            LadybirdReportPaintingDiagnostic(detail.characters());
        }
        return true;
    }

private:
    static bool configure_native_window(decltype(&::OH_NativeWindow_NativeWindowHandleOpt) handle_opt,
        OHNativeWindow* native_window, int32_t width, int32_t height, bool initial)
    {
        if (initial) {
            // Keep the surface GPU-only (clear CPU_READ/CPU_WRITE) so GPU & RenderService can use AFBC compression.
            uint64_t usage = 0;
            if (handle_opt(native_window, GET_USAGE, &usage) == 0) {
                usage &= ~(static_cast<uint64_t>(NATIVEBUFFER_USAGE_CPU_READ) | static_cast<uint64_t>(NATIVEBUFFER_USAGE_CPU_WRITE));
                usage |= static_cast<uint64_t>(NATIVEBUFFER_USAGE_HW_RENDER) | static_cast<uint64_t>(NATIVEBUFFER_USAGE_HW_TEXTURE);
                (void)handle_opt(native_window, SET_USAGE, usage);
            }
            if (handle_opt(native_window, SET_FORMAT, static_cast<int32_t>(NATIVEBUFFER_PIXEL_FMT_RGBA_8888)) != 0)
                return false;
            (void)handle_opt(native_window, SET_TIMEOUT, 1000);
        }
        return handle_opt(native_window, SET_BUFFER_GEOMETRY, width, height) == 0;
    }

    void retire_shared_windows()
    {
        bool any_retired = false;
        for (auto const& [_, entry] : m_windows) {
            if (entry.window->retired.load()) {
                any_retired = true;
                break;
            }
        }
        if (!any_retired)
            return;
        auto previous_display = m_api.GetCurrentDisplay();
        auto previous_context = m_api.GetCurrentContext();
        auto previous_draw = m_api.GetCurrentSurface(EGL_DRAW);
        auto previous_read = m_api.GetCurrentSurface(EGL_READ);
        bool bound = false;
        for (auto it = m_windows.begin(); it != m_windows.end();) {
            if (!it->second.window->retired.load()) { ++it; continue; }
            if (!bound) { if (!make_current()) fail_runtime("shared-window-retirement-context"); bound = true; }
            Ladybird::OHOS::shared_producer_surface_destroyed(m_api.DestroySurface(m_display, it->second.surface) == EGL_TRUE);
            it = m_windows.erase(it);
        }
        if (bound && (previous_context != m_egl_context || previous_draw != m_surface || previous_read != m_surface)) {
            auto restore_display = previous_display == EGL_NO_DISPLAY ? m_display : previous_display;
            s_bound_skia_context = nullptr;
            if (!m_api.MakeCurrent(restore_display, previous_draw, previous_read, previous_context))
                fail_runtime("shared-window-retirement-restore-context");
        }
    }
    bool sharing_failure(char const* reason)
    {
        LadybirdDisableGpuImageSharing();
        auto detail = ByteString::formatted("SkiaGpu imageSharing=fallback reason={} savedSettingUnchanged=true", reason);
        LadybirdReportPaintingDiagnostic(detail.characters());
        return false;
    }
    [[noreturn]] void fail_runtime(char const* reason) const
    {
        auto detail = ByteString::formatted("SkiaGpu fallback=cpu reason={} reconnect=required", reason);
        LadybirdReportPaintingDiagnostic(detail.characters());
        _exit(70);
    }
    bool make_current() const
    {
        if (!LadybirdExperimentalWebGLEnabled() && s_bound_skia_context == this)
            return true;
        if (!pthread_equal(m_thread, pthread_self())) return false;
        if (m_api.GetCurrentContext() == m_egl_context && m_api.GetCurrentDisplay() == m_display
            && m_api.GetCurrentSurface(EGL_DRAW) == m_surface) {
            s_bound_skia_context = this;
            return true;
        }
        auto success = m_api.MakeCurrent(m_display, m_surface, m_surface, m_egl_context) == EGL_TRUE;
        if (success) {
            s_bound_skia_context = this;
            if (LadybirdPaintingMetricsEnabled()) ++s_timing.switches;
        } else {
            s_bound_skia_context = nullptr;
        }
        return success;
    }

    NativeApi& m_api;
    EGLDisplay m_display;
    EGLConfig m_config;
    EGLSurface m_surface;
    EGLContext m_egl_context;
    sk_sp<GrDirectContext> m_context;
    PresenterConfig m_presenter;
    pthread_t m_thread;
    uint64_t m_created_us { now_us() };
    struct WindowEntry {
        std::shared_ptr<SharedNativeWindow> window;
        EGLSurface surface { EGL_NO_SURFACE };
        int32_t width { 0 };
        int32_t height { 0 };
        bool swap_interval_set { false };
    };
    std::map<SharedNativeWindow*, WindowEntry> m_windows;
    uint64_t m_shared_frames { 0 };
    RefPtr<Core::Timer> m_window_cleanup;
};

static OhosSkiaBackendContext::PresenterConfig init_direct_presenter(
    NativeApi const& api, EGLDisplay display, EGLConfig config, EGLSurface skia_surface,
    EGLContext skia_egl_context, GrDirectContext* sk_context, int client_version)
{
    OhosSkiaBackendContext::PresenterConfig out {};
    if (!LadybirdGpuImageSharingActive() || !api.presenter_gl_valid())
        return out;
    s_bound_skia_context = nullptr;

    // 1. Render a 24x24 padded BGRA_8888 test pattern on Skia's context:
    //    top [0..16, 0..8) = (17, 83, 149, 255), bottom [0..16, 8..16) = (220, 40, 60, 255),
    //    padding rows/cols [16..24) = (0, 255, 0, 255).
    auto info = SkImageInfo::Make(24, 24, kBGRA_8888_SkColorType, kPremul_SkAlphaType, SkColorSpace::MakeSRGB());
    auto probe = SkSurfaces::RenderTarget(sk_context, skgpu::Budgeted::kNo, info);
    if (!probe) return out;
    probe->getCanvas()->clear(SkColorSetARGB(255, 0, 255, 0));
    SkPaint top_paint;
    top_paint.setColor(SkColorSetARGB(255, 17, 83, 149));
    probe->getCanvas()->drawRect(SkRect::MakeXYWH(0, 0, 16, 8), top_paint);
    SkPaint bottom_paint;
    bottom_paint.setColor(SkColorSetARGB(255, 220, 40, 60));
    probe->getCanvas()->drawRect(SkRect::MakeXYWH(0, 8, 16, 8), bottom_paint);

    auto backend_tex = SkSurfaces::GetBackendTexture(probe.get(), SkSurfaces::BackendHandleAccess::kFlushRead);
    GrGLTextureInfo gl_info {};
    if (!backend_tex.isValid() || !GrBackendTextures::GetGLTextureInfo(backend_tex, &gl_info)
        || gl_info.fID == 0 || gl_info.fTarget != GL_TEXTURE_2D)
        return out;

    GLsync fence = api.gl_FenceSync && api.gl_WaitSync && api.gl_DeleteSync
        ? api.gl_FenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0) : nullptr;
    api.gl_Flush();

    EGLint pbuffer_attrs[] { EGL_WIDTH, 1, EGL_HEIGHT, 1, EGL_NONE };
    out.pbuffer = api.CreatePbufferSurface(display, config, pbuffer_attrs);
    EGLint ctx_attrs[] { EGL_CONTEXT_CLIENT_VERSION, client_version, EGL_NONE };
    out.context = out.pbuffer != EGL_NO_SURFACE
        ? api.CreateContext(display, config, skia_egl_context, ctx_attrs) : EGL_NO_CONTEXT;

    auto cleanup = [&] {
        if (fence) { api.gl_DeleteSync(fence); fence = nullptr; }
        if (out.context != EGL_NO_CONTEXT) {
            if (out.pbuffer != EGL_NO_SURFACE
                && api.MakeCurrent(display, out.pbuffer, out.pbuffer, out.context) == EGL_TRUE) {
                if (out.sampler && api.gl_DeleteSamplers) api.gl_DeleteSamplers(1, &out.sampler);
                if (out.vbo) api.gl_DeleteBuffers(1, &out.vbo);
                if (out.program) api.gl_DeleteProgram(out.program);
            }
            api.MakeCurrent(display, skia_surface, skia_surface, skia_egl_context);
            api.DestroyContext(display, out.context);
        } else {
            api.MakeCurrent(display, skia_surface, skia_surface, skia_egl_context);
        }
        if (out.pbuffer != EGL_NO_SURFACE) api.DestroySurface(display, out.pbuffer);
        out = {};
    };

    if (out.context == EGL_NO_CONTEXT || api.MakeCurrent(display, out.pbuffer, out.pbuffer, out.context) != EGL_TRUE) {
        cleanup();
        return out;
    }

    if (fence) {
        api.gl_WaitSync(fence, 0, GL_TIMEOUT_IGNORED);
        api.gl_DeleteSync(fence);
        fence = nullptr;
    }

    static constexpr char kVertexShader[] =
        "attribute vec2 a_pos;\n"
        "attribute vec2 a_uv;\n"
        "uniform vec2 u_uv_scale;\n"
        "uniform float u_flip_y;\n"
        "varying vec2 v_uv;\n"
        "void main() {\n"
        "    gl_Position = vec4(a_pos, 0.0, 1.0);\n"
        "    v_uv = vec2(a_uv.x * u_uv_scale.x, mix(a_uv.y * u_uv_scale.y, 1.0 - a_uv.y * u_uv_scale.y, u_flip_y));\n"
        "}\n";
    static constexpr char kFragmentShader[] =
        "precision mediump float;\n"
        "varying vec2 v_uv;\n"
        "uniform sampler2D u_tex;\n"
        "uniform float u_swap_rb;\n"
        "void main() {\n"
        "    vec4 c = texture2D(u_tex, v_uv);\n"
        "    gl_FragColor = mix(c, c.bgra, u_swap_rb);\n"
        "}\n";

    GLuint vs = compile_shader(api, GL_VERTEX_SHADER, kVertexShader);
    GLuint fs = compile_shader(api, GL_FRAGMENT_SHADER, kFragmentShader);
    if (!vs || !fs) {
        if (vs) api.gl_DeleteShader(vs);
        if (fs) api.gl_DeleteShader(fs);
        cleanup();
        return out;
    }
    out.program = api.gl_CreateProgram();
    api.gl_AttachShader(out.program, vs);
    api.gl_AttachShader(out.program, fs);
    api.gl_BindAttribLocation(out.program, 0, "a_pos");
    api.gl_BindAttribLocation(out.program, 1, "a_uv");
    api.gl_LinkProgram(out.program);
    api.gl_DeleteShader(vs);
    api.gl_DeleteShader(fs);
    GLint linked = 0;
    api.gl_GetProgramiv(out.program, GL_LINK_STATUS, &linked);
    if (!linked) {
        cleanup();
        return out;
    }

    out.u_uv_scale = api.gl_GetUniformLocation(out.program, "u_uv_scale");
    out.u_flip_y = api.gl_GetUniformLocation(out.program, "u_flip_y");
    out.u_swap_rb = api.gl_GetUniformLocation(out.program, "u_swap_rb");
    GLint u_tex = api.gl_GetUniformLocation(out.program, "u_tex");
    if (out.u_uv_scale < 0 || out.u_flip_y < 0 || out.u_swap_rb < 0 || u_tex < 0) {
        cleanup();
        return out;
    }

    static constexpr GLfloat kQuad[16] {
        -1.0f,  1.0f, 0.0f, 0.0f,
        -1.0f, -1.0f, 0.0f, 1.0f,
         1.0f,  1.0f, 1.0f, 0.0f,
         1.0f, -1.0f, 1.0f, 1.0f,
    };
    api.gl_GenBuffers(1, &out.vbo);
    api.gl_BindBuffer(GL_ARRAY_BUFFER, out.vbo);
    api.gl_BufferData(GL_ARRAY_BUFFER, sizeof(kQuad), kQuad, GL_STATIC_DRAW);

    // Permanent GL state on our dedicated presenter context.
    api.gl_UseProgram(out.program);
    api.gl_Uniform1i(u_tex, 0);
    api.gl_EnableVertexAttribArray(0);
    api.gl_EnableVertexAttribArray(1);
    api.gl_VertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 4 * sizeof(GLfloat), nullptr);
    api.gl_VertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, 4 * sizeof(GLfloat), reinterpret_cast<void*>(2 * sizeof(GLfloat)));
    api.gl_Disable(GL_DEPTH_TEST);
    api.gl_Disable(GL_STENCIL_TEST);
    api.gl_Disable(GL_BLEND);
    api.gl_Disable(GL_SCISSOR_TEST);
    api.gl_Disable(GL_CULL_FACE);
    api.gl_ActiveTexture(GL_TEXTURE0);

    // Use a GLES3 sampler object so we NEVER mutate Skia's texture parameters.
    if (client_version >= 3 && api.gl_GenSamplers && api.gl_SamplerParameteri && api.gl_BindSampler) {
        api.gl_GenSamplers(1, &out.sampler);
        api.gl_SamplerParameteri(out.sampler, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        api.gl_SamplerParameteri(out.sampler, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        api.gl_SamplerParameteri(out.sampler, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        api.gl_SamplerParameteri(out.sampler, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        api.gl_BindSampler(0, out.sampler);
    }

    // 2. Verify orientation (flip_y), channel order (swap_rb), and 16/24 crop into a 16x16 FBO.
    GLuint fbo = 0, dst_tex = 0;
    api.gl_GenTextures(1, &dst_tex);
    api.gl_BindTexture(GL_TEXTURE_2D, dst_tex);
    api.gl_TexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    api.gl_TexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    api.gl_TexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, 16, 16, 0, GL_RGBA, GL_UNSIGNED_BYTE, nullptr);
    api.gl_GenFramebuffers(1, &fbo);
    api.gl_BindFramebuffer(GL_FRAMEBUFFER, fbo);
    api.gl_FramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, dst_tex, 0);

    bool matched = false;
    if (api.gl_CheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE) {
        api.gl_Viewport(0, 0, 16, 16);
        api.gl_BindTexture(GL_TEXTURE_2D, gl_info.fID);
        api.gl_Uniform2f(out.u_uv_scale, 16.0f / 24.0f, 16.0f / 24.0f);
        uint8_t pixels[16 * 16 * 4] {};
        auto px_eq = [&](int row, int col, uint8_t r, uint8_t g, uint8_t b, uint8_t a) {
            size_t off = static_cast<size_t>((row * 16 + col) * 4);
            return pixels[off] == r && pixels[off + 1] == g && pixels[off + 2] == b && pixels[off + 3] == a;
        };
        for (float flip : { 1.0f, 0.0f }) {
            for (float swap : { 0.0f, 1.0f }) {
                api.gl_Uniform1f(out.u_flip_y, flip);
                api.gl_Uniform1f(out.u_swap_rb, swap);
                api.gl_DrawArrays(GL_TRIANGLE_STRIP, 0, 4);
                api.gl_ReadPixels(0, 0, 16, 16, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
                // GL row 13 (ndc_y > 0 = screen top) must match Skia top half (17, 83, 149, 255).
                // GL row 2  (ndc_y < 0 = screen bottom) must match Skia bottom half (220, 40, 60, 255).
                if (px_eq(13, 8, 17, 83, 149, 255) && px_eq(2, 8, 220, 40, 60, 255)) {
                    out.flip_y = flip;
                    out.swap_rb = swap;
                    matched = true;
                    break;
                }
            }
            if (matched) break;
        }
        api.gl_BindTexture(GL_TEXTURE_2D, 0);
    }

    api.gl_BindFramebuffer(GL_FRAMEBUFFER, 0);
    api.gl_DeleteFramebuffers(1, &fbo);
    api.gl_DeleteTextures(1, &dst_tex);

    if (!matched) {
        LadybirdReportPaintingDiagnostic("SkiaGpu directPresenter=FAIL reason=orientation-or-channel-probe");
        cleanup();
        return out;
    }

    api.gl_Uniform1f(out.u_flip_y, out.flip_y);
    api.gl_Uniform1f(out.u_swap_rb, out.swap_rb);
    api.MakeCurrent(display, skia_surface, skia_surface, skia_egl_context);
    out.ready = true;
    auto detail = ByteString::formatted("SkiaGpu directPresenter=PASS flipY={} swapRB={} sampler={}",
        static_cast<int>(out.flip_y), static_cast<int>(out.swap_rb), out.sampler != 0 ? 1 : 0);
    LadybirdReportPaintingDiagnostic(detail.characters());
    return out;
}

bool present_ohos_skia_shared_window(PaintingSurface& surface, std::shared_ptr<SharedNativeWindow> const& window,
    int32_t painted_width, int32_t painted_height)
{
    auto context = surface.skia_backend_context();
    auto* ohos = context ? dynamic_cast<OhosSkiaBackendContext*>(context.ptr()) : nullptr;
    return ohos && ohos->present_shared_window(surface, window, painted_width, painted_height);
}

static RefPtr<SkiaBackendContext> try_create_ohos_skia_backend(NativeApi& api, char const*& failure_reason)
{
    if (!api.valid()) {
        failure_reason = api.is_native_system ? "native-EGL-GLES-load" : "ANGLE-EGL-GLES-load";
        return {};
    }
    EGLDisplay display = EGL_NO_DISPLAY;
    if (api.is_native_system) {
        display = api.GetDisplay(EGL_DEFAULT_DISPLAY);
    } else {
        EGLAttrib display_attributes[] { EGL_PLATFORM_ANGLE_TYPE_ANGLE, EGL_PLATFORM_ANGLE_TYPE_OPENGLES_ANGLE,
            EGL_PLATFORM_ANGLE_DEVICE_TYPE_ANGLE, EGL_PLATFORM_ANGLE_DEVICE_TYPE_EGL_ANGLE, EGL_NONE };
        display = api.GetPlatformDisplay(EGL_PLATFORM_ANGLE_ANGLE, reinterpret_cast<void*>(EGL_DEFAULT_DISPLAY), display_attributes);
    }
    EGLint major = 0, minor = 0;
    if (display == EGL_NO_DISPLAY || !api.Initialize(display, &major, &minor) || !api.BindAPI(EGL_OPENGL_ES_API)) {
        failure_reason = "EGL-initialize";
        return {};
    }
    EGLConfig config {};
    EGLSurface surface = EGL_NO_SURFACE;
    EGLContext egl_context = EGL_NO_CONTEXT;
    int client_version = 3;
    for (; client_version >= 2; --client_version) {
        EGLint attributes[] { EGL_SURFACE_TYPE, EGL_PBUFFER_BIT | (LadybirdGpuImageSharingActive() ? EGL_WINDOW_BIT : 0),
            EGL_RENDERABLE_TYPE, client_version == 3 ? 0x0040 /* EGL_OPENGL_ES3_BIT */ : EGL_OPENGL_ES2_BIT,
            EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8, EGL_NONE };
        EGLint count = 0;
        if (!api.ChooseConfig(display, attributes, &config, 1, &count) || count != 1) continue;
        EGLint pbuffer[] { EGL_WIDTH, 1, EGL_HEIGHT, 1, EGL_NONE };
        surface = api.CreatePbufferSurface(display, config, pbuffer);
        if (surface == EGL_NO_SURFACE) continue;
        EGLint context_attributes[] { EGL_CONTEXT_CLIENT_VERSION, client_version, EGL_NONE };
        egl_context = api.CreateContext(display, config, EGL_NO_CONTEXT, context_attributes);
        if (egl_context != EGL_NO_CONTEXT) break;
        api.DestroySurface(display, surface);
        surface = EGL_NO_SURFACE;
    }
    if (egl_context == EGL_NO_CONTEXT) {
        failure_reason = "EGL-context";
        return {};
    }
    auto release = [&] {
        s_bound_skia_context = nullptr;
        api.MakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        api.DestroyContext(display, egl_context);
        api.DestroySurface(display, surface);
    };
    s_bound_skia_context = nullptr;
    if (!api.MakeCurrent(display, surface, surface, egl_context)) {
        release();
        failure_reason = "EGL-make-current";
        return {};
    }

    auto const* renderer = api.gl_GetString ? reinterpret_cast<char const*>(api.gl_GetString(GL_RENDERER)) : nullptr;
    auto const* gl_version = api.gl_GetString ? reinterpret_cast<char const*>(api.gl_GetString(GL_VERSION)) : nullptr;
    auto& shader_cache = OhosShaderDiskCache::the();
    shader_cache.configure(api.is_native_system ? "native" : "angle",
        renderer ? renderer : "unknown", gl_version ? gl_version : "unknown");
    if (!api.blob_cache_registered && api.GetProcAddress) {
        auto set_blob_funcs = reinterpret_cast<PFNEGLSETBLOBCACHEFUNCSANDROIDPROC>(
            api.GetProcAddress("eglSetBlobCacheFuncsANDROID"));
        if (set_blob_funcs) {
            set_blob_funcs(display, &OhosShaderDiskCache::egl_set_blob, &OhosShaderDiskCache::egl_get_blob);
            (void)api.GetError();
            api.blob_cache_registered = true;
        }
    }

    auto interface = GrGLMakeAssembledGLESInterface(&api, NativeApi::resolve);
    GrContextOptions options;
    options.fPersistentCache = &shader_cache;
    options.fShaderCacheStrategy = GrContextOptions::ShaderCacheStrategy::kBackendBinary;
    options.fReduceOpsTaskSplitting = GrContextOptions::Enable::kNo;
    options.fGlyphCacheTextureMaximumBytes = 4 * 1024 * 1024;
    auto context = interface ? GrDirectContexts::MakeGL(interface, options) : nullptr;
    if (!context) {
        release();
        failure_reason = "Ganesh-context";
        return {};
    }
    context->setResourceCacheLimit(160 * 1024 * 1024);

    // A genuine GPU render target, colour readback, and release check at context creation.
    bool self_check = false;
    {
        auto info = SkImageInfo::Make(16, 16, kBGRA_8888_SkColorType, kPremul_SkAlphaType, SkColorSpace::MakeSRGB());
        auto check = SkSurfaces::RenderTarget(context.get(), skgpu::Budgeted::kNo, info);
        if (check) {
            check->getCanvas()->clear(SkColorSetARGB(255, 17, 83, 149));
            context->flushAndSubmit(check.get(), GrSyncCpu::kYes);
            uint32_t pixels[256] {};
            self_check = check->readPixels(info, pixels, 16 * 4, 0, 0)
                && pixels[0] == 0xff115395 && pixels[255] == 0xff115395;
        }
    }
    if (!self_check) {
        context.reset();
        release();
        failure_reason = "GPU-pixel-self-check";
        return {};
    }

    auto presenter = init_direct_presenter(api, display, config, surface, egl_context, context.get(), client_version);
    if (api.is_native_system && LadybirdGpuImageSharingActive() && !presenter.ready) {
        context.reset();
        release();
        failure_reason = "direct-presenter";
        return {};
    }
    auto text = ByteString::formatted(
        "SkiaGpu backend=GLES loader={} clientVersion={} renderer={} pixelSelfCheck=PASS directPresenter={}",
        api.is_native_system ? "native-system-EGL" : "ANGLE-native-EGL",
        client_version, renderer ? renderer : "unknown", presenter.ready ? "READY" : "OFF");
    LadybirdReportPaintingDiagnostic(text.characters());
    return adopt_ref(*new OhosSkiaBackendContext(api, display, config, surface, egl_context, move(context), presenter));
}

RefPtr<SkiaBackendContext> create_ohos_skia_backend()
{
    if (!LadybirdPageGpuPaintingActive()) return {};
    if (LadybirdPageGpuFault() == 1) {
        LadybirdReportPaintingDiagnostic("SkiaGpu fallback=cpu reason=diagnostic-initialization-failure");
        return {};
    }
    if (!LadybirdExperimentalWebGLEnabled()) {
        static NeverDestroyed<NativeApi> native_storage(
            "/system/lib64/libEGL.so", "/system/lib64/libGLESv3.so", true, "libEGL.so", "libGLESv3.so");
        char const* native_failure = "unknown";
        if (auto backend = try_create_ohos_skia_backend(*native_storage, native_failure))
            return backend;
        auto detail = ByteString::formatted("SkiaGpu nativeBypass=fallback-to-ANGLE reason={}", native_failure);
        LadybirdReportPaintingDiagnostic(detail.characters());
    }
    static NeverDestroyed<NativeApi> angle_storage("libohangle-egl.so", "libohangle-gles.so", false);
    char const* angle_failure = "unknown";
    if (auto backend = try_create_ohos_skia_backend(*angle_storage, angle_failure))
        return backend;
    auto detail = ByteString::formatted("SkiaGpu fallback=cpu reason={}", angle_failure);
    LadybirdReportPaintingDiagnostic(detail.characters());
    return {};
}
}

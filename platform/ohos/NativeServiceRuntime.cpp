// SPDX-License-Identifier: BSD-2-Clause
#include "NativeServiceRuntime.h"
#include "NativeServiceStartup.h"
#include "ServicePolicy.h"
#include "OhosFrameTimeline.h"
#include <AK/Array.h>
#include <AK/ByteString.h>
#include <AK/HashMap.h>
#include <AK/kmalloc.h>
#include <LibCore/EventLoop.h>
#include <LibCore/File.h>
#include <LibCore/Notifier.h>
#include <cerrno>
#include <cstring>
#include <unistd.h>

namespace WebView {
class RuntimeObserver;
static HashMap<pid_t, OwnPtr<RuntimeObserver>>& observers();
class RuntimeObserver {
public:
    AK_ALLOC_WITH_KMALLOC;
    RuntimeObserver(NonnullOwnPtr<Core::File> file, pid_t pid, ByteString role)
        : m_file(move(file)), m_pid(pid), m_role(move(role))
    {
        m_notifier = Core::Notifier::construct(m_file->fd(), Core::Notifier::Type::Read);
        m_notifier->on_activation = [this] { read_frame(); };
    }
private:
    void finish()
    {
        m_notifier->set_enabled(false);
        auto* identity = this;
        Core::deferred_invoke([pid = m_pid, identity] {
            auto found = observers().find(pid);
            if (found != observers().end() && found->value.ptr() == identity) observers().remove(found);
        });
    }
    void read_frame()
    {
        for (unsigned reads = 0; reads < 8; ++reads) {
            auto count = ::read(m_file->fd(), m_bytes.data() + m_received, m_expected - m_received);
            if (count < 0 && errno == EINTR) continue;
            if (count < 0 && errno == EAGAIN) return;
            if (count <= 0) { finish(); return; }
            m_received += static_cast<size_t>(count);
            if (m_received != m_expected) continue;
            if (m_expected == sizeof(LadybirdStartupHeader)) {
                memcpy(&m_header, m_bytes.data(), sizeof(m_header));
                if (m_header.magic != LADYBIRD_STARTUP_MAGIC
                    || (m_header.stage != LADYBIRD_STARTUP_FAILED
                        && (m_header.stage != LADYBIRD_RUNTIME_DIAGNOSTIC || m_role != "Compositor"))
                    || !m_header.detail_size || m_header.detail_size > LADYBIRD_STARTUP_MAX_DETAIL) {
                    warnln("Native {} runtime channel rejected an invalid frame", m_role); finish(); return;
                }
                m_expected += m_header.detail_size;
                continue;
            }
            auto detail = StringView { m_bytes.data() + sizeof(m_header), m_header.detail_size };
            if (m_header.stage == LADYBIRD_RUNTIME_DIAGNOSTIC) {
                if (++m_diagnostic_count > 64 || detail.contains('\n') || detail.contains('\r') || detail.contains('\0')) {
                    warnln("Native {} runtime channel rejected an invalid diagnostic", m_role); finish(); return;
                }
                dbgln("OHLadybird.NativeGraphics PID {}: {}", m_pid, detail);
                if (detail.starts_with("FrameTimeline "sv)) {
                    auto text = detail.to_byte_string();
                    Ladybird::OHOS::LadybirdFrameTimelineIngest(m_pid, text.characters());
                }
                if (detail.starts_with("SkiaGpu fallback=cpu reason="sv))
                    Ladybird::OHOS::LadybirdDisablePageGpuPainting();
                m_received = 0;
                m_expected = sizeof(LadybirdStartupHeader);
                continue;
            }
            warnln("Native {} PID {} returned an error: {}", m_role, m_pid, detail);
            finish(); return;
        }
    }
    NonnullOwnPtr<Core::File> m_file;
    RefPtr<Core::Notifier> m_notifier;
    pid_t m_pid;
    ByteString m_role;
    LadybirdStartupHeader m_header {};
    Array<u8, sizeof(LadybirdStartupHeader) + LADYBIRD_STARTUP_MAX_DETAIL> m_bytes;
    size_t m_received = 0;
    size_t m_expected = sizeof(LadybirdStartupHeader);
    unsigned m_diagnostic_count = 0;
};
static HashMap<pid_t, OwnPtr<RuntimeObserver>>& observers()
{
    static auto* map = new HashMap<pid_t, OwnPtr<RuntimeObserver>>;
    return *map;
}
ErrorOr<void> observe_native_service_runtime(int fd, pid_t pid, StringView role)
{
    if (observers().contains(pid)) return Error::from_errno(EEXIST);
    auto file = TRY(Core::File::adopt_fd(fd, Core::File::OpenMode::Read));
    observers().set(pid, make<RuntimeObserver>(move(file), pid, ByteString(role)));
    return {};
}
}

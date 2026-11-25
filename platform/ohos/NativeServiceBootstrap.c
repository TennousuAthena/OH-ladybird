// SPDX-License-Identifier: BSD-2-Clause
#include <AbilityKit/native_child_process.h>
#include "NativeServiceStartup.h"
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

// Keep the platform entry independent of the browser's C++ dependency graph.
// Report loader failures through the UI-owned pipe before loading that graph.
static void start_service(NativeChildProcess_Args args, const char* role, const char* library)
{
    int diagnostic_fd = -1;
    int startup_fd = -1;
    unsigned count = 0;
    for (NativeChildProcess_Fd* node = args.fdList.head; node && count++ < 16; node = node->next) {
        if (node->fdName && strcmp(node->fdName, "stderr") == 0 && node->fd >= 0)
            diagnostic_fd = node->fd;
        if (node->fdName && strcmp(node->fdName, "startup") == 0 && node->fd >= 0)
            startup_fd = node->fd;
    }
    if (ladybird_startup_send(startup_fd, LADYBIRD_STARTUP_ENTERED, role, strlen(role)) != 0)
        _Exit(1);
    if (diagnostic_fd >= 0)
        dprintf(diagnostic_fd, "OHLadybird.NativeBootstrap role=%s entry reached\n", role);
#ifdef OHOS_WEB_GC_TWO_THREADS
    if (strcmp(role, "WebContent") == 0)
        (void)setenv("LIBGC_MARKER_THREADS", "2", 0);
#endif
    void* handle = dlopen(library, RTLD_NOW | RTLD_LOCAL);
    if (!handle) {
        const char* error = dlerror();
        (void)ladybird_startup_send(startup_fd, LADYBIRD_STARTUP_FAILED, error, strnlen(error, LADYBIRD_STARTUP_MAX_DETAIL));
        if (diagnostic_fd >= 0)
            dprintf(diagnostic_fd, "OHLadybird.NativeBootstrap role=%s dlopen failed: %s\n", role, error);
        _Exit(1);
    }
    void (*entry)(NativeChildProcess_Args) = (void (*)(NativeChildProcess_Args))dlsym(handle, "LadybirdServiceMain");
    if (!entry) {
        const char* error = dlerror();
        (void)ladybird_startup_send(startup_fd, LADYBIRD_STARTUP_FAILED, error, strnlen(error, LADYBIRD_STARTUP_MAX_DETAIL));
        if (diagnostic_fd >= 0)
            dprintf(diagnostic_fd, "OHLadybird.NativeBootstrap role=%s dlsym failed: %s\n", role, error);
        _Exit(1);
    }
    // The actual service validates the envelope, credentials and sandbox, and
    // invokes the original upstream main. Retain the library until process exit.
    entry(args);
    _Exit(1); // Native service entries must exit with their upstream result.
}

#define SERVICE_ENTRY(role) \
    __attribute__((visibility("default"))) void Ladybird##role##Main(NativeChildProcess_Args args); \
    void Ladybird##role##Main(NativeChildProcess_Args args) { start_service(args, #role, "lib" #role ".so"); }

SERVICE_ENTRY(WebContent)
SERVICE_ENTRY(RequestServer)
SERVICE_ENTRY(ImageDecoder)
SERVICE_ENTRY(MediaServer)
SERVICE_ENTRY(AudioServer)
SERVICE_ENTRY(VideoDecoderServer)
SERVICE_ENTRY(Compositor)

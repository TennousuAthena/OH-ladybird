// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <errno.h>
#include <sys/socket.h>

#define LADYBIRD_STARTUP_MAGIC UINT32_C(0x4c425354)
#define LADYBIRD_STARTUP_ENTERED 1u
#define LADYBIRD_STARTUP_READY 2u
#define LADYBIRD_STARTUP_FAILED 3u
#define LADYBIRD_RUNTIME_DIAGNOSTIC 4u
#define LADYBIRD_STARTUP_MAX_DETAIL 2048u
typedef struct LadybirdStartupHeader {
    uint32_t magic;
    uint32_t stage;
    uint32_t detail_size;
} LadybirdStartupHeader;

static inline int ladybird_startup_send(int fd, uint32_t stage, const char* detail, size_t size)
{
    if (fd < 0 || size > LADYBIRD_STARTUP_MAX_DETAIL)
        return -1;
    LadybirdStartupHeader header = { LADYBIRD_STARTUP_MAGIC, stage, (uint32_t)size };
    const void* buffers[2] = { &header, detail };
    size_t sizes[2] = { sizeof(header), size };
    for (unsigned i = 0; i < 2; ++i) {
        const char* bytes = (const char*)buffers[i];
        size_t remaining = sizes[i];
        while (remaining) {
            ssize_t written = send(fd, bytes, remaining, MSG_NOSIGNAL);
            if (written < 0 && errno == EINTR)
                continue;
            if (written <= 0)
                return -1;
            bytes += written;
            remaining -= (size_t)written;
        }
    }
    return 0;
}

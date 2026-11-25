#include <errno.h>
#include <mach/mach.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

static mach_msg_return_t measure_send(mach_msg_header_t *message, mach_msg_option_t options,
    mach_msg_size_t send_size, mach_msg_size_t receive_limit, mach_port_name_t receive_name,
    mach_msg_timeout_t timeout, mach_port_name_t notify)
{
    if (!(options & MACH_SEND_MSG) || !message || (message->msgh_id != 0x4950c001 && message->msgh_id != 0x4950c002))
        return mach_msg(message, options, send_size, receive_limit, receive_name, timeout, notify);

    mach_msg_id_t kind = message->msgh_id;
    size_t offset = sizeof(*message);
    uint32_t payload_size = 0;
    int measured = 0;
    if (message->msgh_bits & MACH_MSGH_BITS_COMPLEX) {
        uint32_t descriptors;
        if (send_size >= offset + sizeof(descriptors)) {
            memcpy(&descriptors, (const char *)message + offset, sizeof(descriptors));
            offset += sizeof(descriptors);
            if (kind == 0x4950c001 && descriptors > 0) {
                offset += (size_t)(descriptors - 1) * sizeof(mach_msg_port_descriptor_t);
                offset += offsetof(mach_msg_ool_descriptor_t, size);
            } else {
                offset += (size_t)descriptors * sizeof(mach_msg_port_descriptor_t);
            }
        }
    }
    if (offset + sizeof(payload_size) <= send_size) {
        memcpy(&payload_size, (const char *)message + offset, sizeof(payload_size));
        measured = kind == 0x4950c001 || payload_size <= send_size - offset - sizeof(payload_size);
    }
    if (!measured)
        return mach_msg(message, options, send_size, receive_limit, receive_name, timeout, notify);
    uint64_t wall_start = clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW);
    uint64_t cpu_start = clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID);
    mach_msg_return_t result = mach_msg(message, options, send_size, receive_limit, receive_name, timeout, notify);
    int saved_errno = errno;
    uint64_t cpu_ns = clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID) - cpu_start;
    uint64_t wall_ns = clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW) - wall_start;
    char line[192];
    int size = snprintf(line, sizeof(line), "IPC_SEND process=%s pid=%d kind=%x bytes=%u payload=%u result=%d wall_ns=%llu cpu_ns=%llu\n",
        getprogname(), getpid(), (unsigned)kind, send_size, payload_size,
        result, (unsigned long long)wall_ns, (unsigned long long)cpu_ns);
    if (size > 0 && (size_t)size < sizeof(line))
        (void)write(STDERR_FILENO, line, (size_t)size);
    errno = saved_errno;
    return result;
}

__attribute__((used, section("__DATA,__interpose")))
static const struct { const void *replacement; const void *original; } hook = { measure_send, mach_msg };

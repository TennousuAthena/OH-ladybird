// SPDX-License-Identifier: BSD-2-Clause
#include "ServiceContext.h"
#include "ServicePolicy.h"
#if defined(OHOS_SANDBOX_RENDERER)
#    include <Services/RendererSandbox.h>
namespace RendererSandbox {
ErrorOr<void> apply_sandbox(StringView)
{
    return Ladybird::OHOS::verify_service_sandbox(StringView { OHOS_SERVICE_ROLE, sizeof(OHOS_SERVICE_ROLE) - 1 }, true);
}
}
#elif defined(OHOS_SANDBOX_REQUEST)
#    include <RequestServer/Sandbox.h>
namespace RequestServer {
ErrorOr<void> apply_sandbox(StringView, Vector<ByteString> const&, Optional<StringView>)
{
    // Network authority belongs to the NORMAL-mode RequestServer. Renderers
    // use independent UIDs and receive only connected transports from the UI.
    return Ladybird::OHOS::verify_service_sandbox("RequestServer"sv, false);
}
}
#elif defined(OHOS_SANDBOX_IMAGE)
#    include <ImageDecoder/Sandbox.h>
namespace ImageDecoder {
ErrorOr<void> apply_sandbox(StringView)
{
    return Ladybird::OHOS::verify_service_sandbox("ImageDecoder"sv, true);
}
}
#elif defined(OHOS_SANDBOX_MEDIA)
#    include <MediaServer/Sandbox.h>
namespace MediaServer {
ErrorOr<void> apply_sandbox(StringView)
{
    return Ladybird::OHOS::verify_service_sandbox("MediaServer"sv, false);
}
}
#elif defined(OHOS_SANDBOX_AUDIO)
#    include <AudioServer/Sandbox.h>
namespace AudioServer {
ErrorOr<void> apply_sandbox(StringView)
{
    // NB: It runs with the application's UID: SELinux denies isolated processes the audio policy service.
    return Ladybird::OHOS::verify_service_sandbox("AudioServer"sv, false);
}
}
#elif defined(OHOS_SANDBOX_VIDEO)
#    include <VideoDecoderServer/Sandbox.h>
namespace VideoDecoderServer {
ErrorOr<void> apply_sandbox(StringView)
{
    return Ladybird::OHOS::verify_service_sandbox("VideoDecoderServer"sv, true);
}
}
#elif defined(OHOS_SANDBOX_COMPOSITOR)
#    include <Compositor/Sandbox.h>
namespace Compositor {
ErrorOr<void> apply_sandbox(StringView, StringView, StringView)
{
    return Ladybird::OHOS::verify_service_sandbox("Compositor"sv, Ladybird::OHOS::compositor_has_independent_uid());
}
}
#else
#    error "A fixed service sandbox role is required"
#endif

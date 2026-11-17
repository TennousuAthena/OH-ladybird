// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <multimedia/player_framework/native_avcapability.h>
#include <multimedia/player_framework/native_avcodec_videodecoder.h>

// Query capabilities without linking or packaging the SDK's system libraries.
// A reported resolution is a capability claim, not a successful decode test.
static void collect_media_capabilities()
{
    QJsonObject report { {"schemaVersion", 1}, {"pid", static_cast<int>(getpid())},
        {"capturedAt", QDateTime::currentDateTimeUtc().toString(Qt::ISODate)},
        {"scope", "Application UID capability query and decoder create/destroy; no frames decoded"} };
    auto* base = dlopen("libnative_media_codecbase.so", RTLD_NOW | RTLD_LOCAL);
    auto* decoder = dlopen("libnative_media_vdec.so", RTLD_NOW | RTLD_LOCAL);
    auto query = base ? reinterpret_cast<decltype(&OH_AVCodec_GetCapabilityByCategory)>(dlsym(base, "OH_AVCodec_GetCapabilityByCategory")) : nullptr;
    auto name = base ? reinterpret_cast<decltype(&OH_AVCapability_GetName)>(dlsym(base, "OH_AVCapability_GetName")) : nullptr;
    auto hardware = base ? reinterpret_cast<decltype(&OH_AVCapability_IsHardware)>(dlsym(base, "OH_AVCapability_IsHardware")) : nullptr;
    auto sizes = base ? reinterpret_cast<decltype(&OH_AVCapability_AreVideoSizeAndFrameRateSupported)>(dlsym(base, "OH_AVCapability_AreVideoSizeAndFrameRateSupported")) : nullptr;
    auto formats = base ? reinterpret_cast<decltype(&OH_AVCapability_GetVideoSupportedPixelFormats)>(dlsym(base, "OH_AVCapability_GetVideoSupportedPixelFormats")) : nullptr;
    auto profiles = base ? reinterpret_cast<decltype(&OH_AVCapability_GetSupportedProfiles)>(dlsym(base, "OH_AVCapability_GetSupportedProfiles")) : nullptr;
    auto create = decoder ? reinterpret_cast<decltype(&OH_VideoDecoder_CreateByName)>(dlsym(decoder, "OH_VideoDecoder_CreateByName")) : nullptr;
    auto destroy = decoder ? reinterpret_cast<decltype(&OH_VideoDecoder_Destroy)>(dlsym(decoder, "OH_VideoDecoder_Destroy")) : nullptr;
    auto ready = query && name && hardware && sizes && formats && profiles && create && destroy;
    report["apiAvailable"] = ready;
    QJsonArray codecs;
    if (ready) {
        struct CodecMime { char const* symbol; char const* fallback; };
        CodecMime mime_types[] {
            {"OH_AVCODEC_MIMETYPE_VIDEO_AVC", "video/avc"},
            {"OH_AVCODEC_MIMETYPE_VIDEO_HEVC", "video/hevc"},
            {"OH_AVCODEC_MIMETYPE_VIDEO_VP8", "video/vp8"},
            {"OH_AVCODEC_MIMETYPE_VIDEO_VP9", "video/vp9"},
            {"OH_AVCODEC_MIMETYPE_VIDEO_AV1", "video/av1"},
            {"OH_AVCODEC_MIMETYPE_AUDIO_AAC", "audio/mp4a-latm"},
        };
        for (auto definition : mime_types) {
            // The native SDK uses video/vp8, video/vp9 and video/av1;
            // web-facing MIME spellings must not produce false negatives.
            auto constant = reinterpret_cast<char const**>(dlsym(base, definition.symbol));
            auto* mime = constant && *constant ? *constant : definition.fallback;
            for (auto category : {HARDWARE, SOFTWARE}) {
                auto* capability = query(mime, false, category);
                QJsonObject item { {"mime", mime}, {"requestedCategory", category == HARDWARE ? "hardware" : "software"},
                    {"available", capability != nullptr}, {"mimeSymbol", definition.symbol},
                    {"mimeFromSdkConstant", constant && *constant} };
                if (capability) {
                    auto* codec_name = name(capability);
                    item["name"] = codec_name ? QString::fromUtf8(codec_name) : QString();
                    item["isHardware"] = hardware(capability);
                    if (QByteArray(mime).startsWith("video/")) {
                        QJsonArray combinations;
                        for (auto resolution : {QSize(1280, 720), QSize(1920, 1080), QSize(3840, 2160)}) {
                            for (auto fps : {30, 60}) {
                                combinations.append(QJsonObject { {"width", resolution.width()}, {"height", resolution.height()},
                                    {"fps", fps}, {"advertisedSupported", sizes(capability, resolution.width(), resolution.height(), fps)} });
                            }
                        }
                        item["sizeAndFrameRates"] = combinations;
                        auto array = [capability](auto function) {
                            int32_t const* values = nullptr;
                            uint32_t count = 0;
                            auto result = function(capability, &values, &count);
                            QJsonArray list;
                            if (result == AV_ERR_OK && values && count <= 256) {
                                for (uint32_t index = 0; index < count; ++index)
                                    list.append(values[index]);
                            }
                            return QJsonObject { {"returnCode", static_cast<int>(result)}, {"count", static_cast<int>(count)}, {"values", list} };
                        };
                        item["pixelFormats"] = array(formats);
                        item["profiles"] = array(profiles);
                        // Hold at most one decoder at a time, and never start it.
                        auto* instance = codec_name ? create(codec_name) : nullptr;
                        item["decoderCreated"] = instance != nullptr;
                        if (instance)
                            item["destroyReturnCode"] = static_cast<int>(destroy(instance));
                    }
                }
                codecs.append(item);
            }
        }
    }
    report["codecs"] = codecs;
    QSaveFile file(QStringLiteral("/data/storage/el2/base/files/browser-media-capabilities.json"));
    if (file.open(QIODevice::WriteOnly)) {
        file.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
        file.write(QJsonDocument(report).toJson(QJsonDocument::Indented));
        file.commit();
    }
    if (decoder) dlclose(decoder);
    if (base) dlclose(base);
    s_report["mediaCapabilitiesQueried"] = true;
    s_report["mediaCapabilityApiAvailable"] = ready;
}

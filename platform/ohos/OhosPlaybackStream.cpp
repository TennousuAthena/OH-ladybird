#include <AK/ScopeGuard.h>
#include <AudioServer/PlatformAudio.h>
#include <LibCore/EventLoop.h>
#include <hilog/log.h>
#include <ohaudio/native_audiorenderer.h>
#include <ohaudio/native_audiostreambuilder.h>

namespace Audio {

class OhosPlaybackStream final : public PlaybackStream {
public:
    explicit OhosPlaybackStream(AudioDataRequestCallback callback)
        : m_callback(move(callback))
        , m_loop(Core::EventLoop::current())
    {
    }

    ~OhosPlaybackStream() override
    {
        if (m_renderer)
            OH_AudioRenderer_Release(m_renderer);
    }

    ErrorOr<void> initialize(OutputState state)
    {
        OH_AudioStreamBuilder* builder = nullptr;
        if (OH_AudioStreamBuilder_Create(&builder, AUDIOSTREAM_TYPE_RENDERER) != AUDIOSTREAM_SUCCESS)
            return Error::from_string_literal("OHAudio renderer builder unavailable");
        ScopeGuard destroy_builder = [&] { OH_AudioStreamBuilder_Destroy(builder); };
        if (OH_AudioStreamBuilder_SetSamplingRate(builder, sample_rate) != AUDIOSTREAM_SUCCESS
            || OH_AudioStreamBuilder_SetChannelCount(builder, 2) != AUDIOSTREAM_SUCCESS
            || OH_AudioStreamBuilder_SetSampleFormat(builder, AUDIOSTREAM_SAMPLE_F32LE) != AUDIOSTREAM_SUCCESS
            || OH_AudioStreamBuilder_SetRendererInfo(builder, AUDIOSTREAM_USAGE_MUSIC) != AUDIOSTREAM_SUCCESS
            || OH_AudioStreamBuilder_SetRendererWriteDataCallback(builder, write_samples, this) != AUDIOSTREAM_SUCCESS)
            return Error::from_string_literal("OHAudio could not create a stereo float renderer");
        // NB: Left to itself, OHAudio asks for about 93 ms of audio at a time, more than the clients' rings hold (they
        //     keep 60 ms ahead). The mixer fills what they lack with silence, so audio played at two thirds of its
        //     speed, broken up by gaps. A callback per 20 ms, the length the system's audio server mixes in, fits.
        auto frame_size_result = OH_AudioStreamBuilder_SetFrameSizeInCallback(builder, callback_frames);
        if (OH_AudioStreamBuilder_GenerateRenderer(builder, &m_renderer) != AUDIOSTREAM_SUCCESS)
            return Error::from_string_literal("OHAudio could not create a stereo float renderer");
        int32_t latency = 0;
        if (OH_AudioRenderer_GetLatency(m_renderer, AUDIOSTREAM_LATENCY_TYPE_ALL, &latency) == AUDIOSTREAM_SUCCESS && latency > 0)
            m_latency = AK::Duration::from_milliseconds(latency);
        int32_t frames_per_callback = 0;
        (void)OH_AudioRenderer_GetFrameSizeInCallback(m_renderer, &frames_per_callback);
        OH_LOG_Print(LOG_APP, LOG_INFO, 0x0F0A, "OHLadybirdAudio", "renderer ready: frames per callback %{public}d (set %{public}d: %{public}d), latency %{public}d ms",
            frames_per_callback, callback_frames, static_cast<int>(frame_size_result), latency);
        if (state == OutputState::Playing && OH_AudioRenderer_Start(m_renderer) != AUDIOSTREAM_SUCCESS)
            return Error::from_string_literal("OHAudio could not start playback");
        return {};
    }

    SampleSpecification sample_specification() const override { return { sample_rate, ChannelMap::stereo() }; }

    NonnullRefPtr<Core::ThreadedPromise<void>> resume() override
    {
        return control([](OH_AudioRenderer* renderer) { return OH_AudioRenderer_Start(renderer); });
    }

    NonnullRefPtr<Core::ThreadedPromise<void>> drain_buffer_and_suspend() override
    {
        return control([](OH_AudioRenderer* renderer) { return OH_AudioRenderer_Pause(renderer); });
    }

    NonnullRefPtr<Core::ThreadedPromise<void>> discard_buffer_and_suspend() override
    {
        return control([](OH_AudioRenderer* renderer) {
            auto result = OH_AudioRenderer_Pause(renderer);
            return result == AUDIOSTREAM_SUCCESS ? OH_AudioRenderer_Flush(renderer) : result;
        });
    }

    void notify_data_available() override { }

    NonnullRefPtr<Core::ThreadedPromise<void>> set_volume(double volume) override
    {
        return control([volume](OH_AudioRenderer* renderer) { return OH_AudioRenderer_SetVolume(renderer, static_cast<float>(volume)); });
    }

private:
    static OH_AudioData_Callback_Result write_samples(OH_AudioRenderer*, void* context, void* data, int32_t bytes)
    {
        if (!data || bytes <= 0 || bytes % (2 * sizeof(float)) != 0)
            return AUDIO_DATA_CALLBACK_RESULT_INVALID;
        auto& stream = *static_cast<OhosPlaybackStream*>(context);
        Span<float> buffer { static_cast<float*>(data), static_cast<size_t>(bytes) / sizeof(float) };
        auto samples = stream.m_callback(buffer, MonotonicTime::now() + stream.m_latency);
        if (samples.size() > buffer.size())
            return AUDIO_DATA_CALLBACK_RESULT_INVALID;
        if (!samples.is_empty() && samples.data() != buffer.data())
            memmove(buffer.data(), samples.data(), samples.size() * sizeof(float));
        buffer.slice(samples.size()).fill(0);
        return AUDIO_DATA_CALLBACK_RESULT_VALID;
    }

    template<typename Operation>
    NonnullRefPtr<Core::ThreadedPromise<void>> control(Operation operation)
    {
        auto promise = Core::ThreadedPromise<void>::create();
        m_loop.deferred_invoke([self = NonnullRefPtr(*this), promise, operation = move(operation)] {
            if (operation(self->m_renderer) == AUDIOSTREAM_SUCCESS)
                promise->resolve();
            else
                promise->reject(Error::from_string_literal("OHAudio playback control failed"));
        });
        return promise;
    }

    static constexpr u32 sample_rate = 48000;
    static constexpr int32_t callback_frames = sample_rate / 50;
    AudioDataRequestCallback m_callback;
    Core::EventLoop& m_loop;
    OH_AudioRenderer* m_renderer { nullptr };
    AK::Duration m_latency {};
};

NonnullRefPtr<PlaybackStream::CreatePromise> create_platform_playback_stream(OutputState state, u32, PlaybackStream::AudioDataRequestCallback callback)
{
    auto stream = adopt_ref(*new OhosPlaybackStream(move(callback)));
    if (auto result = stream->initialize(state); result.is_error())
        return PlaybackStream::CreatePromise::rejected(result.release_error());
    return PlaybackStream::CreatePromise::resolved(NonnullRefPtr<PlaybackStream>(move(stream)));
}

}

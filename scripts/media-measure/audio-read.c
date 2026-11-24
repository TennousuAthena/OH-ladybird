#include <stdbool.h>
#include <stdio.h>
#include <ohaudio/native_audio_volume_manager.h>

int main(void)
{
    OH_AudioVolumeManager *manager = NULL;
    int32_t level;
    bool muted;
    if (OH_AudioManager_GetAudioVolumeManager(&manager) ||
        OH_AudioVolumeManager_GetVolumeByUsage(manager, AUDIOSTREAM_USAGE_MUSIC, &level) ||
        OH_AudioVolumeManager_IsMuteByUsage(manager, AUDIOSTREAM_USAGE_MUSIC, &muted))
        return 1;
    printf("{\"level\":%d,\"muted\":%s}\n", level, muted ? "true" : "false");
    return 0;
}

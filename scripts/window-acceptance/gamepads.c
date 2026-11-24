#include <GameControllerKit/game_device.h>
#include <stdio.h>

int main(void)
{
    GameDevice_AllDeviceInfos *devices = NULL;
    int32_t count = -1;
    if (OH_GameDevice_GetAllDeviceInfos(&devices) || !devices)
        return 1;
    int result = OH_GameDevice_AllDeviceInfos_GetCount(devices, &count);
    if (OH_GameDevice_DestroyAllDeviceInfos(&devices) || result || count < 0)
        return 1;
    printf("%d\n", (int)count);
    return 0;
}

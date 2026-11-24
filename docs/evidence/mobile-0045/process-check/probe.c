#include <AbilityKit/native_child_process.h>
#include <IPCKit/ipc_cremote_object.h>
#include <stdio.h>
#include <unistd.h>

static int reply(uint32_t code, const OHIPCParcel *data, OHIPCParcel *response, void *context)
{
    return 0;
}

OHIPCRemoteStub *NativeChildProcess_OnConnect(void)
{
    return OH_IPCRemoteStub_Create("org.ladybird.capabilitycheck", reply, NULL, NULL);
}

void NativeChildProcess_MainProc(void) {}
void CapabilityChild(NativeChildProcess_Args args) {}

static void started(int code, OHIPCRemoteProxy *proxy)
{
    if (proxy)
        OH_IPCRemoteProxy_Destroy(proxy);
}

int main(int argc, char **argv)
{
    FILE *report = fopen("/data/storage/el2/base/files/isolated-capability-check.txt", "w");
    if (!report)
        return 1;
    bool supported = OH_Ability_IsNativeChildProcessSupported();
    Ability_ChildProcessConfigs *configs = OH_Ability_CreateChildProcessConfigs();
    if (!configs)
        return 2;
    int mode = OH_Ability_ChildProcessConfigs_SetIsolationMode(configs, NCP_ISOLATION_MODE_ISOLATED);
    int uid = OH_Ability_ChildProcessConfigs_SetIsolationUid(configs, true);
    fprintf(report, "appPid=%d supported=%d isolationMode=%d isolationUid=%d\n", getpid(), supported, mode, uid);
    if (mode == 0 && uid == 0) {
        int32_t child = -1;
        NativeChildProcess_Args args = { .entryParams = "check" };
        int result = OH_Ability_StartNativeChildProcessWithConfigs("libqt_widgets_probe.so:CapabilityChild", args, configs, &child);
        fprintf(report, "StartWithConfigs=%d childPid=%d\n", result, child);
        if (!supported && result != 0) {
            result = OH_Ability_CreateNativeChildProcessWithConfigs("libqt_widgets_probe.so", configs, started);
            fprintf(report, "CreateWithConfigs=%d\n", result);
        }
    }
    OH_Ability_DestroyChildProcessConfigs(configs);
    fclose(report);
    sleep(5);
    return 0;
}

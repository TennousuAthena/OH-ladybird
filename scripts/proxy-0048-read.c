#include <network/netmanager/net_connection.h>
#include <stdio.h>

int main(void)
{
    NetConn_HttpProxy proxy = {0};
    int status = OH_NetConn_GetDefaultHttpProxy(&proxy);
    printf("%d\n%s\n%u\n%d\n", status, proxy.host, proxy.port, proxy.exclusionListSize);
    if (proxy.exclusionListSize < 0 || proxy.exclusionListSize > NETCONN_MAX_EXCLUSION_SIZE)
        return 1;
    for (int index = 0; index < proxy.exclusionListSize; ++index)
        puts(proxy.exclusionList[index]);
    return 0;
}

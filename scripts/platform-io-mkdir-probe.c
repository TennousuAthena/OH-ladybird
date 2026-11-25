#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    int result = mkdir(argv[1], 0777);
    int error = result < 0 ? errno : 0;
    printf("mkdir path=%s result=%d errno=%d (%s)\n", argv[1], result, error, strerror(error));
    if (result < 0)
        return 1;
    if (rmdir(argv[1]) < 0) {
        perror("rmdir");
        return 2;
    }
    return 0;
}

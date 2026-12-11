/* Main executable of the universal Glitcher.app (see fuse_apps.py): starts the
 * PyInstaller build for this Mac's chip, Contents/MacOS/Glitcher-arm64 or
 * Glitcher-x86_64, in the same process (execv), with the same arguments. */
#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <unistd.h>

int main(int argc, char **argv) {
    char path[PATH_MAX], real[PATH_MAX], target[PATH_MAX];
    uint32_t size = sizeof(path);
    if (_NSGetExecutablePath(path, &size) != 0) return 1;
    if (realpath(path, real) == NULL) strncpy(real, path, sizeof(real) - 1);
    int arm = 0;
    size_t len = sizeof(arm);
    if (sysctlbyname("hw.optional.arm64", &arm, &len, NULL, 0) != 0) arm = 0;
    snprintf(target, sizeof(target), "%s/Glitcher-%s", dirname(real), arm ? "arm64" : "x86_64");
    (void)argc;
    argv[0] = target;
    execv(target, argv);
    perror(target);
    return 1;
}

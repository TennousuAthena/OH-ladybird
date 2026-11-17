#!/usr/bin/env python3
"""Build pinned ANGLE's actual native EGL/GLES backend with the OHOS toolchain."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".local/angle-tools"
SOURCE = ROOT / ".local/src/angle"
BUILD = ROOT / "build/ohos-angle"
PREFIX = ROOT / ".local/angle-ohos-7258"
CONVERTER_URL = "https://raw.githubusercontent.com/WebKit/WebKit/0742522b24152262b04913242cb0b3c48de92ba0/Source/ThirdParty/ANGLE/gni-to-cmake.py"
CONVERTER_SHA512 = "cf9dab1b59cd44b9ce05a2dc4636115e770dfe7d5cfbd90c3fef659628ac8155c57b866480f7cfe9a0afeb31ff5ce5eed74473f386120a7fc5910e8b032bd61d"
PLY_URL = "https://files.pythonhosted.org/packages/a3/58/35da89ee790598a0700ea49b2a66594140f44dec458c07e8e3d4979137fc/ply-3.11-py2.py3-none-any.whl"
PLY_SHA256 = "096f9b8350b65ebd2fd1346b12452efe5b9607f7482813ffca50c22722a807ce"


def run(*args, **kwargs):
    subprocess.run([str(a) for a in args], check=True, **kwargs)


def git(*args):
    return subprocess.check_output(["git", "-C", str(SOURCE), *args], text=True).strip()


def download(path, url, algorithm, digest):
    if not path.exists():
        path.write_bytes(urllib.request.urlopen(url, timeout=30).read())
    if hashlib.new(algorithm, path.read_bytes()).hexdigest() != digest:
        raise SystemExit(f"Pinned source checksum mismatch: {path}; preserve and inspect")


def main():
    spec = json.loads((ROOT / "probes/core/web-dependencies.json").read_text())["angle"]
    env = os.environ.copy()
    env.setdefault("OHOS_SDK_ROOT", "/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony")
    env.setdefault("OH_LADYBIRD_MODERN_CLANG_ROOT", "/Applications/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/bin")
    sdk = Path(env["OHOS_SDK_ROOT"])
    if int(json.loads((sdk / "native/oh-uni-package.json").read_text())["apiVersion"]) != 26:
        raise SystemExit("ANGLE baseline requires OHOS SDK API 26")
    if not (SOURCE / ".git").exists():
        run("git", "init", SOURCE)
        run("git", "-C", SOURCE, "remote", "add", "origin", spec["repository"])
        run("git", "-C", SOURCE, "fetch", "--depth", "1", "--filter=blob:none", "origin", spec["revision"])
        run("git", "-C", SOURCE, "checkout", "--detach", "FETCH_HEAD")
    if git("rev-parse", "HEAD") != spec["revision"]:
        raise SystemExit("Unexpected ANGLE revision; preserve the checkout")
    # Expand the former headers-only checkout without fetching unrelated tests.
    run("git", "-C", SOURCE, "sparse-checkout", "set", "include", "src", "util", "scripts", "extensions", "third_party", "build_overrides")
    if not (SOURCE / "third_party/zlib/.git").exists():
        run("git", "-C", SOURCE, "submodule", "update", "--init", "--depth", "1", "third_party/zlib")
    zlib_revision = "4028ebf8710ee39d2286cb0f847f9b95c59f84d8"
    actual_zlib = subprocess.check_output(["git", "-C", str(SOURCE / "third_party/zlib"), "rev-parse", "HEAD"], text=True).strip()
    if git("rev-parse", "HEAD:third_party/zlib") != zlib_revision or actual_zlib != zlib_revision:
        raise SystemExit("Unexpected pinned ANGLE zlib wrapper revision")
    for patch in sorted((ROOT / "patches/angle").glob("*.patch")):
        if subprocess.run(["git", "-C", str(SOURCE), "apply", "--reverse", "--check", str(patch)], capture_output=True).returncode == 0:
            continue
        run("git", "-C", SOURCE, "apply", "--check", patch)
        run("git", "-C", SOURCE, "apply", patch)
    TOOLS.mkdir(parents=True, exist_ok=True)
    converter = TOOLS / "gni-to-cmake.py"
    download(converter, CONVERTER_URL, "sha512", CONVERTER_SHA512)
    ply_wheel = TOOLS / "ply-3.11-py2.py3-none-any.whl"
    download(ply_wheel, PLY_URL, "sha256", PLY_SHA256)
    python_path = TOOLS / "python"
    python_path.mkdir(exist_ok=True)
    # Extract only the verified host-side parser into the project-local tool path.
    with zipfile.ZipFile(ply_wheel) as wheel:
        for item in wheel.infolist():
            if not item.is_dir() and item.filename.startswith("ply/"):
                target = python_path / item.filename
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(wheel.read(item))
    env["PYTHONPATH"] = str(python_path)
    generated = TOOLS / "generated"
    generated.mkdir(exist_ok=True)
    for filename, output, prepend in (("src/compiler.gni", "Compiler.cmake", ""),
                                     ("src/libGLESv2.gni", "GLESv2.cmake", ""),
                                     ("src/libANGLE/renderer/gl/gl_backend.gni", "GL.cmake", "src/libANGLE/renderer/gl/")):
        command = [sys.executable, str(converter), str(SOURCE / filename), str(generated / output)]
        if prepend:
            command += ["--prepend", prepend]
        run(*command, env=env)
    headers = BUILD / "include"
    headers.mkdir(parents=True, exist_ok=True)
    revision = spec["revision"][:12]
    date = git("show", "-s", "--format=%ci", "HEAD")
    (headers / "angle_commit.h").write_text(f'#define ANGLE_COMMIT_HASH "{revision}"\n#define ANGLE_COMMIT_HASH_SIZE 12\n#define ANGLE_COMMIT_DATE "{date}"\n#define ANGLE_REVISION 7258\n')
    # The cache identifier includes the actual local platform changes.
    digest = hashlib.sha256(spec["revision"].encode())
    for patch in sorted((ROOT / "patches/angle").glob("*.patch")):
        digest.update(patch.read_bytes())
    (headers / "ANGLEShaderProgramVersion.h").write_text(f'#define ANGLE_PROGRAM_VERSION "{digest.hexdigest()[:12]}"\n#define ANGLE_PROGRAM_VERSION_HASH_SIZE 12\n')
    run("cmake", "-S", ROOT / "cmake/ohos-angle", "-B", BUILD, "-G", "Ninja",
        f"-DCMAKE_TOOLCHAIN_FILE={ROOT / 'cmake/ohos-arm64.cmake'}", "-DCMAKE_BUILD_TYPE=Release",
        "-DOH_LADYBIRD_NATIVE_API=26", f"-DOH_LADYBIRD_MODERN_CLANG_ROOT={env['OH_LADYBIRD_MODERN_CLANG_ROOT']}",
        f"-DCMAKE_INSTALL_PREFIX={PREFIX}", env=env)
    run("cmake", "--build", BUILD, "--parallel", "4", env=env)
    run("cmake", "--install", BUILD, env=env)
    record = {"revision": spec["revision"], "zlibWrapperRevision": actual_zlib,
              "converterSha512": CONVERTER_SHA512, "plyWheelSha256": PLY_SHA256,
              "platform": "OHOS", "nativeBackend": "EGL/OpenGL ES", "libraries": {},
              "runtimeAcceptance": "Not established by compilation",
              "inputSha256": {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                              for path in [Path(__file__).resolve(), ROOT / "cmake/ohos-angle/CMakeLists.txt",
                                           *sorted((ROOT / "patches/angle").glob("*.patch"))]}}
    for path in sorted((PREFIX / "lib").glob("*.so")):
        record["libraries"][path.name] = {"bytes": path.stat().st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    (ROOT / "build/stage1/angle-native-build.json").write_text(json.dumps(record, indent=2) + "\n")
    print(f"Built actual ANGLE native OHOS libraries: {PREFIX}", flush=True)


if __name__ == "__main__":
    main()

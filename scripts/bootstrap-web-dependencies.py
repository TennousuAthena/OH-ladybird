#!/usr/bin/env python3
"""Build the pinned real database/XML/network/SDL/media dependencies for OHOS."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
ORDER = ("sqlite", "libxml2", "zstd", "nghttp2", "nghttp3", "ngtcp2", "curl", "angle", "sdl3", "ffmpeg")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", nargs="+", choices=ORDER)
    parser.add_argument("--ffmpeg-work-dir", "--ohcodec-work-dir", type=Path,
                        help="Use a separate FFmpeg source, build and install root")
    args = parser.parse_args()
    work = args.ffmpeg_work_dir.resolve() if args.ffmpeg_work_dir else None
    if work and args.only not in (None, ["ffmpeg"]):
        parser.error("--ffmpeg-work-dir builds only ffmpeg")
    selected = {"ffmpeg"} if work else set(args.only or ORDER)
    sdk = Path(os.environ["OHOS_SDK_ROOT"])
    if int(json.loads((sdk / "native/oh-uni-package.json").read_text())["apiVersion"]) != 26:
        raise SystemExit("This baseline requires OHOS SDK API 26")
    lock = json.loads((ROOT / "probes/core/web-dependencies.json").read_text())
    hsts = None if work else lock.get("hstsPreload")
    if hsts:
        data_path = ROOT / ".local/cache/ladybird/HSTSPreload/transport_security_state_static.json"
        if not data_path.exists():
            data = urllib.request.urlopen(hsts["sourceUrl"], timeout=30).read()
            if hashlib.sha256(data).hexdigest() != hsts["sha256"]:
                raise SystemExit("Pinned HSTS download SHA256 mismatch")
            data_path.parent.mkdir(parents=True, exist_ok=True)
            data_path.write_bytes(data)
        if hashlib.sha256(data_path.read_bytes()).hexdigest() != hsts["sha256"]:
            raise SystemExit("Pinned HSTS file changed; preserve and inspect")
    if hsts and hsts.get("licenseUrl"):
        license_path = ROOT / "build/stage1/licenses/hsts-preload/LICENSE"
        if not license_path.exists():
            license_data = urllib.request.urlopen(hsts["licenseUrl"], timeout=30).read()
            if hashlib.sha256(license_data).hexdigest() != hsts["licenseSha256"]:
                raise SystemExit("Pinned Chromium license SHA256 mismatch")
            license_path.parent.mkdir(parents=True, exist_ok=True)
            license_path.write_bytes(license_data)
        if hashlib.sha256(license_path.read_bytes()).hexdigest() != hsts["licenseSha256"]:
            raise SystemExit("Pinned Chromium license changed; preserve and inspect")
    prefix = work / "prefix" if work else ROOT / ".local/web-ohos"
    gfx = ROOT / ".local/gfx-ohos"
    icu = ROOT / ".local/icu-ohos-78.3"
    openssl = ROOT / ".local/openssl-ohos-3.6.5"
    psl = ROOT / ".local/libpsl-ohos-0.23.3"
    prefixes = [prefix, gfx, icu, openssl, psl]
    llvm = sdk / "native/llvm/bin"
    logs = work / "logs" if work else ROOT / "build/stage1"
    logs.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    for flag in ("CPPFLAGS", "CFLAGS", "CXXFLAGS", "LDFLAGS"):
        env[flag] = ""
    env["PKG_CONFIG_PATH"] = ""
    env["PKG_CONFIG_LIBDIR"] = ":".join(str(p / "lib/pkgconfig") for p in prefixes)
    env["PKG_CONFIG_SYSROOT_DIR"] = ""
    options = {
        "sqlite": [],
        "libxml2": ["-DLIBXML2_WITH_PROGRAMS=OFF", "-DLIBXML2_WITH_TESTS=OFF", "-DLIBXML2_WITH_DOCS=OFF",
                    "-DLIBXML2_WITH_PYTHON=OFF", "-DLIBXML2_WITH_ICONV=OFF", "-DLIBXML2_WITH_ICU=ON"],
        "zstd": ["-DZSTD_BUILD_PROGRAMS=OFF", "-DZSTD_BUILD_TESTS=OFF", "-DZSTD_BUILD_SHARED=OFF", "-DZSTD_BUILD_STATIC=ON"],
        "nghttp2": ["-DENABLE_LIB_ONLY=ON", "-DBUILD_STATIC_LIBS=ON", "-DBUILD_SHARED_LIBS=OFF", "-DBUILD_TESTING=OFF", "-DENABLE_DOC=OFF"],
        "nghttp3": ["-DENABLE_LIB_ONLY=ON", "-DENABLE_STATIC_LIB=ON", "-DENABLE_SHARED_LIB=OFF", "-DBUILD_TESTING=OFF"],
        "ngtcp2": ["-DENABLE_LIB_ONLY=ON", "-DENABLE_STATIC_LIB=ON", "-DENABLE_SHARED_LIB=OFF", "-DBUILD_TESTING=OFF",
                   "-DENABLE_OPENSSL=ON", "-DENABLE_GNUTLS=OFF", "-DENABLE_BORINGSSL=OFF", "-DENABLE_WOLFSSL=OFF"],
        "curl": ["-DBUILD_CURL_EXE=OFF", "-DBUILD_SHARED_LIBS=OFF", "-DBUILD_STATIC_LIBS=ON", "-DBUILD_TESTING=OFF",
                 "-DBUILD_EXAMPLES=OFF", "-DBUILD_LIBCURL_DOCS=OFF", "-DBUILD_MISC_DOCS=OFF", "-DCURL_USE_OPENSSL=ON",
                 "-DCURL_USE_LIBPSL=ON", "-DCURL_BROTLI=ON", "-DCURL_ZSTD=ON", "-DUSE_NGHTTP2=ON", "-DUSE_NGTCP2=ON",
                 "-DCURL_DISABLE_WEBSOCKETS=OFF", "-DHTTP_ONLY=OFF", "-DCURL_DISABLE_LDAP=ON", "-DCURL_DISABLE_LDAPS=ON",
                 "-DCURL_CA_FALLBACK=ON", "-DCURL_CA_BUNDLE=none", "-DCURL_CA_PATH=none", "-DCURL_USE_LIBSSH2=OFF"],
        # Qt owns UI/input and LibMedia owns audio. SDL supplies the actual
        # joystick/gamepad/event subsystem used by upstream LibWeb; physical
        # device integration is separately pending, without Linux evdev probing.
        "sdl3": ["-DSDL_SHARED=OFF", "-DSDL_STATIC=ON", "-DSDL_TEST_LIBRARY=OFF", "-DSDL_TESTS=OFF", "-DSDL_EXAMPLES=OFF",
                 "-DSDL_UNIX_CONSOLE_BUILD=ON", "-DSDL_VIDEO=OFF", "-DSDL_RENDER=OFF", "-DSDL_GPU=OFF", "-DSDL_AUDIO=OFF", "-DSDL_CAMERA=OFF",
                 "-DSDL_HAPTIC=OFF", "-DSDL_HIDAPI=OFF", "-DSDL_HIDAPI_JOYSTICK=OFF", "-DSDL_JOYSTICK=ON",
                 "-USDL_JOYSTICK_VIRTUAL", "-DSDL_VIRTUAL_JOYSTICK=ON", "-DSDL_DBUS=OFF", "-DSDL_IBUS=OFF", "-DSDL_LIBUDEV=OFF"],
    }

    def run(name, stage, command, cwd=None):
        with (logs / f"{name}-{stage}.log").open("w") as log:
            subprocess.run(command, cwd=cwd, env=env, check=True, stdout=log, stderr=subprocess.STDOUT)

    for name in ORDER:
        if name not in selected:
            continue
        spec = lock[name]
        source = ROOT / ".local/src" / name
        if work:
            cached_source = source
            source = work / "source"
            if not source.exists() and cached_source.exists():
                subprocess.run(["git", "clone", "--no-hardlinks", "--no-checkout", str(cached_source), str(source)], check=True)
                subprocess.run(["git", "-C", str(source), "checkout", "--detach", spec["revision"]], check=True)
        if name == "sqlite":
            archive = logs / "sqlite-autoconf-3540100.tar.gz"
            if not archive.exists():
                archive.write_bytes(urllib.request.urlopen(spec["sourceUrl"], timeout=30).read())
            if hashlib.sha512(archive.read_bytes()).hexdigest() != spec["sourceSha512"]:
                raise SystemExit("SQLite official archive SHA512 mismatch")
            source.mkdir(exist_ok=True)
            with tarfile.open(archive) as package:
                for item in package.getmembers():
                    filename = Path(item.name).name
                    if filename in spec["sourceFiles"] and item.isfile() and not (source / filename).exists():
                        (source / filename).write_bytes(package.extractfile(item).read())
            for filename, digest in spec["sourceFiles"].items():
                if hashlib.sha256((source / filename).read_bytes()).hexdigest() != digest:
                    raise SystemExit(f"SQLite source mismatch: {filename}; preserve and inspect")
            copyright_file = logs / "licenses/sqlite/copyright"
            copyright_file.parent.mkdir(parents=True, exist_ok=True)
            copyright_file.write_text("SQLite is in the Public Domain.\nhttps://www.sqlite.org/copyright.html\n")
        else:
            if not source.exists():
                if name == "angle":
                    subprocess.run(["git", "init", str(source)], check=True)
                    subprocess.run(["git", "-C", str(source), "remote", "add", "origin", spec["repository"]], check=True)
                    subprocess.run(["git", "-C", str(source), "fetch", "--depth", "1", "--filter=blob:none", "origin", spec["revision"]], check=True)
                    subprocess.run(["git", "-C", str(source), "sparse-checkout", "set", "include"], check=True)
                    subprocess.run(["git", "-C", str(source), "checkout", "--detach", "FETCH_HEAD"], check=True)
                else:
                    subprocess.run(["git", "clone", "--depth", "1", "--branch", spec["tag"], spec["repository"], str(source)], check=True)
            revision = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
            if revision != spec["revision"]:
                raise SystemExit(f"Unexpected {name} revision; preserve and inspect {source}")
            for submodule in spec.get("submodules", []):
                checkout = source / submodule["path"]
                if not (checkout / ".git").exists():
                    subprocess.run(["git", "-C", str(source), "submodule", "update", "--init", "--depth", "1", submodule["path"]], check=True)
                gitlink = subprocess.check_output(["git", "-C", str(source), "rev-parse", f"HEAD:{submodule['path']}"], text=True).strip()
                revision = subprocess.check_output(["git", "-C", str(checkout), "rev-parse", "HEAD"], text=True).strip()
                if gitlink != submodule["revision"] or revision != submodule["revision"]:
                    raise SystemExit(f"Unexpected {name} submodule revision: {submodule['path']}")
                for filename in submodule["licenseFiles"]:
                    destination = logs / "licenses" / name / submodule["path"] / filename
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(checkout / filename, destination)
            for patch in sorted((ROOT / "patches" / name).glob("*.patch")):
                if subprocess.run(["git", "-C", str(source), "apply", "--reverse", "--check", str(patch)], capture_output=True).returncode == 0:
                    continue
                subprocess.run(["git", "-C", str(source), "apply", "--check", str(patch)], check=True)
                subprocess.run(["git", "-C", str(source), "apply", str(patch)], check=True)
            for filename in spec["licenseFiles"]:
                destination = logs / "licenses" / name / filename
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source / filename, destination)
        if name == "angle":
            if not (source / "include/GLES2/gl2ext_angle.h").is_file():
                raise SystemExit("Pinned ANGLE compile headers are missing")
            print(f"Prepared {name} {spec['version']} official compile headers", flush=True)
            continue
        build = work / "build" if work else ROOT / ".local/build" / f"{name}-ohos"
        if name in ("curl", "ngtcp2"):
            build = build.with_name(f"{name}-{openssl.name}")
        if name == "ffmpeg":
            build.mkdir(parents=True, exist_ok=True)
            flags = f"--target=aarch64-linux-ohos26.0.0 --sysroot={sdk / 'native/sysroot'}"
            host_sdk = subprocess.check_output(["/usr/bin/xcrun", "--sdk", "macosx", "--show-sdk-path"], text=True).strip()
            configure = [str(source / "configure"), "--target-os=ohos", "--arch=aarch64", "--enable-cross-compile",
                f"--cc={llvm / 'clang'}", f"--cxx={llvm / 'clang++'}", f"--ar={llvm / 'llvm-ar'}",
                f"--nm={llvm / 'llvm-nm'}", f"--ranlib={llvm / 'llvm-ranlib'}", f"--strip={llvm / 'llvm-strip'}",
                "--host-cc=/Applications/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/bin/clang",
                f"--host-cflags=-isysroot {host_sdk}", f"--host-ldflags=-isysroot {host_sdk}",
                f"--extra-cflags={flags} -fPIC", f"--extra-ldflags={flags}", f"--prefix={prefix}",
                "--build-suffix=-ladybird", "--enable-pic", "--enable-shared", "--disable-static", "--disable-autodetect",
                "--disable-programs", "--disable-doc", "--disable-debug", "--disable-gpl", "--disable-nonfree",
                "--disable-everything", "--disable-network", "--disable-avdevice", "--disable-avfilter", "--disable-swscale",
                "--enable-avcodec", "--enable-avformat", "--enable-swresample", "--enable-pthreads",
                "--enable-runtime-cpudetect", "--enable-libdav1d", "--enable-zlib", "--pkg-config-flags=--static",
                "--enable-ohcodec",
                # NB: aac: upstream decodes AAC with the platform's decoder (AudioToolbox, Media Foundation) or the system's FFmpeg
                #     on Linux. HarmonyOS has neither for LibMedia, so the bundled FFmpeg decodes it (docs/site-fixes-1201.md).
                "--enable-decoder=aac,h264,hevc,h264_oh,hevc_oh,vp8,vp9,libdav1d,theora,vorbis,opus,flac,mp3float,pcm_u8,pcm_s16le,pcm_s24le,pcm_s32le,pcm_f32le,pcm_alaw,pcm_mulaw",
                "--enable-parser=vp8,vp9,av1,flac,mpegaudio", "--enable-demuxer=ogg,mov,flac,wav"]
            for stage, command in [("configure", configure), ("build", ["make", "-j4"]),
                                   ("install", ["make", "install-libs", "install-headers"])]:
                run(name, stage, command, build)
        else:
            cmake_source = ROOT / "cmake/ohos-sqlite" if name == "sqlite" else source / "build/cmake" if name == "zstd" else source
            paths = ";".join(str(p) for p in prefixes)
            configure = ["cmake", "-S", str(cmake_source), "-B", str(build), "-G", "Ninja",
                f"-DCMAKE_TOOLCHAIN_FILE={ROOT / 'cmake/ohos-arm64.cmake'}", "-DOH_LADYBIRD_NATIVE_API=26",
                "-DOH_LADYBIRD_MODERN_CLANG_ROOT=", "-DCMAKE_BUILD_TYPE=Release", "-DCMAKE_POSITION_INDEPENDENT_CODE=ON",
                "-DCMAKE_SKIP_RPATH=ON", "-DCMAKE_POLICY_VERSION_MINIMUM=3.5", "-DBUILD_SHARED_LIBS=OFF",
                f"-DCMAKE_INSTALL_PREFIX={prefix}", "-DCMAKE_INSTALL_LIBDIR=lib", f"-DCMAKE_PREFIX_PATH={paths}",
                f"-DCMAKE_FIND_ROOT_PATH={paths}", f"-DOPENSSL_ROOT_DIR={openssl}", f"-DICU_ROOT={icu}",
                f"-DZLIB_LIBRARY={gfx / 'lib/libz.a'}", f"-DZLIB_INCLUDE_DIR={gfx / 'include'}", *options[name]]
            for stage, command in [("configure", configure), ("build", ["cmake", "--build", str(build), "--parallel", "4"]),
                                   ("install", ["cmake", "--install", str(build)])]:
                run(name, stage, command)
        print(f"Built {name} {spec.get('sourceVersion', spec['version'])} for OHOS", flush=True)


if __name__ == "__main__":
    main()

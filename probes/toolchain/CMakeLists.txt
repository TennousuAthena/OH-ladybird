cmake_minimum_required(VERSION 3.25)
project(OH_Ladybird_Toolchain_Probe LANGUAGES C CXX)
if(NOT CMAKE_SYSTEM_NAME STREQUAL "OHOS" OR NOT CMAKE_CROSSCOMPILING)
    message(FATAL_ERROR "Use the project's independent OHOS toolchain.")
endif()
set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_SKIP_RPATH TRUE)
get_filename_component(probe_root "${CMAKE_CURRENT_SOURCE_DIR}/../.." ABSOLUTE)
set(OH_LADYBIRD_SOURCE "${probe_root}/.local/src/ladybird" CACHE PATH "Pinned, patched Ladybird source")
if(NOT EXISTS "${OH_LADYBIRD_SOURCE}/AK/Platform.h")
    message(FATAL_ERROR "Run scripts/bootstrap-ladybird-source.sh first.")
endif()
find_program(RUST_CARGO cargo REQUIRED)
set(rust_profile debug)
if(CMAKE_BUILD_TYPE STREQUAL "Release")
    set(rust_profile release)
    set(rust_profile_flag --release)
    set(rust_symbol_flags "-C debuginfo=2 -C strip=none -C link-arg=-Wl,--build-id=sha1")
endif()
set(rust_library "${CMAKE_CURRENT_BINARY_DIR}/cargo/${RUST_TARGET_TRIPLE}/${rust_profile}/libohos_rust_probe.so")
add_custom_command(OUTPUT "${rust_library}"
    COMMAND "${CMAKE_COMMAND}" -E env
        "CARGO_TARGET_AARCH64_UNKNOWN_LINUX_OHOS_LINKER=${CMAKE_C_COMPILER}"
        "CARGO_TARGET_AARCH64_UNKNOWN_LINUX_OHOS_RUSTFLAGS=-C link-arg=--sysroot=${CMAKE_SYSROOT} -C link-arg=--target=${CMAKE_C_COMPILER_TARGET} -C link-arg=-Wl,-soname,libohos_rust_probe.so ${rust_symbol_flags}"
        "${RUST_CARGO}" build --offline --locked ${rust_profile_flag}
        --manifest-path "${CMAKE_CURRENT_SOURCE_DIR}/rust/Cargo.toml"
        --target "${RUST_TARGET_TRIPLE}" --target-dir "${CMAKE_CURRENT_BINARY_DIR}/cargo"
    DEPENDS rust/Cargo.toml rust/Cargo.lock rust/src/lib.rs "${probe_root}/rust-toolchain.toml"
    VERBATIM)
add_custom_target(ohos_rust_probe_build DEPENDS "${rust_library}")
add_library(ohos_rust_probe SHARED IMPORTED GLOBAL)
set_target_properties(ohos_rust_probe PROPERTIES IMPORTED_LOCATION "${rust_library}" IMPORTED_SONAME "libohos_rust_probe.so")
add_dependencies(ohos_rust_probe ohos_rust_probe_build)
add_library(ohos_platform_probe SHARED platform.cpp)
target_include_directories(ohos_platform_probe PRIVATE "${OH_LADYBIRD_SOURCE}")
target_link_libraries(ohos_platform_probe PRIVATE ohos_rust_probe)
target_link_options(ohos_platform_probe PRIVATE LINKER:--no-undefined)

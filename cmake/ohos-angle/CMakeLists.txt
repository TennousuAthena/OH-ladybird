cmake_minimum_required(VERSION 3.25)
project(OH_Ladybird_ANGLE LANGUAGES C CXX)
if(NOT CMAKE_SYSTEM_NAME STREQUAL "OHOS" OR NOT CMAKE_CROSSCOMPILING)
    message(FATAL_ERROR "ANGLE requires the independent OHOS toolchain")
endif()
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
set(CMAKE_SKIP_RPATH TRUE)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
get_filename_component(probe_root "${CMAKE_CURRENT_SOURCE_DIR}/../.." ABSOLUTE)
set(angle_source "${probe_root}/.local/src/angle")
set(is_ohos TRUE)
set(is_linux FALSE)
set(is_android FALSE)
set(is_apple FALSE)
set(is_win FALSE)
set(angle_enable_gl_null FALSE)
set(angle_enable_astc_encoder FALSE)
set(angle_enable_vulkan FALSE)
set(angle_enable_metal FALSE)
set(angle_enable_d3d11 FALSE)
include("${probe_root}/.local/angle-tools/generated/Compiler.cmake")
include("${probe_root}/.local/angle-tools/generated/GLESv2.cmake")
include("${probe_root}/.local/angle-tools/generated/GL.cmake")
find_package(Threads REQUIRED)
add_library(ohos_angle_zlib SHARED IMPORTED)
set_target_properties(ohos_angle_zlib PROPERTIES
    IMPORTED_LOCATION "${probe_root}/.local/gfx-ohos/lib/libz.so"
    INTERFACE_INCLUDE_DIRECTORIES "${probe_root}/.local/gfx-ohos/include")
set(angle_sources
    ${libangle_common_sources}
    ${libangle_common_shader_state_sources}
    ${angle_preprocessor_sources}
    ${angle_translator_glsl_base_sources}
    ${angle_translator_essl_sources}
    ${angle_translator_essl_symbol_table_sources}
    ${angle_translator_glsl_and_vulkan_base_sources}
    ${angle_translator_glsl_sources}
    ${angle_translator_sources}
    ${libangle_sources} ${libangle_headers}
    ${libangle_image_util_sources} ${libangle_image_util_headers}
    ${xxhash_sources} ${gl_backend_sources} ${libangle_gpu_info_util_sources}
    src/common/angle_version_info.cpp
    src/common/gl_enum_utils.cpp src/common/gl_enum_utils_autogen.cpp
    src/common/linux/dma_buf_utils.cpp
    src/gpu_info_util/SystemInfo_ohos.cpp
    src/libANGLE/capture/FrameCapture_mock.cpp
    src/libANGLE/capture/serialize_mock.cpp
    third_party/zlib/google/compression_utils_portable.cc)
list(REMOVE_DUPLICATES angle_sources)
list(TRANSFORM angle_sources PREPEND "${angle_source}/")
add_library(ANGLE STATIC ${angle_sources})
foreach(group libglesv2_entry_point_sources libglesv2_sources libegl_sources)
    list(TRANSFORM ${group} PREPEND "${angle_source}/")
endforeach()
add_library(GLESv2 SHARED ${libglesv2_entry_point_sources} ${libglesv2_sources})
add_library(EGL SHARED ${libegl_sources})
foreach(target ANGLE GLESv2 EGL)
    target_include_directories(${target} PRIVATE
        "${angle_source}/include" "${angle_source}/include/KHR" "${angle_source}/src"
        "${angle_source}/src/common/third_party/base" "${angle_source}/src/common/base"
        "${angle_source}/src/common/third_party/xxhash" "${angle_source}/third_party/zlib/google"
        "${CMAKE_CURRENT_BINARY_DIR}/include")
    target_compile_definitions(${target} PRIVATE ANGLE_IS_OHOS ANGLE_STANDALONE_BUILD
        ANGLE_ENABLE_ESSL ANGLE_ENABLE_GLSL ANGLE_ENABLE_OPENGL ANGLE_CAPTURE_ENABLED=0)
endforeach()
target_compile_definitions(ANGLE PRIVATE GL_GLES_PROTOTYPES=0 EGL_EGL_PROTOTYPES=0 LIBANGLE_IMPLEMENTATION)
target_compile_definitions(GLESv2 PRIVATE GL_GLES_PROTOTYPES=0 EGL_EGL_PROTOTYPES=0 LIBGLESV2_IMPLEMENTATION)
target_compile_definitions(EGL PRIVATE GL_GLES_PROTOTYPES=1 EGL_EGL_PROTOTYPES=1 EGLAPI=)
target_link_libraries(ANGLE PRIVATE ohos_angle_zlib Threads::Threads dl)
target_link_libraries(GLESv2 PRIVATE ANGLE dl)
target_link_libraries(EGL PRIVATE GLESv2 dl)
# Distinct SONAMEs leave the real SDK EGL/GLES drivers available to ANGLE's
# native loader. Bind ANGLE's internal entry-point calls to its own definitions.
set_target_properties(GLESv2 PROPERTIES OUTPUT_NAME ohangle-gles)
set_target_properties(EGL PROPERTIES OUTPUT_NAME ohangle-egl LINKER_LANGUAGE CXX)
foreach(target GLESv2 EGL)
    target_link_options(${target} PRIVATE "LINKER:-Bsymbolic-functions" "LINKER:--no-undefined")
endforeach()
install(TARGETS GLESv2 EGL LIBRARY DESTINATION lib)

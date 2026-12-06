# Build the original Qt widgets frontend with the same ARM64 libraries as the
# engine. The HAP is finalized by the application packaging project.
set(OHOS_QT_PREFIX "${probe_root}/.local/qt-ohos-6.12.0" CACHE PATH "Pinned Qt OHOS installation")
set(QT_HOST_PATH "${probe_root}/.local/qt-host-6.12.0" CACHE PATH "Matching Qt host tools")
list(PREPEND CMAKE_PREFIX_PATH "${OHOS_QT_PREFIX}")
list(PREPEND CMAKE_FIND_ROOT_PATH "${OHOS_QT_PREFIX}")
find_package(PDFJS REQUIRED)
include("${LADYBIRD_SOURCE_DIR}/UI/cmake/ResourceFiles.cmake")
include(licenses)

function(create_ladybird_bundle target_name)
    set_target_properties(${target_name} PROPERTIES OUTPUT_NAME "Ladybird")
    copy_resources_to_build("${CMAKE_BINARY_DIR}/share/Lagom" ${target_name})
    # The interface translations (docs/localization.md): catalogs read by platform/ohos/OhosLocalization.cpp and the
    # script that translates the browser's own pages.
    copy_resource_set(ladybird/l10n RESOURCES "${probe_root}/l10n/zh-Hans.json" "${probe_root}/l10n/zh-Hant.json"
        "${probe_root}/l10n/l10n.js" TARGET ${target_name} DESTINATION "${CMAKE_BINARY_DIR}/share/Lagom")
endfunction()

add_subdirectory("${LADYBIRD_SOURCE_DIR}/Libraries/LibWakeLock" "Libraries/LibWakeLock")
add_subdirectory("${LADYBIRD_SOURCE_DIR}/Libraries/LibGamepad" "Libraries/LibGamepad")
add_subdirectory("${LADYBIRD_SOURCE_DIR}/Services/Hub" "Services/Hub" EXCLUDE_FROM_ALL)
target_include_directories(hubservice PRIVATE "${probe_root}/platform/ohos")
set_property(TARGET LibWakeLock LibGamepad PROPERTY VERSION)
set_property(TARGET LibWakeLock LibGamepad PROPERTY SOVERSION)
find_package(Qt6 REQUIRED COMPONENTS GuiPrivate OpenGL Widgets)
get_target_property(wakelock_sources LibWakeLock SOURCES)
list(FILTER wakelock_sources EXCLUDE REGEX "DisplaySleepInhibitorNoOp[.]cpp$")
set_property(TARGET LibWakeLock PROPERTY SOURCES "${wakelock_sources}")
target_sources(LibWakeLock PRIVATE "${probe_root}/platform/ohos/OhosDisplaySleepInhibitor.cpp")
target_link_libraries(LibWakeLock PRIVATE Qt6::GuiPrivate native_window_manager hilog_ndk.z)
add_subdirectory("${LADYBIRD_SOURCE_DIR}/UI/Qt" "UI/Qt")
target_include_directories(ladybird_impl PUBLIC "${probe_root}/platform/ohos")
set(memory_observer "${probe_root}/platform/ohos/OhosMemoryPressureObserver.cpp")
target_sources(ladybird_impl PRIVATE "${memory_observer}")
set_source_files_properties("${memory_observer}" TARGET_DIRECTORY ladybird_impl PROPERTIES
    COMPILE_OPTIONS "-fexceptions"
    COMPILE_DEFINITIONS "NAPI_CPP_EXCEPTIONS;NODE_ADDON_API_ENABLE_TYPE_CHECK_ON_AS"
    INCLUDE_DIRECTORIES "${probe_root}/.local/ohos-deps/additional-packages/include")
target_link_libraries(ladybird_impl PRIVATE ace_napi.z)
target_sources(ladybird_impl PRIVATE "${probe_root}/platform/ohos/OhosSharedImageConsumer.cpp"
    "${probe_root}/platform/ohos/OhosTouchGestureRecognizer.cpp")
target_link_libraries(ladybird_impl PRIVATE Qt6::OpenGL Qt6::GuiPrivate native_display_manager hilog_ndk.z ohos_native_process)
if(OH_LADYBIRD_ENABLE_DIAGNOSTICS)
    # Reached only through dlsym from the diagnostic loader option.
    target_sources(ladybird PRIVATE "${probe_root}/platform/ohos/OhosSharedDisplayValidation.cpp")
endif()
target_link_libraries(ladybird PRIVATE Qt6::OpenGL ohos_native_process)
target_include_directories(ladybird_impl PUBLIC "${LADYBIRD_SOURCE_DIR}/Services" "${CMAKE_BINARY_DIR}/Services")
target_link_libraries(ladybird_impl PUBLIC AK LibCore LibGfx LibIPC LibMain LibThreading LibWebView LibURL LibWakeLock LibGamepad
    hubipc hubservice OpenSSL::Crypto OpenSSL::SSL)
# Qt's OHOS loader resolves the real LibMain main() from this shared library.
# Pull that archive member in explicitly instead of relying on incidental uses
# of Main::return_code_for_errors().
target_link_options(ladybird PRIVATE "LINKER:--undefined=main")

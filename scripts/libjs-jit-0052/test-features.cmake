cmake_minimum_required(VERSION 3.29)

# Stop at the real runtime crate's build boundary, before any target is generated.
function(add_subdirectory directory)
    if(NOT directory STREQUAL "Rust" OR NOT LIBJS_RUST_FEATURES STREQUAL EXPECTED)
        message(FATAL_ERROR "Unexpected runtime features at ${directory}: ${LIBJS_RUST_FEATURES} (expected ${EXPECTED})")
    endif()
    cmake_language(EXIT 0)
endfunction()

function(check_libjs)
    include("${SOURCE}/Libraries/LibJS/CMakeLists.txt")
endfunction()

check_libjs()
message(FATAL_ERROR "LibJS did not configure its runtime crate")

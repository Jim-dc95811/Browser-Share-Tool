cmake_minimum_required(VERSION 3.21)
project(bst_cef_probe LANGUAGES C CXX)
if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux")
  message(FATAL_ERROR "This Phase 1A probe targets Linux only.")
endif()
if(NOT CEF_ROOT OR NOT EXISTS "${CEF_ROOT}/Release/libcef.so" OR
    NOT EXISTS "${CEF_ROOT}/Resources/icudtl.dat")
  message(FATAL_ERROR "Set CEF_ROOT to the complete Linux CEF binary SDK, not the development-source ZIP.")
endif()
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release CACHE STRING "Build configuration" FORCE)
endif()
if(NOT CMAKE_BUILD_TYPE STREQUAL "Release")
  message(FATAL_ERROR "The probe uses the Release CEF binary SDK only.")
endif()
set(USE_SANDBOX ON CACHE BOOL "Keep Chromium sandbox enabled" FORCE)
# No native window / X11 API is used by this probe.
set(CEF_TESTS_USE_X11 OFF CACHE BOOL "No X11 calls in this probe" FORCE)
list(APPEND CMAKE_MODULE_PATH "${CEF_ROOT}/cmake")
find_package(CEF REQUIRED)
add_subdirectory("${CEF_LIBCEF_DLL_WRAPPER_PATH}" libcef_dll_wrapper)
ADD_LOGICAL_TARGET("libcef_lib" "${CEF_LIB_DEBUG}" "${CEF_LIB_RELEASE}")
SET_CEF_TARGET_OUT_DIR()
add_executable(bst_cef_probe probe.cc)
SET_EXECUTABLE_TARGET_PROPERTIES(bst_cef_probe)
add_dependencies(bst_cef_probe libcef_dll_wrapper)
target_link_libraries(bst_cef_probe libcef_lib libcef_dll_wrapper ${CEF_STANDARD_LIBS})
set_target_properties(bst_cef_probe PROPERTIES
  INSTALL_RPATH "$ORIGIN"
  BUILD_WITH_INSTALL_RPATH TRUE
  RUNTIME_OUTPUT_DIRECTORY "${CEF_TARGET_OUT_DIR}")
COPY_FILES("bst_cef_probe" "${CEF_BINARY_FILES}" "${CEF_BINARY_DIR}" "${CEF_TARGET_OUT_DIR}")
COPY_FILES("bst_cef_probe" "${CEF_RESOURCE_FILES}" "${CEF_RESOURCE_DIR}" "${CEF_TARGET_OUT_DIR}")
if(EXISTS "${CEF_BINARY_DIR}/libminigbm.so")
  COPY_FILES("bst_cef_probe" "libminigbm.so" "${CEF_BINARY_DIR}" "${CEF_TARGET_OUT_DIR}")
endif()
# The developer must use the official sandbox setup for the test system.
# Do not automatically change ownership or permissions on runtime binaries.

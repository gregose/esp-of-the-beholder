# SPDX-License-Identifier: GPL-3.0-or-later
cmake_minimum_required(VERSION 3.16)

set(BOARD "sunton" CACHE STRING
    "Firmware board: sunton or waveshare-esp32-p4-wifi6-touch-lcd-5")

if(DEFINED ENV{PROJECT_SOURCE_REV})
    set(PROJECT_SOURCE_REV "$ENV{PROJECT_SOURCE_REV}")
endif()

set(SCUMMVM_DIR "${CMAKE_CURRENT_LIST_DIR}/third_party/scummvm")
if(NOT EXISTS "${SCUMMVM_DIR}/backends/platform/esp32/components/scummvm/CMakeLists.txt")
    message(FATAL_ERROR "The vendored ScummVM ESP32 component is missing")
endif()

list(APPEND EXTRA_COMPONENT_DIRS "${SCUMMVM_DIR}/backends/platform/esp32/components")

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
idf_build_set_property(BOARD "${BOARD}")
# Each board keeps its own component lock; Sunton retains dependencies.lock.
if(NOT BOARD STREQUAL "sunton")
    idf_build_set_property(DEPENDENCIES_LOCK "${CMAKE_CURRENT_LIST_DIR}/dependencies.${BOARD}.lock")
endif()
project(esp_of_the_beholder)

set(SCUMMVM_DATA_DIR "${CMAKE_BINARY_DIR}/scummvm-data")
file(MAKE_DIRECTORY "${SCUMMVM_DATA_DIR}")
configure_file("${SCUMMVM_DIR}/dists/engine-data/kyra.dat"
               "${SCUMMVM_DATA_DIR}/kyra.dat" COPYONLY)
littlefs_create_partition_image(scummdata "${SCUMMVM_DATA_DIR}" FLASH_IN_PROJECT)

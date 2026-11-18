# SPDX-License-Identifier: GPL-3.0-or-later
cmake_minimum_required(VERSION 3.16)

if(DEFINED ENV{PROJECT_SOURCE_REV})
    set(PROJECT_SOURCE_REV "$ENV{PROJECT_SOURCE_REV}")
endif()

if(NOT DEFINED ENV{SCUMMVM_DIR}
   OR NOT EXISTS "$ENV{SCUMMVM_DIR}/backends/platform/esp32/components/scummvm/CMakeLists.txt")
    message(FATAL_ERROR "Run tools/prepare_scummvm.sh inside the pinned SBX and export SCUMMVM_DIR")
endif()

list(APPEND EXTRA_COMPONENT_DIRS "$ENV{SCUMMVM_DIR}/backends/platform/esp32/components")

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(esp_of_the_beholder)

set(SCUMMVM_DATA_DIR "${CMAKE_BINARY_DIR}/scummvm-data")
file(MAKE_DIRECTORY "${SCUMMVM_DATA_DIR}")
configure_file("$ENV{SCUMMVM_DIR}/dists/engine-data/kyra.dat"
               "${SCUMMVM_DATA_DIR}/kyra.dat" COPYONLY)
littlefs_create_partition_image(scummdata "${SCUMMVM_DATA_DIR}" FLASH_IN_PROJECT)

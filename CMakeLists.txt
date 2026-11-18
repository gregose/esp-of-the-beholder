# SPDX-License-Identifier: GPL-3.0-or-later
cmake_minimum_required(VERSION 3.16)

if(DEFINED ENV{PROJECT_SOURCE_REV})
    set(PROJECT_SOURCE_REV "$ENV{PROJECT_SOURCE_REV}")
endif()

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(esp_of_the_beholder)

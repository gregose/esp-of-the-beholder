# SPDX-License-Identifier: GPL-3.0-or-later
idf_build_get_property(board BOARD)
idf_build_get_property(board_target IDF_TARGET)
if(board STREQUAL "sunton")
    if(NOT board_target STREQUAL "esp32s3")
        message(FATAL_ERROR "BOARD=sunton requires the esp32s3 target")
    endif()
    set(board_sources "board_sunton.c" "board_touch.c" "board_sd.c")
    set(board_name "Sunton")
else()
    message(FATAL_ERROR "Unsupported BOARD='${board}'; only sunton is implemented")
endif()

idf_component_register(
    SRCS
        "main.c"
        "memory_diagnostics.c"
        "text_input.c"
        "touch_gesture.c"
        "panel_map.c"
        "scanout_fill.c"
        "display_present.c"
        "scummvm_backend.cpp"
        "esp-graphics.cpp"
        "esp-mutex.cpp"
        "posixesp-fs-factory.cpp"
        "protocol_frame.c"
        "protocol_endpoint.c"
        ${board_sources}
        "device_input.c"
    INCLUDE_DIRS "."
    REQUIRES
        esp_driver_uart
        esp_driver_gpio
        esp_driver_i2c
        esp_driver_sdspi
        esp_driver_spi
        esp_lcd
        esp_psram
        esp_timer
        espressif__zlib
        fatfs
        sdmmc
        scummvm
        joltwallet__littlefs
)

string(LENGTH "${PROJECT_SOURCE_REV}" PROJECT_SOURCE_REV_LENGTH)
if(NOT PROJECT_SOURCE_REV MATCHES "^[0-9a-f]+$"
   OR PROJECT_SOURCE_REV_LENGTH LESS 40
   OR PROJECT_SOURCE_REV_LENGTH GREATER 64)
    message(FATAL_ERROR "Pass PROJECT_SOURCE_REV as the 40- or 64-character source commit")
endif()

target_compile_definitions(${COMPONENT_LIB} PRIVATE
    PROJECT_SOURCE_REV="${PROJECT_SOURCE_REV}"
    BOARD_NAME="${board_name}"
)

target_compile_options(${COMPONENT_LIB} PRIVATE
    -DHAVE_CONFIG_H
    -Wno-error=deprecated-enum-float-conversion
    -Wno-error=overloaded-virtual
    -Wno-error=reorder
)

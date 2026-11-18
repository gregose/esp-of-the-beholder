# SPDX-License-Identifier: GPL-3.0-or-later
idf_component_register(SRCS "main.c" "protocol_frame.c" "protocol_endpoint.c" "board_sunton.c" "board_touch.c" "board_sd.c" "device_input.c"
                       INCLUDE_DIRS "." REQUIRES esp_driver_uart esp_driver_gpio esp_driver_i2c esp_driver_sdspi esp_driver_spi esp_lcd esp_psram esp_timer fatfs sdmmc)

string(LENGTH "${PROJECT_SOURCE_REV}" PROJECT_SOURCE_REV_LENGTH)
if(NOT PROJECT_SOURCE_REV MATCHES "^[0-9a-f]+$"
   OR PROJECT_SOURCE_REV_LENGTH LESS 40
   OR PROJECT_SOURCE_REV_LENGTH GREATER 64)
    message(FATAL_ERROR "Pass PROJECT_SOURCE_REV as the 40- or 64-character source commit")
endif()

target_compile_definitions(${COMPONENT_LIB} PRIVATE
    PROJECT_SOURCE_REV="${PROJECT_SOURCE_REV}"
)

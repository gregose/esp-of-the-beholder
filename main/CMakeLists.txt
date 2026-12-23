# SPDX-License-Identifier: GPL-3.0-or-later
idf_build_get_property(board BOARD)
idf_build_get_property(board_target IDF_TARGET)
if(board STREQUAL "sunton")
    if(NOT board_target STREQUAL "esp32s3")
        message(FATAL_ERROR "BOARD=sunton requires the esp32s3 target")
    endif()
    set(board_sources "board_sunton.c" "board_touch.c" "board_sd.c")
    set(board_requires esp_driver_sdspi esp_driver_spi)
    set(board_name "Sunton")
    if(CONFIG_BEHOLDER_AUDIO)
        message(FATAL_ERROR "CONFIG_BEHOLDER_AUDIO has no BOARD=sunton output")
    endif()
    if(CONFIG_BEHOLDER_BATTERY_STATUS)
        message(FATAL_ERROR "CONFIG_BEHOLDER_BATTERY_STATUS has no BOARD=sunton sensor")
    endif()
elseif(board STREQUAL "waveshare-esp32-p4-wifi6-touch-lcd-5")
    if(NOT board_target STREQUAL "esp32p4")
        message(FATAL_ERROR "BOARD=${board} requires the esp32p4 target")
    endif()
    set(board_sources
        "board_waveshare_esp32_p4_wifi6_touch_lcd_5.c"
        "board_waveshare_esp32_p4_wifi6_touch_lcd_5_touch.c"
        "board_waveshare_esp32_p4_wifi6_touch_lcd_5_sd.c"
        "board_waveshare_esp32_p4_wifi6_touch_lcd_5_audio.c")
    set(board_requires esp_driver_sdmmc sdmmc esp_hw_support esp_mm esp_driver_i2s espressif__esp_codec_dev esp_adc)
    if(CONFIG_BEHOLDER_BATTERY_STATUS)
        list(APPEND board_sources "board_waveshare_esp32_p4_wifi6_touch_lcd_5_battery.c"
             "battery_status.c" "battery_indicator.c")
    endif()
    set(board_name "Waveshare ESP32-P4-WIFI6-Touch-LCD-5")
else()
    message(FATAL_ERROR "Unsupported BOARD='${board}'; use sunton or waveshare-esp32-p4-wifi6-touch-lcd-5")
endif()

idf_component_register(
    SRCS
        "main.c"
        "memory_diagnostics.c"
        "text_input.c"
        "touch_gesture.c"
        "idle_yield.c"
        "panel_map.c"
        "scanout_fill.c"
        "display_present.c"
        "panel_rotate.c"
        "scummvm_backend.cpp"
        "esp-mixer.cpp"
        "audio_pcm.c"
        "esp-graphics.cpp"
        "esp-mutex.cpp"
        "posixesp-fs-factory.cpp"
        "protocol_frame.c"
        "protocol_endpoint.c"
        "resume_state.c"
        "save_storage.c"
        "game_catalog.c"
        "boot_ui.c"
        "boot_screen.c"
        ${board_sources}
        "device_input.c"
    INCLUDE_DIRS "."
    REQUIRES
        esp_driver_uart
        esp_driver_gpio
        esp_driver_i2c
        esp_app_format
        esp_lcd
        esp_psram
        esp_timer
        espressif__zlib
        fatfs
        sdmmc
        scummvm
        joltwallet__littlefs
        ${board_requires}
)

string(LENGTH "${PROJECT_SOURCE_REV}" PROJECT_SOURCE_REV_LENGTH)
if(NOT PROJECT_SOURCE_REV MATCHES "^[0-9a-f]+$"
   OR PROJECT_SOURCE_REV_LENGTH LESS 40
   OR PROJECT_SOURCE_REV_LENGTH GREATER 64)
    message(FATAL_ERROR "Pass PROJECT_SOURCE_REV as the 40- or 64-character source commit")
endif()

# Boot splash and selector art (#71): committed PNGs under assets/boot are
# converted to C arrays in the build directory; see docs/boot-ux.md.
get_filename_component(repo_root "${CMAKE_CURRENT_LIST_DIR}/.." ABSOLUTE)
idf_build_get_property(python PYTHON)
file(GLOB boot_asset_pngs "${repo_root}/assets/boot/*.png")
set(boot_asset_font "${repo_root}/third_party/scummvm/graphics/fonts/consolefont.cpp")
set(boot_assets_c "${CMAKE_CURRENT_BINARY_DIR}/boot_assets_data.c")
add_custom_command(
    OUTPUT "${boot_assets_c}"
    COMMAND "${python}" -m tools.boot_assets generate-c
            --asset-dir "${repo_root}/assets/boot" --font "${boot_asset_font}"
            --out "${boot_assets_c}"
    WORKING_DIRECTORY "${repo_root}"
    DEPENDS ${boot_asset_pngs} "${boot_asset_font}" "${repo_root}/tools/boot_assets.py"
    COMMENT "Converting boot splash and selector PNGs"
    VERBATIM)
target_sources(${COMPONENT_LIB} PRIVATE "${boot_assets_c}")

# Splash build info: a vendor-dirty marker and the pinned ScummVM tag.
set(boot_vendor_dirty 0)
if(DEFINED ENV{PROJECT_VENDOR_DIRTY_PATHS_JSON})
    string(JSON vendor_dirty_count ERROR_VARIABLE vendor_dirty_error
           LENGTH "$ENV{PROJECT_VENDOR_DIRTY_PATHS_JSON}")
    if(vendor_dirty_error OR NOT vendor_dirty_count EQUAL 0)
        set(boot_vendor_dirty 1)
    endif()
endif()
file(READ "${repo_root}/config/toolchain.lock.json" toolchain_lock)
string(JSON boot_scummvm_version GET "${toolchain_lock}" scummvm tag)

target_compile_definitions(${COMPONENT_LIB} PRIVATE
    PROJECT_SOURCE_REV="${PROJECT_SOURCE_REV}"
    BOARD_NAME="${board_name}"
    BOOT_VENDOR_DIRTY=${boot_vendor_dirty}
    BOOT_SCUMMVM_VERSION="${boot_scummvm_version}"
)

target_compile_options(${COMPONENT_LIB} PRIVATE
    -DHAVE_CONFIG_H
    -Wno-error=deprecated-enum-float-conversion
    -Wno-error=overloaded-virtual
    -Wno-error=reorder
)

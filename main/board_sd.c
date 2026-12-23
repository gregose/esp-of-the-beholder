// SPDX-License-Identifier: GPL-3.0-or-later
#include "board.h"

#include "diskio_impl.h"
#include "diskio_sdmmc.h"
#include "driver/sdspi_host.h"
#include "driver/spi_common.h"
#include "esp_log.h"
#include "esp_vfs_fat.h"
#include "ff.h"
#include "sdmmc_cmd.h"

#include <errno.h>
#include <sys/stat.h>

static const char *TAG = "sunton-sd";
static sdmmc_card_t card;
static FATFS *filesystem;

esp_err_t board_sd_mount(void)
{
    sdmmc_host_t host = SDSPI_HOST_DEFAULT();
    spi_bus_config_t bus = {
        .mosi_io_num = 11, .miso_io_num = 13, .sclk_io_num = 12,
        .quadwp_io_num = -1, .quadhd_io_num = -1, .max_transfer_sz = 4096,
    };
    esp_err_t err = spi_bus_initialize(host.slot, &bus, SDSPI_DEFAULT_DMA);
    if (err != ESP_OK) {
        return err;
    }
    if ((err = sdspi_host_init()) != ESP_OK) {
        return err;
    }
    sdspi_device_config_t config = SDSPI_DEVICE_CONFIG_DEFAULT();
    config.gpio_cs = 10;
    config.host_id = host.slot;
    sdspi_dev_handle_t handle;
    if ((err = sdspi_host_init_device(&config, &handle)) != ESP_OK) {
        return err;
    }
    host.slot = handle;
    if ((err = sdmmc_card_init(&host, &card)) != ESP_OK) {
        return err;
    }
    BYTE drive;
    if ((err = ff_diskio_get_drive(&drive)) != ESP_OK) {
        return err;
    }
    /* Writable at the block level; the firmware only writes below
     * /sdcard/beholder (save_storage_write_allowed, #83). */
    ff_diskio_register_sdmmc(drive, &card);
    char fat_drive[] = "0:";
    fat_drive[0] = '0' + drive;
    const esp_vfs_fat_conf_t vfs_config = {
        .base_path = "/sdcard",
        .fat_drive = fat_drive,
        .max_files = 16,
    };
    if ((err = esp_vfs_fat_register_cfg(&vfs_config, &filesystem)) != ESP_OK) {
        ff_diskio_unregister(drive);
        return err;
    }
    char games[] = "0:/games";
    games[0] = fat_drive[0];
    FRESULT result = f_mount(filesystem, fat_drive, 1);
    if (result == FR_OK) {
        FF_DIR directory;
        result = f_opendir(&directory, games);
        if (result == FR_OK) {
            unsigned entries = 0;
            FILINFO info;
            while ((result = f_readdir(&directory, &info)) == FR_OK && info.fname[0]) {
                ++entries;
                ESP_LOGI(TAG, "games entry: %s%s", info.fname,
                         (info.fattrib & AM_DIR) ? "/" : "");
            }
            f_closedir(&directory);
            if (result == FR_OK) {
                ESP_LOGI(TAG, "SD mounted at /sdcard; games entries=%u", entries);
                struct stat posix_info;
                errno = 0;
                int posix_result = stat("/sdcard/games", &posix_info);
                ESP_LOGI(TAG, "POSIX games path: stat=%d errno=%d directory=%d",
                         posix_result, errno,
                         posix_result == 0 && S_ISDIR(posix_info.st_mode));
            }
        }
    }
    if (result != FR_OK) {
        ESP_LOGE(TAG, "SD filesystem check failed: FatFS result %d", result);
        f_mount(NULL, fat_drive, 0);
        esp_vfs_fat_unregister_path("/sdcard");
        filesystem = NULL;
        ff_diskio_unregister(drive);
        return ESP_FAIL;
    }
    return ESP_OK;
}

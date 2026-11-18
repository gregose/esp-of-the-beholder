// SPDX-License-Identifier: GPL-3.0-or-later
#include "board_sunton.h"

#include "diskio_impl.h"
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

static DSTATUS readonly_status(BYTE drive)
{
    (void)drive;
    return STA_PROTECT;
}

static DRESULT readonly_read(BYTE drive, BYTE *data, DWORD sector, UINT count)
{
    (void)drive;
    return sdmmc_read_sectors(&card, data, sector, count) == ESP_OK ? RES_OK : RES_ERROR;
}

static DRESULT readonly_write(BYTE drive, const BYTE *data, DWORD sector, UINT count)
{
    (void)drive;
    (void)data;
    (void)sector;
    (void)count;
    return RES_WRPRT;
}

static DRESULT readonly_ioctl(BYTE drive, BYTE command, void *data)
{
    (void)drive;
    switch (command) {
    case CTRL_SYNC: return RES_OK;
    case GET_SECTOR_COUNT: *(DWORD *)data = card.csd.capacity; return RES_OK;
    case GET_SECTOR_SIZE: *(WORD *)data = card.csd.sector_size; return RES_OK;
    case GET_BLOCK_SIZE: *(DWORD *)data = 1; return RES_OK;
    default: return RES_PARERR;
    }
}

esp_err_t sunton_sd_mount_readonly(void)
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
    static const ff_diskio_impl_t readonly_driver = {
        .init = readonly_status, .status = readonly_status, .read = readonly_read,
        .write = readonly_write, .ioctl = readonly_ioctl,
    };
    ff_diskio_register(drive, &readonly_driver);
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
                ESP_LOGI(TAG, "read-only SD mounted at /sdcard; games entries=%u", entries);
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
        ESP_LOGE(TAG, "read-only SD filesystem check failed: FatFS result %d", result);
        f_mount(NULL, fat_drive, 0);
        esp_vfs_fat_unregister_path("/sdcard");
        filesystem = NULL;
        ff_diskio_unregister(drive);
        return ESP_FAIL;
    }
    return ESP_OK;
}

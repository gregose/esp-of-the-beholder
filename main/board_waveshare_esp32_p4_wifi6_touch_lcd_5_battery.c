// SPDX-License-Identifier: GPL-3.0-or-later
#include "board_waveshare_esp32_p4_wifi6_touch_lcd_5_battery.h"

#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_cali_scheme.h"
#include "esp_adc/adc_oneshot.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"

static const char *TAG = "waveshare-battery";
static adc_oneshot_unit_handle_t adc;
static adc_cali_handle_t calibration;
static portMUX_TYPE state_lock = portMUX_INITIALIZER_UNLOCKED;
static battery_level_t level = BATTERY_UNKNOWN;

battery_level_t waveshare_battery_level(void)
{
    portENTER_CRITICAL(&state_lock);
    const battery_level_t result = level;
    portEXIT_CRITICAL(&state_lock);
    return result;
}

static void sample_task(void *arg)
{
    (void)arg;
    battery_status_t status;
    battery_status_init(&status, CONFIG_BEHOLDER_BATTERY_SAMPLE_MS);
    bool failed = false;
    TickType_t last = xTaskGetTickCount();
    for (;;) {
        int total = 0, minimum = 10000, maximum = 0;
        esp_err_t err = ESP_OK;
        for (unsigned i = 0; i < 16; ++i) {
            int raw, mv;
            if ((err = adc_oneshot_read(adc, ADC_CHANNEL_4, &raw)) != ESP_OK ||
                (err = adc_cali_raw_to_voltage(calibration, raw, &mv)) != ESP_OK) break;
            /* R12=200k, R15=100k: GPIO20 sees BAT/3. */
            mv = mv * 3 + CONFIG_BEHOLDER_BATTERY_CAL_OFFSET_MV;
            total += mv;
            if (mv < minimum) minimum = mv;
            if (mv > maximum) maximum = mv;
        }
        const int mv = total / 16;
        const bool valid = err == ESP_OK && mv >= 2500 && mv <= 4450 &&
                           maximum - minimum <= 300;
        if (!valid && !failed) {
            ESP_LOGE(TAG, "battery sample invalid: %s mv=%d spread=%d; showing unknown",
                     esp_err_to_name(err), mv, maximum - minimum);
        } else if (valid && failed) {
            ESP_LOGI(TAG, "battery sampling recovered; awaiting five good windows");
        }
        failed = !valid;
        const battery_level_t next = battery_status_sample(&status, valid, mv,
                                                           maximum - minimum);
        if (next != waveshare_battery_level()) {
            ESP_LOGI(TAG, "voltage estimate level=%d filtered_mv=%d sample_mv=%d (not SOC)",
                     next, status.filtered_mv, mv);
        }
        portENTER_CRITICAL(&state_lock);
        level = next;
        portEXIT_CRITICAL(&state_lock);
        xTaskDelayUntil(&last, pdMS_TO_TICKS(CONFIG_BEHOLDER_BATTERY_SAMPLE_MS));
    }
}

esp_err_t waveshare_battery_start(void)
{
    const adc_oneshot_unit_init_cfg_t unit = {.unit_id = ADC_UNIT_1};
    const adc_oneshot_chan_cfg_t channel = {
        .atten = ADC_ATTEN_DB_12, .bitwidth = ADC_BITWIDTH_DEFAULT,
    };
    const adc_cali_curve_fitting_config_t cal = {
        .unit_id = ADC_UNIT_1, .chan = ADC_CHANNEL_4,
        .atten = ADC_ATTEN_DB_12, .bitwidth = ADC_BITWIDTH_DEFAULT,
    };
    esp_err_t err = adc_oneshot_new_unit(&unit, &adc);
    if (err != ESP_OK) return err;
    if ((err = adc_oneshot_config_channel(adc, ADC_CHANNEL_4, &channel)) == ESP_OK) {
        err = adc_cali_create_scheme_curve_fitting(&cal, &calibration);
    }
    if (err != ESP_OK) {
        adc_oneshot_del_unit(adc);
        adc = NULL;
        return err;
    }
    if (xTaskCreate(sample_task, "battery", 3072, NULL, 1, NULL) != pdPASS) {
        adc_cali_delete_scheme_curve_fitting(calibration);
        adc_oneshot_del_unit(adc);
        calibration = NULL;
        adc = NULL;
        return ESP_ERR_NO_MEM;
    }
    ESP_LOGI(TAG, "GPIO20 ADC1 CH4 voltage estimate; sample_ms=%d offset_mv=%d; no STAT",
             CONFIG_BEHOLDER_BATTERY_SAMPLE_MS, CONFIG_BEHOLDER_BATTERY_CAL_OFFSET_MV);
    return ESP_OK;
}

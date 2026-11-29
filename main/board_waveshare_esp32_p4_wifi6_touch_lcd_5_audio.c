// SPDX-License-Identifier: GPL-3.0-or-later
/* ES8311 codec on the shared I2C bus feeding the NS4150B mono class-D speaker
 * amplifier. Pins follow Waveshare BSP 1.0.4 and the board schematic: I2S MCLK
 * GPIO13, BCLK GPIO12, LRCK GPIO10, DOUT GPIO9 (codec DSDIN); amplifier
 * enable (PA_CTRL) GPIO53, active high with a 10 kOhm pull-down. The P4 is I2S
 * master and supplies MCLK at 256 fs from the audio PLL. */
#include "sdkconfig.h"

#if CONFIG_BEHOLDER_AUDIO

#include "audio_pcm.h"
#include "board.h"
#include "board_waveshare_esp32_p4_wifi6_touch_lcd_5.h"

#include "driver/i2s_std.h"
#include "es8311_codec.h"
#include "esp_attr.h"
#include "esp_codec_dev_defaults.h"
#include "esp_log.h"

enum {
    AUDIO_MCLK_GPIO = 13,
    AUDIO_BCLK_GPIO = 12,
    AUDIO_WS_GPIO = 10,
    AUDIO_DOUT_GPIO = 9,
    AUDIO_PA_GPIO = 53,
};

// ES8311 DAC volume register: 0.5 dB steps, 0xBF is 0 dB and 0xFF is +32 dB.
enum {
    ES8311_DAC_VOLUME_REG = 0x32,
    ES8311_DAC_VOLUME_0DB = 0xBF,
};

static const char *TAG = "waveshare-p4-audio";

typedef struct {
    i2s_chan_handle_t tx;
    const audio_codec_if_t *codec;
    uint32_t underruns;
    int dac_gain_half_db;
} sink_ctx_t;

// Static storage keeps the ISR context in internal RAM, as an IRAM-safe I2S
// callback requires.
static sink_ctx_t sink_ctx;
static audio_sink_t sink;

static bool IRAM_ATTR on_send_q_ovf(i2s_chan_handle_t handle, i2s_event_data_t *event, void *user)
{
    (void)handle;
    (void)event;
    __atomic_fetch_add(&((sink_ctx_t *)user)->underruns, 1, __ATOMIC_RELAXED);
    return false;
}

static esp_err_t sink_write(void *ctx, const int16_t *stereo, size_t bytes, size_t *written,
                            uint32_t timeout_ms)
{
    return i2s_channel_write(((sink_ctx_t *)ctx)->tx, stereo, bytes, written, timeout_ms);
}

static uint32_t sink_take_underruns(void *ctx)
{
    return __atomic_exchange_n(&((sink_ctx_t *)ctx)->underruns, 0, __ATOMIC_RELAXED);
}

// esp_codec_dev subtracts the 3.3 V DAC / 5 V amplifier gain (-3.6 dB) before
// writing the DAC register, so requests above about -3.6 dB become digital
// gain inside the codec. Reading the register back records what was applied.
static esp_err_t set_codec_volume(sink_ctx_t *ctx, const audio_codec_if_t *codec, int db)
{
    int reg = 0;
    if (codec->set_vol(codec, (float)db) != ESP_CODEC_DEV_OK ||
        codec->get_reg(codec, ES8311_DAC_VOLUME_REG, &reg) != ESP_CODEC_DEV_OK) {
        return ESP_FAIL;
    }
    const int half_db = (reg & 0xFF) - ES8311_DAC_VOLUME_0DB;
    __atomic_store_n(&ctx->dac_gain_half_db, half_db, __ATOMIC_RELAXED);
    const int magnitude = half_db < 0 ? -half_db : half_db;
    ESP_LOGI(TAG, "volume %d dB: DAC register 0x%02x, %c%d.%d dB digital", db, reg & 0xFF,
             half_db < 0 ? '-' : '+', magnitude / 2, magnitude % 2 * 5);
    return ESP_OK;
}

static esp_err_t sink_set_volume_db(void *ctx, int db)
{
    // The I2C master driver serialises this with touch.
    return set_codec_volume((sink_ctx_t *)ctx, ((sink_ctx_t *)ctx)->codec, db);
}

static int sink_digital_gain_half_db(void *ctx)
{
    return __atomic_load_n(&((sink_ctx_t *)ctx)->dac_gain_half_db, __ATOMIC_RELAXED);
}

static esp_err_t start_i2s(i2s_chan_handle_t *tx)
{
    i2s_chan_config_t chan = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_AUTO, I2S_ROLE_MASTER);
    chan.dma_desc_num = CONFIG_BEHOLDER_AUDIO_DMA_BLOCKS;
    chan.dma_frame_num = CONFIG_BEHOLDER_AUDIO_BLOCK_FRAMES;
    // Play silence, not stale buffers, whenever the mixer falls behind.
    chan.auto_clear = true;
    esp_err_t err = i2s_new_channel(&chan, tx, NULL);
    if (err != ESP_OK) {
        return err;
    }
    i2s_std_config_t std = {
        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(CONFIG_BEHOLDER_AUDIO_SAMPLE_RATE),
        .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT,
                                                        I2S_SLOT_MODE_STEREO),
        .gpio_cfg = {
            .mclk = AUDIO_MCLK_GPIO,
            .bclk = AUDIO_BCLK_GPIO,
            .ws = AUDIO_WS_GPIO,
            .dout = AUDIO_DOUT_GPIO,
            .din = I2S_GPIO_UNUSED,
        },
    };
    // The audio PLL gives exact 44.1 kHz-family clocks; the display uses PLL_F240M.
    std.clk_cfg.clk_src = I2S_CLK_SRC_APLL;
    std.clk_cfg.mclk_multiple = I2S_MCLK_MULTIPLE_256;
    const i2s_event_callbacks_t callbacks = {.on_send_q_ovf = on_send_q_ovf};
    if ((err = i2s_channel_init_std_mode(*tx, &std)) != ESP_OK ||
        (err = i2s_channel_register_event_callback(*tx, &callbacks, &sink_ctx)) != ESP_OK ||
        (err = i2s_channel_enable(*tx)) != ESP_OK) {
        i2s_del_channel(*tx);
        *tx = NULL;
    }
    return err;
}

static esp_err_t start_codec(i2c_master_bus_handle_t bus, uint8_t address)
{
    audio_codec_i2c_cfg_t i2c_cfg = {
        .addr = (uint8_t)(address << 1),  // esp_codec_dev takes the 8-bit form
        .bus_handle = bus,
    };
    const audio_codec_ctrl_if_t *ctrl = audio_codec_new_i2c_ctrl(&i2c_cfg);
    const audio_codec_gpio_if_t *gpio = audio_codec_new_gpio();
    if (!ctrl || !gpio) {
        goto fail;
    }
    es8311_codec_cfg_t cfg = {
        .ctrl_if = ctrl,
        .gpio_if = gpio,
        .codec_mode = ESP_CODEC_DEV_WORK_MODE_DAC,
        .pa_pin = AUDIO_PA_GPIO,
        .pa_reverted = false,
        .master_mode = false,
        .use_mclk = true,
        .hw_gain = {.pa_voltage = 5.0, .codec_dac_voltage = 3.3},
    };
    // Opens the codec with the amplifier held off.
    const audio_codec_if_t *codec = es8311_codec_new(&cfg);
    if (!codec) {
        goto fail;
    }
    esp_codec_dev_sample_info_t fs = {
        .bits_per_sample = 16,
        .channel = 2,
        .sample_rate = CONFIG_BEHOLDER_AUDIO_SAMPLE_RATE,
        .mclk_multiple = 256,
    };
    // Set the level before enable() powers the amplifier and unmutes.
    if (codec->set_fs(codec, &fs) == ESP_CODEC_DEV_OK &&
        set_codec_volume(&sink_ctx, codec, audio_volume_db(AUDIO_VOLUME_DEFAULT_LEVEL)) == ESP_OK &&
        codec->enable(codec, true) == ESP_CODEC_DEV_OK) {
        sink_ctx.codec = codec;
        return ESP_OK;
    }
    codec->close(codec);
    audio_codec_delete_codec_if(codec);
fail:
    if (ctrl) audio_codec_delete_ctrl_if(ctrl);
    if (gpio) audio_codec_delete_gpio_if(gpio);
    return ESP_FAIL;
}

const audio_sink_t *board_audio_open(void)
{
    i2c_master_bus_handle_t bus;
    esp_err_t err = waveshare_p4_i2c_bus(&bus);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "shared I2C bus unavailable: %s", esp_err_to_name(err));
        return NULL;
    }
    // CE selects 0x18 or 0x19; the vendor BSP uses 0x18.
    const uint8_t addresses[] = {0x18, 0x19};
    uint8_t address = 0;
    for (unsigned i = 0; i < sizeof(addresses) && !address; ++i) {
        if (i2c_master_probe(bus, addresses[i], 100) == ESP_OK) {
            address = addresses[i];
        }
    }
    if (!address) {
        ESP_LOGE(TAG, "ES8311 not found at 0x18/0x19");
        return NULL;
    }
    // Clocks and silent DMA run before the codec and amplifier start, so the
    // codec locks to MCLK and the amplifier never sees a floating input.
    if ((err = start_i2s(&sink_ctx.tx)) != ESP_OK) {
        ESP_LOGE(TAG, "I2S start failed: %s", esp_err_to_name(err));
        return NULL;
    }
    if (start_codec(bus, address) != ESP_OK) {
        ESP_LOGE(TAG, "ES8311 setup failed at 0x%02x", address);
        i2s_channel_disable(sink_ctx.tx);
        i2s_del_channel(sink_ctx.tx);
        sink_ctx.tx = NULL;
        return NULL;
    }
    sink = (audio_sink_t){
        .name = "es8311",
        .sample_rate = CONFIG_BEHOLDER_AUDIO_SAMPLE_RATE,
        .queue_blocks = CONFIG_BEHOLDER_AUDIO_DMA_BLOCKS,
        .mono = true,
        .ctx = &sink_ctx,
        .write = sink_write,
        .take_underruns = sink_take_underruns,
        .set_volume_db = sink_set_volume_db,
        .digital_gain_half_db = sink_digital_gain_half_db,
    };
    ESP_LOGI(TAG, "ES8311 at 0x%02x, %u Hz 16-bit I2S, MCLK 256fs (APLL), %u x %u-frame DMA, "
             "default volume %d dB, amplifier GPIO%d on",
             address, (unsigned)sink.sample_rate, (unsigned)sink.queue_blocks,
             (unsigned)CONFIG_BEHOLDER_AUDIO_BLOCK_FRAMES, audio_volume_db(AUDIO_VOLUME_DEFAULT_LEVEL),
             AUDIO_PA_GPIO);
    return &sink;
}

#endif

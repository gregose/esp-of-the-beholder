/* ScummVM - Graphic Adventure Engine
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 */

#define FORBIDDEN_SYMBOL_ALLOW_ALL

#include "sdkconfig.h"

#if CONFIG_BEHOLDER_AUDIO

#include "esp-mixer.h"

#include <string.h>

#include "audio_pcm.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"

static const char *TAG = "audio";
static constexpr uint32_t AUDIO_TASK_STACK_BYTES = 8 * 1024;
static constexpr int64_t AUDIO_STATS_PERIOD_US = 10 * 1000 * 1000;

EspMixerManager::EspMixerManager(const audio_sink_t *sink)
	: _sink(sink), _frames(CONFIG_BEHOLDER_AUDIO_BLOCK_FRAMES),
	  _gainQ15(audio_pcm_clamp_gain(CONFIG_BEHOLDER_AUDIO_VOLUME_PERCENT * AUDIO_PCM_UNITY_Q15 / 100,
	                                AUDIO_PCM_UNITY_Q15)) {
}

EspMixerManager::~EspMixerManager() {
	_stop = true;
	while (_task)
		vTaskDelay(pdMS_TO_TICKS(10));
	heap_caps_free(_block);
}

void EspMixerManager::init() {
	const size_t bytes = _frames * 2 * sizeof(int16_t);
	// The sink copies into its own DMA buffers, so the mix block can live in PSRAM.
	_block = static_cast<int16_t *>(heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
	if (!_block)
		_block = static_cast<int16_t *>(heap_caps_malloc(bytes, MALLOC_CAP_8BIT));
	_mixer = new Audio::MixerImpl(_sink->sample_rate, true, _frames);
	if (!_block) {
		ESP_LOGE(TAG, "no memory for %u-byte mix block; audio stays silent", (unsigned)bytes);
		_mixer->setReady(false);
		return;
	}
	TaskHandle_t task = nullptr;
	if (xTaskCreatePinnedToCore(taskEntry, "audio", AUDIO_TASK_STACK_BYTES, this,
	                            CONFIG_BEHOLDER_AUDIO_TASK_PRIORITY, &task,
	                            CONFIG_BEHOLDER_AUDIO_TASK_CORE) != pdPASS) {
		ESP_LOGE(TAG, "cannot start audio task; audio stays silent");
		_mixer->setReady(false);
		return;
	}
	_task = task;
	ESP_LOGI(TAG, "mixer %u Hz stereo%s, %u-frame blocks (%u us), gain %u/32768, sink=%s, "
	         "task core %d prio %d",
	         (unsigned)_sink->sample_rate, _sink->mono ? "->mono" : "", (unsigned)_frames,
	         (unsigned)(_frames * 1000000ULL / _sink->sample_rate), (unsigned)_gainQ15, _sink->name,
	         CONFIG_BEHOLDER_AUDIO_TASK_CORE, CONFIG_BEHOLDER_AUDIO_TASK_PRIORITY);
	_mixer->setReady(true);
}

void EspMixerManager::suspendAudio() {
	_audioSuspended = true;
}

int EspMixerManager::resumeAudio() {
	if (!_audioSuspended)
		return -2;
	_audioSuspended = false;
	return 0;
}

void EspMixerManager::taskEntry(void *arg) {
	static_cast<EspMixerManager *>(arg)->run();
	static_cast<EspMixerManager *>(arg)->_task = nullptr;
	vTaskDelete(nullptr);
}

void EspMixerManager::run() {
	const size_t bytes = _frames * 2 * sizeof(int16_t);
	const uint32_t budgetUs = _frames * 1000000ULL / _sink->sample_rate;
	const uint32_t writeTimeoutMs = budgetUs * 4 / 1000 + 10;
	audio_pcm_stats_t stats = {};
	audio_pcm_pacer_t pacer;
	audio_pcm_pacer_init(&pacer, budgetUs, _sink->queue_blocks);
	uint64_t mixUsTotal = 0;
	uint32_t mixUsMax = 0;
	uint32_t lateBlocks = 0;
	uint32_t droppedBlocks = 0;
	int64_t lastLog = esp_timer_get_time();
	// Discard underruns counted while the sink idled before the first block.
	_sink->take_underruns(_sink->ctx);

	// Codec digital gain (0.5 dB units) and the matching largest clean sample.
	int codecGain = 0;
	uint32_t headroom = audio_pcm_headroom_limit(0);

	uint32_t phase = 0;
	uint32_t toneFrames = (uint64_t)CONFIG_BEHOLDER_AUDIO_TEST_TONE_MS * _sink->sample_rate / 1000;
	if (toneFrames)
		ESP_LOGI(TAG, "test tone 440 Hz for %d ms", CONFIG_BEHOLDER_AUDIO_TEST_TONE_MS);

	while (!_stop) {
		const int64_t start = esp_timer_get_time();
		if (toneFrames) {
			const uint32_t n = toneFrames < _frames ? toneFrames : _frames;
			memset(_block, 0, bytes);
			audio_pcm_tone(_block, n, _sink->sample_rate, 440, INT16_MAX / 4, &phase);
			toneFrames -= n;
		} else if (_audioSuspended) {
			memset(_block, 0, bytes);
		} else {
			_mixer->mixCallback(reinterpret_cast<byte *>(_block), bytes);
		}
		if (_sink->mono)
			audio_pcm_downmix_mono(_block, _frames);
		audio_pcm_apply(_block, _frames * 2, _gainQ15, &stats);
		if (_sink->digital_gain_half_db) {
			const int gain = _sink->digital_gain_half_db(_sink->ctx);
			if (gain != codecGain) {
				codecGain = gain;
				headroom = audio_pcm_headroom_limit(gain);
			}
			audio_pcm_note_headroom(&stats, _block, _frames * 2, headroom);
		}
		const int64_t mixed = esp_timer_get_time();
		const uint32_t mixUs = (uint32_t)(mixed - start);
		mixUsTotal += mixUs;
		if (mixUs > mixUsMax)
			mixUsMax = mixUs;

		// When the queue already ran dry (auto_clear is playing silence), this
		// block would only arrive late and shift everything after it; drop it.
		if (audio_pcm_pacer_late(&pacer, mixed)) {
			++droppedBlocks;
			audio_pcm_pacer_dropped(&pacer, mixed);
		} else {
			// A failed or timed-out write shows up as a short write in the stats.
			size_t written = 0;
			_sink->write(_sink->ctx, _block, bytes, &written, writeTimeoutMs);
			audio_pcm_note_write(&stats, bytes, written);
			audio_pcm_pacer_queued(&pacer, esp_timer_get_time());
		}

		// An over-budget mix leaves the DMA queue empty, so the write never
		// blocks; yield a tick so lower-priority work on this core (IDLE, the
		// task watchdog) is not starved while the mixer cannot keep up.
		if (mixUs >= budgetUs) {
			++lateBlocks;
			vTaskDelay(1);
		}

		const int64_t now = esp_timer_get_time();
		if (now - lastLog >= AUDIO_STATS_PERIOD_US) {
			stats.underruns += _sink->take_underruns(_sink->ctx);
			const uint32_t avgUs = stats.blocks ? (uint32_t)(mixUsTotal / stats.blocks) : 0;
			ESP_LOGI(TAG, "stats sink=%s blocks=%u silent=%u peak=%u clipped=%u short=%u "
			         "underruns=%u late=%u dropped=%u mix_avg_us=%u mix_max_us=%u budget_us=%u "
			         "cpu=%u%% stack_free=%u codec_gain_half_db=%d headroom=%u over=%u",
			         _sink->name, (unsigned)stats.blocks, (unsigned)stats.silent_blocks,
			         (unsigned)stats.peak, (unsigned)stats.clipped_samples,
			         (unsigned)stats.short_writes, (unsigned)stats.underruns,
			         (unsigned)lateBlocks, (unsigned)droppedBlocks, (unsigned)avgUs,
			         (unsigned)mixUsMax, (unsigned)budgetUs,
			         (unsigned)(budgetUs ? avgUs * 100 / budgetUs : 0),
			         (unsigned)uxTaskGetStackHighWaterMark(nullptr), codecGain,
			         (unsigned)headroom, (unsigned)stats.over_headroom);
			stats = {};
			mixUsTotal = 0;
			mixUsMax = 0;
			lateBlocks = 0;
			droppedBlocks = 0;
			lastLog = now;
		}
	}
}

#endif

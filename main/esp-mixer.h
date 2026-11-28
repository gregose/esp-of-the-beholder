/* ScummVM - Graphic Adventure Engine
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 */

#pragma once

#include "audio_output.h"
#include "backends/mixer/mixer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

// Runs ScummVM's mixer (and every OPL/AdLib stream it owns) on a dedicated
// task and hands each PCM block to a board-neutral audio_sink_t.
class EspMixerManager final : public MixerManager {
public:
	explicit EspMixerManager(const audio_sink_t *sink);
	~EspMixerManager() override;

	void init() override;
	void suspendAudio() override;
	int resumeAudio() override;

private:
	static void taskEntry(void *arg);
	void run();

	const audio_sink_t *_sink;
	int16_t *_block = nullptr;
	uint32_t _frames;
	uint32_t _gainQ15;
	volatile bool _stop = false;
	volatile TaskHandle_t _task = nullptr;
};

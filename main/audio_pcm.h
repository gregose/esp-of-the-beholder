// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// Board-neutral PCM helpers. Everything here is plain C so the host tests
// exercise the exact code the firmware runs.

#define AUDIO_PCM_UNITY_Q15 32768u

// Speaker volume levels offered to the player (1..AUDIO_VOLUME_LEVELS). The
// default keeps the first accepted -12 dB output. Level 7 is 0 dB; levels 8,
// 9 and 10 are +3, +6 and +9 dB boosts that may clip loud passages.
#define AUDIO_VOLUME_LEVELS 10
#define AUDIO_VOLUME_DEFAULT_LEVEL 3

// Codec output gain in dB for a level; out-of-range levels are clamped.
int audio_volume_db(int level);

typedef struct {
    uint32_t blocks;
    uint32_t frames;
    uint32_t silent_blocks;
    uint32_t clipped_samples;  // full-scale samples produced by the mixer, before gain
    uint32_t short_writes;     // sink accepted fewer bytes than offered
    uint32_t underruns;        // sink reported it ran dry (e.g. I2S DMA starved)
    uint32_t over_headroom;    // samples the sink's digital gain pushes past full scale
    uint16_t peak;             // largest |sample| after gain since the last reset
} audio_pcm_stats_t;

// Largest |sample| that still fits in 16 bits after a downstream digital gain
// of gain_half_db (0.5 dB units). Non-positive gains return 32768, which no
// sample exceeds.
uint32_t audio_pcm_headroom_limit(int gain_half_db);

// Counts samples whose magnitude exceeds limit into stats->over_headroom.
void audio_pcm_note_headroom(audio_pcm_stats_t *stats, const int16_t *samples, size_t count,
                             uint32_t limit);

uint32_t audio_pcm_clamp_gain(uint32_t requested_q15, uint32_t limit_q15);

// Scales interleaved samples in place by gain_q15 (<= unity), updates stats
// and returns the block peak.
uint16_t audio_pcm_apply(int16_t *samples, size_t count, uint32_t gain_q15,
                         audio_pcm_stats_t *stats);

void audio_pcm_note_write(audio_pcm_stats_t *stats, size_t offered_bytes, size_t written_bytes);

// Replaces both channels of each interleaved stereo frame with their average,
// for a mono speaker fed from either I2S slot.
void audio_pcm_downmix_mono(int16_t *stereo, size_t frames);

// Fills interleaved stereo frames with a triangle wave of the given peak.
// *phase carries the oscillator between calls.
void audio_pcm_tone(int16_t *stereo, size_t frames, uint32_t rate, uint32_t freq,
                    int16_t amplitude, uint32_t *phase);

// Estimates when the sink's queued audio runs out, so a block whose mix
// finishes after that point is dropped instead of written late.
typedef struct {
    int64_t drained_at_us;  // -1 until the first block is queued
    uint32_t block_us;
    uint32_t depth;         // blocks the sink can hold
} audio_pcm_pacer_t;

void audio_pcm_pacer_init(audio_pcm_pacer_t *pacer, uint32_t block_us, uint32_t depth);

// True when the queue ran dry more than half a block before now_us.
bool audio_pcm_pacer_late(const audio_pcm_pacer_t *pacer, int64_t now_us);

// Record a block queued at now_us. The estimate never exceeds a full queue.
void audio_pcm_pacer_queued(audio_pcm_pacer_t *pacer, int64_t now_us);

// Record a dropped block: its slot plays as silence, so judge the next block
// from now_us.
void audio_pcm_pacer_dropped(audio_pcm_pacer_t *pacer, int64_t now_us);

#ifdef __cplusplus
}
#endif

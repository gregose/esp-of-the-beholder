// SPDX-License-Identifier: GPL-3.0-or-later
#include "audio_pcm.h"

#include <math.h>

uint32_t audio_pcm_clamp_gain(uint32_t requested_q15, uint32_t limit_q15)
{
    if (limit_q15 > AUDIO_PCM_UNITY_Q15) limit_q15 = AUDIO_PCM_UNITY_Q15;
    return requested_q15 < limit_q15 ? requested_q15 : limit_q15;
}

uint16_t audio_pcm_apply(int16_t *samples, size_t count, uint32_t gain_q15,
                         audio_pcm_stats_t *stats)
{
    if (gain_q15 > AUDIO_PCM_UNITY_Q15) gain_q15 = AUDIO_PCM_UNITY_Q15;
    uint16_t peak = 0;
    uint32_t clipped = 0;
    for (size_t i = 0; i < count; ++i) {
        int32_t s = samples[i];
        if (s >= INT16_MAX || s <= INT16_MIN) ++clipped;
        // The largest product is -32768 * 32768, which fits in int32_t.
        s = (s * (int32_t)gain_q15) >> 15;
        samples[i] = (int16_t)s;
        uint16_t magnitude = (uint16_t)(s < 0 ? -s : s);
        if (magnitude > peak) peak = magnitude;
    }
    if (stats) {
        stats->blocks++;
        stats->frames += (uint32_t)(count / 2);
        stats->clipped_samples += clipped;
        if (peak == 0) stats->silent_blocks++;
        if (peak > stats->peak) stats->peak = peak;
    }
    return peak;
}

uint32_t audio_pcm_headroom_limit(int gain_half_db)
{
    if (gain_half_db <= 0) return 32768u;
    return (uint32_t)(32767.0 / pow(10.0, gain_half_db / 40.0));
}

void audio_pcm_note_headroom(audio_pcm_stats_t *stats, const int16_t *samples, size_t count,
                             uint32_t limit)
{
    if (!stats || limit >= 32768u) return;
    uint32_t over = 0;
    for (size_t i = 0; i < count; ++i) {
        int32_t s = samples[i];
        if ((uint32_t)(s < 0 ? -s : s) > limit) ++over;
    }
    stats->over_headroom += over;
}

void audio_pcm_note_write(audio_pcm_stats_t *stats, size_t offered_bytes, size_t written_bytes)
{
    if (stats && written_bytes < offered_bytes) stats->short_writes++;
}

void audio_pcm_downmix_mono(int16_t *stereo, size_t frames)
{
    for (size_t i = 0; i < frames; ++i) {
        // Arithmetic shift floors the average; the sum cannot overflow int32_t.
        int16_t mono = (int16_t)(((int32_t)stereo[2 * i] + stereo[2 * i + 1]) >> 1);
        stereo[2 * i] = mono;
        stereo[2 * i + 1] = mono;
    }
}

void audio_pcm_pacer_init(audio_pcm_pacer_t *pacer, uint32_t block_us, uint32_t depth)
{
    pacer->drained_at_us = -1;
    pacer->block_us = block_us;
    pacer->depth = depth ? depth : 1;
}

bool audio_pcm_pacer_late(const audio_pcm_pacer_t *pacer, int64_t now_us)
{
    return pacer->drained_at_us >= 0 && now_us > pacer->drained_at_us + pacer->block_us / 2;
}

void audio_pcm_pacer_queued(audio_pcm_pacer_t *pacer, int64_t now_us)
{
    int64_t start = pacer->drained_at_us > now_us ? pacer->drained_at_us : now_us;
    int64_t drained = start + pacer->block_us;
    int64_t full = now_us + (int64_t)pacer->depth * pacer->block_us;
    pacer->drained_at_us = drained < full ? drained : full;
}

void audio_pcm_pacer_dropped(audio_pcm_pacer_t *pacer, int64_t now_us)
{
    pacer->drained_at_us = now_us + pacer->block_us;
}

void audio_pcm_tone(int16_t *stereo, size_t frames, uint32_t rate, uint32_t freq,
                    int16_t amplitude, uint32_t *phase)
{
    if (amplitude < 0) amplitude = 0;
    const uint32_t step = rate ? (uint32_t)(((uint64_t)freq << 32) / rate) : 0;
    uint32_t p = phase ? *phase : 0;
    for (size_t i = 0; i < frames; ++i) {
        // Fold the 32-bit phase into a symmetric triangle in [-32768, 32767].
        uint32_t top = p >> 16;
        int32_t tri = top < 32768u ? (int32_t)top * 2 - 32768 : (int32_t)(65535u - top) * 2 - 32767;
        int16_t v = (int16_t)((tri * (int32_t)amplitude) / 32768);
        stereo[2 * i] = v;
        stereo[2 * i + 1] = v;
        p += step;
    }
    if (phase) *phase = p;
}

int audio_volume_db(int level)
{
    static const int8_t db[AUDIO_VOLUME_LEVELS] = {-24, -18, -12, -9, -6, -3, 0, 3, 6, 9};
    if (level < 1) level = 1;
    if (level > AUDIO_VOLUME_LEVELS) level = AUDIO_VOLUME_LEVELS;
    return db[level - 1];
}

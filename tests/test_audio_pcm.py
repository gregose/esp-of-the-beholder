# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the board-neutral audio PCM helpers without ESP-IDF or hardware."""

import ctypes
import math
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UNITY = 32768


class Stats(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint32) for name in (
        "blocks", "frames", "silent_blocks", "clipped_samples", "short_writes", "underruns",
        "over_headroom")
    ] + [("peak", ctypes.c_uint16)]


class Pacer(ctypes.Structure):
    _fields_ = [("drained_at_us", ctypes.c_int64), ("block_us", ctypes.c_uint32),
                ("depth", ctypes.c_uint32)]


class AudioPcmTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        library = Path(cls.temp.name) / "audio_pcm.so"
        (Path(cls.temp.name) / "esp_err.h").write_text("typedef int esp_err_t;\n", encoding="utf-8")
        subprocess.run([shutil.which("cc") or "cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-shared", "-fPIC", "-I", cls.temp.name, str(ROOT / "main/audio_pcm.c"),
                        "-o", str(library), "-lm"],
                       check=True)
        lib = ctypes.CDLL(str(library))
        lib.audio_pcm_clamp_gain.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
        lib.audio_pcm_clamp_gain.restype = ctypes.c_uint32
        lib.audio_pcm_apply.argtypes = [ctypes.POINTER(ctypes.c_int16), ctypes.c_size_t,
                                        ctypes.c_uint32, ctypes.POINTER(Stats)]
        lib.audio_pcm_apply.restype = ctypes.c_uint16
        lib.audio_pcm_note_write.argtypes = [ctypes.POINTER(Stats), ctypes.c_size_t, ctypes.c_size_t]
        lib.audio_pcm_downmix_mono.argtypes = [ctypes.POINTER(ctypes.c_int16), ctypes.c_size_t]
        lib.audio_pcm_tone.argtypes = [ctypes.POINTER(ctypes.c_int16), ctypes.c_size_t,
                                       ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int16,
                                       ctypes.POINTER(ctypes.c_uint32)]
        lib.audio_pcm_pacer_init.argtypes = [ctypes.POINTER(Pacer), ctypes.c_uint32, ctypes.c_uint32]
        lib.audio_pcm_pacer_late.argtypes = [ctypes.POINTER(Pacer), ctypes.c_int64]
        lib.audio_pcm_pacer_late.restype = ctypes.c_bool
        lib.audio_pcm_pacer_queued.argtypes = [ctypes.POINTER(Pacer), ctypes.c_int64]
        lib.audio_pcm_pacer_dropped.argtypes = [ctypes.POINTER(Pacer), ctypes.c_int64]
        lib.audio_volume_db.argtypes = [ctypes.c_int]
        lib.audio_volume_db.restype = ctypes.c_int
        lib.audio_pcm_headroom_limit.argtypes = [ctypes.c_int]
        lib.audio_pcm_headroom_limit.restype = ctypes.c_uint32
        lib.audio_pcm_note_headroom.argtypes = [ctypes.POINTER(Stats), ctypes.POINTER(ctypes.c_int16),
                                                ctypes.c_size_t, ctypes.c_uint32]
        cls.lib = lib

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def tone(self, frames, freq=440, amplitude=32767, rate=22050, phase=None):
        buf = (ctypes.c_int16 * (frames * 2))()
        phase = phase if phase is not None else ctypes.c_uint32(0)
        self.lib.audio_pcm_tone(buf, frames, rate, freq, amplitude, ctypes.byref(phase))
        return buf, phase

    def test_tone_is_non_silent_with_expected_peak_and_pitch(self):
        buf, _ = self.tone(22050)
        left = list(buf[0::2])
        self.assertEqual(left, list(buf[1::2]))
        self.assertGreaterEqual(max(left), 32700)
        self.assertLessEqual(min(left), -32700)
        rising = sum(1 for a, b in zip(left, left[1:]) if a < 0 <= b)
        self.assertIn(rising, (439, 440, 441))
        rms = math.sqrt(sum(v * v for v in left) / len(left))
        self.assertAlmostEqual(rms / 32767, 1 / math.sqrt(3), delta=0.01)

    def test_tone_phase_continues_across_blocks(self):
        whole, _ = self.tone(512)
        first, phase = self.tone(256)
        second, _ = self.tone(256, phase=phase)
        self.assertEqual(list(whole), list(first) + list(second))

    def test_gain_scales_and_reports_peak(self):
        buf, _ = self.tone(1024)
        stats = Stats()
        peak = self.lib.audio_pcm_apply(buf, len(buf), UNITY // 4, ctypes.byref(stats))
        self.assertTrue(8180 <= peak <= 8192)
        self.assertEqual(stats.peak, peak)
        self.assertEqual((stats.blocks, stats.frames, stats.silent_blocks), (1, 1024, 0))
        self.assertLessEqual(max(abs(v) for v in buf), 8192)

    def test_silence_stays_zero_and_is_counted(self):
        buf = (ctypes.c_int16 * 512)()
        stats = Stats()
        self.assertEqual(self.lib.audio_pcm_apply(buf, 512, UNITY, ctypes.byref(stats)), 0)
        self.assertEqual(list(buf), [0] * 512)
        self.assertEqual((stats.silent_blocks, stats.peak), (1, 0))

    def test_full_scale_input_is_counted_and_gain_never_exceeds_unity(self):
        buf = (ctypes.c_int16 * 4)(32767, -32768, 100, -100)
        stats = Stats()
        self.lib.audio_pcm_apply(buf, 4, 5 * UNITY, ctypes.byref(stats))
        self.assertEqual(list(buf), [32767, -32768, 100, -100])
        self.assertEqual(stats.clipped_samples, 2)
        self.assertEqual(stats.peak, 32768)

    def test_gain_matches_signed_reference_across_sample_range(self):
        samples = list(range(-32768, 32768))
        for gain in (0, 1, 3277, UNITY // 2, UNITY, UNITY * 2):
            with self.subTest(gain=gain):
                buf = (ctypes.c_int16 * len(samples))(*samples)
                stats = Stats()
                peak = self.lib.audio_pcm_apply(buf, len(buf), gain, ctypes.byref(stats))
                expected = [(sample * min(gain, UNITY)) >> 15 for sample in samples]
                self.assertEqual(list(buf), expected)
                self.assertEqual(peak, max(abs(value) for value in expected))
                self.assertEqual(stats.clipped_samples, 2)

    def test_volume_limit_caps_requested_gain(self):
        clamp = self.lib.audio_pcm_clamp_gain
        self.assertEqual(clamp(UNITY, UNITY // 2), UNITY // 2)
        self.assertEqual(clamp(UNITY // 4, UNITY // 2), UNITY // 4)
        self.assertEqual(clamp(3 * UNITY, 2 * UNITY), UNITY)
        self.assertEqual(clamp(UNITY, 0), 0)

    def test_short_writes_are_counted(self):
        stats = Stats()
        self.lib.audio_pcm_note_write(ctypes.byref(stats), 1024, 1024)
        self.lib.audio_pcm_note_write(ctypes.byref(stats), 1024, 512)
        self.lib.audio_pcm_note_write(ctypes.byref(stats), 1024, 0)
        self.assertEqual(stats.short_writes, 2)

    def test_mono_downmix_averages_each_frame_into_both_slots(self):
        samples = [32767, 32767, -32768, -32768, 32767, -32768, 101, 0, -101, 0, 7, 9]
        buf = (ctypes.c_int16 * (len(samples) + 2))(*samples, 1234, -1234)
        self.lib.audio_pcm_downmix_mono(buf, len(samples) // 2)
        self.assertEqual(list(buf), [
            32767, 32767, -32768, -32768, -1, -1, 50, 50, -51, -51, 8, 8, 1234, -1234])

    def test_pacer_drops_only_blocks_that_finish_after_the_queue_drains(self):
        pacer = Pacer()
        self.lib.audio_pcm_pacer_init(ctypes.byref(pacer), 1000, 4)
        late = lambda now: self.lib.audio_pcm_pacer_late(ctypes.byref(pacer), now)
        self.assertFalse(late(10**9))  # nothing queued yet
        for now in (0, 100, 200, 300):  # fill the queue without blocking
            self.lib.audio_pcm_pacer_queued(ctypes.byref(pacer), now)
        self.assertEqual(pacer.drained_at_us, 4000)
        self.lib.audio_pcm_pacer_queued(ctypes.byref(pacer), 400)
        self.assertEqual(pacer.drained_at_us, 4400)  # capped at a full queue
        self.assertFalse(late(4900))  # within half a block of the drain point
        self.assertTrue(late(4901))
        self.lib.audio_pcm_pacer_dropped(ctypes.byref(pacer), 4901)
        self.assertFalse(late(6401))
        self.assertTrue(late(6402))  # a second slow mix is dropped as well
        self.lib.audio_pcm_pacer_queued(ctypes.byref(pacer), 6000)
        self.assertEqual(pacer.drained_at_us, 7000)

    def test_volume_levels_keep_1_to_7_and_add_three_boosts(self):
        levels = [self.lib.audio_volume_db(level) for level in range(-1, 13)]
        # Out-of-range levels clamp; level 3 keeps the accepted -12 dB output.
        self.assertEqual(levels, [-24, -24, -24, -18, -12, -9, -6, -3, 0, 3, 6, 9, 9, 9])

    def test_headroom_counts_samples_a_downstream_boost_would_clip(self):
        limit = self.lib.audio_pcm_headroom_limit
        self.assertEqual([limit(g) for g in (-24, 0)], [32768, 32768])
        # ES8311 register steps at levels 7 to 10: +3.5, +6.5, +9.5 and +12.5 dB.
        for half_db in (7, 13, 19, 25):
            with self.subTest(half_db=half_db):
                value = limit(half_db)
                self.assertLessEqual(value * 10 ** (half_db / 40), 32767)
                self.assertGreater((value + 1) * 10 ** (half_db / 40), 32767)
        stats = Stats()
        top = limit(19)
        buf = (ctypes.c_int16 * 6)(top, -top, top + 1, -top - 1, -32768, 0)
        self.lib.audio_pcm_note_headroom(ctypes.byref(stats), buf, 6, top)
        self.assertEqual(stats.over_headroom, 3)
        self.lib.audio_pcm_note_headroom(ctypes.byref(stats), buf, 6, limit(0))
        self.assertEqual(stats.over_headroom, 3)


if __name__ == "__main__":
    unittest.main()

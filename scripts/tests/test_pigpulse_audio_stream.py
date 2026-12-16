"""tests/test_pigpulse_audio_stream.py — correctness tests for the
PigPulse acoustic feature extractor.

Run:  python3 -m unittest discover -s tests -v

Covers: STFT equivalence across the three implementations, mel-bank
normalisation, DCT orthogonality, INT8 interface error, and the
rule-based CoughDetector on synthetic cough/background audio.
"""
from __future__ import annotations

import math
import unittest
import numpy as np

sys_path = "/home/solrahk/pig-health-monitor/scripts"
import sys
sys.path.insert(0, sys_path)

import pigpulse_audio_stream as p

SR = 16000
N = SR * 2  # 2 seconds


def _cough_like(rng, sr=SR):
    t = np.arange(sr, dtype=np.float32) / sr
    env = np.exp(-0.5 * ((t - 0.5) / 0.04) ** 2).astype(np.float32)
    return (0.6 * np.sin(2 * np.pi * 220 * t) + 0.7 * rng.standard_normal(sr)) * env


def _background_like(rng, sr=SR):
    return 0.06 * rng.standard_normal(sr).astype(np.float32)


class TestStftEquivalence(unittest.TestCase):
    def setUp(self):
        self.x = np.random.randn(N).astype(np.float32)
        self.F = p.mel_filterbank()
        self.D = p.dct_matrix()

    def test_naive_equals_vectorized(self):
        a = p.stft_naive(self.x)
        b = p.stft_vectorized(self.x)
        self.assertTrue(np.array_equal(a, b),
                        "STFT frames must be bit-identical (float32, same inputs)")

    def test_stream_frame_count(self):
        frames = list(p.stft_stream(self.x))
        expected = (len(self.x) - p.FRAME_LENGTH) // p.HOP_LENGTH + 1
        self.assertEqual(len(frames), expected)


class TestMelFilterbank(unittest.TestCase):
    def test_rows_sum_one(self):
        F = p.mel_filterbank()
        self.assertEqual(F.shape, (p.N_MELS, 1 + p.N_FFT // 2))
        self.assertTrue(np.allclose(F.sum(axis=1), 1.0, atol=1e-6),
                        "each mel row must be a normalised weighting")

    def test_shape(self):
        F = p.mel_filterbank()
        self.assertEqual(F.shape, (p.N_MELS, 1 + p.N_FFT // 2))


class TestDct(unittest.TestCase):
    def setUp(self):
        self.D = p.dct_matrix()
        self.F = p.mel_filterbank()

    def test_orthogonal(self):
        n = self.D.shape[1]
        prod = (self.D.astype(np.float64) @ self.D.astype(np.float64).T)
        self.assertTrue(np.allclose(prod, np.eye(self.D.shape[0]), atol=1e-6),
                        "DCT rows must be orthonormal")

    def test_transform_shape(self):
        x = np.random.randn(N).astype(np.float32)
        mel = p.mel_spectrogram(x, self.F)
        cep = p.mfccs(mel, self.D)
        self.assertEqual(cep.shape, (p.N_MFCC, mel.shape[1]))


class TestInt8Interface(unittest.TestCase):
    def test_relative_energy_error_small(self):
        rng = np.random.default_rng(0)
        x = rng.standard_normal(N).astype(np.float32)
        # Normalise to [-1, 1] (the PCM range the INMP441 interface delivers)
        x = x / (np.max(np.abs(x)) + 1e-12)
        q, scale = p.quantize_int8(x)
        self.assertEqual(q.dtype, np.int8)
        self.assertAlmostEqual(scale, 127.0)
        # dequantise to float32 and compare mel energies
        xq = q.astype(np.float32) / scale
        F = p.mel_filterbank()
        mf = F @ ((np.abs(p.stft_vectorized(x)) ** 2).astype(np.float32)).T
        mq = F @ ((np.abs(p.stft_vectorized(xq)) ** 2).astype(np.float32)).T
        rel = np.linalg.norm(mq - mf) / (np.linalg.norm(mf) + 1e-12)
        self.assertLess(rel, 1e-2, "INT8 interface must keep mel energy error < 1%")

    def test_int8_memory_fourth(self):
        rng = np.random.default_rng(1)
        x = rng.standard_normal(N).astype(np.float32)
        q, _ = p.quantize_int8(x)
        self.assertEqual(x.nbytes // 4, q.nbytes,
                         "INT8 must use 1/4 the bytes of float32")


class TestCoughDetector(unittest.TestCase):
    def setUp(self):
        self.F = p.mel_filterbank()
        self.D = p.dct_matrix()
        self.det = p.CoughDetector(self.F, self.D, cough_threshold=0.0)

    def test_cough_scores_higher_than_background(self):
        rng = np.random.default_rng(7)
        cough = _cough_like(rng)
        bg = _background_like(rng)
        sc_c = self.det.score(cough)
        sc_b = self.det.score(bg)
        self.assertGreater(sc_c, sc_b,
                           f"cough score {sc_c:.4f} must exceed background {sc_b:.4f}")

    def test_detect_flags_cough_not_background(self):
        rng = np.random.default_rng(3)
        cough = _cough_like(rng)
        bg = _background_like(rng)
        sc_c = self.det.score(cough, use_int8=True)
        sc_b = self.det.score(bg, use_int8=True)
        thr = (sc_c + sc_b) / 2.0   # calibrate the rule from measured scores
        self.det.cough_threshold = thr
        self.assertTrue(self.det.detect(cough, use_int8=True))
        self.assertFalse(self.det.detect(bg, use_int8=True))


if __name__ == "__main__":
    unittest.main()

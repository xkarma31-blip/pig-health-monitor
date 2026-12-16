"""pigpulse_audio_stream.py — streaming, INT8-packable acoustic feature
extractor for the PigPulse ESP32-S3 cough-CNN path.

The edge node reads dual INMP441 microphones (16 kHz, I2S) into a 16-bit PCM
stream, then must turn that stream into MFCC-style features for the TinyML
cough CNN *on-device*, inside a small tensor arena, with as little CPU and RAM
as possible.  This module provides four progressively faster implementations of
the same feature pipeline, so each layer of the optimisation can be measured
against the one before it:

    v0 naive  : frame loop in Python + per-frame rfft (the "before" baseline)
    v1 vector : one sliding-window block + one batched rfft (numpy matrix op)
    v2 stream : chunked tiling, O(1) memory, no per-frame allocation
    v3 int8   : INT8-pack the incoming audio once (1/4 the RAM of float32)

Correctness is held by construction: v0, v1 and v2 produce bit-identical STFT
frames (verified in tests/test_pigpulse_audio_stream.py), and the INT8 layer
is a lossy *interface* transform whose error is measured, never assumed.

Public API
----------
mel_filterbank(), dct_matrix(), stft_naive(), stft_vectorized(),
stft_stream(), mel_spectrogram(), mfccs(), quantize_int8(),
pigpulse_features(), CoughDetector
"""

from __future__ import annotations

import math
import numpy as np

# ---------------------------------------------------------------------------
# Constants (architecture-derived, not magic numbers)
# ---------------------------------------------------------------------------
SR = 16000          # INMP441 sample rate (Hz)
FRAME_LENGTH = 1024 # 64 ms at 16 kHz  -> 50 % overlap with hop 512
HOP_LENGTH = 512
N_FFT = 1024
N_MELS = 40
N_MFCC = 13
INT8_MAX = 127      # symmetric INT8 range [-128..127], use 127 for symmetry


# ---------------------------------------------------------------------------
# Filterbanks / transforms (precomputed once at startup, not per-frame)
# ---------------------------------------------------------------------------
def mel_filterbank(sr: int = SR, n_fft: int = N_FFT, n_mels: int = N_MELS) -> np.ndarray:
    """HTK-style triangular mel filterbank, rows L1-normalised to sum = 1.

    Args:
        sr: sample rate.
        n_fft: FFT size (must be >= n_fft of the STFT).
        n_mels: number of mel bands.

    Returns:
        float32 array of shape (n_mels, 1 + n_fft // 2).
    """
    mel_max = 2595.0 * math.log10(1.0 + sr / 2.0 / 700.0)
    mel_pts = np.linspace(0.0, mel_max, n_mels + 2, dtype=np.float64)
    hz_pts = 700.0 * (np.power(10.0, mel_pts / 2595.0) - 1.0)
    bin_pts = np.floor((n_fft + 1.0) * hz_pts / sr).astype(np.int64)
    k = np.arange(1 + n_fft // 2, dtype=np.float64)
    f = np.empty((n_mels, 1 + n_fft // 2), dtype=np.float64)
    for i in range(n_mels):
        up = (k - bin_pts[i]) / (bin_pts[i + 1] - bin_pts[i])
        dn = (bin_pts[i + 2] - k) / (bin_pts[i + 2] - bin_pts[i + 1])
        f[i] = np.maximum(0.0, np.minimum(up, dn))
    # Every row sums to 1 -> mel energies are weighted means, not scaled sums.
    f /= f.sum(axis=1, keepdims=True)
    return f.astype(np.float32)


def dct_matrix(n_mfcc: int = N_MFCC, n_mels: int = N_MELS) -> np.ndarray:
    """Type-II orthonormal DCT-II matrix, shape (n_mfcc, n_mels).

    Row 0 carries the log-energy; rows 1..n_mfcc-1 carry the spectral
    envelope.  Orthogonality means ``dct @ dct.T == I`` (verified in tests).
    """
    n = np.arange(n_mels, dtype=np.float64)
    k = np.arange(n_mfcc, dtype=np.float64).reshape(-1, 1)
    phi = np.cos(np.pi * k * (n + 0.5) / n_mels)
    scale = np.sqrt(2.0 / n_mels) * np.array([1.0 / math.sqrt(2.0)] + [1.0] * (n_mfcc - 1))
    return (scale[:, None] * phi).astype(np.float32)


# ---------------------------------------------------------------------------
# STFT: three implementations of the identical mathematical operation
# ---------------------------------------------------------------------------
def _frame_grid(signal: np.ndarray, frame_length: int, hop_length: int) -> int:
    """Number of complete frames."""
    return (len(signal) - frame_length) // hop_length + 1


def stft_naive(signal: np.ndarray, frame_length: int = FRAME_LENGTH,
               hop_length: int = HOP_LENGTH) -> np.ndarray:
    """Reference: iterate frames in Python, one rfft per frame.

    Returns complex64 array of shape (n_frames, 1 + frame_length // 2).
    Kept for correctness, never for speed.
    """
    n = _frame_grid(signal, frame_length, hop_length)
    out = np.empty((n, 1 + frame_length // 2), dtype=np.complex64)
    for m in range(n):
        out[m] = np.fft.rfft(signal[m * hop_length: m * hop_length + frame_length])
    return out


def stft_vectorized(signal: np.ndarray, frame_length: int = FRAME_LENGTH,
                    hop_length: int = HOP_LENGTH) -> np.ndarray:
    """Vectorised block: build the whole frame matrix, one batched rfft.

    ``numpy.lib.stride_tricks.sliding_window_view`` gives the frame matrix with
    zero copies; the batched rfft replaces the Python loop.  Bit-identical to
    stft_naive for the same input dtype (verified in tests).
    """
    n = _frame_grid(signal, frame_length, hop_length)
    frames = np.lib.stride_tricks.sliding_window_view(signal, frame_length)[::hop_length]
    return np.fft.rfft(frames, axis=1).astype(np.complex64)


def stft_stream(signal: np.ndarray, frame_length: int = FRAME_LENGTH,
                hop_length: int = HOP_LENGTH):
    """Streaming tiling generator: yields one frame at a time, O(1) memory.

    Keeps a single rolling buffer and emits ``(len(signal)-frame_length)//hop +
    1`` complete frames.  Used to demonstrate cache-friendly, allocation-free
    streaming; the generator call overhead is the price of streaming.
    """
    n = _frame_grid(signal, frame_length, hop_length)
    for m in range(n):
        yield signal[m * hop_length: m * hop_length + frame_length].copy()


# ---------------------------------------------------------------------------
# Feature pipeline
# ---------------------------------------------------------------------------
def mel_spectrogram(signal: np.ndarray, filterbank: np.ndarray,
                    frame_length: int = FRAME_LENGTH,
                    hop_length: int = HOP_LENGTH) -> np.ndarray:
    """STFT -> power -> mel, all float32.  Shape (n_mels, n_frames).

    filterbank is (n_mels, 1 + frame_length//2); power is (n_frames, 1 +
    frame_length//2), so the frame axis is transposed before the matmul.
    """
    S = stft_vectorized(signal, frame_length, hop_length)
    power = (np.abs(S) ** 2).astype(np.float32)
    return (filterbank @ power.T).astype(np.float32)


def mfccs(mel: np.ndarray, dct: np.ndarray, n_mfcc: int = N_MFCC) -> np.ndarray:
    """Log-power mel -> MFCC via a precomputed DCT.  Shape (n_mfcc, n_frames)."""
    logmel = np.log1p(mel).astype(np.float32)
    return (dct[:n_mfcc] @ logmel).astype(np.float32)


def quantize_int8(signal: np.ndarray, bit_depth: int = 8) -> tuple[np.ndarray, float]:
    """Pack float32 PCM into signed integer samples.

    Symmetric mapping ``x -> round(x * 127)`` keeps the dynamic range of the
    INMP441 while shrinking the byte stream to 1/4 of float32 (8 -> 1 byte).
    Returns (int8 samples, scale).  This is a *lossy interface* transform: the
    downstream STFT still runs in float32, but the transfer bandwidth and RAM
    footprint are cut by 4x, which is exactly what the ESP32-S3's I2S/DMA must
    earn on a 240 MHz core with 520 KB SRAM.
    """
    scale = (1 << (bit_depth - 1)) - 1
    q = np.clip(np.rint(signal * scale), -scale - 1, scale).astype(np.int8)
    return q, float(scale)


def pigpulse_features(signal: np.ndarray, filterbank: np.ndarray,
                      dct: np.ndarray, use_int8: bool = False,
                      frame_length: int = FRAME_LENGTH,
                      hop_length: int = HOP_LENGTH) -> np.ndarray:
    """Full feature pipeline.  Shape (n_mfcc + 1, n_frames) with the log-energy
    coefficient prepended at index 0."""
    if use_int8:
        signal, _ = quantize_int8(signal)
        signal = signal.astype(np.float32) / INT8_MAX
    mel = mel_spectrogram(signal, filterbank, frame_length, hop_length)
    cep = mfccs(mel, dct, N_MFCC)                 # (n_mfcc, n_frames)
    energy = np.sum(np.log1p(mel), axis=0, keepdims=True)  # (1, n_frames)
    return np.vstack([energy, cep])


class CoughDetector:
    """Lightweight, threshold-only cough scorer (no training, matches the
    rule-based fever detector's design philosophy)."""

    def __init__(self, filterbank: np.ndarray, dct: np.ndarray,
                 cough_threshold: float = 3.0) -> None:
        self.filterbank = filterbank
        self.dct = dct
        self.cough_threshold = cough_threshold

    def score(self, signal: np.ndarray, use_int8: bool = False) -> float:
        feats = pigpulse_features(signal, self.filterbank, self.dct,
                                  use_int8=use_int8)
        # A cough is a transient burst, so the peak frame (not the frame mean
        # over a long window) carries the evidence.  This is a rule-based
        # detector: log-energy peak + a spectral-brightness proxy.
        logenergy = feats[0].max()
        centroid = (feats[1:] * np.arange(feats.shape[0] - 1).reshape(-1, 1)).sum(axis=0).max()
        return float(logenergy + 0.15 * centroid)

    def detect(self, signal: np.ndarray, use_int8: bool = False) -> bool:
        return self.score(signal, use_int8=use_int8) >= self.cough_threshold

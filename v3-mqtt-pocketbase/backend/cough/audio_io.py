"""
Audio I/O utilities for the PigPulse cough classifier.

Provides
--------
load_audio()
    Decode WAV / FLAC / MP3 / OGG / OPUS to mono float64 at 16 kHz.
window_5s()
    Extract the exact 5.0 s (80 000 sample) window the model was trained on.
score_manual_clip()
    Score a clip through the SAME arithmetic as the live path: no scaler,
    sigmoid(coef . embedding + intercept).

Dependency policy (important)
-----------------------------
The Pi that runs the live classifier has numpy + ffmpeg but **no scipy and no
soundfile** (measured on 192.168.69.1, 2026-12-18).  Every third-party import
below is therefore lazy and optional, and this module imports cleanly with
numpy alone.  The decoding chain degrades gracefully:

    1. stdlib ``wave``  - PCM WAV, zero third-party deps, exact.
    2. ``soundfile``    - native WAV/FLAC (and MP3/OGG when libsndfile has them).
    3. ``ffmpeg`` CLI   - everything else (MP3/OGG/OPUS/FLAC), and it performs
                          the sample-rate conversion with swresample.

Resampling policy
-----------------
Naive index decimation (``np.linspace``) aliases high-frequency content into
the band that matters for cough energy, so it is never used.  ``scipy.signal.
resample_poly`` is used when scipy is available (anti-aliased polyphase FIR);
otherwise the decode is handed back to ffmpeg's swresample.  If neither is
available the call raises instead of silently returning aliased audio.

Parity note
-----------
``_compute_log_mel_features`` below is the *training-side* reference
(n_fft=1024, hop=256).  It is NOT the live front-end.  The live front-end is
``cough_classifier.numpy_logmel`` (n_fft=512, hop=160, ``melW.npy``), and the
only production scorer is ``cough_classifier.embed`` -> ``cough_prob``.
"""

from __future__ import annotations

import io
import math
import os
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

TARGET_SR = 16000
WINDOW_SAMPLES = 5 * TARGET_SR  # 80 000

# Magic-byte -> file suffix, used when a BytesIO has to be spilled to disk for
# the ffmpeg CLI.  ffmpeg probes by content, but a correct suffix avoids the
# demuxer guessing wrong on short/ambiguous payloads.
_MAGIC_SUFFIX = (
    (b"RIFF", ".wav"),
    (b"fLaC", ".flac"),
    (b"OggS", ".ogg"),
    (b"ID3", ".mp3"),
    (b"\x1a\x45\xdf\xa3", ".webm"),
)


# ─── helpers ──────────────────────────────────────────────────────────────────

def _to_mono(data: np.ndarray) -> np.ndarray:
    """Average a (n, ch) array down to (n,)."""
    if data.ndim == 1:
        return data
    if data.ndim == 2:
        if data.shape[1] == 1:
            return data[:, 0]
        return np.mean(data, axis=1)
    raise ValueError(f"unsupported audio shape {data.shape}")


def _pcm_to_float(raw: bytes, sampwidth: int) -> np.ndarray:
    """Convert interleaved little-endian PCM bytes to float64 in [-1, 1]."""
    if sampwidth == 1:
        # 8-bit WAV is unsigned by definition.
        return (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128.0) / 128.0
    if sampwidth == 2:
        return np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    if sampwidth == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        val = (b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16))
        val = np.where(val & 0x800000, val - 0x1000000, val)
        return val.astype(np.float64) / 8388608.0
    if sampwidth == 4:
        return np.frombuffer(raw, dtype="<i4").astype(np.float64) / 2147483648.0
    raise ValueError(f"unsupported PCM sample width {sampwidth}")


def _decode_wav_pcm(audio_path) -> tuple[np.ndarray, int] | None:
    """Decode a PCM WAV with the stdlib ``wave`` module.

    Returns (mono float64, sample_rate) or None when the file is not a PCM WAV
    this module can read (compressed WAV, float WAV, truncated file, ...).
    """
    try:
        if isinstance(audio_path, (str, Path)):
            with wave.open(str(audio_path), "rb") as wf:
                sr = wf.getframerate()
                ch = wf.getnchannels()
                width = wf.getsampwidth()
                raw = wf.readframes(wf.getnframes())
        elif isinstance(audio_path, io.BytesIO):
            pos = audio_path.tell()
            audio_path.seek(0)
            with wave.open(audio_path, "rb") as wf:
                sr = wf.getframerate()
                ch = wf.getnchannels()
                width = wf.getsampwidth()
                raw = wf.readframes(wf.getnframes())
            audio_path.seek(pos)
        else:
            return None
        if not raw:
            return None
        data = _pcm_to_float(raw, width)
        if ch > 1:
            data = data.reshape(-1, ch).mean(axis=1)
        return data, int(sr)
    except Exception:
        return None


def _decode_soundfile(audio_path) -> tuple[np.ndarray, int] | None:
    """Decode with libsndfile. Returns (mono float64, sample_rate) or None."""
    try:
        import soundfile as sf
    except Exception:
        return None
    try:
        if isinstance(audio_path, (str, Path)):
            data, sr = sf.read(str(audio_path), dtype="float64", always_2d=False)
        elif isinstance(audio_path, io.BytesIO):
            pos = audio_path.tell()
            audio_path.seek(0)
            data, sr = sf.read(audio_path, dtype="float64", always_2d=False)
            audio_path.seek(pos)
        else:
            return None
        return _to_mono(np.asarray(data)), int(sr)
    except Exception:
        return None


def _sniff_suffix(payload: bytes) -> str:
    for magic, suffix in _MAGIC_SUFFIX:
        if payload.startswith(magic):
            return suffix
    if len(payload) >= 2 and payload[0] == 0xFF and (payload[1] & 0xE0) == 0xE0:
        return ".mp3"  # bare MPEG frame sync
    return ".bin"


def _decode_ffmpeg(audio_path, target_sr: int) -> np.ndarray:
    """Decode anything ffmpeg understands to mono PCM16 at ``target_sr``.

    ffmpeg's swresample does the rate conversion, so this is also the
    resampling fallback when scipy is unavailable.
    """
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise RuntimeError("ffmpeg CLI is not available")

    tmp_path = None
    try:
        if isinstance(audio_path, (str, Path)):
            input_file = str(audio_path)
        elif isinstance(audio_path, io.BytesIO):
            payload = audio_path.getvalue()
            with tempfile.NamedTemporaryFile(suffix=_sniff_suffix(payload),
                                             delete=False) as tmp:
                tmp.write(payload)
                tmp_path = tmp.name
            input_file = tmp_path
        else:
            raise TypeError(f"Unsupported audio_path type: {type(audio_path)}")

        cmd = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
            "-i", input_file,
            "-vn",
            "-ac", "1",
            "-ar", str(target_sr),
            "-acodec", "pcm_s16le",
            "-f", "wav", "pipe:1",
        ]
        result = subprocess.run(cmd, capture_output=True, timeout=120)
        if result.returncode != 0:
            raise RuntimeError(
                f"ffmpeg failed (rc={result.returncode}): "
                f"{result.stderr.decode('utf-8', 'replace')[:300]}"
            )
        if not result.stdout:
            raise RuntimeError("ffmpeg produced no audio")
        # The WAV pipe carries a 44-byte RIFF header; strip it.
        raw = result.stdout
        if raw[:4] == b"RIFF" and len(raw) > 44:
            raw = raw[44:]
        return np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


def _resample_poly(data: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray | None:
    """Anti-aliased polyphase resample. None when scipy is unavailable."""
    try:
        from math import gcd
        from scipy.signal import resample_poly
    except Exception:
        return None
    g = gcd(int(sr_in), int(sr_out))
    up = int(sr_out) // g
    down = int(sr_in) // g
    return np.asarray(resample_poly(data, up, down), dtype=np.float64)


# ─── public API ───────────────────────────────────────────────────────────────

def load_audio(audio_path, target_sr: int = TARGET_SR) -> np.ndarray:
    """Load audio and return mono float64 at ``target_sr``.

    Parameters
    ----------
    audio_path : str, Path, bytes or io.BytesIO
        WAV / FLAC / MP3 / OGG / OPUS source. Raw ``bytes`` are wrapped in a
        BytesIO automatically.
    target_sr : int, default 16000
        Output sample rate. The model was trained at 16 kHz.

    Raises
    ------
    FileNotFoundError
        A path-like input does not exist.
    RuntimeError
        No decoder could handle the input, or a rate conversion was requested
        and neither scipy nor ffmpeg was available.
    """
    if isinstance(audio_path, (bytes, bytearray, memoryview)):
        audio_path = io.BytesIO(bytes(audio_path))
    if isinstance(audio_path, (str, Path)) and not os.path.exists(str(audio_path)):
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    # 1. stdlib PCM WAV - exact and dependency-free (this is what the Pi runs).
    decoded = _decode_wav_pcm(audio_path)
    if decoded is not None:
        data, sr = decoded
        if sr == target_sr:
            return data
        resampled = _resample_poly(data, sr, target_sr)
        if resampled is not None:
            return resampled
        # No scipy: let ffmpeg's swresample do it (anti-aliased).
        return _decode_ffmpeg(audio_path, target_sr)

    # 2. libsndfile - native WAV/FLAC and (depending on the build) MP3/OGG.
    decoded = _decode_soundfile(audio_path)
    if decoded is not None:
        data, sr = decoded
        if sr == target_sr:
            return data
        resampled = _resample_poly(data, sr, target_sr)
        if resampled is not None:
            return resampled
        return _decode_ffmpeg(audio_path, target_sr)

    # 3. ffmpeg - MP3 / OGG / OPUS / anything else.
    return _decode_ffmpeg(audio_path, target_sr)


def window_5s(audio: np.ndarray, sr: int = TARGET_SR) -> np.ndarray:
    """Extract the exact 5.0 s window the model was trained on.

    Longer input is truncated to the FIRST 5 s; shorter input is zero-padded at
    the end.  This matches the training corpus builder byte for byte.
    """
    target_len = WINDOW_SAMPLES if sr == TARGET_SR else int(5 * sr)
    audio = np.asarray(audio)
    if len(audio) >= target_len:
        return audio[:target_len].copy()
    padded = np.zeros(target_len, dtype=audio.dtype)
    padded[: len(audio)] = audio
    return padded


def score_manual_clip(audio, embed_fn, head_coef, head_intercept: float) -> float:
    """Score one clip through the live path's arithmetic.

    This is the *faithful* scorer: load -> 5 s window -> 2048-d embedding ->
    ``sigmoid(coef . embedding + intercept)``.  There is deliberately **no**
    StandardScaler and no mean-pooling shortcut, because the deployed head was
    fitted on raw PANNs embeddings and the live path applies no scaler.  The
    z-score is clipped to [-60, 60] exactly as ``cough_classifier.cough_prob``
    does, so the two agree to floating-point equality.

    Parameters
    ----------
    audio : str, Path, io.BytesIO or np.ndarray
        Source clip. A raw array is assumed to be already at 16 kHz mono.
    embed_fn : callable
        ``window -> embedding`` where embedding is the 2048-d PANNs output.
    head_coef : array-like
        2048 logistic coefficients.
    head_intercept : float
        Logistic intercept.

    Returns
    -------
    float
        Cough probability in [0, 1].
    """
    if isinstance(audio, np.ndarray):
        window = window_5s(audio)
    else:
        window = window_5s(load_audio(audio, target_sr=TARGET_SR))

    embedding = np.asarray(embed_fn(window), dtype=np.float64).ravel()
    coef = np.asarray(head_coef, dtype=np.float64).ravel()
    if embedding.shape != coef.shape:
        raise ValueError(
            f"embedding shape {embedding.shape} does not match head coef shape "
            f"{coef.shape}; the live head expects the 2048-d PANNs embedding"
        )
    z = float(embedding @ coef + float(head_intercept))
    z = max(-60.0, min(60.0, z))
    return float(1.0 / (1.0 + math.exp(-z)))


# ─── training-side reference front-end (NOT the live path) ────────────────────
# Kept for regression tests and corpus tooling only.  The deployed front-end is
# cough_classifier.numpy_logmel (n_fft=512, hop=160, melW.npy).

def _create_mel_filterbank(sr: int = 16000, n_fft: int = 1024,
                           n_mels: int = 64) -> np.ndarray:
    """Slaney-style mel filter bank, rows normalised to unit power."""
    def hz_to_mel(f):
        return 2595.0 * np.log10(1.0 + f / 700.0)

    def mel_to_hz(m):
        return 700.0 * (10.0 ** (m / 2595.0) - 1.0)

    n_bins = n_fft // 2 + 1
    fft_freqs = np.linspace(0, sr / 2.0, n_bins)
    mel_pts = np.linspace(hz_to_mel(0.0), hz_to_mel(sr / 2.0), n_mels + 2)
    hz_pts = mel_to_hz(mel_pts)

    filter_bank = np.zeros((n_mels, n_bins), dtype=np.float64)
    for i in range(n_mels):
        left, centre, right = hz_pts[i], hz_pts[i + 1], hz_pts[i + 2]
        rising = (fft_freqs - left) / max(centre - left, 1e-9)
        falling = (right - fft_freqs) / max(right - centre, 1e-9)
        weights = np.where(
            (fft_freqs >= left) & (fft_freqs <= centre), rising,
            np.where((fft_freqs > centre) & (fft_freqs <= right), falling, 0.0),
        )
        filter_bank[i] = np.maximum(0.0, weights)

    sum_vals = np.sum(filter_bank, axis=1, keepdims=True)
    return filter_bank / (sum_vals + 1e-10)


def _compute_log_mel_features(audio: np.ndarray, sr: int = 16000) -> np.ndarray:
    """Reference log-mel spectrogram (n_fft=1024, hop=256), shape (501, 64).

    NOT the live front-end - see the module docstring.
    """
    from scipy import signal as sp_signal

    n_fft = 1024
    hop = 256
    n_mels = 64

    f, t, Zxx = sp_signal.stft(
        audio, fs=sr, nperseg=n_fft, noverlap=n_fft - hop,
        window="hann", boundary="zeros", padded=True,
    )
    mag = np.abs(Zxx)
    mel_filters = _create_mel_filterbank(sr, n_fft, n_mels)
    mel_spect = np.dot(mel_filters, mag ** 2)
    log_mel = np.log(np.clip(mel_spect, 1e-10, None)).T

    target_frames = 501
    if log_mel.shape[0] < target_frames:
        log_mel = np.pad(log_mel, ((0, target_frames - log_mel.shape[0]), (0, 0)),
                         mode="constant")
    return log_mel[:target_frames, :n_mels]

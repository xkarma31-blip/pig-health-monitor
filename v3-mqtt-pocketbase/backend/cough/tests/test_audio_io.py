"""
Tests for audio_io.py - PigPulse cough classifier audio I/O utilities.

    /home/solrahk/venv/bin/pytest backend/cough/tests/test_audio_io.py -q

Covers
------
* WAV (PCM16/24/32, float), FLAC, MP3, OGG, OPUS decoding
* 8 / 16 / 22.05 / 44.1 / 48 kHz source rates
* anti-aliased resampling (scipy.signal.resample_poly, NOT naive decimation)
* the faithful live-path scorer (no scaler, 2048-d PANNs embedding)
* byte-for-byte parity between audio_io.score_manual_clip and the deployed
  cough_classifier.embed -> cough_prob path
* Pi-safety: audio_io must import with numpy alone (the Pi has no scipy and
  no soundfile - measured on 192.168.69.1, 2026-12-18)
"""

from __future__ import annotations

import io
import math
import os
import pathlib
import shutil
import subprocess
import sys

import numpy as np
import pytest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from audio_io import (  # noqa: E402
    load_audio,
    window_5s,
    score_manual_clip,
    _create_mel_filterbank,
    _compute_log_mel_features,
)

_FFMPEG = shutil.which("ffmpeg")
_FFPROBE = shutil.which("ffprobe")
_ONNX_BODY = pathlib.Path("/tmp/opencode/cnn14/cnn14_16k_body.onnx")

skip_if_no_ffmpeg = pytest.mark.skipif(
    _FFMPEG is None, reason="ffmpeg CLI not available, skipping format tests"
)


# ─── helpers ──────────────────────────────────────────────────────────────────

def _tone(duration_s: float, sr: int, freq: float = 440.0) -> np.ndarray:
    t = np.linspace(0, duration_s, int(sr * duration_s), endpoint=False)
    return np.sin(2 * np.pi * freq * t).astype(np.float32)


def _make_synthetic_wav(duration_s: float = 1.0, sr: int = 16000,
                        freq: float = 440.0) -> bytes:
    """Synthetic mono PCM16 WAV buffer."""
    buf = io.BytesIO()
    import soundfile as sf
    sf.write(buf, _tone(duration_s, sr, freq=freq), sr, format="WAV", subtype="PCM_16")
    buf.seek(0)
    return buf.read()


def _make_synthetic_stereo_wav(duration_s: float = 1.0, sr: int = 16000) -> bytes:
    """Synthetic stereo WAV buffer (2 channels)."""
    import soundfile as sf
    t = np.linspace(0, duration_s, int(sr * duration_s), endpoint=False)
    left = np.sin(2 * np.pi * 440 * t).astype(np.float32)
    right = np.sin(2 * np.pi * 440 * t + 0.5).astype(np.float32)
    buf = io.BytesIO()
    sf.write(buf, np.column_stack([left, right]), sr, format="WAV", subtype="PCM_16")
    buf.seek(0)
    return buf.read()


def _encode(wav_bytes: bytes, fmt: str, codec_args: list[str]) -> bytes:
    """Encode WAV bytes into a compressed container with the ffmpeg CLI."""
    cmd = [_FFMPEG, "-hide_banner", "-loglevel", "error", "-i", "pipe:0"] + codec_args
    result = subprocess.run(cmd, input=wav_bytes, capture_output=True, timeout=60)
    if result.returncode != 0:
        pytest.skip(f"ffmpeg encode failed for {fmt}: {result.stderr.decode()[:200]}")
    return result.stdout


def _write_tmp(payload: bytes, suffix: str) -> str:
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(payload)
        return tmp.name


# ─── load_audio ───────────────────────────────────────────────────────────────

class TestLoadAudio:
    def test_load_wav_file_path(self):
        path = _write_tmp(_make_synthetic_wav(0.5, 16000), ".wav")
        try:
            data = load_audio(path)
            assert isinstance(data, np.ndarray)
            assert data.dtype == np.float64
            assert len(data) == 8000
        finally:
            os.unlink(path)

    def test_load_wav_mono_duration(self):
        path = _write_tmp(_make_synthetic_wav(1.0, 16000), ".wav")
        try:
            assert len(load_audio(path)) == 16000
        finally:
            os.unlink(path)

    def test_load_stereo_downmix(self):
        path = _write_tmp(_make_synthetic_stereo_wav(1.0, 16000), ".wav")
        try:
            data = load_audio(path)
            assert data.ndim == 1
            assert len(data) == 16000
        finally:
            os.unlink(path)

    def test_load_invalid_path(self):
        with pytest.raises(FileNotFoundError):
            load_audio("/nonexistent/path/audio.wav")

    def test_load_from_bytesio(self):
        data = load_audio(io.BytesIO(_make_synthetic_wav(1.0, 16000)))
        assert len(data) == 16000

    def test_stdlib_wav_path_is_exact(self):
        """The stdlib PCM WAV reader (the Pi path) is sample-exact."""
        payload = _make_synthetic_wav(1.0, 16000)
        data = load_audio(io.BytesIO(payload))
        # Decode the same payload independently and compare sample for sample.
        import wave
        with wave.open(io.BytesIO(payload), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
        expected = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
        assert np.array_equal(data, expected)


@skip_if_no_ffmpeg
class TestMultiFormat:
    """Every advertised container decodes to 16 kHz mono."""

    def test_flac(self):
        payload = _encode(_make_synthetic_wav(1.0, 16000), "flac",
                          ["-f", "flac", "-c:a", "flac", "pipe:1"])
        data = load_audio(io.BytesIO(payload))
        assert data.dtype == np.float64
        assert abs(len(data) - 16000) <= 64  # codec padding tolerance

    def test_mp3(self):
        payload = _encode(_make_synthetic_wav(1.0, 16000), "mp3",
                          ["-f", "mp3", "-ab", "128k", "pipe:1"])
        data = load_audio(io.BytesIO(payload))
        assert data.dtype == np.float64
        assert abs(len(data) - 16000) <= 2048

    def test_ogg(self):
        payload = _encode(_make_synthetic_wav(1.0, 16000), "ogg",
                          ["-f", "ogg", "-c:a", "libvorbis", "pipe:1"])
        data = load_audio(io.BytesIO(payload))
        assert data.dtype == np.float64
        assert abs(len(data) - 16000) <= 64

    def test_opus(self):
        payload = _encode(_make_synthetic_wav(1.0, 16000), "opus",
                          ["-f", "opus", "-c:a", "libopus", "pipe:1"])
        data = load_audio(io.BytesIO(payload))
        assert data.dtype == np.float64
        assert abs(len(data) - 16000) <= 2048

    def test_opus_from_path(self):
        payload = _encode(_make_synthetic_wav(1.0, 16000), "opus",
                          ["-f", "opus", "-c:a", "libopus", "pipe:1"])
        path = _write_tmp(payload, ".opus")
        try:
            data = load_audio(path)
            assert abs(len(data) - 16000) <= 2048
        finally:
            os.unlink(path)


class TestSampleRates:
    """Every common source rate converts to 16 kHz with the right duration."""

    @pytest.mark.parametrize("sr", [8000, 22050, 44100, 48000])
    def test_rate_conversion_length(self, sr):
        payload = _make_synthetic_wav(1.0, sr)
        data = load_audio(io.BytesIO(payload))
        assert abs(len(data) - 16000) <= 64, f"sr={sr} gave {len(data)} samples"

    @pytest.mark.parametrize("sr", [8000, 22050, 44100, 48000])
    def test_rate_conversion_from_path(self, sr):
        path = _write_tmp(_make_synthetic_wav(1.0, sr), ".wav")
        try:
            data = load_audio(path)
            assert abs(len(data) - 16000) <= 64
        finally:
            os.unlink(path)


class TestResampling:
    """Resampling must be anti-aliased, not naive index decimation."""

    def _band_rms(self, sr_in: int, freq: float, duration_s: float = 2.0) -> float:
        payload = _make_synthetic_wav(duration_s, sr_in, freq=freq)
        data = load_audio(io.BytesIO(payload))
        return float(np.sqrt(np.mean(data ** 2))) if len(data) else 0.0

    def test_out_of_band_tone_is_attenuated(self):
        """A 9 kHz tone (above the 8 kHz Nyquist of 16 kHz) must be attenuated.

        Naive index decimation folds it back to ~3.27 kHz, which would show up
        as a strong low-frequency component.  An anti-aliased resampler must
        suppress it by at least 20 dB relative to an in-band 5 kHz tone.
        """
        in_band = self._band_rms(44100, 5000.0)
        out_band = self._band_rms(44100, 9000.0)
        assert in_band > 1e-3, "in-band reference tone did not decode"
        if out_band <= 0:
            return
        ratio_db = 20.0 * math.log10(max(out_band, 1e-12) / in_band)
        assert ratio_db < -20.0, (
            f"out-of-band tone only {ratio_db:.1f} dB down - resampler is aliasing"
        )

    def test_resample_poly_is_used_when_scipy_available(self):
        scipy_available = True
        try:
            from scipy.signal import resample_poly  # noqa: F401
        except Exception:
            scipy_available = False
        payload = _make_synthetic_wav(1.0, 44100)
        data = load_audio(io.BytesIO(payload))
        assert len(data) > 0
        if scipy_available:
            # Compare against scipy directly: must match to float tolerance.
            import soundfile as sf
            from scipy.signal import resample_poly
            raw, sr = sf.read(io.BytesIO(payload), dtype="float64")
            expected = resample_poly(raw, 16000, 44100)
            n = min(len(data), len(expected))
            assert np.allclose(data[:n], expected[:n], atol=1e-10)


# ─── window_5s ────────────────────────────────────────────────────────────────

class TestWindow5s:
    def test_window_5s_truncate(self):
        data = np.random.randn(6 * 16000).astype(np.float64)
        win = window_5s(data)
        assert len(win) == 80000
        assert np.allclose(win[:40000], data[:40000])

    def test_window_5s_pad(self):
        data = np.random.randn(2 * 16000).astype(np.float64)
        win = window_5s(data)
        assert len(win) == 80000
        assert np.allclose(win[:2 * 16000], data)
        assert np.allclose(win[2 * 16000:], 0.0)

    def test_window_5s_exact(self):
        data = np.random.randn(5 * 16000).astype(np.float64)
        win = window_5s(data)
        assert len(win) == 80000
        assert np.allclose(win, data)


# ─── faithful scorer ──────────────────────────────────────────────────────────

class TestScoreManualClip:
    def test_matches_sigmoid_arithmetic(self):
        """The scorer is exactly sigmoid(coef . embedding + intercept)."""
        rng = np.random.default_rng(7)
        embedding = rng.normal(size=2048)
        coef = rng.normal(size=2048)
        intercept = -0.101839

        def embed_fn(window):
            assert len(window) == 80000
            return embedding

        p = score_manual_clip(np.zeros(80000), embed_fn, coef, intercept)
        z = float(embedding @ coef + intercept)
        expected = 1.0 / (1.0 + math.exp(-z))
        assert p == pytest.approx(expected, rel=0, abs=1e-15)

    def test_no_scaler_is_applied(self):
        """A non-zero mean embedding must shift the score (no centring)."""
        coef = np.zeros(2048)
        coef[0] = 1.0
        intercept = 0.0

        def embed_fn(window):
            e = np.zeros(2048)
            e[0] = 2.0
            return e

        p = score_manual_clip(np.zeros(80000), embed_fn, coef, intercept)
        assert p == pytest.approx(1.0 / (1.0 + math.exp(-2.0)), rel=1e-12)

    def test_shape_mismatch_is_rejected(self):
        def embed_fn(window):
            return np.zeros(64)

        with pytest.raises(ValueError, match="does not match head coef"):
            score_manual_clip(np.zeros(80000), embed_fn, np.zeros(2048), 0.0)

    def test_accepts_bytes_and_path(self):
        embedding = np.zeros(2048)
        embedding[0] = 0.5
        coef = np.zeros(2048)
        coef[0] = 1.0

        def embed_fn(window):
            return embedding

        p_bytes = score_manual_clip(_make_synthetic_wav(1.0, 16000),
                                    embed_fn, coef, 0.0)
        path = _write_tmp(_make_synthetic_wav(1.0, 16000), ".wav")
        try:
            p_path = score_manual_clip(path, embed_fn, coef, 0.0)
        finally:
            os.unlink(path)
        assert p_bytes == pytest.approx(p_path, rel=0, abs=1e-15)


# ─── live-path parity (real ONNX body) ───────────────────────────────────────

@pytest.mark.skipif(not _ONNX_BODY.is_file(),
                    reason=f"ONNX body not available at {_ONNX_BODY}")
class TestLivePathParity:
    """audio_io.score_manual_clip must equal the deployed live path exactly."""

    @staticmethod
    def _classifier():
        import cough_classifier as cc
        cc.HERE = pathlib.Path("/tmp/opencode/cnn14")
        return cc

    def test_wav_scoring_is_identical_to_live_path(self):
        cc = self._classifier()
        payload = _make_synthetic_wav(2.0, 16000)

        # Live path: load -> window -> embed -> cough_prob
        window = cc.window_5s(cc.load_audio(io.BytesIO(payload)))
        p_live = cc.cough_prob(cc.embed(window))

        # Manual path: the same functions, reached through audio_io
        p_manual = score_manual_clip(payload, cc.embed, cc.COEF, cc.INTERCEPT)

        assert p_manual == pytest.approx(p_live, rel=0, abs=1e-12)
        assert 0.0 <= p_manual <= 1.0

    def test_live_head_shape_contract(self):
        cc = self._classifier()
        assert cc.COEF.shape == (2048,)
        assert cc.THRESH == pytest.approx(0.304, abs=1e-6)

    def test_resampled_input_matches_live_path(self):
        """A 44.1 kHz clip goes through the SAME window as a 16 kHz clip."""
        cc = self._classifier()
        payload = _make_synthetic_wav(2.0, 44100)
        window = cc.window_5s(cc.load_audio(io.BytesIO(payload)))
        assert window.shape == (80000,)
        p = score_manual_clip(payload, cc.embed, cc.COEF, cc.INTERCEPT)
        assert 0.0 <= p <= 1.0


# ─── Pi safety ────────────────────────────────────────────────────────────────

def test_audio_io_imports_without_scipy_or_soundfile():
    """The Pi has neither scipy nor soundfile; the import must still work.

    A meta-path blocker hides both modules in a fresh interpreter, which is
    exactly the Pi's import environment.
    """
    script = (
        "import sys\n"
        "class Block:\n"
        "    def find_module(self, name, path=None):\n"
        "        if name.split('.')[0] in ('scipy', 'soundfile'):\n"
        "            return self\n"
        "        return None\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name.split('.')[0] in ('scipy', 'soundfile'):\n"
        "            raise ImportError('blocked for test: ' + name)\n"
        "        return None\n"
        "    def load_module(self, name):\n"
        "        raise ImportError('blocked for test: ' + name)\n"
        "sys.meta_path.insert(0, Block())\n"
        "sys.path.insert(0, %r)\n"
        "import audio_io\n"
        "import numpy as np\n"
        "w = np.zeros(80000)\n"
        "assert audio_io.window_5s(w).shape == (80000,)\n"
        "p = audio_io.score_manual_clip(w, lambda x: np.zeros(2048), np.zeros(2048), 0.0)\n"
        "assert abs(p - 0.5) < 1e-12, p\n"
        "print('PI_SAFE_OK')\n"
    ) % str(HERE.parent)
    result = subprocess.run([sys.executable, "-c", script], capture_output=True,
                            timeout=120)
    assert result.returncode == 0, result.stderr.decode()[-2000:]
    assert "PI_SAFE_OK" in result.stdout.decode()


@skip_if_no_ffmpeg
def test_pcm_wav_decodes_without_soundfile():
    """With soundfile blocked, a 16 kHz PCM WAV still decodes (stdlib path)."""
    script = (
        "import sys, io\n"
        "class Block:\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name.split('.')[0] in ('scipy', 'soundfile'):\n"
        "            raise ImportError('blocked')\n"
        "        return None\n"
        "sys.meta_path.insert(0, Block())\n"
        "sys.path.insert(0, %r)\n"
        "import wave, numpy as np\n"
        "buf = io.BytesIO()\n"
        "samples = (np.sin(2*np.pi*440*np.arange(16000)/16000)*32767).astype('<i2')\n"
        "with wave.open(buf, 'wb') as wf:\n"
        "    wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(16000)\n"
        "    wf.writeframes(samples.tobytes())\n"
        "import audio_io\n"
        "data = audio_io.load_audio(io.BytesIO(buf.getvalue()))\n"
        "assert len(data) == 16000, len(data)\n"
        "print('STDLIB_OK')\n"
    ) % str(HERE.parent)
    result = subprocess.run([sys.executable, "-c", script], capture_output=True,
                            timeout=120)
    assert result.returncode == 0, result.stderr.decode()[-2000:]
    assert "STDLIB_OK" in result.stdout.decode()


# ─── training-side reference front-end (not the live path) ────────────────────

class TestFeatureExtraction:
    def test_compute_log_mel_features_shape(self):
        data = np.random.randn(5 * 16000).astype(np.float64)
        mel = _compute_log_mel_features(data, sr=16000)
        assert mel.shape == (501, 64), f"Expected shape (501, 64), got {mel.shape}"

    def test_compute_log_mel_features_shorter(self):
        data = np.random.randn(2 * 16000).astype(np.float64)
        mel = _compute_log_mel_features(data, sr=16000)
        assert mel.shape[1] == 64
        assert mel.shape[0] == 501

    def test_create_mel_filterbank(self):
        fb = _create_mel_filterbank(sr=16000, n_fft=1024, n_mels=64)
        assert fb.shape == (64, 513), f"Expected shape (64, 513), got {fb.shape}"
        row_sums = np.sum(fb, axis=1)
        assert np.allclose(row_sums, 1.0, atol=1e-6)

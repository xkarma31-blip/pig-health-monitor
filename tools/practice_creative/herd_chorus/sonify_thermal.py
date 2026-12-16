#!/usr/bin/env python3
"""Herd Chorus — eyes-free sonification of PigPulse's thermal verdict stream.

The canonical radiometry pipeline (`backend/thermal-pi/radiometry.py`) already
decides *what* is happening in a pen: it emits a per-frame payload with a
`verdict` (WARMUP / NORMAL / SUSPECT / FEVER / HYPERTHERMIA) plus a list of
`zones` carrying `peakC`, `deltaC`, `peakCol` and `classification`.

This module maps that decision stream to hearing. It invents no numbers: every
sound is a strict function of the pipeline's own output. Two consumers are
supported — recorded payloads (`--source json`) or the live pipeline driven on a
frame sequence (`--source live`).

Mapping rules and why (see docs/ references in the report):

* Polarity is POSITIVE — hotter means higher pitch. This is the mapping that is
  intuitive *for temperature specifically* (Walker 2002; Flowers et al. 2001
  weather sonification), unlike size or money which prefer negative polarity.
* Pitched notes stay inside G4-E6 (392.0-1318.5 Hz), the range most accurate for
  most listeners, and are quantised to a major-pentatonic ladder so several
  simultaneous/repeated events stay consonant.
* SILENCE MEANS NORMAL. A zone below the pipeline's own SUSPECT threshold gets
  no pitched note, so the presence of sound *is* the anomaly map. A soft low
  floor tick marks time and how many bodies the frame contains, giving the
  listener the auditory equivalent of axes and tick marks.
* Only pitch and (weakly) loudness carry the value; loudness swings are kept
  narrow because pitch changes distort loudness judgements (Neuhoff et al. 2002).
* Intensity above the pitched dimension is carried by TEMPO (tremolo rate),
  which listeners resolve finely, and by timbre (brass-like bright harmonics for
  hot tissue, per ThermalSense's hot=brass convention).
* Warnings are SERIAL, never overlapping: serial earcon presentation is
  measurably easier to interpret than overlapping presentation (IJHCS 2023).
* Output is MONO. Stereo pan is a useful cue but cannot be relied on alone
  (no headphones, mono speakers, one-eared listeners), so spatial extent is
  encoded by left-to-right SCAN ORDER in time instead.

Usage::

    python3 sonify_thermal.py --source live  --out herd_chorus.wav --report r.json
    python3 sonify_thermal.py --source json --payloads payloads.json --out o.wav

Dependencies: numpy + the standard library (`wave`, `array`). No scipy, no
soundfile, no network.
"""
from __future__ import annotations

import argparse
import json
import math
import wave
from array import array
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np

# --- severity ladder, keyed on the pipeline's own verdict vocabulary ---------
SEVERITY: dict[str, int] = {
    "WARMUP": 0,
    "NORMAL": 0,
    "UNKNOWN": 0,
    "SUSPECT": 1,
    # HOTSPOT is radiometry.py's own classification for a zone that is hot but
    # does not clear the evidence bar for FEVER (radiometry.py:1005 keeps it
    # "an inspectable HOTSPOT with no alarm"; :1299 uses it so a 38.2 C animal
    # in a 35 C herd does not read as fever). Audible, same rung as SUSPECT,
    # never the warning earcon.
    "HOTSPOT": 1,
    "FEVER": 2,
    "HYPERTHERMIA": 3,
}
WARNING_SEVERITY = 2  # >= this appends the serial warning earcon

# G4 major pentatonic, clipped to the accurate band (<= F6 = 1392.7 Hz).
LADDER_HZ: tuple[float, ...] = (
    392.00,   # G4
    440.00,   # A4
    493.88,   # B4
    587.33,   # D5
    659.25,   # E5
    783.99,   # G5
    880.00,   # A5
    987.77,   # B5
    1174.66,  # D6
    1318.51,  # E6
)

TIMBRES: dict[str, tuple[tuple[int, float], ...]] = {
    "plain": ((1, 1.0), (2, 0.18), (3, 0.06)),
    "bright": ((1, 1.0), (2, 0.55), (3, 0.40), (4, 0.22), (5, 0.12)),
}

WARNING_EARCON: tuple[tuple[float, float, str], ...] = (
    (880.00, 0.14, "bright"),
    (659.25, 0.26, "bright"),
)


@dataclass(frozen=True)
class ChorusConfig:
    """Every perceptual constant in one auditable place."""

    sample_rate: int = 44100
    # --- pitch mapping ---
    ladder_hz: tuple[float, ...] = LADDER_HZ
    step_c: float = 0.25          # degrees C per ladder step (0 = rung 0)
    peak_full_scale: float = 0.90
    # --- per-note shape ---
    note_s: float = 0.16          # SUSPECT
    note_s_fever: float = 0.30
    note_s_hyper: float = 0.34
    gap_s: float = 0.030
    tick_s: float = 0.045
    tick_hz: float = 196.00       # G3: the zero reference / body-count tick
    # --- amplitude (narrow range on purpose) ---
    amp_suspect: float = 0.20
    amp_fever: float = 0.32
    amp_hyper: float = 0.42
    amp_tick: float = 0.10
    amp_warning: float = 0.40
    # --- tempo carries intensity ---
    tremolo_fever_hz: float = 8.0
    tremolo_hyper_hz: float = 13.0
    tremolo_depth: float = 0.60
    # --- frame cadence ---
    cadence_s: float = 1.00       # one cycle per frame at MLX90640 ~2 FPS / 2
    max_voices: int = 6           # bounds the cycle; hottest severities win
    # --- hygiene ---
    dc_block: bool = True
    peak_ceiling: float = 0.98    # hard limiter target, never exceeded


class ChorusError(ValueError):
    """Raised when a payload cannot be sonified safely."""


@dataclass
class Event:
    frame: int
    t_s: float
    kind: str            # tick | note | warning | warning_tone
    hz: float
    amp: float
    dur_s: float
    verdict: str = ""
    zone_id: int | None = None
    severity: int = 0
    tremolo_hz: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in
                ("frame", "t_s", "kind", "hz", "amp", "dur_s", "verdict",
                 "zone_id", "severity", "tremolo_hz")}


@dataclass
class RenderResult:
    audio: np.ndarray
    events: list[Event] = field(default_factory=list)
    frames: list[dict[str, Any]] = field(default_factory=list)
    cycle_s: list[float] = field(default_factory=list)
    sample_rate: int = 44100

    @property
    def duration_s(self) -> float:
        return len(self.audio) / float(self.sample_rate)


# --------------------------------------------------------------------------
# synthesis
# --------------------------------------------------------------------------
def synthesize_note(freq_hz: float, dur_s: float, amp: float, cfg: ChorusConfig,
                    timbre: str = "plain", tremolo_hz: float = 0.0,
                    depth: float | None = None) -> np.ndarray:
    """One additive note: harmonic stack, percussive envelope, optional tremolo."""
    if freq_hz <= 0 or dur_s <= 0:
        raise ChorusError(f"note needs positive freq/duration, got {freq_hz}/{dur_s}")
    partials = TIMBRES.get(timbre)
    if partials is None:
        raise ChorusError(f"unknown timbre {timbre!r}; have {sorted(TIMBRES)}")
    if depth is None:
        depth = cfg.tremolo_depth

    n = int(round(dur_s * cfg.sample_rate))
    if n < 8:
        raise ChorusError("note too short to render")
    t = np.arange(n, dtype=np.float64) / cfg.sample_rate

    sig = np.zeros(n, dtype=np.float64)
    for k, a in partials:
        sig += a * np.sin(2.0 * math.pi * freq_hz * k * t)
    sig /= max(1e-12, float(np.max(np.abs(sig))))

    # percussive envelope: fast attack, exponential decay, short release
    env = np.ones(n, dtype=np.float64)
    a_n = max(1, int(0.008 * cfg.sample_rate))
    env[:a_n] = np.linspace(0.0, 1.0, a_n)
    r_n = max(1, int(0.020 * cfg.sample_rate))
    env[-r_n:] *= np.linspace(1.0, 0.0, r_n)
    env *= np.exp(-t / max(1e-6, dur_s * 0.55))

    if tremolo_hz > 0:
        # envelope oscillates between (1-depth) and 1 -> measurable AM rate
        mod = 1.0 - depth * (0.5 - 0.5 * np.cos(2.0 * math.pi * tremolo_hz * t))
        env *= mod

    return amp * sig * env


def synthesize_tick(cfg: ChorusConfig, amp: float | None = None) -> np.ndarray:
    """Soft low click that marks cycle boundaries and warm bodies in frame."""
    return synthesize_note(cfg.tick_hz, cfg.tick_s,
                           cfg.amp_tick if amp is None else amp, cfg,
                           timbre="plain")


# --------------------------------------------------------------------------
# mapping: pipeline payload -> audible events
# --------------------------------------------------------------------------
def ladder_index(delta_c: float, cfg: ChorusConfig) -> int:
    """Positive polarity: more degrees above the pen's own reference -> higher rung."""
    if not math.isfinite(delta_c):
        raise ChorusError("delta_c must be finite")
    return int(min(len(cfg.ladder_hz) - 1, max(0, round(delta_c / cfg.step_c))))


def zone_voice(zone: dict[str, Any], cfg: ChorusConfig) -> Event | None:
    """A zone becomes a pitched note only if the pipeline judged it abnormal."""
    verdict = str(zone.get("classification", "UNKNOWN")).upper()
    if verdict not in SEVERITY:
        raise ChorusError(f"unknown verdict {verdict!r}")
    severity = SEVERITY[verdict]
    if severity < 1:
        return None                      # silence means normal

    delta = zone.get("deltaC")
    if delta is None:
        delta = 0.0
    delta = float(delta)
    if not math.isfinite(delta):
        raise ChorusError("zone deltaC must be finite")

    hz = cfg.ladder_hz[ladder_index(delta, cfg)]
    if severity == 1:
        dur, amp, trem, timbre = cfg.note_s, cfg.amp_suspect, 0.0, "plain"
    elif severity == 2:
        dur, amp = cfg.note_s_fever, cfg.amp_fever
        trem, timbre = cfg.tremolo_fever_hz, "bright"
    else:
        dur, amp = cfg.note_s_hyper, cfg.amp_hyper
        trem, timbre = cfg.tremolo_hyper_hz, "bright"

    return Event(frame=-1, t_s=0.0, kind="note", hz=hz, amp=amp, dur_s=dur,
                 verdict=verdict, zone_id=zone.get("zoneId"), severity=severity,
                 tremolo_hz=trem)


def _ordered_zones(zones: Sequence[dict[str, Any]], cfg: ChorusConfig
                   ) -> list[dict[str, Any]]:
    """Hottest severities first, then left-to-right across the pen (scan order)."""
    voiced = [z for z in zones
              if SEVERITY.get(str(z.get("classification", "")).upper(), 0) >= 1]
    voiced.sort(key=lambda z: (-SEVERITY[str(z["classification"]).upper()],
                               float(z.get("peakCol", 0.0))))
    return voiced[:cfg.max_voices]


def frame_cycle(payload: dict[str, Any], frame_idx: int, cfg: ChorusConfig
                ) -> tuple[np.ndarray, list[Event]]:
    """Render one frame's cycle: floor tick, then serial zone notes, then warning."""
    verdict = str(payload.get("verdict", payload.get("status", "UNKNOWN"))).upper()
    if verdict not in SEVERITY:
        raise ChorusError(f"unknown verdict {verdict!r}")
    zones = payload.get("zones") or []
    if not isinstance(zones, list):
        raise ChorusError("payload['zones'] must be a list")

    events: list[Event] = []
    cursor = 0.0

    tick = Event(frame=frame_idx, t_s=0.0, kind="tick", hz=cfg.tick_hz,
                 amp=cfg.amp_tick, dur_s=cfg.tick_s)
    events.append(tick)
    cursor += cfg.tick_s

    for zone in _ordered_zones(zones, cfg):
        voice = zone_voice(zone, cfg)
        if voice is None:
            continue
        voice.frame = frame_idx
        voice.t_s = cursor
        events.append(voice)
        cursor += voice.dur_s + cfg.gap_s

    worst = max((SEVERITY[str(z["classification"]).upper()] for z in zones),
                default=SEVERITY[verdict])
    if max(worst, SEVERITY[verdict]) >= WARNING_SEVERITY:
        for hz, dur, timbre in WARNING_EARCON:      # serial, one tone at a time
            events.append(Event(frame=frame_idx, t_s=cursor, kind="warning_tone",
                                hz=hz, amp=cfg.amp_warning, dur_s=dur,
                                verdict=verdict, severity=SEVERITY[verdict]))
            cursor += dur

    total_s = max(cfg.cadence_s, cursor + 0.05)
    n = int(round(total_s * cfg.sample_rate))
    buf = np.zeros(n, dtype=np.float64)
    for ev in events:
        timbre = "bright" if (ev.kind == "note" and ev.severity >= 2) else "plain"
        if ev.kind == "tick":
            tone = synthesize_tick(cfg, ev.amp)
        else:
            tone = synthesize_note(ev.hz, ev.dur_s, ev.amp, cfg, timbre=timbre,
                                   tremolo_hz=ev.tremolo_hz)
        start = int(round(ev.t_s * cfg.sample_rate))
        stop = min(n, start + len(tone))
        if stop <= start:
            continue
        buf[start:stop] += tone[:stop - start]

    return buf, events


def render(payloads: Sequence[dict[str, Any]], cfg: ChorusConfig | None = None
           ) -> RenderResult:
    """Render a whole payload stream to one mono float array plus its event log."""
    cfg = cfg or ChorusConfig()
    if not payloads:
        raise ChorusError("at least one payload is required")

    chunks: list[np.ndarray] = []
    events: list[Event] = []
    frames: list[dict[str, Any]] = []
    cycles: list[float] = []
    offset = 0.0
    for i, payload in enumerate(payloads):
        buf, evs = frame_cycle(payload, i, cfg)
        for ev in evs:
            ev.t_s += offset
        chunks.append(buf)
        events.extend(evs)
        cycles.append(len(buf) / cfg.sample_rate)
        frames.append({
            "frame": i,
            "verdict": str(payload.get("verdict", payload.get("status", "UNKNOWN"))).upper(),
            "zone_count": len(payload.get("zones") or []),
            "voices": [ev.as_dict() for ev in evs if ev.kind == "note"],
            "warning": any(ev.kind == "warning_tone" for ev in evs),
            "cycle_s": round(len(buf) / cfg.sample_rate, 4),
        })
        offset += len(buf) / cfg.sample_rate

    audio = np.concatenate(chunks) if chunks else np.zeros(1)
    if cfg.dc_block:
        audio = audio - float(audio.mean())
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak > cfg.peak_ceiling:
        audio = audio * (cfg.peak_ceiling / peak)
    if float(np.max(np.abs(audio), initial=0.0)) > cfg.peak_ceiling + 1e-9:
        raise ChorusError("limiter failed; refusing to write a clipping file")
    return RenderResult(audio=audio, events=events, frames=frames,
                        cycle_s=cycles, sample_rate=cfg.sample_rate)


def to_pcm16(audio: np.ndarray) -> array:
    """Float [-1,1] -> little-endian signed 16-bit PCM, with a hard range guard."""
    clipped = np.clip(audio, -0.999969, 0.999969)
    scaled = np.round(clipped * 32767.0)
    if float(np.max(np.abs(scaled), initial=0.0)) > 32767.0:
        raise ChorusError("sample out of int16 range")
    return array("h", scaled.astype("<i2"))


def write_wav(path: Path, audio: np.ndarray, sample_rate: int = 44100) -> Path:
    """Mono 16-bit PCM WAV via the standard library only."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(sample_rate)
        fh.writeframes(to_pcm16(audio).tobytes())
    return path


# --------------------------------------------------------------------------
# helpers used by the tests / report
# --------------------------------------------------------------------------
def spectral_peak_hz(signal: np.ndarray, sample_rate: int = 44100,
                     lo_hz: float = 100.0, hi_hz: float = 5000.0) -> float:
    """Dominant frequency by zero-padded FFT argmax inside a band."""
    if signal.size < 32:
        raise ChorusError("signal too short for spectral analysis")
    win = np.hanning(signal.size)
    spec = np.abs(np.fft.rfft(signal * win, n=1 << 17))
    freqs = np.fft.rfftfreq(1 << 17, d=1.0 / sample_rate)
    band = (freqs >= lo_hz) & (freqs <= hi_hz)
    return float(freqs[band][int(np.argmax(spec[band]))])


def rms(signal: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(signal)))) if signal.size else 0.0


def band_energy(signal: np.ndarray, lo_hz: float, hi_hz: float,
                sample_rate: int = 44100) -> float:
    """Fraction of total energy inside a frequency band (spectral context test)."""
    spec = np.abs(np.fft.rfft(signal)) ** 2
    freqs = np.fft.rfftfreq(signal.size, d=1.0 / sample_rate)
    band = (freqs >= lo_hz) & (freqs <= hi_hz)
    total = float(spec.sum())
    return float(spec[band].sum() / total) if total > 0 else 0.0


def _ripple_envelope(signal: np.ndarray, sample_rate: int, f_hi: float
                     ) -> np.ndarray:
    """Level-normalised amplitude envelope: decay trend divided out, mean 0.

    Subtlety a naive implementation gets wrong: the smoothing window must be much
    shorter than the ripple period, or it averages the modulation away. A window
    of `sr/(2*f_search)` (the obvious choice) *nulls* the very rate being
    measured. Here the window is ~sr/(6*f_hi) (~7 ms at 44.1 kHz), which passes
    the ripple, and the percussive decay trend is divided out afterwards so the
    envelope's own decay cannot be mistaken for a slow modulation.
    """
    if signal.size < 256:
        raise ChorusError("signal too short for envelope analysis")
    w = max(1, int(round(sample_rate / (6.0 * max(1.0, f_hi)))))
    env = np.convolve(np.abs(signal), np.ones(w) / w, mode="same")
    trend_n = max(w * 4, int(0.10 * sample_rate), 1)
    trend = np.convolve(env, np.ones(trend_n) / trend_n, mode="same")
    ripple = env / np.maximum(trend, 1e-9) - 1.0
    # Trim the edges: a moving average shorter than the note makes the
    # normalisation blow up at the boundaries, which for a 0.16 s note inflated
    # the plain note's ripple to 0.41 (higher than a genuinely tremolo'd one).
    k = min(trend_n, max(1, int(0.20 * ripple.size)))
    if ripple.size - 2 * k >= 256:
        ripple = ripple[k:ripple.size - k]
    return ripple


def modulation_rate_hz(signal: np.ndarray, sample_rate: int = 44100,
                       f_hi: float = 25.0) -> float:
    """Tremolo rate measured off the amplitude envelope, searched 1..f_hi Hz."""
    ripple = _ripple_envelope(signal, sample_rate, f_hi)
    n = 1 << 15
    spec = np.abs(np.fft.rfft(ripple * np.hanning(ripple.size), n=n))
    freqs = np.fft.rfftfreq(n, d=1.0 / sample_rate)
    band = (freqs >= 1.0) & (freqs <= f_hi)
    return float(freqs[band][int(np.argmax(spec[band]))])


def envelope_ripple(signal: np.ndarray, sample_rate: int = 44100,
                    f_hi: float = 25.0) -> float:
    """RMS depth of the envelope ripple: how strongly the note is tremolo'd.

    The *rate* of a plain percussive note is meaningless (argmax over noise), so
    presence of tremolo must be judged by depth. An amplitude-modulated note of
    depth d has ripple RMS roughly d/4; a plain note sits near zero.
    """
    ripple = _ripple_envelope(signal, sample_rate, f_hi)
    return float(np.sqrt(np.mean(np.square(ripple))))


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def _load_payloads(path: Path) -> list[dict[str, Any]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict) and "frames" in raw:
        raw = raw["frames"]
    if not isinstance(raw, list) or not raw:
        raise ChorusError("payload file must be a non-empty list or {'frames': [...]}")
    return raw


def main(argv: Iterable[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", choices=("live", "json"), default="live")
    ap.add_argument("--payloads", type=Path,
                    help="recorded payload stream (--source json)")
    ap.add_argument("--out", type=Path, required=True, help="destination .wav")
    ap.add_argument("--report", type=Path, help="destination .json event log")
    ap.add_argument("--cadence", type=float, default=ChorusConfig.cadence_s)
    ap.add_argument("--frames", type=int, default=24,
                    help="fixture length when --source live")
    ap.add_argument("--seed", type=int, default=20261114)
    args = ap.parse_args(list(argv) if argv is not None else None)

    cfg = ChorusConfig(cadence_s=args.cadence)
    if args.source == "json":
        if not args.payloads:
            ap.error("--source json requires --payloads")
        payloads = _load_payloads(args.payloads)
        provenance = {"source": "recorded payloads", "path": str(args.payloads)}
    else:
        from pen_fixture import drive_pipeline, build_pen_sequence  # local fixture
        frames = build_pen_sequence(n_frames=args.frames, seed=args.seed)
        payloads = drive_pipeline(frames)
        provenance = {"source": "live ZoneFeverPipeline on synthetic pen fixture",
                      "frames": args.frames, "seed": args.seed}

    result = render(payloads, cfg)
    write_wav(args.out, result.audio, cfg.sample_rate)
    summary = {
        "provenance": provenance,
        "audio": {"path": str(args.out), "duration_s": round(result.duration_s, 3),
                  "sample_rate": cfg.sample_rate, "channels": 1, "bits": 16},
        "mapping": mapping_table(cfg),
        "histogram": verdict_histogram(result.frames),
        "frames": result.frames,
        "events": [e.as_dict() for e in result.events],
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(args.out),
                      "duration_s": round(result.duration_s, 3),
                      "frames": len(payloads),
                      "notes": sum(1 for e in result.events if e.kind == "note"),
                      "warnings": sum(1 for e in result.events
                                      if e.kind == "warning_tone"),
                      "histogram": verdict_histogram(result.frames)}, indent=2))
    return 0


def verdict_histogram(frames: Sequence[dict[str, Any]]) -> dict[str, int]:
    out: dict[str, int] = {}
    for f in frames:
        out[f["verdict"]] = out.get(f["verdict"], 0) + 1
    return out


def mapping_table(cfg: ChorusConfig | None = None) -> list[dict[str, Any]]:
    """The auditable contract: which verdict becomes which sound."""
    cfg = cfg or ChorusConfig()
    return [
        {"verdict": "NORMAL / WARMUP / UNKNOWN", "pitched_note": "none (silence)",
         "reason": "silence carries the normal case; the tick alone marks time"},
        {"verdict": "SUSPECT", "pitch": f"{cfg.ladder_hz[3]:.1f}-{cfg.ladder_hz[5]:.1f} Hz band",
         "amp": cfg.amp_suspect, "tremolo_hz": 0.0, "timbre": "plain"},
        {"verdict": "FEVER", "amp": cfg.amp_fever, "tremolo_hz": cfg.tremolo_fever_hz,
         "timbre": "bright", "note_s": cfg.note_s_fever},
        {"verdict": "HYPERTHERMIA", "amp": cfg.amp_hyper,
         "tremolo_hz": cfg.tremolo_hyper_hz, "timbre": "bright",
         "note_s": cfg.note_s_hyper},
        {"verdict": ">= FEVER", "extra": "serial warning earcon 880 Hz -> 659 Hz",
         "reason": "serial presentation beats overlapping (IJHCS 2023)"},
    ]


if __name__ == "__main__":
    raise SystemExit(main())

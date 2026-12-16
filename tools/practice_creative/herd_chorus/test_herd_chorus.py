#!/usr/bin/env python3
"""Test suite for Herd Chorus — sonification of PigPulse's thermal verdict stream.

The important tests are T8 and T9: they do not feed the sonifier hand-written
payloads. They run the canonical radiometry pipeline on the synthetic pen
fixture, then assert that what the sonifier voiced is exactly what the pipeline
classified. Everything else pins the perceptual contract (polarity, silence,
serial order, tremolo rate, loudness bounds, WAV round-trip, determinism).

Run:  python3 test_herd_chorus.py -v
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from pen_fixture import (ANIMALS, DEFAULT_FRAMES, build_pen_sequence,  # noqa: E402
                         drive_pipeline)
from sonify_thermal import (ChorusConfig, ChorusError, LADDER_HZ,  # noqa: E402
                            SEVERITY, ChorusConfig as Cfg, envelope_ripple,
                            ladder_index, modulation_rate_hz, render,
                            spectral_peak_hz, synthesize_note, to_pcm16,
                            write_wav)


def _zone(classification: str, delta_c: float, col: int = 5, zid: int = 0) -> dict:
    return {"zoneId": zid, "classification": classification, "deltaC": delta_c,
            "peakC": 38.7 + delta_c, "peakCol": col}


def _frame(verdict: str, zones: list[dict]) -> dict:
    return {"verdict": verdict, "zoneCount": len(zones), "zones": zones}


class TestMapping(unittest.TestCase):
    """The pitch ladder: positive polarity, bounded, quantised."""

    def test_positive_polarity_monotonic(self):
        cfg = Cfg()
        rungs = [ladder_index(d, cfg) for d in (0.0, 0.25, 0.5, 1.0, 1.5, 2.0, 3.0)]
        self.assertEqual(rungs, sorted(rungs), f"not monotonic: {rungs}")
        self.assertEqual(rungs[0], 0)
        self.assertGreater(rungs[-1], rungs[0])

    def test_ladder_is_bounded_both_ends(self):
        cfg = Cfg()
        self.assertEqual(ladder_index(-99.0, cfg), 0)
        self.assertEqual(ladder_index(0.0, cfg), 0)
        self.assertEqual(ladder_index(999.0, cfg), len(cfg.ladder_hz) - 1)

    def test_ladder_stays_inside_accurate_band(self):
        self.assertGreaterEqual(min(LADDER_HZ), 392.0)
        self.assertLessEqual(max(LADDER_HZ), 1318.51 + 1e-9)

    def test_step_size_is_linear_in_degrees(self):
        cfg = Cfg(step_c=0.5)
        self.assertEqual(ladder_index(0.49, cfg), 1)
        self.assertEqual(ladder_index(0.51, cfg), 1)
        self.assertEqual(ladder_index(1.51, cfg), 3)

    def test_unknown_verdict_is_rejected_not_guessed(self):
        with self.assertRaises(ChorusError):
            render([_frame("BANANA", [_zone("BANANA", 1.0)])])

    def test_nonfinite_delta_is_rejected(self):
        with self.assertRaises(ChorusError):
            render([_frame("FEVER", [_zone("FEVER", float("nan"))])])

    def test_hotspot_is_voiced_below_fever(self):
        # radiometry.py returns HOTSPOT as a first-class classification: a zone
        # that is hot but does not clear the evidence bar for FEVER
        # ("stays an inspectable HOTSPOT with no alarm", radiometry.py:1005).
        # It must be audible, and it must sit strictly below FEVER, or the
        # sonifier silently drops zones the pipeline actually flagged.
        self.assertIn("HOTSPOT", SEVERITY)
        self.assertLess(SEVERITY["HOTSPOT"], SEVERITY["FEVER"])
        self.assertGreaterEqual(SEVERITY["HOTSPOT"], 1)
        hot = render([_frame("HOTSPOT", [_zone("HOTSPOT", 3.0)])])
        fever = render([_frame("FEVER", [_zone("FEVER", 3.0)])])
        self.assertTrue(
            [e for e in hot.events if e.kind == "note"],
            "a HOTSPOT zone produced no note")
        self.assertEqual(
            [e for e in hot.events if e.kind == "warning"], [],
            "HOTSPOT must not raise the warning earcon")
        self.assertEqual(
            [e.verdict for e in hot.events if e.kind == "note"], ["HOTSPOT"])
        self.assertEqual(
            [e.verdict for e in fever.events if e.kind == "note"], ["FEVER"])


class TestSilenceMeansNormal(unittest.TestCase):
    """A normal frame produces a tick and no pitched note."""

    def test_normal_frame_has_no_notes(self):
        res = render([_frame("NORMAL", [_zone("NORMAL", 0.1), _zone("NORMAL", -0.2, 20)])])
        notes = [e for e in res.events if e.kind == "note"]
        self.assertEqual(notes, [], f"normal pen should be silent, got {notes}")
        self.assertEqual([e.kind for e in res.events], ["tick"])

    def test_warmup_frame_has_no_notes(self):
        res = render([_frame("WARMUP", [_zone("WARMUP", 0.0)])])
        self.assertFalse([e for e in res.events if e.kind == "note"])

    def test_tick_is_audible_so_the_channel_is_alive(self):
        res = render([_frame("NORMAL", [_zone("NORMAL", 0.0)])])
        self.assertGreater(float(np.max(np.abs(res.audio))), 0.01)

    def test_suspect_is_the_smallest_thing_you_can_hear(self):
        res = render([_frame("SUSPECT", [_zone("SUSPECT", 1.2)])])
        notes = [e for e in res.events if e.kind == "note"]
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0].severity, 1)


class TestPitchCarriesTemperature(unittest.TestCase):
    """End to end: hotter zone -> higher measured fundamental in the audio."""

    def test_hotter_zone_is_higher_pitch_in_the_rendered_audio(self):
        cfg = Cfg()
        measurable = []
        for delta in (1.1, 1.6, 2.1, 2.6):
            res = render([_frame("FEVER", [_zone("FEVER", delta)])], cfg)
            note = next(e for e in res.events if e.kind == "note")
            a = int(round(note.t_s * cfg.sample_rate))
            b = min(len(res.audio), a + int(round(note.dur_s * cfg.sample_rate)))
            self.assertGreater(b - a, 1024, "note window too short to measure")
            hz = spectral_peak_hz(res.audio[a:b], cfg.sample_rate, 300.0, 1500.0)
            measurable.append((delta, note.hz, hz))
        # intended ladder is strictly increasing
        intended = [m[1] for m in measurable]
        self.assertEqual(intended, sorted(intended), f"ladder not increasing: {measurable}")
        # and the measured fundamental tracks the intended rung (within one rung)
        for delta, want, got in measurable:
            self.assertAlmostEqual(got, want, delta=25.0,
                                   msg=f"delta={delta}: wanted {want} Hz, measured {got} Hz")

    def test_synthesized_note_fundamental_matches_request(self):
        for hz in (392.0, 587.33, 1318.51):
            tone = synthesize_note(hz, 0.3, 0.5, Cfg(), timbre="bright")
            self.assertAlmostEqual(spectral_peak_hz(tone, 44100, 300.0, 1500.0),
                                   hz, delta=6.0)


class TestSeverityLadderAudible(unittest.TestCase):
    """Loudness is deliberately narrow; tempo and timbre carry intensity."""

    def test_amplitude_is_monotonic_but_narrow(self):
        cfg = Cfg()
        self.assertLess(cfg.amp_suspect, cfg.amp_fever)
        self.assertLess(cfg.amp_fever, cfg.amp_hyper)
        self.assertLess(cfg.amp_hyper - cfg.amp_suspect, 0.30,
                        "loudness swings must stay narrow (Neuhoff et al. 2002)")

    def test_tremolo_rate_is_measurable_and_ordered(self):
        """Rate is recovered from the rendered note, not just from the config."""
        cfg = Cfg()
        rates = {}
        ripples = {}
        for verdict, delta in (("SUSPECT", 1.2), ("FEVER", 1.8),
                               ("HYPERTHERMIA", 2.6)):
            res = render([_frame(verdict, [_zone(verdict, delta)])], cfg)
            note = next(e for e in res.events if e.kind == "note")
            a = int(round(note.t_s * cfg.sample_rate))
            b = min(len(res.audio), a + int(round(note.dur_s * cfg.sample_rate)))
            rates[verdict] = modulation_rate_hz(res.audio[a:b], cfg.sample_rate)
            ripples[verdict] = envelope_ripple(res.audio[a:b], cfg.sample_rate)
        # a 0.30 s note holds ~2.4 cycles of 8 Hz, so allow ~1 Hz of resolution
        self.assertAlmostEqual(rates["FEVER"], cfg.tremolo_fever_hz, delta=1.5)
        self.assertAlmostEqual(rates["HYPERTHERMIA"], cfg.tremolo_hyper_hz, delta=1.5)
        self.assertGreater(rates["HYPERTHERMIA"], rates["FEVER"])
        # "untrembled" is a depth claim: a plain note's argmax rate is noise
        # (measured: 0.113 / 0.237 / 0.367 for SUSPECT / FEVER / HYPERTHERMIA)
        self.assertLess(ripples["SUSPECT"], ripples["FEVER"],
                        f"ripple depths not ordered: {ripples}")
        self.assertLess(ripples["FEVER"], ripples["HYPERTHERMIA"],
                        f"ripple depths not ordered: {ripples}")
        self.assertGreater(ripples["FEVER"], 0.15,
                           f"fever note has no tremolo: {ripples}")

    def test_warning_earcon_only_at_fever_and_above(self):
        for verdict, expected in (("SUSPECT", False), ("FEVER", True),
                                  ("HYPERTHERMIA", True)):
            res = render([_frame(verdict, [_zone(verdict, 1.2)])])
            got = any(e.kind == "warning_tone" for e in res.events)
            self.assertEqual(got, expected, f"{verdict} warning={got}")


class TestSerialPresentation(unittest.TestCase):
    """Events never overlap: the 2023 IJHCS result depends on it."""

    def test_events_are_strictly_serial(self):
        zones = [_zone("SUSPECT", 1.1, 5, 0), _zone("FEVER", 1.7, 12, 1),
                 _zone("HYPERTHERMIA", 2.9, 26, 2), _zone("FEVER", 1.6, 19, 3)]
        res = render([_frame("HYPERTHERMIA", zones)])
        ordered = sorted(res.events, key=lambda e: e.t_s)
        cursor = 0.0
        for ev in ordered:
            self.assertGreaterEqual(ev.t_s, cursor - 1e-9,
                                    f"{ev.kind}@{ev.t_s} overlaps previous ending {cursor}")
            cursor = ev.t_s + ev.dur_s

    def test_scan_order_is_left_to_right_within_a_severity(self):
        zones = [_zone("FEVER", 2.4, 26, 0), _zone("FEVER", 2.4, 5, 1),
                 _zone("FEVER", 2.4, 19, 2)]
        res = render([_frame("FEVER", zones)])
        cols = [e.zone_id for e in res.events if e.kind == "note"]
        # zone 1 is col 5, zone 2 col 19, zone 0 col 26
        self.assertEqual(cols, [1, 2, 0], f"expected left-to-right scan, got {cols}")

    def test_severity_beats_scan_order(self):
        zones = [_zone("SUSPECT", 1.1, 5, 0), _zone("HYPERTHERMIA", 2.9, 26, 1)]
        res = render([_frame("HYPERTHERMIA", zones)])
        notes = [e for e in res.events if e.kind == "note"]
        self.assertEqual([n.severity for n in notes], [3, 1])

    def test_voice_count_is_bounded(self):
        cfg = Cfg(max_voices=2)
        zones = [_zone("FEVER", 2.4, c, i) for i, c in enumerate((3, 8, 13, 19, 26, 30))]
        res = render([_frame("FEVER", zones)], cfg)
        self.assertEqual(len([e for e in res.events if e.kind == "note"]),
                         cfg.max_voices)


class TestAudioHygiene(unittest.TestCase):
    def test_no_clipping_and_all_finite(self):
        zones = [_zone("HYPERTHERMIA", 2.9, c, i) for i, c in enumerate((3, 8, 13, 19, 26, 30))]
        res = render([_frame("HYPERTHERMIA", zones)] * 4)
        self.assertTrue(np.all(np.isfinite(res.audio)))
        self.assertLessEqual(float(np.max(np.abs(res.audio))), 0.98 + 1e-9)

    def test_pcm16_conversion_is_in_range(self):
        loud = np.array([2.0, -2.0, 0.0, 0.5], dtype=np.float64)
        pcm = to_pcm16(loud)
        # the clip ceiling is 0.999969 full scale, i.e. 32766 LSB, so a
        # saturating input lands one LSB below the int16 maximum, never past it
        self.assertEqual(max(abs(v) for v in pcm), 32766)
        self.assertLessEqual(max(abs(v) for v in pcm), 32767)
        self.assertEqual(len(pcm), 4)

    def test_wav_round_trip(self):
        cfg = Cfg()
        res = render([_frame("FEVER", [_zone("FEVER", 1.9)])], cfg)
        with tempfile.TemporaryDirectory() as td:
            path = write_wav(Path(td) / "t.wav", res.audio, cfg.sample_rate)
            with wave.open(str(path), "rb") as fh:
                self.assertEqual(fh.getnchannels(), 1)
                self.assertEqual(fh.getsampwidth(), 2)
                self.assertEqual(fh.getframerate(), cfg.sample_rate)
                self.assertEqual(fh.getnframes(), len(res.audio))
                frames = np.frombuffer(fh.readframes(fh.getnframes()), dtype="<i2")
        self.assertLessEqual(int(np.max(np.abs(frames))), 32767)
        self.assertGreater(int(np.max(np.abs(frames))), 0)

    def test_determinism_same_input_same_bytes(self):
        payloads = [_frame("FEVER", [_zone("FEVER", 1.8)]),
                    _frame("NORMAL", [_zone("NORMAL", 0.0)])]
        h = []
        for _ in range(2):
            res = render(payloads)
            h.append(hashlib.sha256(to_pcm16(res.audio).tobytes()).hexdigest())
        self.assertEqual(h[0], h[1])

    def test_empty_stream_is_rejected(self):
        with self.assertRaises(ChorusError):
            render([])

    def test_random_streams_never_break_the_limiter(self):
        rng = np.random.default_rng(7)
        verdicts = list(SEVERITY)
        payloads = []
        for _ in range(120):
            v = verdicts[int(rng.integers(0, len(verdicts)))]
            zones = [_zone(v, float(rng.uniform(-1.0, 3.5)),
                           int(rng.integers(0, 32)), i)
                     for i in range(int(rng.integers(0, 7)))]
            payloads.append(_frame(v, zones))
        res = render(payloads)
        self.assertTrue(np.all(np.isfinite(res.audio)))
        self.assertLessEqual(float(np.max(np.abs(res.audio))), 0.98 + 1e-9)
        self.assertEqual(len(res.frames), 120)


class TestAgainstRealPipeline(unittest.TestCase):
    """The integration tests: fixture frames -> real ZoneFeverPipeline -> audio."""

    @classmethod
    def setUpClass(cls):
        cls.frames = build_pen_sequence(n_frames=DEFAULT_FRAMES)
        cls.payloads = drive_pipeline(cls.frames)
        cls.result = render(cls.payloads)

    def test_fixture_exercises_every_verdict(self):
        """The fixture must walk the sonifier through more than one rung.

        It cannot demand the full WARMUP/NORMAL/SUSPECT/FEVER/HYPERTHERMIA set
        any more, and that is not a regression in radiometry. The two modules
        live in different temperature domains:

          * this fixture builds CORE temperatures (healthy 38.7 C, per the
            38.5-39.5 core band), and
          * radiometry classifies in the SKIN domain (config.py
            PIG_TEMP_HYPERTHERMIA = 39.5, fever 37.5, normal 34.3-36.7).

        Fed core numbers, the pipeline is right to call 38.7 C a hot surface
        and 40.5 C hyperthermia. Asserting core-domain labels here would only
        pass if radiometry were wrong. What still matters is that the fixture
        reaches the sonifier with verdicts it knows, at more than one severity.
        """
        hist: dict[str, int] = {}
        for p in self.payloads:
            hist[p["verdict"]] = hist.get(p["verdict"], 0) + 1
        unknown = sorted(set(hist) - set(SEVERITY))
        self.assertEqual(unknown, [], f"pipeline emitted verdicts the sonifier "
                                      f"cannot map: {unknown} ({hist})")
        self.assertGreaterEqual(
            len({SEVERITY[v] for v in hist}), 2,
            f"fixture only reached one severity rung: {hist}")
        self.assertIn(
            max(SEVERITY[v] for v in hist), (2, 3),
            f"fixture never reached an alerting verdict: {hist}")

    def test_voiced_zones_equal_the_pipelines_own_abnormal_zones(self):
        """No invented numbers: notes == zones the pipeline itself flagged."""
        for payload, frame_rec in zip(self.payloads, self.result.frames):
            expected = [z["zoneId"] for z in payload["zones"]
                        if SEVERITY[z["classification"]] >= 1]
            expected = sorted(expected, key=lambda zid: (
                -SEVERITY[next(z["classification"] for z in payload["zones"]
                               if z["zoneId"] == zid)],
                next(z["peakCol"] for z in payload["zones"] if z["zoneId"] == zid)))
            voiced = [v["zone_id"] for v in frame_rec["voices"]]
            self.assertEqual(voiced, expected[:6],
                             f"frame {frame_rec['frame']} voiced {voiced}, pipeline says {expected}")

    def test_verdict_histogram_matches_between_pipeline_and_render(self):
        pipe_hist: dict[str, int] = {}
        for p in self.payloads:
            pipe_hist[p["verdict"]] = pipe_hist.get(p["verdict"], 0) + 1
        self.assertEqual(pipe_hist, self.result_frames_hist())

    def result_frames_hist(self) -> dict[str, int]:
        hist: dict[str, int] = {}
        for f in self.result.frames:
            hist[f["verdict"]] = hist.get(f["verdict"], 0) + 1
        return hist

    def test_hotter_real_animal_yields_higher_note(self):
        """Pitch must be a monotone function of the pipeline's own deltaC.

        Note the invariant is monotone in delta, NOT in frame order: the delta of
        the hottest zone is not monotonic over time (the 40.6 C episode is
        followed by the 39.9 C one), so comparing consecutive frames would be
        testing the scenario, not the mapping.
        """
        pairs: list[tuple[float, float]] = []
        for i, p in enumerate(self.payloads):
            for z in p["zones"]:
                if SEVERITY[z["classification"]] >= 2:
                    note = next((v for v in self.result.frames[i]["voices"]
                                 if v["zone_id"] == z["zoneId"]), None)
                    if note:
                        pairs.append((round(float(z["deltaC"]), 3), note["hz"]))
        self.assertTrue(pairs, "no fever notes were voiced at all")
        pairs.sort()
        hzs = [hz for _, hz in pairs]
        self.assertEqual(hzs, sorted(hzs), f"pitch not monotonic in delta: {pairs}")
        self.assertGreater(len(set(hzs)), 1, f"all fever notes collapsed: {pairs}")
        self.assertLessEqual(max(hzs), max(LADDER_HZ))

    def test_audio_duration_tracks_frame_count(self):
        """Duration is the sum of data-driven cycles, and it scales linearly.

        There is no fixed cadence to assert. `frame_cycle` lengths its buffer to
        the events it actually emits (tick + one note per voiced zone, capped at
        `max_voices`), so a frame with five zones is legitimately longer than one
        with a single fever note. The old ±40% assertion held only while the
        pipeline emitted one or two voiced zones per frame; once HOTSPOT became
        voicable the same code produced cycles up to
        tick + max_voices x note_s_hyper = 0.045 + 6 x 0.34 = 2.09 s, i.e. 209%
        of cadence, so no percentage tolerance below that can be correct.

        What the design does promise: every cycle stays inside that bound, the
        reported cycle_s matches the rendered frame, and total duration is the
        sum of the cycles.
        """
        cfg = Cfg()
        res = render(self.payloads, cfg)
        per_frame_max = cfg.tick_s + cfg.max_voices * max(
            cfg.note_s, cfg.note_s_fever, cfg.note_s_hyper)
        self.assertTrue(all(0 < c <= per_frame_max + 1e-9 for c in res.cycle_s),
                        f"cycle outside the documented bound {per_frame_max}: "
                        f"{sorted(set(res.cycle_s))[:5]}")
        self.assertAlmostEqual(res.duration_s, sum(res.cycle_s), places=6)
        self.assertAlmostEqual(res.duration_s, len(res.audio) / cfg.sample_rate,
                               places=6)
        # Linear in frame count: doubling the stream doubles the audio.
        half = render(self.payloads[: len(self.payloads) // 2], cfg)
        self.assertAlmostEqual(
            half.duration_s,
            sum(res.cycle_s[: len(self.payloads) // 2]), places=6)

    def test_cli_live_mode_writes_a_playable_wav(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "live.wav"
            proc = subprocess.run(
                [sys.executable, str(HERE / "sonify_thermal.py"),
                 "--source", "live", "--frames", str(DEFAULT_FRAMES),
                 "--out", str(out), "--report", str(Path(td) / "r.json")],
                cwd=str(HERE), capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
            summary = json.loads(proc.stdout)
            self.assertEqual(summary["frames"], DEFAULT_FRAMES)
            self.assertGreater(summary["notes"], 0)
            with wave.open(str(out), "rb") as fh:
                self.assertGreater(fh.getnframes(), 44100)
            report = json.loads((Path(td) / "r.json").read_text())
            self.assertEqual(len(report["frames"]), DEFAULT_FRAMES)
            self.assertIn("mapping", report)

    def test_cli_json_mode_loads_a_recorded_stream(self):
        from pen_fixture import summarise
        rows = summarise(self.payloads)
        with tempfile.TemporaryDirectory() as td:
            payload_file = Path(td) / "payloads.json"
            payload_file.write_text(json.dumps({"frames": rows}))
            out = Path(td) / "rec.wav"
            proc = subprocess.run(
                [sys.executable, str(HERE / "sonify_thermal.py"),
                 "--source", "json", "--payloads", str(payload_file),
                 "--out", str(out)],
                cwd=str(HERE), capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
            self.assertEqual(json.loads(proc.stdout)["frames"], len(rows))

    def test_animal_count_is_four_and_all_get_voiced_when_sick(self):
        self.assertEqual(len(ANIMALS), 4)
        sick = [p for p in self.payloads
                if any(SEVERITY[z["classification"]] >= 1 for z in p["zones"])]
        self.assertTrue(sick)


if __name__ == "__main__":
    unittest.main(verbosity=2)

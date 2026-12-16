#!/usr/bin/env python3
"""The validation report must fail loudly when it cannot be written.

`tests/validate_zones.py` exists to produce evidence: a JSON report of what
each synthetic scene produced. Before this guard, an OSError from `open` or
`json.dump` escaped the script, the traceback was the only signal, and a
stale report from the previous run could be mistaken for a fresh one.

    cd backend/thermal-pi && python3 -m unittest tests.test_validate_zones_export -v
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import validate_zones  # noqa: E402


class ExportGuardTest(unittest.TestCase):
    def test_successful_export_writes_the_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "validation_results.json")
            payload = {"results": [{"scenario": "x"}], "note": "n"}
            with contextlib.redirect_stdout(io.StringIO()):
                ok = validate_zones._export_report(out, payload)
            self.assertTrue(ok)
            with open(out) as fh:
                self.assertEqual(json.load(fh), payload)

    def test_write_failure_is_reported_instead_of_raising(self):
        """A failure to put the report in place is reported, not raised.

        The injection point is the rename, which is the step that can fail
        after the text has already been written (a full disk between the
        write and the rename, a read-only directory, a permission change).
        """
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "validation_results.json")
            with contextlib.redirect_stderr(io.StringIO()) as err:
                with mock.patch.object(validate_zones.os, "replace",
                                       side_effect=OSError("read-only file system")):
                    ok = validate_zones._export_report(out, {"results": []})
            self.assertFalse(ok)
            self.assertIn("validation_results.json", err.getvalue())
            # The failed run must not leave a temporary file behind, and it
            # must not have produced a report either.
            self.assertEqual(os.listdir(tmp), [], os.listdir(tmp))

    def test_the_temporary_file_has_a_unique_name(self):
        """The report is staged under a unique name, not `out_path + '.tmp'`.

        A predictable staging name is a collision waiting to happen: two
        runs writing the same report would write the same temporary file.
        """
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "validation_results.json")
            seen = []
            real_mkstemp = validate_zones.tempfile.mkstemp

            def spy(*args, **kwargs):
                fd, path = real_mkstemp(*args, **kwargs)
                seen.append(path)
                return fd, path

            with mock.patch.object(validate_zones.tempfile, "mkstemp",
                                   side_effect=spy):
                with contextlib.redirect_stdout(io.StringIO()):
                    ok = validate_zones._export_report(out, {"results": []})
            self.assertTrue(ok)
            self.assertEqual(len(seen), 1)
            self.assertNotEqual(seen[0], out + ".tmp")
            self.assertEqual(os.path.dirname(seen[0]), os.path.abspath(tmp))
            # The staging file is renamed over the report, so it is gone.
            self.assertFalse(os.path.exists(seen[0]))
            self.assertTrue(os.path.exists(out))

    def test_serialize_failure_is_reported_instead_of_raising(self):
        """A value json cannot serialise is a report failure too."""
        with contextlib.redirect_stderr(io.StringIO()) as err:
            ok = validate_zones._export_report("/tmp/never-written.json",
                                               {"results": object()})
        self.assertFalse(ok)
        self.assertIn("never-written.json", err.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)

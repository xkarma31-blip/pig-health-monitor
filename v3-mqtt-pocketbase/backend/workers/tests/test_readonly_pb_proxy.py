"""Field-allowlist behaviour of the public read-only PocketBase proxy."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from readonly_pb_proxy import sanitize  # noqa: E402


def test_pigs_keep_contract_scalars_and_real_enrollment_date():
    out = sanitize(
        "pigs",
        {
            "id": "p1",
            "pigId": "pig-001",
            "name": "Wilbur",
            "healthStatus": "NORMAL",
            "created": "2026-09-02 03:00:56.674Z",
            "ownerId": "must-not-leak",
        },
    )
    assert out == {
        "id": "p1",
        "pigId": "pig-001",
        "name": "Wilbur",
        "healthStatus": "NORMAL",
        "created": "2026-09-02 03:00:56.674Z",
    }


def test_nested_structures_never_reach_the_public_contract():
    out = sanitize("pigs", {"id": "p1", "tags": {"breed": "Duroc"}, "name": "Babe"})
    assert "tags" not in out
    assert out == {"id": "p1", "name": "Babe"}


def test_unknown_collection_is_empty():
    assert sanitize("admins", {"id": "a1", "email": "admin@example.com"}) == {}


def test_telemetry_keeps_real_sensor_fields_only():
    out = sanitize(
        "telemetry",
        {"id": "t1", "center": 37.9, "rms": 1200, "secret": "x", "nested": {"a": 1}},
    )
    assert out == {"id": "t1", "center": 37.9, "rms": 1200}

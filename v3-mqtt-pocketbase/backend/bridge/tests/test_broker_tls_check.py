#!/usr/bin/env python3
"""Smoke tests for broker_tls_check.py (F14 — transport TLS)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import broker_tls_check


class TestBrokerTlsCheck(unittest.TestCase):
    def test_sha256_hex_length(self):
        # ascii PEM without BEGIN header should still hash.
        self.assertEqual(len(broker_tls_check.sha256_hex("abc")), 64)

    def test_module_imports_clean(self):
        # Must import without paho/mqtt dependency.
        self.assertTrue(callable(broker_tls_check.inspect_broker))


if __name__ == "__main__":
    unittest.main(verbosity=2)

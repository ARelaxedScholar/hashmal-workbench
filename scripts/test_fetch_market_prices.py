#!/usr/bin/env python3
"""Unit tests for scripts/fetch_market_prices.py (stdlib unittest)."""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fetch_market_prices as fmp


class TestFetchMarketPrices(unittest.TestCase):
    def test_metric_ton_to_lb_conversion(self) -> None:
        # 2557.36 USD/metric ton -> ~1.160000 USD/lb
        lb_price = fmp.metric_ton_to_lb(2557.36224)
        self.assertAlmostEqual(lb_price, 1.16, places=5)

    def test_canonical_hash_determinism_and_sensitivity(self) -> None:
        base = {
            "schemaVersion": "1.0.0",
            "snapshotId": "",
            "timestampUtc": "2026-12-28T00:00:00Z",
            "comexCuUsdPerLb": 5.48,
            "comexAlUsdPerLb": 1.16,
            "blsSteelConduitPpi": 398.51,
            "blsPvcConduitPpi": 179.57,
            "blsConcretePpi": 397.34,
            "asOfDates": {
                "WPU1333": "2026-11",
                "comex_cu": "2026-12-28",
            },
            "overrides": {},
        }
        h1 = fmp.compute_snapshot_hash(base)
        # Reordered dict keys must produce identical hash
        reordered = dict(base)
        reordered["asOfDates"] = {
            "comex_cu": "2026-12-28",
            "WPU1333": "2026-11",
        }
        h2 = fmp.compute_snapshot_hash(reordered)
        self.assertEqual(h1, h2)
        self.assertEqual(len(h1), 64)

        # Changing any price must change the hash
        modified = dict(base)
        modified["comexCuUsdPerLb"] = 5.49
        self.assertNotEqual(h1, fmp.compute_snapshot_hash(modified))

    def test_schema_validation_rejects_out_of_bounds_and_bad_hash(self) -> None:
        snap = {
            "schemaVersion": "1.0.0",
            "snapshotId": "",
            "timestampUtc": "2026-12-28T00:00:00Z",
            "comexCuUsdPerLb": 5.48,
            "comexAlUsdPerLb": 1.16,
            "blsSteelConduitPpi": 398.51,
            "blsPvcConduitPpi": 179.57,
            "blsConcretePpi": 397.34,
            "asOfDates": {},
            "overrides": {},
        }
        snap["snapshotId"] = fmp.compute_snapshot_hash(snap)
        fmp.validate_snapshot(snap)

        bad_hash = dict(snap)
        bad_hash["snapshotId"] = "0" * 64
        with self.assertRaises(ValueError):
            fmp.validate_snapshot(bad_hash)

        bad_cu = dict(snap)
        bad_cu["comexCuUsdPerLb"] = 999.0
        bad_cu["snapshotId"] = fmp.compute_snapshot_hash(bad_cu)
        with self.assertRaises(ValueError):
            fmp.validate_snapshot(bad_cu)

    def test_validate_snapshot_rejects_bool_nonfinite_and_invalid_overrides(self) -> None:
        base = {
            "schemaVersion": "1.0.0",
            "snapshotId": "",
            "timestampUtc": "2026-12-28T00:00:00Z",
            "comexCuUsdPerLb": 5.48,
            "comexAlUsdPerLb": 1.16,
            "blsSteelConduitPpi": 398.51,
            "blsPvcConduitPpi": 179.57,
            "blsConcretePpi": 397.34,
            "asOfDates": {},
            "overrides": {"wire:cu:500:xhhw2": 12.5, "zero_override": 0.0},
        }
        base["snapshotId"] = fmp.compute_snapshot_hash(base)
        fmp.validate_snapshot(base)

        # Python bools (True == 1.0 in BOUNDS [1.0, 25.0]) MUST be rejected
        for bad_val in (True, False, float("nan"), float("inf"), float("-inf")):
            bad_snap = dict(base)
            bad_snap["comexCuUsdPerLb"] = bad_val
            bad_snap["snapshotId"] = fmp.compute_snapshot_hash(bad_snap)
            with self.assertRaises(ValueError, msg=f"Expected rejection for comexCuUsdPerLb={bad_val!r}"):
                fmp.validate_snapshot(bad_snap)

        # Invalid override values (bool, NaN, inf, negative, non-numeric) MUST be rejected
        for bad_ovr in (True, False, float("nan"), float("inf"), float("-inf"), -0.01):
            bad_snap = dict(base)
            bad_snap["overrides"] = {"wire:cu:500:xhhw2": bad_ovr}
            bad_snap["snapshotId"] = fmp.compute_snapshot_hash(bad_snap)
            with self.assertRaises(ValueError, msg=f"Expected rejection for override={bad_ovr!r}"):
                fmp.validate_snapshot(bad_snap)

        bad_str_ovr = dict(base)
        bad_str_ovr["overrides"] = {"wire:cu:500:xhhw2": "not-a-number"}
        with self.assertRaises(ValueError):
            fmp.validate_snapshot(bad_str_ovr)

        bad_type_ovr = dict(base)
        bad_type_ovr["overrides"] = ["not-a-dict"]
        with self.assertRaises(ValueError):
            fmp.validate_snapshot(bad_type_ovr)

    def test_offline_fallback_and_history_write(self) -> None:
        with mock.patch.object(fmp, "fetch_yahoo_futures_price", side_effect=OSError("offline")), \
             mock.patch.object(fmp, "fetch_bls_ppi_series", side_effect=OSError("offline")):
            with tempfile.TemporaryDirectory() as tmp:
                out_path = pathlib.Path(tmp) / "market-prices.json"
                hist_dir = pathlib.Path(tmp) / "history"
                rc = fmp.main([
                    "--output", str(out_path),
                    "--history-dir", str(hist_dir),
                    "--offline-fallback",
                ])
                self.assertEqual(rc, 0)
                self.assertTrue(out_path.exists())
                data = json.loads(out_path.read_text(encoding="utf-8"))
                fmp.validate_snapshot(data)
                self.assertAlmostEqual(data["comexCuUsdPerLb"], 5.48, places=4)
                self.assertAlmostEqual(data["comexAlUsdPerLb"], 1.16, places=4)
                day_file = hist_dir / f"{data['timestampUtc'][:10]}.json"
                self.assertTrue(day_file.exists())


if __name__ == "__main__":
    unittest.main()

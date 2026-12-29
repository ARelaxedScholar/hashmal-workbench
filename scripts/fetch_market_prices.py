#!/usr/bin/env python3
"""Fetch live COMEX Copper/Aluminum and BLS PPI series for Hashmal nec-cost-opt.

Stdlib only. Produces a schema-validated JSON MarketSnapshot with a canonical
SHA-256 snapshot_id matching `crates/nec-cost-opt/src/cost_model.rs`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import pathlib
import sys
import urllib.error
import urllib.request
from typing import Any

SCHEMA_VERSION = "1.0.0"
LB_PER_METRIC_TON = 2204.62262

YAHOO_CU_URL = "https://query1.finance.yahoo.com/v8/finance/chart/HG=F?range=5d&interval=1d"
YAHOO_AL_URL = "https://query1.finance.yahoo.com/v8/finance/chart/ALI=F?range=5d&interval=1d"
BLS_API_URL = "https://api.bls.gov/publicAPI/v2/timeseries/data/"

BLS_SERIES = {
    "WPU101705": "blsSteelConduitPpi",
    "WPU07210603": "blsPvcConduitPpi",
    "WPU1333": "blsConcretePpi",
}

# Verified baseline fallback values used ONLY when --offline-fallback is enabled and a feed fails.
OFFLINE_FALLBACK = {
    "comexCuUsdPerLb": 5.48,
    "comexAlUsdPerLb": 1.16,
    "blsSteelConduitPpi": 398.51,
    "blsPvcConduitPpi": 179.57,
    "blsConcretePpi": 397.34,
    "asOfDates": {
        "comex_cu": "2026-12-28",
        "comex_al": "2026-12-28",
        "WPU101705": "2026-11",
        "WPU07210603": "2026-11",
        "WPU1333": "2026-11",
    },
}

BOUNDS: dict[str, tuple[float, float]] = {
    "comexCuUsdPerLb": (1.0, 25.0),
    "comexAlUsdPerLb": (0.3, 10.0),
    "blsSteelConduitPpi": (50.0, 2000.0),
    "blsPvcConduitPpi": (50.0, 2000.0),
    "blsConcretePpi": (50.0, 2000.0),
}


def metric_ton_to_lb(usd_per_metric_ton: float) -> float:
    """Convert USD per metric ton to USD per pound."""
    return usd_per_metric_ton / LB_PER_METRIC_TON


def compute_snapshot_hash(snapshot: dict[str, Any]) -> str:
    """Compute canonical SHA-256 hex digest matching Rust `compute_snapshot_hash`."""
    lines = [
        f"schema={snapshot['schemaVersion']}",
        f"ts={snapshot['timestampUtc']}",
        f"cu={float(snapshot['comexCuUsdPerLb']):.6f}",
        f"al={float(snapshot['comexAlUsdPerLb']):.6f}",
        f"steel_ppi={float(snapshot['blsSteelConduitPpi']):.6f}",
        f"pvc_ppi={float(snapshot['blsPvcConduitPpi']):.6f}",
        f"concrete_ppi={float(snapshot['blsConcretePpi']):.6f}",
    ]
    as_of = snapshot.get("asOfDates") or {}
    for k in sorted(as_of.keys()):
        lines.append(f"date:{k}={as_of[k]}")
    overrides = snapshot.get("overrides") or {}
    for k in sorted(overrides.keys()):
        lines.append(f"override:{k}={float(overrides[k]):.6f}")
    canonical = "\n".join(lines) + "\n"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_snapshot(snapshot: dict[str, Any]) -> None:
    """Validate required fields, numeric bounds, and snapshot_id integrity."""
    required = [
        "schemaVersion",
        "snapshotId",
        "timestampUtc",
        "comexCuUsdPerLb",
        "comexAlUsdPerLb",
        "blsSteelConduitPpi",
        "blsPvcConduitPpi",
        "blsConcretePpi",
    ]
    for key in required:
        if key not in snapshot:
            raise ValueError(f"Missing required snapshot field: {key}")

    for field, (lo, hi) in BOUNDS.items():
        val = snapshot[field]
        if (
            isinstance(val, bool)
            or not isinstance(val, (int, float))
            or not math.isfinite(float(val))
            or not (lo <= float(val) <= hi)
        ):
            raise ValueError(f"Field {field}={val} outside valid bounds [{lo}, {hi}]")

    overrides = snapshot.get("overrides")
    if overrides is not None:
        if not isinstance(overrides, dict):
            raise ValueError("Field overrides must be a JSON object")
        for k, v in overrides.items():
            if (
                isinstance(v, bool)
                or not isinstance(v, (int, float))
                or not math.isfinite(float(v))
                or float(v) < 0.0
            ):
                raise ValueError(
                    f"Override {k}={v} must be a finite non-negative number"
                )

    expected_hash = compute_snapshot_hash(snapshot)
    if snapshot["snapshotId"] != expected_hash:
        raise ValueError(
            f"snapshotId mismatch: got {snapshot['snapshotId']}, expected {expected_hash}"
        )


def _http_json(url: str, payload: dict[str, Any] | None = None, timeout: int = 15) -> dict[str, Any]:
    headers = {
        "User-Agent": "HashmalMarketFetcher/0.2 (+https://github.com/hashmal)",
        "Accept": "application/json",
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_yahoo_futures_price(url: str, timeout: int = 15) -> tuple[float, str]:
    """Fetch latest valid close/market price and YYYY-MM-DD date from Yahoo Finance chart API."""
    body = _http_json(url, timeout=timeout)
    result = body["chart"]["result"][0]
    meta = result.get("meta", {})
    price = meta.get("regularMarketPrice")
    ts = meta.get("regularMarketTime")
    if price is None:
        closes = [c for c in result["indicators"]["quote"][0].get("close", []) if c is not None]
        if not closes:
            raise ValueError(f"No valid close prices in Yahoo response for {url}")
        price = closes[-1]
    if ts is not None:
        as_of = dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc).strftime("%Y-%m-%d")
    else:
        as_of = dt.datetime.now(tz=dt.timezone.utc).strftime("%Y-%m-%d")
    return float(price), as_of


def fetch_bls_ppi_series(timeout: int = 20) -> tuple[dict[str, float], dict[str, str]]:
    """Fetch latest WPU101705, WPU07210603, WPU1333 from BLS Public API v2."""
    now_year = dt.datetime.now(tz=dt.timezone.utc).year
    payload = {
        "seriesid": list(BLS_SERIES.keys()),
        "startyear": str(now_year - 1),
        "endyear": str(now_year),
    }
    body = _http_json(BLS_API_URL, payload=payload, timeout=timeout)
    if body.get("status") != "REQUEST_SUCCEEDED":
        raise RuntimeError(f"BLS API error: {body.get('message')}")
    values: dict[str, float] = {}
    dates: dict[str, str] = {}
    for series in body["Results"]["series"]:
        sid = series["seriesID"]
        rows = series.get("data", [])
        if not rows:
            raise ValueError(f"No data rows returned for BLS series {sid}")
        # BLS returns newest first; find first numeric observation
        chosen = None
        for row in rows:
            try:
                val = float(row["value"])
                period = str(row["period"])
                month = period[1:] if period.startswith("M") else period
                chosen = (val, f"{row['year']}-{month}")
                break
            except (KeyError, ValueError):
                continue
        if chosen is None:
            raise ValueError(f"No numeric observation for BLS series {sid}")
        values[sid], dates[sid] = chosen
    return values, dates


def build_snapshot(offline_fallback: bool = False, timestamp_utc: str | None = None) -> dict[str, Any]:
    """Build a complete, hash-stamped MarketSnapshot dictionary."""
    ts = timestamp_utc or dt.datetime.now(tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    as_of_dates: dict[str, str] = {}
    feed_status: dict[str, str] = {}

    # 1. COMEX Copper (HG=F, $/lb)
    try:
        cu_price, cu_date = fetch_yahoo_futures_price(YAHOO_CU_URL)
        as_of_dates["comex_cu"] = cu_date
        feed_status["comex_cu"] = "live"
    except Exception as exc:
        if not offline_fallback:
            raise
        cu_price = OFFLINE_FALLBACK["comexCuUsdPerLb"]
        as_of_dates["comex_cu"] = OFFLINE_FALLBACK["asOfDates"]["comex_cu"]
        feed_status["comex_cu"] = f"fallback ({type(exc).__name__})"

    # 2. COMEX Aluminum (ALI=F, $/metric ton -> $/lb)
    try:
        al_mt, al_date = fetch_yahoo_futures_price(YAHOO_AL_URL)
        # ALI=F quotes in USD/metric ton (typically 1800..4500); convert to $/lb
        al_price = metric_ton_to_lb(al_mt) if al_mt > 50.0 else al_mt
        as_of_dates["comex_al"] = al_date
        feed_status["comex_al"] = "live"
    except Exception as exc:
        if not offline_fallback:
            raise
        al_price = OFFLINE_FALLBACK["comexAlUsdPerLb"]
        as_of_dates["comex_al"] = OFFLINE_FALLBACK["asOfDates"]["comex_al"]
        feed_status["comex_al"] = f"fallback ({type(exc).__name__})"

    # 3. BLS PPI series
    try:
        bls_vals, bls_dates = fetch_bls_ppi_series()
        steel_ppi = bls_vals["WPU101705"]
        pvc_ppi = bls_vals["WPU07210603"]
        concrete_ppi = bls_vals["WPU1333"]
        as_of_dates.update(bls_dates)
        feed_status["bls_ppi"] = "live"
    except Exception as exc:
        if not offline_fallback:
            raise
        steel_ppi = OFFLINE_FALLBACK["blsSteelConduitPpi"]
        pvc_ppi = OFFLINE_FALLBACK["blsPvcConduitPpi"]
        concrete_ppi = OFFLINE_FALLBACK["blsConcretePpi"]
        for sid in BLS_SERIES:
            as_of_dates[sid] = OFFLINE_FALLBACK["asOfDates"][sid]
        feed_status["bls_ppi"] = f"fallback ({type(exc).__name__})"

    snapshot: dict[str, Any] = {
        "schemaVersion": SCHEMA_VERSION,
        "snapshotId": "",
        "timestampUtc": ts,
        "comexCuUsdPerLb": round(cu_price, 6),
        "comexAlUsdPerLb": round(al_price, 6),
        "blsSteelConduitPpi": round(steel_ppi, 4),
        "blsPvcConduitPpi": round(pvc_ppi, 4),
        "blsConcretePpi": round(concrete_ppi, 4),
        "sourceUrls": {
            "comex_cu": YAHOO_CU_URL,
            "comex_al": YAHOO_AL_URL,
            "bls_ppi": BLS_API_URL,
        },
        "asOfDates": dict(sorted(as_of_dates.items())),
        "overrides": {},
        "feedStatus": feed_status,
    }
    snapshot["snapshotId"] = compute_snapshot_hash(snapshot)
    validate_snapshot(snapshot)
    return snapshot


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch live COMEX/BLS market prices for nec-cost-opt.")
    parser.add_argument(
        "--output",
        type=pathlib.Path,
        default=pathlib.Path("artifacts/nec_raceway_demo/market-prices.json"),
        help="Path to write market-prices.json",
    )
    parser.add_argument(
        "--history-dir",
        type=pathlib.Path,
        default=None,
        help="Optional directory to archive YYYY-MM-DD.json snapshots",
    )
    parser.add_argument(
        "--offline-fallback",
        action="store_true",
        help="Fall back to calibrated baseline values if a live feed is unreachable",
    )
    args = parser.parse_args(argv)

    snapshot = build_snapshot(offline_fallback=args.offline_fallback)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(snapshot, indent=2, sort_keys=False) + "\n"
    args.output.write_text(rendered, encoding="utf-8")

    if args.history_dir is not None:
        args.history_dir.mkdir(parents=True, exist_ok=True)
        day_str = snapshot["timestampUtc"][:10]
        (args.history_dir / f"{day_str}.json").write_text(rendered, encoding="utf-8")

    print(
        f"Wrote {args.output} | snapshotId={snapshot['snapshotId'][:12]}... "
        f"| Cu=${snapshot['comexCuUsdPerLb']:.4f}/lb | Al=${snapshot['comexAlUsdPerLb']:.4f}/lb "
        f"| status={snapshot['feedStatus']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

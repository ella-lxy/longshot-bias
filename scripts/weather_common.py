"""Small shared helpers: paths, UTC times, cached public requests, CSV files."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/weather_pilot"
PROCESSED = ROOT / "data/processed/weather_pilot"
REPORTS = ROOT / "reports/weather_pilot"
GAMMA = "https://gamma-api.polymarket.com"
HISTORY = "https://data-api.polymarket.com/v2/prices-history"
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "weather-calibration-research-pilot/1.0"})


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def write_csv(path, rows, columns=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=columns).to_csv(path, index=False)


def utc(value):
    """All comparisons use aware UTC datetimes; naive input is rejected."""
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, timezone.utc)
    if isinstance(value, datetime):
        result = value
    else:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError(f"Timestamp lacks a timezone: {value}")
    return result.astimezone(timezone.utc)


def iso(value):
    return utc(value).isoformat().replace("+00:00", "Z")


def relative(path):
    return str(Path(path).resolve().relative_to(ROOT))


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def array(value):
    result = json.loads(value) if isinstance(value, str) else value
    if not isinstance(result, list):
        raise ValueError("Expected an array or JSON-encoded array")
    return result


def load_config():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=ROOT / "config/weather_pilot.json")
    parser.add_argument("--offline", action="store_true", help="Use saved responses only")
    parser.add_argument("--live", action="store_true", help="Discover through Gamma instead of the legacy snapshot")
    args = parser.parse_args()
    return read_json(args.config), args


def request_file(url, params, path, offline=False, session=None):
    """Cache bodies and request metadata, including empty/error responses.

    Existing successful responses are never fetched again. Every network attempt
    has its own body file; the canonical body is the last attempt. Failures are
    returned as records so a caller can report them without inventing data.
    """
    path = Path(path)
    meta_path = path.with_suffix(path.suffix + ".meta.json")
    expected_url = requests.Request("GET", url, params=params).prepare().url
    previous = read_json(meta_path) if meta_path.exists() else {}
    if path.exists() and meta_path.exists():
        metadata = previous
        if (metadata.get("ok") and metadata.get("url") == expected_url
                and metadata.get("body_sha256") == sha256(path)):
            return metadata
    if offline:
        return {"ok": False, "error": "not_in_successful_cache", "body_path": relative(path)}
    path.parent.mkdir(parents=True, exist_ok=True)
    attempts = list(previous.get("attempts", []))
    for attempt in range(1, 4):
        fetched = datetime.now(timezone.utc).isoformat()
        try:
            response = (session if session is not None else SESSION).get(url, params=params, timeout=(5, 30))
            body = response.content
            status = response.status_code
            attempt_path = path.with_name(f"{path.stem}.attempt{len(list(path.parent.glob(path.stem + '.attempt*' + path.suffix))) + 1}{path.suffix}")
            attempt_path.write_bytes(body)
            attempts.append({"retrieved_at_utc": fetched, "status": status,
                             "url": response.url, "body_path": relative(attempt_path)})
            path.write_bytes(body)
            metadata = {"ok": 200 <= status < 300, "url": response.url,
                        "request_params": params, "status": status,
                        "retrieved_at_utc": fetched, "body_path": relative(path),
                        "body_sha256": sha256(path), "attempts": attempts}
            if not metadata["ok"]:
                metadata["error"] = f"HTTP {status}"
            write_json(meta_path, metadata)
            if status != 429 and status < 500:
                time.sleep(0.12)
                return metadata
        except requests.RequestException as exc:
            attempts.append({"retrieved_at_utc": fetched, "error": str(exc)})
            metadata = {"ok": False, "url": url, "request_params": params,
                        "body_path": relative(path), "error": str(exc), "attempts": attempts}
            write_json(meta_path, metadata)
        if attempt < 3:
            time.sleep(attempt)
    return metadata


def selected_events():
    return read_json(PROCESSED / "selected_events.json")["events"]

"""Stage 4: reproduce temperature outcomes from routine station METAR reports.

The archived report timestamp is a proxy for first publication. We cannot prove
the historical API arrival time or reconstruct corrections as of that instant.
Those limitations are explicit columns, never inferred from Gamma endDate.
"""

import calendar
import hashlib
import re
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_FLOOR
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

from weather_common import (PROCESSED, RAW, ROOT, iso, load_config, read_json, relative,
                            request_file, sha256, utc, write_csv, write_json)


def supported_rules(text):
    required = ["hourly temperature remark",
                "A report whose line begins with SPECI is a special observation and does not count.",
                "Each market in this event states its range in whole degrees Fahrenheit.",
                "with a value ending in exactly half rounded up to the next higher whole degree",
                "An observation counts if its time stamp, converted to the station's local time (including any daylight-saving shift in effect), falls on the observation date.",
                "This market will resolve at the issuance of the first METAR observation for the station on the day following the observation date or by 11:59 PM ET on the day following the observation date, whichever comes first.",
                "lowest bracket", "Weather Underground"]
    return all(fragment in text for fragment in required)


def fahrenheit_bucket_value(celsius):
    # floor(x + .5) implements ties toward the higher integer, including negatives.
    value = Decimal(str(celsius)) * Decimal(9) / Decimal(5) + Decimal(32)
    return int((value + Decimal("0.5")).to_integral_value(rounding=ROUND_FLOOR))


def report_timestamp(day, hour, minute, anchor):
    """METAR DDHHMMZ lacks month/year. Choose the date nearest the query's end."""
    candidates = []
    for shift in (-1, 0, 1):
        month_index = anchor.year * 12 + anchor.month - 1 + shift
        year, month = divmod(month_index, 12)
        month += 1
        if 1 <= day <= calendar.monthrange(year, month)[1]:
            candidates.append(datetime(year, month, day, hour, minute, tzinfo=timezone.utc))
    if not candidates:
        raise ValueError("Invalid METAR day")
    return min(candidates, key=lambda value: abs((value - anchor).total_seconds()))


def parse_metars(text, station, anchor):
    rows, errors = [], []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        stamp = re.search(r"\b" + re.escape(station) + r"\s+(\d{2})(\d{2})(\d{2})Z\b", line)
        if not stamp:
            errors.append("unparsed_line:" + line[:100])
            continue
        try:
            timestamp = report_timestamp(*map(int, stamp.groups()), anchor)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        speci = line.startswith("SPECI")
        remark = re.search(r"\bT([01])(\d{3})[01]\d{3}\b", line)
        value, method = None, "missing_temperature"
        if remark:
            value = float(Decimal(remark[2]) / 10 * (-1 if remark[1] == "1" else 1))
            method = "hourly_T_remark"
        elif body := re.search(r"(?:^|\s)(M?\d{2})/(?:M?\d{2}|/)?(?=\s|$)", line.split(" RMK ")[0]):
            value = float(body[1].replace("M", "-"))
            method = "body_whole_C_fallback"
        rows.append({"station_id": station, "timestamp": iso(timestamp), "temperature_c": value,
                     "temperature_method": method, "routine": not speci,
                     "correction": " COR " in f" {line} ", "raw_report": line})
    return rows, errors


def validate_event(markets, reports, parse_errors):
    market = markets[0]
    event_date = date.fromisoformat(market["event_date"])
    zone = ZoneInfo(market["station_timezone"])
    next_date = event_date + timedelta(days=1)
    deadline = datetime.combine(next_date, time(23, 59), ZoneInfo("America/New_York")).astimezone(timezone.utc)
    routine = [r for r in reports if r["routine"]]
    on_day = [r for r in routine if utc(r["timestamp"]).astimezone(zone).date() == event_date]
    following = [r for r in routine if utc(r["timestamp"]).astimezone(zone).date() == next_date
                 and utc(r["timestamp"]) <= deadline]
    temperatures = [r for r in on_day if r["temperature_c"] is not None]
    flags = ["reference_uses_report_timestamp_not_observed_publication_time",
             "retrospective_archive_cannot_verify_corrections_asof_cutoff",
             "official_settlement_time_not_independently_verified"]
    rule_ok = all(supported_rules(m["rules"]) for m in markets)
    if not rule_ok:
        flags.append("unsupported_rule_text")
    if parse_errors:
        flags.append("unparsed_weather_lines")
    missing_temperatures = sum(r["temperature_c"] is None for r in on_day)
    if missing_temperatures:
        flags.append("routine_reports_without_temperature_ignored_per_rules")
    # Repeated timestamps with differing temperatures cannot be resolved as-of.
    bytime = defaultdict(set)
    for report in on_day:
        bytime[report["timestamp"]].add(report["temperature_c"])
    conflicts = any(len(values) > 1 for values in bytime.values())
    if conflicts:
        flags.append("conflicting_report_versions")
    if any(r["correction"] for r in on_day):
        flags.append("corrected_report_in_retrospective_archive")
    reference = min((utc(r["timestamp"]) for r in following), default=None)
    if reference is None:
        # A finite archive window with no next-day report does not prove absence
        # through the rule's deadline. Do not invent a deadline/fallback outcome.
        flags.append("no_first_following_day_METAR_in_saved_window")
    exceptional_delay = bool(reference) and (utc(market["parent_closed_time"]) - reference).total_seconds() > 86400
    if exceptional_delay:
        flags.append("possible_exceptional_resolution_delay_requires_review")
    maximum = max((r["temperature_c"] for r in temperatures), default=None)
    rounded = fahrenheit_bucket_value(maximum) if maximum is not None else None
    external_winners = [m["market_id"] for m in markets if rounded is not None
                        and (m["bucket_low_f"] is None or rounded >= m["bucket_low_f"])
                        and (m["bucket_high_f"] is None or rounded <= m["bucket_high_f"])]
    gamma_winners = [m["market_id"] for m in markets if m["gamma_won"] == 1]
    winner_matches = len(external_winners) == 1 and external_winners == gamma_winners
    if not winner_matches:
        flags.append("external_outcome_does_not_match_unique_Gamma_winner")
    times = sorted({utc(r["timestamp"]) for r in temperatures})
    day_start = datetime.combine(event_date, time(), zone).astimezone(timezone.utc)
    day_end = datetime.combine(next_date, time(), zone).astimezone(timezone.utc)
    covers_day = bool(times) and (times[0] - day_start).total_seconds() <= 7200 and (day_end - times[-1]).total_seconds() <= 7200
    max_gap = max(((b - a).total_seconds() / 60 for a, b in zip(times, times[1:])), default=None)
    if not covers_day:
        flags.append("archive_does_not_cover_local_day_edges")
    if max_gap is not None and max_gap > 90:
        flags.append("routine_temperature_gap_over_90_minutes")
    sparse = max_gap is not None and max_gap > 180
    if sparse:
        flags.append("routine_temperature_gap_over_3_hours")
    possible_truncation = len(reports) >= 400
    if possible_truncation:
        flags.append("weather_response_may_hit_API_entry_cap")
    infrastructure_ok = all(m["bucket_set_valid"] and m["gamma_one_winner"] and m["rules_consistent"]
                            and m["token_mapping_unique"] for m in markets)
    # Outcome verified against retrieved archive + contract rule. Exact historical
    # publication/correction timing remains a separate, explicitly false claim.
    outcome_verified = (rule_ok and infrastructure_ok and winner_matches and covers_day
                        and not conflicts and not parse_errors and not sparse and not possible_truncation)
    maximum_reports = [r["raw_report"] for r in temperatures if r["temperature_c"] == maximum]
    return {
        "event_id": market["event_id"], "city": market["city"], "event_date": market["event_date"],
        "station_id": market["station_id"], "station_timezone": market["station_timezone"],
        "listed_buckets": len(markets), "gamma_winning_market_id": gamma_winners[0] if len(gamma_winners) == 1 else None,
        "external_winning_market_id": external_winners[0] if len(external_winners) == 1 else None,
        "winning_bucket_label": next((m["bucket_label"] for m in markets if m["market_id"] in external_winners), None),
        "maximum_temperature_c": maximum, "rounded_maximum_f": rounded,
        "maximum_report_evidence": maximum_reports, "routine_temperature_observations": len(temperatures),
        "routine_reports_without_temperature": missing_temperatures,
        "SPECI_excluded": sum(not r["routine"] for r in reports),
        "body_temperature_fallback_count": sum(r["temperature_method"] == "body_whole_C_fallback" for r in temperatures),
        "first_temperature_observation": iso(times[0]) if times else None,
        "last_temperature_observation": iso(times[-1]) if times else None,
        "maximum_routine_gap_minutes": max_gap, "local_day_edges_covered": covers_day,
        "reference_timestamp": iso(reference) if reference else None,
        "reference_method": "first_next_local_day_routine_METAR_report_timestamp" if reference else "unverified",
        "reference_precision": "report_time_proxy" if reference else "unverified",
        "reference_rule_supported": rule_ok, "reference_report_verified": bool(reference) and rule_ok,
        "reference_publication_time_verified": False, "observations_asof_cutoff_verified": False,
        "rule_deadline_utc": iso(deadline), "outcome_verified": outcome_verified,
        "outcome_verification_scope": "retrospective_METAR_archive_matches_Gamma",
        "analysis_eligible_with_reference_proxy": outcome_verified and bool(reference) and not exceptional_delay,
        "strict_publication_clock_eligible": False,
        "winner_method": "routine_METAR_max_T_remark_else_body_C_then_F_half_up_integer_bucket",
        "resolution_source": market["resolution_source"], "quality_flags": flags,
        "Gamma_market_end_time": market["market_end_time"],
        "Gamma_parent_closed_time": market["parent_closed_time"],
        "official_settlement_time": None, "settlement_time_verified": False,
        "parse_errors": parse_errors}


def main():
    _, args = load_config()
    markets = read_json(PROCESSED / "markets.json")
    grouped = defaultdict(list)
    for market in markets:
        grouped[market["event_id"]].append(market)
    records, all_reports = [], []
    for event_id, children in grouped.items():
        market = children[0]
        source = market["resolution_source"]
        query = parse_qs(urlparse(source).query)
        anchor = utc(query["date"][0])
        path = RAW / "weather" / f"{event_id}_{market['station_id']}.txt"
        if event_id == "1318438":
            legacy_path = ROOT / "data/raw/category_feasibility/verify_weather_metar_nyc_nov7.txt"
        else:
            legacy_path = None
        if legacy_path and legacy_path.exists():
            body_path = legacy_path
            meta = {"ok": True, "source": "legacy_snapshot", "body_path": relative(body_path),
                    "body_sha256": sha256(body_path), "url": source, "retrieved_at_utc": None,
                    "note": "Original retrieval time unavailable; original raw body reused"}
        else:
            meta = request_file(source, None, path, args.offline)
            body_path = path
        if meta["ok"]:
            reports, errors = parse_metars(body_path.read_text(encoding="utf-8"), market["station_id"], anchor)
            if not reports:
                errors.append("empty_or_unparseable_weather_response")
        else:
            reports, errors = [], [meta.get("error", "weather_request_failed")]
        try:
            record = validate_event(children, reports, errors)
        except (ValueError, KeyError, TypeError) as exc:
            record = {"event_id": event_id, "city": market["city"], "outcome_verified": False,
                      "analysis_eligible_with_reference_proxy": False, "quality_flags": [str(exc)]}
        record["raw_weather_metadata"] = meta
        record["rules_sha256"] = hashlib.sha256(market["rules"].encode()).hexdigest()
        records.append(record)
        for report in reports:
            report.update(event_id=event_id, raw_weather_file=relative(body_path),
                          local_timestamp=utc(report["timestamp"]).astimezone(ZoneInfo(market["station_timezone"])).isoformat())
            all_reports.append(report)
        print(f"Weather {event_id} {market['city']}: outcome={record['outcome_verified']} reference={record.get('reference_timestamp')} winner={record.get('winning_bucket_label')}", flush=True)
    write_json(PROCESSED / "event_validation.json", records)
    write_csv(PROCESSED / "event_validation.csv", [{k: (";".join(v) if isinstance(v, list) else v)
              for k, v in r.items() if not isinstance(v, dict)} for r in records])
    write_csv(PROCESSED / "weather_observations.csv", all_reports)


if __name__ == "__main__":
    main()

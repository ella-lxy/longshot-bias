"""Stage 2: map each disjoint temperature bucket to its V1 YES token."""

import re
from urllib.parse import parse_qs, urlparse

from weather_common import PROCESSED, array, load_config, selected_events, write_csv, write_json


def parse_bucket(label):
    """Integer Fahrenheit brackets, including unbounded tails."""
    text = label.replace("−", "-").replace("–", "-")
    if "°F" not in text:
        raise ValueError("Only the pilot's whole-Fahrenheit rules are implemented")
    if match := re.fullmatch(r"(-?\d+)°F or below", text):
        return None, int(match[1])
    if match := re.fullmatch(r"(-?\d+)°F or higher", text):
        return int(match[1]), None
    if match := re.fullmatch(r"(-?\d+)-(-?\d+)°F", text):
        low, high = map(int, match.groups())
        if low <= high:
            return low, high
    raise ValueError(f"Unsupported bucket: {label}")


def exhaustive_buckets(rows):
    bounds = sorted(((r["bucket_low_f"], r["bucket_high_f"]) for r in rows),
                    key=lambda pair: float("-inf") if pair[0] is None else pair[0])
    if not bounds or bounds[0][0] is not None or bounds[-1][1] is not None:
        return False
    for (_, high), (low, _) in zip(bounds, bounds[1:]):
        if high is None or low is None or low != high + 1:
            return False
    return True


def extract_market(event, market, timezones):
    if event.get("version") != "v1" or market.get("version") != "v1":
        raise ValueError("V2 markets are outside this cohort")
    labels, ids, prices = map(array, (market.get("outcomes"), market.get("clobTokenIds"), market.get("outcomePrices")))
    if len(labels) != 2 or set(labels) != {"Yes", "No"} or len(ids) != 2 or len(prices) != 2:
        raise ValueError("Unusable outcome/token mapping")
    yes = labels.index("Yes")
    numeric_prices = [float(p) for p in prices]
    if sorted(numeric_prices) != [0.0, 1.0] or not ids[yes] or not str(ids[yes]).isdigit():
        raise ValueError("Non-binary final payout or missing YES token")
    source = market.get("resolutionSource", "")
    url = urlparse(source)
    if url.hostname != "aviationweather.gov" or url.path != "/api/data/metar":
        raise ValueError("Unsupported weather source")
    station = parse_qs(url.query).get("ids", [""])[0]
    if station not in timezones:
        raise ValueError(f"Station timezone needs review: {station}")
    label = market.get("groupItemTitle", "")
    low, high = parse_bucket(label)
    city_match = re.fullmatch(r"Highest temperature in (.+) on .+\?", event["title"])
    if not city_match or not event.get("eventDate"):
        raise ValueError("Missing city or observation date")
    return {
        "event_id": str(event["id"]), "market_id": str(market["id"]),
        "token_id": str(ids[yes]), "version": "v1", "city": city_match[1],
        "event_date": event["eventDate"], "station_id": station,
        "station_timezone": timezones[station], "bucket_label": label,
        "bucket_low_f": low, "bucket_high_f": high, "gamma_won": int(numeric_prices[yes]),
        "gamma_resolution_status": market.get("umaResolutionStatus"),
        "market_created_at": market.get("createdAt"), "market_start_time": market.get("startDate"),
        "market_end_time": market.get("endDate"), "market_closed_time": market.get("closedTime"),
        "parent_closed_time": event.get("closedTime"), "official_settlement_time": None,
        "settlement_time_verified": False, "resolution_source": source,
        "question": market.get("question"), "rules": market.get("description", "")}


def main():
    config, _ = load_config()
    rows, issues = [], []
    for event in selected_events():
        event_rows = []
        for market in event["markets"]:
            try:
                event_rows.append(extract_market(event, market, config["station_timezones"]))
            except (ValueError, TypeError, KeyError) as exc:
                issues.append({"event_id": event["id"], "market_id": market.get("id"),
                               "stage": "extraction", "reason": str(exc)})
        complete = len(event_rows) == len(event["markets"]) and exhaustive_buckets(event_rows)
        one_winner = sum(r["gamma_won"] for r in event_rows) == 1
        consistent = len({(r["station_id"], r["event_date"], r["rules"], r["resolution_source"])
                          for r in event_rows}) == 1
        unique = len({r["token_id"] for r in event_rows}) == len(event_rows)
        for row in event_rows:
            row.update(bucket_set_valid=complete, gamma_one_winner=one_winner,
                       rules_consistent=consistent, token_mapping_unique=unique)
        if not all((complete, one_winner, consistent, unique)):
            issues.append({"event_id": event["id"], "stage": "extraction",
                           "reason": "invalid_bucket_set_or_winner_or_rules_or_tokens"})
        rows.extend(event_rows)
    if len({r["token_id"] for r in rows}) != len(rows):
        raise ValueError("A token appears in multiple parent events; cohort cannot be safely joined")
    write_json(PROCESSED / "markets.json", rows)
    write_csv(PROCESSED / "markets.csv", [{k: v for k, v in r.items() if k != "rules"} for r in rows])
    write_json(PROCESSED / "extraction_issues.json", issues)
    print(f"Extraction: {len(rows)} YES buckets; {len(issues)} issues")


if __name__ == "__main__":
    main()

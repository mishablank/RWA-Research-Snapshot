"""Collect public market observations. Revisions and outliers go to review."""

import argparse
import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
RWA = "https://app.rwa.xyz/"
LLAMA = "https://stablecoins.llama.fi/stablecoincharts/all"
LABELS = {
    "distributed": "Distributed Asset Value",
    "represented": "Represented Asset Value",
    "stablecoins": "Total Stablecoin Value",
    "treasuries": "Distributed Value",
    "commodities": "Distributed Value",
    "stocks": "Distributed Value",
    "credit": "Distributed Value",
    "real-estate": "Distributed Value",
    "buidl": "Total Asset Value",
    "usyc": "Total Asset Value",
    "usdc": "Market Cap",
    "usdc-holders": "Holders",
    "usdc-transfers": "Monthly Transfer Volume",
}
URLS = {
    key: RWA + (key if label == "Distributed Value" else "")
    for key, label in LABELS.items()
}
for key in ("buidl", "usyc", "usdc", "usdc-holders", "usdc-transfers"):
    URLS[key] = RWA + "assets/" + key.split("-")[0].upper()
URLS["llama"] = LLAMA


def fetch(url: str, limit: int = 36_000_000) -> bytes:
    req = Request(
        url, headers={"User-Agent": "RWAResearch/1.0 (+https://rwaresearch.info/)"}
    )
    with urlopen(req, timeout=25) as response:
        raw = response.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Response size limit exceeded")
    return raw


class VisibleText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in ("script", "style", "noscript", "template"):
            self.hidden += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript", "template"):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data: str) -> None:
        if not self.hidden and data.strip():
            self.parts.append(data.strip())


def dashboard(raw: bytes, path: str) -> dict:
    parser = VisibleText()
    parser.feed(raw.decode())
    text = " ".join(parser.parts)
    values = {}
    for key, label in LABELS.items():
        if URLS[key] != RWA + path:
            continue
        if key == "usdc-holders":
            holders = re.findall(r"\bHolders\s+([0-9,]+)\b", text)
            if len(holders) != 1:
                raise ValueError("Expected one holder count")
            values[key] = int(holders[0].replace(",", ""))
            continue
        matches = re.findall(
            re.escape(label) + r"\s*\$([0-9]+(?:\.\d+)?)\s*([MBT])\b", text
        )
        if len(matches) != 1:
            raise ValueError(f"Expected one {label}, found {len(matches)}")
        value, scale = matches[0]
        values[key] = int(Decimal(value) * {"M": 10**6, "B": 10**9, "T": 10**12}[scale])
    return values


def stablecoins(raw: bytes) -> dict:
    values = {}
    for item in json.loads(raw)[-121:]:
        day = datetime.fromtimestamp(int(item["date"]), UTC).date().isoformat()
        parts = item["totalCirculatingUSD"]
        if not parts.get("peggedUSD") or any(
            not math.isfinite(v) or v < 0 for v in parts.values()
        ):
            raise ValueError(f"Invalid USD components for {day}")
        if day in values:
            raise ValueError(f"Duplicate day {day}")
        values[day] = round(math.fsum(parts.values()))
    if not values:
        raise ValueError("Empty stablecoin series")
    return values


def merge(
    history: dict, key: str, values: dict, retrieved: str, *, live: bool = False
) -> list:
    issues = []
    series = history.setdefault(key, {})
    for day, value in sorted(values.items()):
        date.fromisoformat(day)
        prev = max((d for d in series if d < day), default=None)
        if day > retrieved[:10] or type(value) is not int or value <= 0:
            reason = "Invalid observation"
        elif day in series and series[day][0] == value:
            continue
        elif day in series and not (
            live and day == retrieved[:10] and retrieved > series[day][1]
        ):
            reason = "Source revision"
        elif any(
            abs(value - series[d][0]) * 5 > series[d][0]
            for d in (prev, day)
            if d in series
        ):
            reason = "Change exceeds 20%"
        else:
            series[day] = [value, retrieved]
            continue
        issues.append(
            {
                "series": key,
                "date": day,
                "value": value,
                "reason": reason,
                "retrieved": retrieved,
            }
        )
    return issues


def write_json(path: Path, data: object) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    )
    temp.replace(path)


def collect(history: dict, now: datetime, get=fetch) -> list:
    issues = []
    stamp = now.isoformat(timespec="seconds").replace("+00:00", "Z")
    today = now.date().isoformat()
    previous = {key: dict(rows) for key, rows in history.items()}

    def quarantine(day: str, keys: tuple, reason: str) -> None:
        values = {}
        for key in keys:
            if day not in history.get(key, {}):
                continue
            values[key] = history[key][day]
            if day in previous.get(key, {}):
                history[key][day] = previous[key][day]
            else:
                del history[key][day]
        issues.append({"reason": reason, "date": day, "readings": values})

    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {url: pool.submit(get, url) for url in sorted(set(URLS.values()))}
        for url, job in jobs.items():
            try:
                raw = job.result()
                if url == LLAMA:
                    # Use closed UTC days. A partial day's supply changes intraday.
                    values = {
                        k: v
                        for k, v in stablecoins(raw).items()
                        if k < today
                        and k >= (now.date() - timedelta(days=120)).isoformat()
                    }
                    if not values:
                        raise ValueError("No recent closed day")
                    issues.extend(merge(history, "llama", values, stamp))
                else:
                    values = dashboard(raw, url[len(RWA) :])
                    for key, value in values.items():
                        issues.extend(
                            merge(history, key, {today: value}, stamp, live=True)
                        )
            except (
                HTTPException,
                OSError,
                ValueError,
                KeyError,
                TypeError,
                OverflowError,
            ) as exc:
                issues.append({"source": url, "error": str(exc)})
    for key in URLS:
        last = max(history.get(key, {}), default=None)
        if not last or (now.date() - date.fromisoformat(last)).days > 2:
            issues.append({"series": key, "reason": "Missing or stale", "last": last})
    components = ("treasuries", "stocks", "commodities", "credit", "real-estate")
    if (
        today in history.get("distributed", {})
        and sum(history.get(k, {}).get(today, [0])[0] for k in components)
        > history["distributed"][today][0]
    ):
        quarantine(today, ("distributed", *components), "Components exceed total")
    for day in sorted(
        set(history.get("llama", {})) & set(history.get("stablecoins", {}))
    ):
        if day in previous.get("llama", set()) and day in previous.get(
            "stablecoins", set()
        ):
            continue
        if abs(history["llama"][day][0] / history["stablecoins"][day][0] - 1) > 0.1:
            quarantine(
                day,
                ("llama", "stablecoins"),
                "Stablecoin providers diverge over 10%. Check scope.",
            )
    return issues


def complete(history: dict, today: date) -> bool:
    yesterday = (today - timedelta(days=1)).isoformat()
    return yesterday in history.get("llama", {}) and all(
        today.isoformat() in history.get(key, {}) for key in LABELS
    )


def publishable(history: dict, today: date) -> bool:
    return today.isoformat() in history.get("distributed", {})


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--history", type=Path, default=ROOT / "observations.json")
    parser.add_argument(
        "--restore", type=Path, help="Merge previous run, prefer reviewed records"
    )
    parser.add_argument("--allow-partial", action="store_true")
    args = parser.parse_args()
    history = json.loads(args.history.read_text()) if args.history.exists() else {}
    if args.restore:
        for key, records in json.loads(args.restore.read_text()).items():
            history[key] = {**records, **history.get(key, {})}
        write_json(args.history, history)
        return
    now = datetime.now(UTC)
    issues = collect(history, now)
    write_json(args.history, history)
    write_json(args.history.with_name("collection-review.json"), issues)
    for key, series in history.items():
        print(
            key,
            len(series),
            max(series, default="missing"),
            series.get(max(series, default="")),
        )
    for issue in issues[:12]:
        print("Review", issue)
    if issues:
        if args.allow_partial and publishable(history, now.date()):
            print(
                f"::warning::{len(issues)} readings held for review. See market-state."
            )
            return
        print(f"{len(issues)} checks require review")
        raise SystemExit(1)


if __name__ == "__main__":
    main()

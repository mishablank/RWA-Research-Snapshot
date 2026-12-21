"""Generate the reader, dated market history and weekly RSS from reviewed inputs."""

import json
import xml.etree.ElementTree as ET
from datetime import UTC, date, datetime, timedelta
from email.utils import format_datetime
from html import escape

from collect import ROOT, URLS
from rwalib import Data, access_label, day_label, fmt_fig, fmt_usd, resolve

NAMES = {
    "distributed": "Transferable assets",
    "represented": "Ledger records only",
    "treasuries": "U.S. Treasury funds",
    "commodities": "Commodities",
    "stocks": "Stocks and ETFs",
    "stablecoins": "Stablecoins · RWA.xyz",
    "llama": "Stablecoins · DefiLlama",
    "credit": "Credit",
    "real-estate": "Real estate",
    "buidl": "BlackRock BUIDL · asset value",
    "usyc": "Circle USYC · asset value",
    "usdc": "USDC · market cap",
    "usdc-holders": "USDC · holder count",
    "usdc-transfers": "USDC · monthly transfer volume",
}
ARCHIVE = {
    "distributed": "rwaxyz-distributed-today",
    "represented": "rwaxyz-represented-today",
    "treasuries": "rwaxyz-treasuries-today",
    "stocks": "rwaxyz-stocks-today",
    "commodities": "rwaxyz-commodities-today",
    "stablecoins": "rwaxyz-stablecoins-today",
}


def history_for(data: Data, raw: dict) -> dict:
    history = {key: dict(raw.get(key, {})) for key in NAMES}
    if set(raw) - set(NAMES):
        raise ValueError("Unknown market series")
    for key, rows in history.items():
        for day, (value, stamp) in rows.items():
            retrieved = datetime.fromisoformat(stamp)
            if (
                retrieved.tzinfo is None
                or date.fromisoformat(day) > retrieved.date()
                or type(value) is not int
                or value <= 0
            ):
                raise ValueError(f"Invalid observation {key} {day}")
    for key, fid in ARCHIVE.items():
        f = data.figures[fid]
        history[key].setdefault(f["as_of"], [f["value_usd"], f["retrieved"]])
    if not history["llama"]:
        f = data.figures["defillama-stablecoins-today"]
        history["llama"][f["as_of"]] = [f["value_usd"], f["retrieved"]]
    return {k: v for k, v in history.items() if v}


def change(rows: dict, end: str, days: int) -> float | None:
    start = (date.fromisoformat(end) - timedelta(days=days)).isoformat()
    if start in rows and end in rows:
        return (rows[end][0] / rows[start][0] - 1) * 100
    return None


def briefings(data: Data, stats: dict, history: dict) -> list:
    latest = max(max(rows) for rows in history.values())
    end = date.fromisoformat(latest)
    end -= timedelta(days=(end.weekday() + 1) % 7)
    editions = []
    for week in range(18):
        stop = end - timedelta(weeks=week)
        stamp = stop.isoformat()
        start = (stop - timedelta(days=6)).isoformat()
        stories = []
        for r in reversed(data.d["revisions"]):
            if len(r["date"]) == 10 and start <= r["date"] <= stamp:
                name = (
                    data.desks[r["desk"]]["name"]
                    if r.get("desk")
                    else "Research update"
                )
                stories.append(
                    (
                        f"{name} · {resolve(r['change'], data, stats)}",
                        "research.html#revisions",
                    )
                )
        moves = []
        for key, rows in history.items():
            pct = change(rows, stamp, 7)
            if pct is None:
                continue
            value = (
                f"{rows[stamp][0]:,}"
                if key == "usdc-holders"
                else fmt_usd(rows[stamp][0])
            )
            changes = [f"{pct:+.2f}% in 7 days"]
            for days in (30, 90):
                delta = change(rows, stamp, days)
                if delta is not None:
                    changes.append(f"{delta:+.2f}% in {days} days")
            moves.append(
                (abs(pct), f"{NAMES[key]} · {value} ({', '.join(changes)})", URLS[key])
            )
        stories.extend((title, url) for _, title, url in sorted(moves, reverse=True))
        if stories:
            editions.append((stamp, stories[:5]))
    return editions


def rss(site: str, editions: list) -> str:
    root = ET.Element("rss", version="2.0")
    channel = ET.SubElement(root, "channel")
    for name, text in [
        ("title", "RWA Research weekly"),
        ("link", site),
        ("description", "Weekly changes in reported market data and research."),
    ]:
        ET.SubElement(channel, name).text = text
    for stamp, stories in editions:
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = f"Week ending {day_label(stamp)}"
        link = site + "#week-" + stamp
        ET.SubElement(item, "link").text = link
        ET.SubElement(item, "guid").text = link
        dt = datetime.fromisoformat(stamp).replace(tzinfo=UTC, hour=23, minute=59)
        ET.SubElement(item, "pubDate").text = format_datetime(dt, usegmt=True)
        ET.SubElement(item, "description").text = " • ".join(t for t, _ in stories)
    ET.indent(root)
    return ET.tostring(root, encoding="unicode", xml_declaration=True) + "\n"


def score(forecast: dict, outcome: dict) -> float | None:
    """Signed percentage error against an editor-matched year-end observation."""
    keys = (
        "metric",
        "asset_class",
        "scope",
        "includes_stablecoins",
        "includes_permissioned",
    )
    if (
        forecast["kind"] != "forecast"
        or outcome["kind"] != "today"
        or outcome["as_of"] != f"{forecast['horizon']}-12-31"
        or outcome["value_usd"] <= 0
        or any(forecast[k] != outcome[k] for k in keys)
        or forecast.get("low_usd") == forecast["value_usd"]
    ):
        return None
    return 100 * (forecast["value_usd"] / outcome["value_usd"] - 1)


def evidence(data: Data) -> str:
    blocks = []
    for key, f in data.figures.items():
        s = data.sources[f["source"]]
        source = "Secondary coverage" if s["provenance"] == "secondary" else "Publisher"
        direct = ""
        if s.get("original_url"):
            source = access_label(s)
            direct = f' · <a href="{escape(s["original_url"])}">Publisher original (access varies)</a>'
        dates = [f"Published {f['published']}"]
        if f["horizon"]:
            dates.append(f"Forecast for {f['horizon']}")
        if f["kind"] == "today":
            dates.append("Measured " + (f["as_of"] or "on an unspecified date"))
        if f.get("retrieved"):
            dates.append("Retrieved " + f["retrieved"])
        extra = ""
        if f.get("excerpt"):
            extra += f"<blockquote>{escape(f['excerpt'])}</blockquote>"
        for other in data.figures.values():
            if other.get("superseded_by") == key:
                extra += f'<a href="#claim-{other["id"]}">Earlier estimate {fmt_fig(other)}</a> '
        if f.get("superseded_by"):
            extra += f'<a href="#claim-{f["superseded_by"]}">Superseded · see replacement</a>'
        amount = fmt_fig(f)
        if f.get("low_usd") == f["value_usd"]:
            amount += "–" + fmt_usd(f["high_usd"])
        locator = escape(f.get("locator", "Exact passage not recorded"))
        blocks.append(f'''<details id="claim-{key}" class="claim"><summary>{escape(data.label(f))} · {amount} · {f["horizon"] or f["as_of"] or f["published"]}</summary>
<p>{escape(f["definition"])}</p><small>{" · ".join(dates)}</small>
<p>{escape(source)} · <a href="{escape(s["url"])}">{escape(s["publisher"])} · {escape(s["title"])}</a>{direct}</p>
<small>{locator}</small> {extra}</details>''')
    return "\n".join(blocks)


def outputs(data: Data, stats: dict, raw: dict) -> dict:
    history = history_for(data, raw)
    site = data.d["meta"]["site"]
    editions = briefings(data, stats, history)
    digest = []
    for i, (stamp, stories) in enumerate(editions):
        links = "".join(
            f'<li><a href="{escape(url)}">{escape(title)}</a></li>'
            for title, url in stories
        )
        digest.append(
            f'<details id="week-{stamp}" {"open" if not i else ""}><summary>Week ending {day_label(stamp)}</summary><ul>{links}</ul></details>'
        )
    if not digest:
        digest.append("<p>Waiting for a complete week of comparable observations.</p>")
    payload = {
        "history": {
            k: {day: v for day, (v, _) in sorted(rows.items())[-150:]}
            for k, rows in history.items()
        },
        "names": NAMES,
        "scopes": {key: scope["label"] for key, scope in data.scopes.items()},
        "urls": URLS,
        "scores": {
            k: score(f, data.figures[f["outcome"]])
            for k, f in data.figures.items()
            if f.get("outcome")
        },
        "figures": data.figures,
        "questions": data.questions,
        "positions": data.d["positions"],
        "sources": {
            k: [s["publisher"], s["url"], access_label(s)]
            for k, s in data.sources.items()
        },
        "desks": {k: s["name"] for k, s in data.desks.items()},
    }
    latest = max(history["distributed"])
    replacements = {
        "date": day_label(latest),
        "value": f"${history['distributed'][latest][0] / 1e9:.2f}B",
        "edition": stats["updated"],
        "reports": stats["reports_read"],
        "digest": "\n".join(digest),
        "claims": evidence(data),
        "payload": json.dumps(
            payload, ensure_ascii=False, separators=(",", ":")
        ).replace("<", "\\u003c"),
    }
    home = (ROOT / "tools/home.html").read_text()
    for key, value in replacements.items():
        home = home.replace("{{" + key + "}}", value)
    return {
        "public/index.html": home,
        "public/feed.xml": rss(site, editions),
        "public/observations.json": json.dumps(
            {
                "sources": URLS,
                "series": history,
                "labels": NAMES,
                "columns": ["value", "retrieved_utc"],
                "unit": "USD except usdc-holders (count)",
                "dates": "DefiLlama (llama) uses closed UTC dates. RWA.xyz keys are dashboard reading dates.",
            },
            sort_keys=True,
            indent=2,
        )
        + "\n",
    }

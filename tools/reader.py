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


BREAKS = {
    "represented": {
        "2026-12-22": "RWA.xyz reported a sharp drop in ledger-only records on 22 Dec 2026. "
        "The cause is unconfirmed. Changes spanning this date are withheld."
    }
}


def change(rows: dict, end: str, days: int, key: str = "") -> float | None:
    start = (date.fromisoformat(end) - timedelta(days=days)).isoformat()
    if any(start < day <= end for day in BREAKS.get(key, {})):
        return None
    if start in rows and end in rows:
        return (rows[end][0] / rows[start][0] - 1) * 100
    return None


def briefings(data: Data, stats: dict, history: dict) -> list:
    latest = max(max(rows) for rows in history.values())
    end = date.fromisoformat(latest)
    end -= timedelta(days=(end.weekday() + 1) % 7)
    editions = []
    issue = "2026-12-22"
    for week in range(18):
        stop = end - timedelta(weeks=week)
        stamp = stop.isoformat()
        start = (stop - timedelta(days=6)).isoformat()
        stories = []
        for r in reversed(data.d["revisions"]):
            if (
                len(r["date"]) == 10
                and start <= r["date"] <= stamp
                and r["date"] != issue
            ):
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
            pct = change(rows, stamp, 7, key)
            if pct is None:
                continue
            value = (
                f"{rows[stamp][0]:,}"
                if key == "usdc-holders"
                else fmt_usd(rows[stamp][0])
            )
            changes = [f"{pct:+.2f}% in 7 days"]
            for days in (30, 90):
                delta = change(rows, stamp, days, key)
                if delta is not None:
                    changes.append(f"{delta:+.2f}% in {days} days")
            moves.append(
                (abs(pct), f"{NAMES[key]} · {value} ({', '.join(changes)})", URLS[key])
            )
        stories.extend((title, url) for _, title, url in sorted(moves, reverse=True))
        if stories:
            editions.append((stamp, stories[:5]))
    if (
        (end - timedelta(weeks=17)).isoformat()
        <= issue
        <= max(latest, data.d["meta"]["updated"])
    ):
        editions.append(
            (
                issue,
                [
                    (
                        f"26 Nov to 21 Dec · Treasury funds gained {stats['treasury_gain']} while the transferable market grew by {stats['market_gain']}.",
                        "#treasury-shift",
                    ),
                    (
                        "Two measures of market growth · Why Birdeye and The Block disagree",
                        "#market-gap",
                    ),
                    (
                        "Which funds can you redeem on time? Compare Solana token ratings.",
                        "#funds",
                    ),
                    (
                        "What rights move with a token? Two SEC staff letters explained.",
                        "#ownership",
                    ),
                ],
            )
        )
    return sorted(editions, reverse=True)


def issue_title(stamp: str) -> str:
    prefix = (
        "Week ending "
        if date.fromisoformat(stamp).weekday() == 6
        else "Research update · "
    )
    return prefix + day_label(stamp)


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
        ET.SubElement(item, "title").text = issue_title(stamp)
        link = site + "#week-" + stamp
        ET.SubElement(item, "link").text = link
        ET.SubElement(item, "guid").text = link
        dt = datetime.fromisoformat(stamp).replace(tzinfo=UTC)
        if dt.weekday() == 6:
            dt = dt.replace(hour=23, minute=59)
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


def fund_table(data: Data) -> str:
    rows = []
    for f in data.d["funds"]:
        term = {
            k: escape(v or "Unverified") for k, v in f.items() if k != "minimum_usd"
        }

        minimum = (
            f"${f['minimum_usd']:,}" if f["minimum_usd"] is not None else "Unverified"
        )
        token = term["token"]
        terms = ""
        if f["terms_url"]:
            terms = f'<a href="{term["terms_url"]}">Check {token} terms ↗</a>'
        rows.append(f"""<details class="fund" data-rating="{term["rating"]}">
<summary><b>{token}</b><span>{term["manager"]}<small>{term["strategy"]} · {term["platform"]}</small></span><strong>{term["rating"]}</strong></summary>
<dl><div><dt>Eligibility</dt><dd>{term["eligibility"]}</dd></div>
<div><dt>Minimum</dt><dd>{minimum}</dd></div>
<div><dt>Fee detail</dt><dd>{term["fee"]}</dd></div>
<div><dt>Redemption</dt><dd>{term["redemption"]}</dd></div></dl>
<small>{term["network"]} · Checked {day_label(f["checked"])} {terms}</small></details>""")
    return "\n".join(rows)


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
            f'<details id="week-{stamp}" {"open" if not i else ""}><summary>{issue_title(stamp)}</summary><ul>{links}</ul></details>'
        )
    if not digest:
        digest.append("<p>Waiting for a complete week of comparable observations.</p>")
    payload = {
        "history": {
            k: {day: v for day, (v, _) in sorted(rows.items())[-150:]}
            for k, rows in history.items()
        },
        "names": NAMES,
        "breaks": BREAKS,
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
        "funds": fund_table(data),
        "stock_remainder": fmt_usd(
            round(data.figures["stock-volume"]["value_usd"] * 0.2)
        ),
        **{f"url_{k}": escape(v["url"]) for k, v in data.sources.items()},
        **{f"stat_{k}": escape(v) for k, v in stats.items()},
        **{f"fig_{k}": fmt_fig(v) for k, v in data.figures.items()},
        "payload": json.dumps(
            payload, ensure_ascii=False, separators=(",", ":")
        ).replace("<", "\\u003c"),
    }
    home = (ROOT / "tools/home.html").read_text()
    for key, value in replacements.items():
        home = home.replace("{{" + key + "}}", value)
    if "{{" in home:
        raise ValueError("Unresolved homepage template value")
    return {
        "public/index.html": home,
        "public/feed.xml": rss(site, editions),
        "public/observations.json": json.dumps(
            {
                "sources": URLS,
                "series": history,
                "labels": NAMES,
                "breaks": BREAKS,
                "columns": ["value", "retrieved_utc"],
                "unit": "USD except usdc-holders (count)",
                "dates": "DefiLlama (llama) uses closed UTC dates. RWA.xyz keys are dashboard reading dates.",
            },
            sort_keys=True,
            indent=2,
        )
        + "\n",
    }

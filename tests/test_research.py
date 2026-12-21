import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import collect
import discover
import reader
import render
import validate
from rwalib import Data, compute_stats


@pytest.fixture()
def data() -> Data:
    return Data(json.loads((ROOT / "data.json").read_text()))


def test_dashboard_reads_only_visible_labels() -> None:
    html = (
        b"<script>Distributed Value $99T</script><p>Distributed Value</p><p>$15.23B</p>"
    )
    assert collect.dashboard(html, "treasuries") == {"treasuries": 15230000000}
    with pytest.raises(ValueError):
        collect.dashboard(b"<p>New definition</p>", "treasuries")


def test_defillama_sums_usd_values_only() -> None:
    row = {
        "date": "1797811200",
        "totalCirculating": {"peggedJPY": 999},
        "totalCirculatingUSD": {"peggedUSD": 100, "peggedJPY": 20},
    }
    assert collect.stablecoins(json.dumps([row]).encode()) == {"2026-12-21": 120}
    row["totalCirculatingUSD"] = {}
    with pytest.raises(ValueError):
        collect.stablecoins(json.dumps([row]).encode())


def test_quarantine_keeps_previous_observations() -> None:
    history = {"distributed": {"2026-12-18": [100, "old"]}}
    assert (
        collect.merge(
            history, "distributed", {"2026-12-19": 103}, "2026-12-21T00:00:00Z"
        )
        == []
    )
    for date, n in [
        ("2026-12-19", 104),
        ("2026-12-20", 500),
        ("2026-12-22", 105),
        ("2026-12-21", -1),
    ]:
        assert collect.merge(history, "distributed", {date: n}, "2026-12-21T00:00:00Z")
    assert list(history["distributed"]) == ["2026-12-18", "2026-12-19"]
    assert history["distributed"]["2026-12-19"][0] == 103


def test_provenance_and_forecasts(data: Data) -> None:
    validate.errors.clear()
    validate.check_integrity(data)
    assert not validate.errors
    for p in data.d["positions"]:
        if "value" in p:
            assert data.sources[p["source"]]["desk"] == p["desk"]
    assert all(
        data.figures[r["figure"]]["horizon"] == 2030
        for r in data.d["views"]["chart_forecast"]
    )
    assert not any(r.get("alt") for rows in data.d["views"].values() for r in rows)
    data.d["positions"][1]["source"] = "sc-owning-rails"
    validate.check_integrity(data)
    assert validate.errors
    validate.errors.clear()


def test_no_mixed_scopes_or_dates(data: Data) -> None:
    s = compute_stats(data)
    assert s["fc_spread"] == "35"
    assert "sc-2028" not in render.build_blob(data, s)
    assert "2026-03" in render.build_blob(data, s)


def test_feed_extract_and_duplicate() -> None:
    raw = b"<rss><channel><item><title>Tokenized bonds</title><link>https://www.bis.org/a?utm_source=aa</link></item></channel></rss>"
    assert discover.links(raw, "https://www.bis.org/rss") == [
        ("Tokenized bonds", "https://www.bis.org/a")
    ]
    claim = discover.extract(
        "We forecast tokenized bonds could reach $1.2 trillion by 2030.", 3
    )[0]
    assert claim["value_usd"] == 1200000000000
    assert claim["page"] == 3 and claim["horizon"] == 2030
    assert claim["status"] == "pending"
    assert discover.extract("GDP was $50 billion.", 1) == []


def test_weekly_does_not_interpolate() -> None:
    rows = {"2026-12-13": [90, ""], "2026-12-14": [100, ""], "2026-12-21": [110, ""]}
    assert reader.change(rows, "2026-12-21", 7) == pytest.approx(10)
    assert reader.change(rows, "2026-12-21", 30) is None
    del rows["2026-12-14"]
    assert reader.change(rows, "2026-12-21", 7) is None


def test_all_claims_and_guides_published(data: Data) -> None:
    html = (ROOT / "public/index.html").read_text()
    assert all(f'id="claim-{key}"' in html for key in data.figures)
    assert html.count('class="guide"') == 6
    assert "feed.xml" in html
    feed = ET.parse(ROOT / "public/feed.xml")
    items = feed.findall("./channel/item")
    assert items and len({i.findtext("guid") for i in items}) == len(items)


def test_retains_good_snapshot_when_feed_breaks() -> None:
    from datetime import UTC, datetime

    history = {"distributed": {"2026-12-18": [100, "old"]}}

    def fail(url: str) -> bytes:
        raise OSError("offline")

    issues = collect.collect(history, datetime(2026, 12, 21, tzinfo=UTC), fail)
    assert history["distributed"] == {"2026-12-18": [100, "old"]}
    assert any(i.get("reason") == "Missing or stale" for i in issues)


def test_doc_scan_is_private_and_idempotent() -> None:
    queue = {}
    raw = b"<p>Tokenization could reach USD 100 billion by 2030.</p>"
    for _ in range(2):
        discover.scan(raw, "Report", "https://example.org/a", queue, [])
    assert len(queue) == 1
    old = next(iter(queue))
    assert queue[old]["claims"][0]["status"] == "pending"
    discover.scan(
        raw.replace(b"100", b"200"), "Report", "https://example.org/a", queue, []
    )
    assert list(queue.values())[-1]["previous"] == old
    assert not (ROOT / "public/review.json").exists()


def test_pdf_links_restricted_to_publisher() -> None:
    doc = discover.Documents("https://example.org/a")
    doc.feed(
        '<a href="https://external.invalid/a.pdf">ignored</a><a href="/r.pdf">Report</a>'
    )
    assert doc.files == ["/r.pdf"]


def test_chart_table_consistency(data: Data) -> None:
    data.d["tables"]["forecast"].pop()
    validate.errors.clear()
    validate.check_integrity(data)
    assert any("chart and table" in err for err in validate.errors)
    validate.errors.clear()


def test_reject_bad_history(data: Data) -> None:
    with pytest.raises(ValueError):
        reader.history_for(
            data, {"llama": {"2026-11-30": [42, "2026-11-29T00:00:00Z"]}}
        )
    with pytest.raises(ValueError):
        reader.history_for(data, {"other": {}})


def test_data_always_matches_public_copy(data: Data) -> None:
    raw = json.loads((ROOT / "observations.json").read_text())
    assert json.loads((ROOT / "public/observations.json").read_text())[
        "series"
    ] == reader.history_for(data, raw)
    assert json.loads((ROOT / "public/data.json").read_text()) == data.d


def test_freshness_and_footprint() -> None:
    import gzip

    assets = ["index.html", "reader.js", "reader.css", "fonts/reader.woff2"]
    assert (
        sum(
            len(gzip.compress((ROOT / "public" / file).read_bytes())) for file in assets
        )
        < 100_000
    )
    assert not validate.usd_ok(100_000_000_000, {101_000_000_000})


def test_score_only_matching_observations(data: Data) -> None:
    forecast = data.figures["binance-2030-base"]
    assert reader.score(forecast, data.figures["binance-today"]) is None
    outcome = dict(
        data.figures["binance-today"], as_of="2030-12-31", value_usd=500_000_000_000
    )
    assert reader.score(forecast, outcome) == pytest.approx(32.2)
    assert reader.score(forecast, dict(outcome, includes_stablecoins=True)) is None
    assert reader.score(forecast, dict(outcome, asset_class="equities")) is None


def test_thin_sources_and_stored_stamps(data: Data) -> None:
    selected = data.figures["binance-2030-base"]
    selected["excerpt"] = "test"
    validate.errors.clear()
    validate.check_integrity(data)
    assert any("locator" in x for x in validate.errors)
    validate.errors.clear()


def test_usdc_units_are_separate() -> None:
    raw = b"Market Cap $68.43B Holders 60,270,059 Monthly Transfer Volume $9.94T"
    values = collect.dashboard(raw, "assets/USDC")
    assert values == {
        "usdc": 68_430_000_000,
        "usdc-holders": 60_270_059,
        "usdc-transfers": 9_940_000_000_000,
    }


def test_matrix_links_every_figure(data: Data) -> None:
    matrix = render.build_matrix(data, compute_stats(data))
    for position in data.d["positions"]:
        for key in position.get("figures", []):
            assert f'href="index.html#claim-{key}"' in matrix
    assert "DeFi only" in matrix


def test_range_endpoints_visible_in_evidence(data: Data) -> None:
    html = reader.evidence(data)
    assert "$1.5T–$2T" in html.split('id="claim-db-2030"')[1].split("</summary>")[0]


def test_missing_history_does_not_publish_invalid_links(data: Data) -> None:
    history = reader.history_for(data, {})
    assert "treasuries" in history
    assert "credit" not in history
    assert "llama" in history


def test_standard_chartered_distinguishes_crypto_and_stablecoins(data: Data) -> None:
    assert data.figures["sc-2028"]["includes_stablecoins"] is True
    assert data.figures["sc-defi-2030"]["metric"] == "defi_deployed"
    assert data.figures["sc-defi-2030"]["source"] == "sc-owning-rails"


def test_daily_refresh_handles_history_and_source_revisions() -> None:
    from datetime import UTC, datetime, timedelta

    start = datetime(2026, 12, 21, tzinfo=UTC)
    history = {}
    total = 100
    coin = 100

    def feeds(url: str) -> bytes:
        if url == collect.LLAMA:
            return json.dumps(
                [
                    {
                        "date": (start + timedelta(days=i)).timestamp(),
                        "totalCirculatingUSD": {"peggedUSD": coin * 10**9},
                    }
                    for i in (-1, 0, 1)
                ]
            ).encode()
        if url == collect.RWA:
            return (
                f"Distributed Asset Value ${total}B Represented Asset Value $1T "
                "Total Stablecoin Value $100B"
            ).encode()
        if url == collect.URLS["usdc"]:
            return b"Market Cap $68B Holders 600 Monthly Transfer Volume $1T"
        if "assets/" in url:
            return b"Total Asset Value $3B"
        return b"Distributed Value $10B"

    assert collect.collect(history, start, feeds) == []
    assert set(history) == set(collect.URLS)
    assert set(history["llama"]) == {"2026-12-20"}
    total = 103
    assert collect.collect(history, start + timedelta(days=1), feeds) == []
    assert len(history["distributed"]) == 2
    assert history["distributed"]["2026-12-21"][0] == 100 * 10**9
    total = 105
    coin = 115
    issues = collect.collect(history, start + timedelta(days=2), feeds)
    assert any(i.get("reason") == "Source revision" for i in issues)
    assert any("diverge" in i.get("reason", "") for i in issues)
    assert history["llama"]["2026-12-21"][0] == 100 * 10**9
    assert "2026-12-22" not in history["llama"]


def test_live_snapshot_reruns_preserve_closed_values() -> None:
    stamp = "2026-12-21T07:20:00Z"
    day = stamp[:10]
    history = {"distributed": {day: [100, stamp]}, "llama": {day: [100, stamp]}}
    now = "2026-12-21T16:20:00Z"
    assert not collect.merge(history, "distributed", {day: 105}, now, live=True)
    assert history["distributed"][day] == [105, now]
    assert collect.merge(history, "distributed", {day: 150}, now, live=True)
    assert collect.merge(
        history, "distributed", {day: 108}, "2026-12-22T01:00:00Z", live=True
    )
    assert collect.merge(history, "llama", {day: 110}, now)
    assert history["distributed"][day] == [105, now]
    assert history["llama"][day] == [100, stamp]


def test_quarantine_restores_prior_same_day_readings() -> None:
    from datetime import UTC, datetime

    stamp = "2026-12-21T07:20:00Z"
    day = stamp[:10]
    history = {
        "distributed": {day: [100 * 10**9, stamp]},
        "credit": {day: [98 * 10**9, stamp]},
    }

    def feed(url: str) -> bytes:
        if url == collect.RWA:
            return b"Distributed Asset Value $96B Represented Asset Value $1T Total Stablecoin Value $100B"
        if url == collect.URLS["credit"]:
            return b"Distributed Value $99B"
        raise OSError("unavailable")

    issues = collect.collect(history, datetime(2026, 12, 21, 16, tzinfo=UTC), feed)
    assert any(i.get("reason") == "Components exceed total" for i in issues)
    assert history["distributed"][day] == [100 * 10**9, stamp]
    assert history["credit"][day] == [98 * 10**9, stamp]

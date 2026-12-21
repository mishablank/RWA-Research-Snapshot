"""Build a private queue from publisher feeds, public reports and local PDFs."""

import argparse
import hashlib
import io
import json
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from collect import ROOT, VisibleText, fetch, write_json

FEEDS = (
    "https://www.bis.org/doclist/bispapers.rss",
    "https://www.bis.org/doclist/bis_fsi_publs.rss",
    "https://www.sec.gov/news/pressreleases.rss",
    "https://www.fsb.org/feed/",
    "https://panteracapital.com/feed/",
)
TOPIC = re.compile(
    r"tokeni[sz]|stablecoin|real.world asset|\bRWAs?\b|digital assets?|distributed ledger|blockchain",
    re.IGNORECASE,
)
MONEY = re.compile(
    r"(?:USD\s*|\$\s*)([\d,]+(?:\.\d+)?)\s*(million|billion|trillion|mn|bn|tn|[mbt])\b",
    re.IGNORECASE,
)


def links(raw: bytes, url: str) -> list:
    result = {}
    for item in ET.fromstring(raw).iter():
        if item.tag.split("}")[-1] not in ("item", "entry"):
            continue
        title = item.findtext("{*}title") or ""
        link = item.find("{*}link")
        if link is None or not TOPIC.search(" ".join(item.itertext())):
            continue
        href = link.get("href") or link.text or ""
        dest = urlsplit(urljoin(url, href.strip()))
        if not href or dest.scheme != "https" or dest.netloc != urlsplit(url).netloc:
            continue
        query = "&".join(x for x in dest.query.split("&") if not x.startswith("utm_"))
        result[dest._replace(query=query, fragment="").geturl()] = title.strip()
    return [(title, href) for href, title in result.items()]


def extract(text: str, page: int | None) -> list:
    candidates = []
    for sentence in re.split(r"(?<=[.!?])\s+", " ".join(text.split())):
        if not TOPIC.search(sentence):
            continue
        for match in MONEY.finditer(sentence):
            amount, unit = match.groups()
            value = (
                float(amount.replace(",", ""))
                * 10 ** {"m": 6, "b": 9, "t": 12}[unit[0].lower()]
            )
            years = re.findall(
                r"\b(?:by|in|through)\s+(20\d\d)\b", sentence, re.IGNORECASE
            )
            candidates.append(
                {
                    "status": "pending",
                    "page": page,
                    "value_usd": round(value),
                    "horizon": int(years[0]) if len(years) == 1 else None,
                    "excerpt": sentence[
                        max(0, match.start() - 160) : match.end() + 180
                    ],
                }
            )
    return candidates


class Documents(VisibleText):
    def __init__(self, origin: str) -> None:
        super().__init__()
        self.origin = origin
        self.files = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        super().handle_starttag(tag, attrs)
        if tag != "a" or self.hidden:
            return
        dest = urlsplit(urljoin(self.origin, dict(attrs).get("href") or ""))
        if (
            dest.scheme == "https"
            and dest.netloc == urlsplit(self.origin).netloc
            and dest.path.lower().endswith(".pdf")
            and dest.path not in self.files
        ):
            self.files.append(dest.path)


def scan(raw: bytes, title: str, url: str, queue: dict, figures: list) -> None:
    if raw.startswith(b"%PDF"):
        from pypdf import PdfReader

        pdf = PdfReader(io.BytesIO(raw))
        if len(pdf.pages) > 500:
            digest = hashlib.sha256(raw).hexdigest()
            queue.setdefault(
                digest,
                {
                    "title": title,
                    "url": url,
                    "retrieved": datetime.now(UTC).date().isoformat(),
                    "status": "manual",
                    "reason": "Over 500 pages",
                    "claims": [],
                },
            )
            return
        pages = [(i, page.extract_text() or "") for i, page in enumerate(pdf.pages, 1)]
    else:
        parser = VisibleText()
        parser.feed(raw.decode(errors="replace"))
        pages = [(None, " ".join(parser.parts))]
    text = " ".join(t for _, t in pages)
    digest = hashlib.sha256(
        " ".join(text.split()).encode() if text.strip() else raw
    ).hexdigest()
    if digest in queue:
        return
    claims = [claim for page, t in pages for claim in extract(t, page)]
    for claim in claims:
        claim["possible_matches"] = [
            f["id"]
            for f in figures
            if f["value_usd"] == claim["value_usd"] and f["horizon"] == claim["horizon"]
        ]
    prior = [k for k in queue if queue[k]["url"] == url]
    queue[digest] = {
        "title": title,
        "url": url,
        "retrieved": datetime.now(UTC).date().isoformat(),
        "status": "pending",
        "previous": max(prior, key=lambda k: queue[k]["retrieved"], default=None),
        "needs_ocr": not text.strip(),
        "claims": claims,
    }


def main() -> None:
    from pypdf.errors import PdfReadError

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "documents", nargs="*", type=Path, help="Local PDF or HTML documents"
    )
    parser.add_argument("--queue", type=Path, default=ROOT / "review.json")
    parser.add_argument("--feed", action="append")
    args = parser.parse_args()
    queue = json.loads(args.queue.read_text()) if args.queue.exists() else {}
    figures = json.loads((ROOT / "data.json").read_text())["figures"]
    before = len(queue)
    for doc in args.documents:
        scan(
            doc.read_bytes(),
            doc.stem,
            doc.as_uri() if doc.is_absolute() else doc.resolve().as_uri(),
            queue,
            figures,
        )
    failures = []
    fetched = set()
    if not args.documents or args.feed:
        for feed in args.feed or FEEDS:
            try:
                items = links(fetch(feed, 4_000_000), feed)
            except (OSError, ValueError, ET.ParseError) as exc:
                failures.append((feed, str(exc)))
                continue
            for title, url in items[:10]:
                try:
                    if url in fetched:
                        continue
                    raw = fetch(url)
                    fetched.add(url)
                    scan(raw, title, url, queue, figures)
                    if not raw.startswith(b"%PDF"):
                        page = Documents(url)
                        page.feed(raw.decode(errors="replace"))
                        for path in page.files[:1]:
                            pdf = urljoin(url, path)
                            if pdf not in fetched:
                                fetched.add(pdf)
                                document = fetch(pdf)
                                if not document.startswith(b"%PDF"):
                                    raise ValueError("Expected a PDF attachment")
                                scan(document, title, pdf, queue, figures)
                except (OSError, ValueError, ET.ParseError, PdfReadError) as exc:
                    failures.append((url, str(exc)))
    write_json(args.queue, queue)
    print(f"{len(queue) - before} new documents, {len(queue)} total")
    for url, error in failures:
        print(f"Review {url} ({error})")
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

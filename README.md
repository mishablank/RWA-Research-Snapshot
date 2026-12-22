# RWA Research

[Reader](https://rwaresearch.info/) · [Research edition](public/research.html) · [Source register](SOURCES.md) · [Data dictionary](DATA.md)

The homepage answers what the market includes, how it has changed and which forecasts use comparable definitions. The long-form report covers the December 2026 editorial edition. Old section links such as `/#forecast` open that edition.

## Run and verify

Python 3.11 or newer. The public site is static and the generator uses the standard library. PDF extraction uses pypdf. Use a virtual environment for local work.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python tools/validate.py
python tools/render.py
python tools/render.py --check
python -m pytest -q
node --check public/reader.js
python -m http.server 8764 --bind 127.0.0.1 --directory public
```

Open [the homepage](http://127.0.0.1:8764/) or [the report](http://127.0.0.1:8764/research.html). To run the browser regression tests with gstack, navigate to each page in a fresh tab, then run `browse eval "$PWD/tests/browser.js"` at 320, 390 and 1280 pixels. The script changes local filters and opens details. Reload between tests.

## Data collection

Run `python tools/collect.py` for public dashboard readings and DefiLlama history. No credentials are needed. The collector reads visible headings on the [RWA.xyz dashboard](https://app.rwa.xyz/) and category and product pages. These values are rounded at the source. A timestamp records when we saw a reading. Underlying assets can have different valuation dates. A page or methodology change requires human inspection.

[DefiLlama history](https://stablecoins.llama.fi/stablecoincharts/all) uses the sum of USD-converted circulating values across pegs on closed UTC days. The collector checks the trailing 120 days, keeps older observations and quarantines conflicting revisions. The historical DefiLlama chart can differ from the archived dashboard reading.

- `observations.json` holds one value and retrieval timestamp per series and date. USD is the default unit. USDC holders are a count. Monthly transfer volume measures activity over a period. Product, asset-class and market totals overlap.
- The collector writes exceptions to `collection-review.json` and exits nonzero. Missing labels, invalid values, stale series, day-to-day changes over 20%, component totals exceeding the market, revisions to closed dates and cross-provider stablecoin differences over 10% trigger review. Changes in methodology can also move totals without any change in assets. Reruns during the same UTC day can update a live dashboard value within the same 20% limit. These thresholds are review heuristics.
- Compare the original source and any flagged record before updating a reviewed value in `observations.json`. The daily workflow reads accepted history from Git. To merge missing dates from an older artifact manually, use `python tools/collect.py --restore previous/observations.json`. Checked-in values take precedence.
- `tools/reader.py` combines observations with dated historical records. It writes `public/observations.json` with source URLs and labels. It embeds up to 150 dates per series in the reader. A historical chart shows gaps, and percentages require a matching date exactly 7, 30 or 90 days earlier.
- The calculator combines disjoint RWA.xyz reporting categories from one reading date. A single asset class replaces the transferable total. Provider totals never get added together. Record-keeping, chain permission and investor eligibility are separate concepts. Underlying collateral may overlap. See [RWA.xyz definitions](https://docs.rwa.xyz/api/homepage-queries).
- The weekly briefing and `public/feed.xml` group up to five observations or editorial revisions per week ending Sunday, prioritizing dated revisions and then absolute weekly changes. Only dates with evidence appear. Subscribe through an RSS reader.

## December 2026 edition

The Treasury comparison uses the reviewed 26 Nov and 21 Dec snapshots. The 22 Dec represented-value discontinuity was checked against the public dashboard. Its cause is unknown. `tools/reader.py` records this break for the chart, returns, weekly RSS and downloadable series. Avoid drawing a line or calculating a change across it.

The 73-report count adds Birdeye’s annual study, the St. Louis Fed explainer and Project Harmonia. The source register also links supporting documents. The `funds` collection records the 11 named rows in Harmonia’s table, with a separate terms URL and check date where available. Null fees, terms and minimums mean unverified. The stock activity example applies a rounded exclusion share to a single trading day. Market size, trading volume and securitized loan collateral use separate metrics.

## Research discovery and review

```bash
python tools/discover.py
python tools/discover.py --feed https://www.bis.org/doclist/bispapers.rss
python tools/discover.py /path/to/report.pdf
```

The discovery tool checks BIS, SEC, FSB and Pantera feeds. It reads up to ten matching links per feed and the first linked PDF on the publisher domain. It identifies content by a text digest and records changed versions. Local PDFs and HTML are also supported. It flags scanned documents for OCR and documents over 500 pages for manual review.

`review.json` contains candidate claims with excerpts, locators, possible matches and status. Rule-based extraction recognizes English USD amounts and possible years. It can confuse dates and targets. It never changes the canonical dataset. Neither review file is served. The GitHub workflow only scans public feeds. Treat its artifacts as visible to anyone with repository Actions access.

1. Verify the claim against the original passage and record publication, observation and retrieval dates separately. Inspect the scenario, unit, inclusions, asset class and any overlap. Discard duplicates and unrelated claims.
2. Add the approved source to `data.json` with its publisher, stable ID, URL and provenance. Record secondary coverage explicitly. Extend the editorial window and metadata when publishing a new edition.
3. Add a figure with the source ID, definition, retrieval date, locator and a short verified excerpt when available. A view can use `{fig:ID}` and `{stat:NAME}`. Insert article figures using paired `<!-- gen:f_ID -->` and `<!-- /gen:f_ID -->` markers. The renderer turns these into links to individual evidence records. Older records without a saved passage are labeled.
4. Update the relevant views, tables, matrix and revisions. For stances supply a specific source from the same desk. For changed projections preserve the original as superseded, set `superseded_by` and keep both records. Mark the candidate reviewed locally. Review state is separate from editorial approval.
5. Run validation, generation and tests. Run `python tools/validate.py --links` for the optional concurrent source check. For a publisher report page or archive, set `link_kind`, place the verified reader destination in `url` and retain the direct publisher link in `original_url`. The checker requires the report title and a link back to the exact original. Archived text must include the saved excerpts. A failed alternate page blocks the check. If the verified page passes but the direct publisher request fails, the checker reports a warning. Check publisher restrictions in a browser.

## Forecasts and comparisons

The main chart excludes off-horizon projections and exceptional scenarios. The explorer still exposes other forecasts and explicitly labeled scenarios. Historical readings carry observation dates when available. The chart and its active table must reference the same figures. Matrix gaps mean no answer was extracted.

The tracker displays each revision and computes growth to December 31 of the target year only where a relevant benchmark exists. These are illustrative paths, not investment returns. To score a mature forecast, set its `outcome` to an editor-confirmed year-end observation with matching scope, unit, asset class and inclusion flags. Signed error is 100 times (forecast divided by observed value minus one). The score excludes low endpoints of published ranges. No elapsed time or benchmark alone establishes a matched outcome.

## Publishing

Edit `tools/home.html`, `public/reader.css` and `public/reader.js` for the reader. Edit `public/research.html` outside generated regions for the report. Run `python tools/render.py` after changes to data, templates or generators. Only `public/` is served. The reader uses one static Fraunces instance at weight 460 with the other axes at default and system sans-serif. The full report retains the variable fonts.

The data-check workflow runs on PRs and main pushes. The weekly link check runs separately. The refresh workflow runs daily at 07:20 UTC (14:20 Bangkok). Fallbacks at 14:11, 19:11 and 23:11 UTC retry days missing a dashboard reading or the previous closed UTC day of DefiLlama data. GitHub can delay schedules. Manual dispatch on main always collects. It restores the last review queue, collects observations, discovers reports, builds and tests. It uploads the review queue and history as `market-state` and the deployable output as `static-site`.

With the repository variable `RWA_PUBLISH=true`, a separate job commits validated observation changes and their three generated public files to main. The Cloudflare Workers Builds integration deploys main to `rwa-snapshot`. The collection and research job has read-only repository access. A missing current transferable total blocks publication. With `--allow-partial`, the workflow publishes other accepted readings, retains prior values for quarantined series and logs a warning with the review artifact. Local collection remains strict by default. A research discovery failure is reported separately and leaves approved market updates eligible. Unchanged readings produce no commit. If main advances during the run, the push fails safely. Rerun from the latest main. To pause publication set `RWA_PUBLISH=false`. A read-only job compares the live homepage, history and RSS files byte for byte with main after publication and on already-complete days. Check Workers Builds if this fails. Manual deployment uses `wrangler deploy` from the root.

## Earlier editorial editions

> **Updated 26 Nov 2026** – refresh to late November. **New numbers:** same-day readings from the RWA.xyz and DefiLlama dashboards (26 Nov: $41.3B distributed, ~$452B represented, $30.8B "active", stablecoins $284B against a $314B peak in May); Morgan Stanley × Oliver Wyman's first market-size forecast (~$2.3T by 2030, from ~$40B); The Block Research's $39.3B September peak; Deutsche Bank's first numbers (~$39B today, $1.5T–$2T by 2030); the IMF's about $65B and IOSCO's $37B, the first market sizes from the official sector; Pantera's September edition (~$332B, 671 assets); Citi's bear–bull range ($2.7T–$8.2T); Standard Chartered's October note moving its $2T stablecoin target from 2028 to 2030. **Corrections:** Keyrock's starting point is $27B (was ~$29B); the consensus tiles now carry a source and a date; the unsourced "5–6× growth" and "sub-$300M equities" claims are gone. **Thesis check:** with two new forecasts in the narrow bucket, the within-bucket spread widens from ≤1.7× to ≤5.8× – scope still explains most of the 35× gap, no longer nearly all of it. **Prose:** events written as upcoming (DTCC's launch, GENIUS rule-making, the CLARITY vote) now say what happened. The matrix has 22 desks; the window runs to 26 Nov 2026.

> **Updated 26 Sep 2026** – data-accuracy pass. **Corrections:** Standard Chartered's ~$4T is a *2028* figure and was sitting unmarked on the 2030 chart – it is now labelled ’28, and the hero reads "6 forecasts · 5 desks" (not "6 studies, same horizon"); the matrix has 19 desks (share text said 18); "same month" on the denominator section was wrong; the permissioned-layer multiple is ~11× (was ~10×); Binance's base-case cut took eleven weeks (was ten); the tail case is 199× today's distributed value (was 198×); equities are ~$1.7B (one line said ~$1.5B); PwC's $715B is fund AUM and is now outlined as a different unit. **Dataset v2:** one record per figure with `horizon`, `as_of`, `published`, `metric`, `scenario` and `status`; stable desk ids; defined position vocabularies; no HTML in the data; a JSON Schema ([`data.schema.json`](data.schema.json)) and a generated data dictionary ([`DATA.md`](DATA.md)). **CI:** `tools/validate.py` checks schema, referential integrity, ranges, dates and horizons, and lints the page prose so no dollar figure or multiple can be hand-typed without a matching record; every headline number on the page is now computed.

> **Updated 20 Aug 2026** – the dataset behind the page is now published (`data.json` · `data.csv` · `positions.csv` · `llms.txt`), the page is generated from it (`tools/render.py`, CI-enforced), and three things were added: a **By scope** chart view (within a scope bucket the desks land ≤1.7× apart – the 35× spread is definitional), a **definitional staircase** ($19B → $695B in four widening steps, with the 21Shares/SC fork), and a **revision log** appendix. Grayscale's ~$30B "today" figure and permissioned-rails lean were extracted from *Investing in the Tokenization Megatrend* (Apr 2026) – the matrix gains a 19th desk.

> **Updated 13 Aug 2026** – adds Binance Research's *Half-Year 2026: On-Chain Markets* (30 Jul) and Standard Chartered's *Chainlink: Owning the rails* (10 Aug, institutional-client note, cited via The Block's same-day coverage). Two consequential changes: Binance **cut its 2030 base case from $1.6T to $661B** (the old base is now its bull case), and SC published its first sourced "today" figure – **~$340B incl. stablecoins**, landing within 3% of 21Shares' $350B by a completely different route (stablecoins in vs. permissioned networks in).

## License

Code is MIT; the editorial content and the dataset (`data.json` and its derived files) are CC BY 4.0 – cite as "Mike Blank, rwaresearch.info". See [LICENSE](LICENSE). The underlying figures remain the property of the publishers identified in [SOURCES.md](SOURCES.md).

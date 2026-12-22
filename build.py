#!/usr/bin/env python3
"""Zero-dependency static site generator for HomeHardeningMap (Cloudflare Pages ready)."""

import html
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).parent
DATA_PATH = ROOT / "data" / "states.json"
SRC_DIR = ROOT / "src"
DIST_DIR = ROOT / "dist"


def esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def badge_html(kind: str, val: str) -> str:
    mapping = {
        "lawStatus": {
            "mandatory": ("tag-green", "Mandatory"),
            "disclosure": ("tag-blue", "Disclosure"),
            "permissive": ("tag-amber", "Permissive"),
            "none": ("tag-gray", "None"),
        },
        "grantStatus": {
            "open": ("tag-green", "Open"),
            "lottery": ("tag-blue", "Lottery"),
            "pending": ("tag-amber", "Pending"),
            "paused": ("tag-red", "Paused"),
            "none": ("tag-gray", "None"),
        },
    }
    cls, label = mapping[kind].get(val, ("tag-gray", val))
    return f'<span class="tag {cls}">{label}</span>'


def simulator_block(default_state: str) -> str:
    return f"""
<section id="simulator">
  <div class="container">
    <div class="card">
      <h2>True Payback Period &amp; NPV Simulator</h2>
      <p style="color:var(--muted);margin-top:-6px;">
        Built on standard U.S. financial math: models <strong>peril-portion-only discounts</strong>, state grant matching formulas,
        evaluator fees, compound premium inflation (CAGR), 5-year recertification costs, and Time Value of Money (Discounted Payback, NPV &amp; IRR).
      </p>

      <div class="sim-grid" style="margin-top:20px;">
        <div>
          <div class="form-grid">
            <div class="field full">
              <label for="sim-state">Preset by Top-15 State</label>
              <select id="sim-state"></select>
            </div>
            <div class="field">
              <label for="sim-cost">Gross Project Cost ($)</label>
              <input id="sim-cost" class="sim-input" type="number" min="0" step="250" value="16200">
            </div>
            <div class="field">
              <label for="sim-eval-fee">Evaluator / Inspection Fee ($)</label>
              <input id="sim-eval-fee" class="sim-input" type="number" min="0" step="50" value="500">
            </div>
            <div class="field">
              <label for="sim-grant-type">State Grant Formula</label>
              <select id="sim-grant-type" class="sim-input">
                <option value="direct_cap">100% up to Cap (AL/LA/OK/NC/KY)</option>
                <option value="match_2to1">2:1 Match up to Cap (FL MSFH)</option>
                <option value="none">No State Grant ($0)</option>
              </select>
            </div>
            <div class="field">
              <label for="sim-grant-cap">Max State Grant ($)</label>
              <input id="sim-grant-cap" class="sim-input" type="number" min="0" step="500" value="10000">
            </div>
            <div class="field full">
              <label class="checkbox-row">
                <input id="sim-low-income" class="sim-input" type="checkbox">
                Low-income tier (waives 2:1 match requirement in FL MSFH)
              </label>
            </div>
            <div class="field">
              <label for="sim-tax-credit">State Tax Credit ($)</label>
              <input id="sim-tax-credit" class="sim-input" type="number" min="0" step="100" value="0">
            </div>
            <div class="field">
              <label for="sim-premium">Current Annual Premium ($)</label>
              <input id="sim-premium" class="sim-input" type="number" min="0" step="100" value="4200">
            </div>
            <div class="field">
              <label for="sim-hazard-share">Peril Portion of Premium (%)</label>
              <input id="sim-hazard-share" class="sim-input" type="number" min="0" max="100" step="1" value="55">
            </div>
            <div class="field">
              <label for="sim-discount">Discount on Peril Portion (%)</label>
              <input id="sim-discount" class="sim-input" type="number" min="0" max="100" step="0.5" value="29">
            </div>
            <div class="field">
              <label for="sim-inflation">Annual Premium Inflation g (%)</label>
              <input id="sim-inflation" class="sim-input" type="number" min="-5" max="25" step="0.5" value="6.0">
            </div>
            <div class="field">
              <label for="sim-discount-rate">Opportunity Cost / HYSA r (%)</label>
              <input id="sim-discount-rate" class="sim-input" type="number" min="0" max="15" step="0.25" value="4.5">
            </div>
            <div class="field">
              <label for="sim-recert">5-Yr Recertification Cost ($)</label>
              <input id="sim-recert" class="sim-input" type="number" min="0" step="50" value="400">
            </div>
            <div class="field">
              <label for="sim-horizon">Analysis Horizon (Years)</label>
              <input id="sim-horizon" class="sim-input" type="number" min="5" max="30" step="1" value="15">
            </div>
            <div class="field full">
              <label for="sim-tax-bracket">Federal Marginal Tax Bracket (%) — for Tax-Free Equivalent Yield</label>
              <input id="sim-tax-bracket" class="sim-input" type="number" min="0" max="37" step="1" value="22">
            </div>
          </div>
        </div>

        <div>
          <div class="kpi-grid">
            <div class="kpi highlight">
              <div class="label">Net Out-of-Pocket</div>
              <div class="val" id="kpi-net-cost">$0</div>
              <div class="sub" id="kpi-grant-used"></div>
            </div>
            <div class="kpi">
              <div class="label">Year 1 Savings</div>
              <div class="val" id="kpi-yr1-sav">$0/yr</div>
              <div class="sub" id="kpi-peril-note"></div>
            </div>
            <div class="kpi">
              <div class="label">Simple Payback</div>
              <div class="val" id="kpi-simple-pb">0 yrs</div>
              <div class="sub" id="kpi-nom-pb"></div>
            </div>
            <div class="kpi highlight">
              <div class="label">Discounted Payback</div>
              <div class="val" id="kpi-disc-pb">0 yrs</div>
              <div class="sub" id="kpi-disc-note"></div>
            </div>
            <div class="kpi" id="kpi-npv-card">
              <div class="label">Net Present Value</div>
              <div class="val" id="kpi-npv">$0</div>
              <div class="sub" id="kpi-pi"></div>
            </div>
            <div class="kpi">
              <div class="label">Effective IRR</div>
              <div class="val" id="kpi-irr">0%</div>
              <div class="sub" id="kpi-tfe"></div>
            </div>
          </div>

          <div class="chart-box">
            <svg id="payback-chart" viewBox="0 0 640 250" role="img" aria-label="Cumulative Cash Flow vs NPV Chart"></svg>
          </div>

          <details class="math-box" open>
            <summary>Show Step-by-Step Financial Math Breakdown</summary>
            <div id="live-math-breakdown" style="margin-top:8px;"></div>
          </details>

          <details class="math-box">
            <summary>View Year-by-Year Cash Flow &amp; Discounted Schedule</summary>
            <div class="table-wrap" style="margin-top:10px;">
              <table>
                <thead>
                  <tr>
                    <th>Year</th><th>Est. Premium</th><th>Gross Savings</th><th>Recert.</th>
                    <th>PV Cash Flow</th><th>Cum. Nominal</th><th>Cum. NPV</th>
                  </tr>
                </thead>
                <tbody id="schedule-body"></tbody>
              </table>
            </div>
          </details>
        </div>
      </div>
    </div>
  </div>
</section>
<script>window.__DEFAULT_STATE__ = "{esc(default_state)}";</script>
"""


def email_block() -> str:
    return """
<section id="template">
  <div class="container">
    <div class="card">
      <h2>Insurer Written Confirmation Template</h2>
      <p style="color:var(--muted);margin-top:-6px;">
        Auto-populated with the selected state's statute. Send this to your insurance agent before signing a roofing or hardening contract.
      </p>
      <textarea id="email-output" class="email-out" readonly></textarea>
      <div style="margin-top:12px;">
        <button type="button" id="copy-email-btn" class="btn">Copy Email Template</button>
      </div>
    </div>
  </div>
</section>
"""


def layout(
    title: str,
    description: str,
    body: str,
    site: dict,
    data_json: str,
    canonical_url: str,
    asset_prefix: str = "",
    json_ld: str = "",
) -> str:
    ld_tag = f'<script type="application/ld+json">{json_ld}</script>' if json_ld else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}">
  <link rel="canonical" href="{esc(canonical_url)}">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(description)}">
  <meta property="og:type" content="website">
  <meta property="og:url" content="{esc(canonical_url)}">
  <link rel="stylesheet" href="{asset_prefix}assets/style.css">
  {ld_tag}
</head>
<body>
  <header>
    <div class="container nav">
      <a class="brand" href="{asset_prefix}index.html">{esc(site["name"])}</a>
      <nav class="nav-links">
        <a href="{asset_prefix}index.html#map">50-State Map</a>
        <a href="{asset_prefix}index.html#top15">Top 15 States</a>
        <a href="#simulator">ROI Simulator</a>
        <a href="#template">Agent Email</a>
      </nav>
    </div>
  </header>
  {body}
  <footer>
    <div class="container">
      <p><strong>Disclaimer:</strong> Informational &amp; mathematical modeling tool only—not legal, tax, or insurance advice. Actual discounts depend on admitted carrier rate filings, policy wind/wildfire peril allocation, and official inspection certificates. Last data verification: {esc(site["updated"])}.</p>
    </div>
  </footer>
  <script>window.__APP_DATA__ = {data_json};</script>
  <script src="{asset_prefix}assets/app.js"></script>
</body>
</html>
"""


def build() -> None:
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    site = data["site"]
    domain = site["domain"].rstrip("/")
    states = data["states"]
    featured = [s for s in states if s.get("featured")]
    data_json = json.dumps(data, separators=(",", ":"))

    if DIST_DIR.exists():
        shutil.rmtree(DIST_DIR)
    (DIST_DIR / "assets").mkdir(parents=True)
    (DIST_DIR / "states").mkdir(parents=True)

    shutil.copy2(SRC_DIR / "style.css", DIST_DIR / "assets" / "style.css")
    shutil.copy2(SRC_DIR / "app.js", DIST_DIR / "assets" / "app.js")
    if (ROOT / "_headers").exists():
        shutil.copy2(ROOT / "_headers", DIST_DIR / "_headers")

    # 1. Build Index Page
    rows_html = []
    for s in featured:
        grant_txt = f"Up to ${s['grantCap']:,}" if s["grantCap"] > 0 else "None / Local"
        rows_html.append(f"""
        <tr>
          <td><strong><a href="states/{s['slug']}.html">{esc(s['name'])} ({s['code']})</a></strong></td>
          <td style="text-transform:capitalize;">{esc(s['hazard'])}</td>
          <td>{badge_html('lawStatus', s['lawStatus'])}</td>
          <td>{badge_html('grantStatus', s['grantStatus'])}</td>
          <td>{grant_txt}</td>
          <td>~{s['discountPct']}% on {s['hazardShare']}% peril portion</td>
          <td><a href="states/{s['slug']}.html">Guide →</a></td>
        </tr>""")

    index_body = f"""
    <div class="hero">
      <div class="container">
        <h1>U.S. Home Hardening Grants &amp; Insurance Discount Tracker</h1>
        <p>Compare wildfire, hurricane, and hail mitigation discount laws across all 50 states—and calculate your true discounted payback period, NPV, and tax-free equivalent yield before signing a contractor.</p>
        <div class="badge-row">
          <span class="pill">50-State Coverage</span>
          <span class="pill">Top 15 High-Demand State Guides</span>
          <span class="pill">Peril-Adjusted Financial Math</span>
          <span class="pill">Updated {esc(site['updated'])}</span>
        </div>
      </div>
    </div>

    <section id="map">
      <div class="container">
        <div class="card">
          <div class="map-header">
            <h2 style="margin:0;">Interactive 50-State Mitigation Map</h2>
            <div class="layer-tabs">
              <button type="button" class="layer-btn active" data-layer="lawStatus">Discount Laws</button>
              <button type="button" class="layer-btn" data-layer="grantStatus">State Grants</button>
              <button type="button" class="layer-btn" data-layer="hazard">Primary Hazard</button>
            </div>
          </div>
          <div class="map-layout">
            <div>
              <div id="us-tile-map" class="tile-map" aria-label="United States 50-state grid map"></div>
              <div id="map-legend" class="legend"></div>
            </div>
            <div id="state-detail" class="detail-panel"></div>
          </div>
        </div>
      </div>
    </section>

    {simulator_block("LA")}

    <section id="top15">
      <div class="container">
        <div class="card">
          <h2>Top 15 High-Demand States Comparison</h2>
          <p style="color:var(--muted);margin-top:-6px;">States with active FORTIFIED / wildfire discount mandates, new 2026–2027 funding rounds, or risk-model disclosure laws.</p>
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>State</th><th>Primary Peril</th><th>Discount Law</th><th>Grant Status</th>
                  <th>Max State Grant</th><th>Typical Benchmark</th><th>Details</th>
                </tr>
              </thead>
              <tbody>{"".join(rows_html)}</tbody>
            </table>
          </div>
        </div>
      </div>
    </section>

    {email_block()}
    """

    index_url = f"{domain}/"
    index_ld = json.dumps({
        "@context": "https://schema.org",
        "@type": "WebApplication",
        "name": f"{site['name']} — U.S. Home Hardening Payback & Grant Tracker",
        "applicationCategory": "FinanceApplication",
        "operatingSystem": "Any",
        "url": index_url,
    })

    (DIST_DIR / "index.html").write_text(
        layout(
            f"{site['name']} — 50-State Home Hardening Grants & Insurance Discount Map",
            "Track state wildfire & FORTIFIED roof grants, mandatory homeowners insurance discounts, and true discounted payback ROI across all 50 U.S. states.",
            index_body, site, data_json, canonical_url=index_url, asset_prefix="", json_ld=index_ld
        ),
        encoding="utf-8",
    )

    # 2. Build Top-15 State SEO Pages
    urls = [index_url]
    for s in featured:
        rules_li = "".join(f"<li>{esc(r)}</li>" for r in s["keyRules"])
        grant_label = f"Up to ${s['grantCap']:,}" if s["grantCap"] > 0 else "No Statewide Direct Grant"
        state_url = f"{domain}/states/{s['slug']}.html"
        state_body = f"""
        <div class="hero">
          <div class="container">
            <p style="margin-bottom:8px;"><a href="../index.html" style="color:#7dd3fc;">← Back to 50-State Map</a></p>
            <h1>{esc(s['name'])} Home Hardening Grants &amp; Insurance Discounts (2026–2027)</h1>
            <p>{esc(s['summary'])}</p>
            <div class="badge-row">
              <span class="pill">Statute: {esc(s['lawTitle'])}</span>
              <span class="pill">Grant: {grant_label}</span>
              <span class="pill">Primary Hazard: {esc(s['hazard'].upper())}</span>
            </div>
          </div>
        </div>

        <section>
          <div class="container">
            <div class="card">
              <h2>Key Rules &amp; Eligibility in {esc(s['name'])}</h2>
              <div style="margin-bottom:14px;">
                {badge_html('lawStatus', s['lawStatus'])} {badge_html('grantStatus', s['grantStatus'])}
              </div>
              <ul>{rules_li}</ul>
              <p style="margin-top:16px;">
                <strong>Official State Resource:</strong>
                <a href="{esc(s['officialUrl'])}" target="_blank" rel="noopener noreferrer">{esc(s['officialUrl'])} ↗</a>
              </p>
            </div>
          </div>
        </section>

        {simulator_block(s["code"])}
        {email_block()}
        """

        faq_ld = json.dumps({
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": f"Does {s['name']} require insurance discounts for home hardening?",
                    "acceptedAnswer": {"@type": "Answer", "text": f"{s['lawTitle']}. {s['summary']}"}
                },
                {
                    "@type": "Question",
                    "name": f"What home hardening grant is available in {s['name']}?",
                    "acceptedAnswer": {"@type": "Answer", "text": f"{s['grantName']} ({grant_label})."}
                }
            ]
        })

        out_file = DIST_DIR / "states" / f"{s['slug']}.html"
        out_file.write_text(
            layout(
                f"{s['name']} Home Hardening Grants & Insurance Discount Calculator | {site['name']}",
                f"{s['name']} ({s['code']}) mitigation discount law ({s['lawTitle']}), {s['grantName']} details, and true NPV payback calculator.",
                state_body, site, data_json, canonical_url=state_url, asset_prefix="../", json_ld=faq_ld
            ),
            encoding="utf-8",
        )
        urls.append(state_url)

    # 3. Generate sitemap.xml & robots.txt
    sitemap_items = "\n".join(
        f"  <url><loc>{esc(u)}</loc><lastmod>{site['updated']}</lastmod></url>" for u in urls
    )
    (DIST_DIR / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{sitemap_items}\n</urlset>\n',
        encoding="utf-8",
    )
    (DIST_DIR / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {domain}/sitemap.xml\n",
        encoding="utf-8",
    )
    print(f"Built {len(urls)} pages into {DIST_DIR}")


if __name__ == "__main__":
    build()

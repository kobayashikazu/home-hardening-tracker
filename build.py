#!/usr/bin/env python3
"""Zero-dependency static site generator for HomeHardeningMap (Cloudflare Pages ready)."""

import html
import json
import os
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).parent
DATA_PATH = ROOT / "data" / "states.json"
FIRMS_PATH = ROOT / "data" / "firms_live.json"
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


def person_schema(operator: dict) -> dict:
    return {
        "@type": "Person",
        "@id": f"{operator['siteUrl'].rstrip('/')}/#person",
        "name": operator["name"],
        "alternateName": operator["handle"],
        "jobTitle": operator["role"],
        "url": operator["siteUrl"],
        "email": f"mailto:{operator['email']}",
        "sameAs": operator.get("sameAs", []),
        "knowsAbout": [
            "U.S. Homeowners Insurance Mitigation Discounts",
            "IBHS FORTIFIED Standards",
            "Wildfire Home Hardening",
            "Financial Payback & NPV Modeling",
            "Public Dataset Analysis",
        ],
    }


def trust_byline(site: dict, operator: dict, asset_prefix: str, source_url: str = "", source_label: str = "") -> str:
    src_part = ""
    if source_url:
        lbl = source_label or "Official State DOI / Program Portal"
        src_part = (
            f'<span>Primary source: <a href="{esc(source_url)}" target="_blank" '
            f'rel="noopener noreferrer">{esc(lbl)} ↗</a></span>'
        )
    return f"""
  <div class="trust-bar">
    <div class="container trust-bar-inner">
      <div class="trust-meta">
        <span>Maintained &amp; verified by <strong><a href="{asset_prefix}about/">{esc(operator['name'])} ({esc(operator['handle'])})</a></strong></span>
        <span>Last verified: <strong>{esc(site['updated'])}</strong></span>
        {src_part}
      </div>
      <div>
        <a href="{asset_prefix}contact/">Report a statute or grant update →</a>
      </div>
    </div>
  </div>
"""




def quick_facts_block(s: dict, updated: str) -> str:
    law_answer = {
        "mandatory": "Yes — Statutory Mandate (Admitted Carriers)",
        "disclosure": "Risk-Model Inclusion / Disclosure Law",
        "permissive": "Optional — Carrier-Filed Credits Allowed",
        "none": "No Statewide Mandate",
    }.get(s["lawStatus"], s["lawStatus"])

    if s["grantCap"] > 0:
        if s["grantType"] == "match_2to1":
            grant_answer = f"Up to ${s['grantCap']:,} (2:1 Match; 100% Low-Income)"
        else:
            grant_answer = f"Up to ${s['grantCap']:,} ({s['grantStatus'].capitalize()})"
    else:
        grant_answer = f"None Statewide ({s['grantStatus'].capitalize()})"

    peril_premium = round(s["defaultPremium"] * (s["hazardShare"] / 100.0))
    est_yr1 = round(peril_premium * (s["discountPct"] / 100.0))

    return f"""
        <section style="padding-bottom:0;">
          <div class="container">
            <div class="card">
              <h2 style="margin-bottom:4px;">{esc(s['name'])} Mitigation Quick Facts (2026–2027 Summary)</h2>
              <p style="margin:0;font-size:0.9rem;color:var(--muted);">
                Direct summary verified <time datetime="{esc(updated)}">{esc(updated)}</time> against official {esc(s['name'])} regulatory sources.
              </p>
              <dl class="quick-facts">
                <div class="qf-item"><dt>Mandatory Discount?</dt><dd>{esc(law_answer)}</dd></div>
                <div class="qf-item"><dt>Max State Grant</dt><dd>{esc(grant_answer)}</dd></div>
                <div class="qf-item"><dt>Primary Peril</dt><dd style="text-transform:capitalize;">{esc(s['hazard'])}</dd></div>
                <div class="qf-item"><dt>Governing Statute</dt><dd>{esc(s['lawTitle'])}</dd></div>
                <div class="qf-item"><dt>Typical Peril Credit</dt><dd>~{s['discountPct']}% on {s['hazardShare']}% peril share</dd></div>
                <div class="qf-item"><dt>Illustrative Yr-1 Savings</dt><dd>~${est_yr1:,}/yr (on ${s['defaultPremium']:,} policy)</dd></div>
              </dl>
            </div>
          </div>
        </section>
"""



def load_firms_data() -> dict:
    default = {
        "status": "awaiting_key",
        "updatedUtc": None,
        "windowHours": 24,
        "sensors": ["VIIRS_NOAA20_NRT", "VIIRS_NOAA21_NRT"],
        "minConfidence": "nominal",
        "attribution": "NASA LANCE / FIRMS VIIRS 375m NRT (NOAA-20 & NOAA-21)",
        "totalDetections": 0,
        "highConfidenceTotal": 0,
        "maxFrpMw": 0.0,
        "states": {},
    }
    if not FIRMS_PATH.exists():
        return default
    try:
        loaded = json.loads(FIRMS_PATH.read_text(encoding="utf-8"))
        default.update(loaded)
        return default
    except Exception:
        return default


def firms_summary_line(firms: dict) -> str:
    status = firms.get("status", "awaiting_key")
    if status in ("live", "sample"):
        badge = "Preview Sample" if status == "sample" else f"Synced {esc(firms.get('updatedUtc') or '')}"
        active_states = len(firms.get("states") or {})
        return (
            f'<span class="live-dot {"warn" if firms.get("highConfidenceTotal", 0) > 0 else ""}"></span>'
            f'<strong>NASA FIRMS VIIRS 375m ({firms.get("windowHours", 24)}h):</strong> '
            f'<strong>{firms.get("totalDetections", 0):,}</strong> U.S. thermal anomalies '
            f'({firms.get("highConfidenceTotal", 0):,} high-conf · max FRP {firms.get("maxFrpMw", 0)} MW · '
            f'{active_states} state(s)) · <span style="color:var(--muted);">{badge}</span>'
        )
    return (
        '<span class="live-dot loading"></span><strong>NASA FIRMS VIIRS 375m Satellite Layer:</strong> '
        'Ready for automated 6-hour GitHub Actions sync once <code>NASA_FIRMS_KEY</code> is added to repository Secrets '
        '(<a href="https://firms.modaps.eosdis.nasa.gov/api/map_key/" target="_blank" rel="noopener noreferrer">free NASA MAP_KEY ↗</a>).'
    )


def firms_state_banner(s: dict, firms: dict) -> str:
    status = firms.get("status", "awaiting_key")
    st_sat = (firms.get("states") or {}).get(s["code"])
    if status not in ("live", "sample"):
        return f"""
        <div class="firms-banner sat-none">
          <span class="live-dot loading"></span><strong>NASA FIRMS VIIRS 375m Satellite Monitor ({esc(s['code'])}):</strong>
          Automated 6-hour thermal anomaly tracking is installed and awaiting a free <code>NASA_FIRMS_KEY</code> secret in GitHub Actions.
          <p class="firms-caveat">Source: NASA LANCE / FIRMS (NOAA-20 &amp; NOAA-21 VIIRS 375m NRT). Thermal anomalies include wildfires, prescribed burns, and static industrial heat sources.</p>
        </div>"""

    sample_lbl = " [Preview Sample]" if status == "sample" else ""
    updated_txt = f"Updated {esc(firms.get('updatedUtc') or '')}"
    if not st_sat or st_sat.get("count", 0) == 0:
        return f"""
        <div class="firms-banner sat-none">
          <span class="live-dot"></span><strong>NASA FIRMS VIIRS 375m ({esc(s['code'])}, last {firms.get('windowHours', 24)}h){sample_lbl}:</strong>
          0 nominal/high-confidence thermal anomalies detected · <span style="color:var(--muted);">{updated_txt}</span>
          <p class="firms-caveat">Source: {esc(firms.get('attribution', 'NASA FIRMS'))}. Low-confidence sun-glint pixels excluded.</p>
        </div>"""

    lvl = st_sat.get("level", "low")
    chips = []
    for idx, hs in enumerate(st_sat.get("hotspots", [])[:3], 1):
        lat = hs["lat"]
        lon = hs["lon"]
        frp = hs["frp"]
        conf_lbl = "High" if hs.get("conf") == "h" else "Nominal"
        lbl = f"NASA Hotspot #{idx} ({s['code']}: {lat:.2f}, {lon:.2f})"
        chips.append(
            f'<span class="hotspot-chip">'
            f'<span><strong>#{idx}</strong> {lat:.3f}, {lon:.3f} · <strong>{frp} MW</strong> ({conf_lbl}, {esc(hs.get("sat", "VIIRS"))})</span>'
            f'<button type="button" class="load-hotspot-btn" data-lat="{lat}" data-lon="{lon}" data-label="{esc(lbl)}">Load into Fire Physics →</button>'
            f'</span>'
        )
    chips_html = f'<div class="hotspot-list">{"".join(chips)}</div>' if chips else ""
    return f"""
        <div class="firms-banner sat-{esc(lvl)}">
          <span class="live-dot {"warn" if lvl in ("high", "elevated") else ""}"></span>
          <strong>NASA FIRMS VIIRS 375m ({esc(s['code'])}, last {firms.get('windowHours', 24)}h){sample_lbl}:</strong>
          <strong>{st_sat['count']}</strong> thermal anomaly detection(s)
          (<strong>{st_sat['highConf']}</strong> high-confidence · Max FRP <strong>{st_sat['maxFrp']} MW</strong> · Avg {st_sat['avgFrp']} MW)
          · <span style="color:var(--muted);">{updated_txt}</span>
          {chips_html}
          <p class="firms-caveat">Note: VIIRS 375m detections represent thermal anomalies (including active wildfires, prescribed burns, agricultural clearing, and static industrial heat sources such as flares or mills), not confirmed structural fires. Source: {esc(firms.get('attribution', 'NASA FIRMS'))}.</p>
        </div>"""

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




def wildfire_physics_block(state_obj: dict) -> str:
    wp = state_obj.get("weatherPoint", {"label": "Paradise / Butte WUI, CA", "lat": 39.7596, "lon": -121.6219})
    default_fuel = state_obj.get("defaultFuel", "FM2")
    fuel_options = [
        ("FM1", "FM1 — Short Grass (1 ft, dry grass / WUI lawn)"),
        ("FM2", "FM2 — Timber Grass & Open Understory"),
        ("FM4", "FM4 — Chaparral / Dense Brush (6 ft)"),
        ("FM5", "FM5 — Light Brush / Shrubs (2 ft)"),
        ("FM8", "FM8 — Closed Timber Litter (Compact)"),
        ("FM9", "FM9 — Long-Needle Pine / Hardwood Litter"),
    ]
    opts_html = "".join(
        f'<option value="{k}"{" selected" if k == default_fuel else ""}>{esc(lbl)}</option>'
        for k, lbl in fuel_options
    )
    return f"""
<section id="wildfire-physics">
  <div class="container">
    <div class="card">
      <div class="physics-header">
        <div>
          <h2 style="margin-bottom:4px;">Live NOAA/NWS Weather &amp; Rothermel (1972) Surface Fire Physics</h2>
          <p style="color:var(--muted);margin:0;">
            100% browser-side USFS surface fire model (<strong>Rothermel 1972 / Albini 1976 / Byram 1959</strong>) paired with live
            <strong>NOAA/NWS</strong> hourly weather. Estimate flame length, spread rate, and ember exposure before choosing hardening upgrades.
          </p>
        </div>
      </div>

      <div class="nws-sync-bar">
        <span><strong>Reference Point:</strong> <span id="phys-ref-label">{esc(wp['label'])}</span></span>
        <label style="font-size:0.8rem;color:var(--muted);">Lat <input id="phys-lat" type="number" step="0.0001" value="{wp['lat']}"></label>
        <label style="font-size:0.8rem;color:var(--muted);">Lon <input id="phys-lon" type="number" step="0.0001" value="{wp['lon']}"></label>
        <button type="button" id="phys-sync-nws" class="btn btn-sm">Sync Live NWS Weather</button>
        <button type="button" id="phys-use-gps" class="btn btn-outline btn-sm">Use My GPS</button>
        <span id="phys-nws-status" class="nws-status-pill">Ready — click Sync to pull live NOAA/NWS hourly data directly into your browser.</span>
      </div>

      <div class="sim-grid">
        <div>
          <div class="form-grid">
            <div class="field full">
              <label for="phys-fuel">Surrounding Surface Fuel Model (Anderson 1982)</label>
              <select id="phys-fuel" class="phys-input">{opts_html}</select>
            </div>
            <div class="field">
              <label for="phys-temp">Air Temperature (°F)</label>
              <input id="phys-temp" class="phys-input" type="number" min="20" max="130" step="1" value="88">
            </div>
            <div class="field">
              <label for="phys-rh">Relative Humidity (%)</label>
              <input id="phys-rh" class="phys-input" type="number" min="2" max="100" step="1" value="18">
            </div>
            <div class="field">
              <label for="phys-m1">1-hr Dead Fuel Moisture (%)</label>
              <input id="phys-m1" class="phys-input" type="number" min="1.5" max="35" step="0.5" value="4.0">
            </div>
            <div class="field" style="justify-content:center;">
              <label class="checkbox-row" style="margin-top:18px;">
                <input id="phys-auto-emc" class="phys-input" type="checkbox" checked>
                Auto-sync via Simard (1968) EMC
              </label>
            </div>
            <div class="field">
              <label for="phys-wind20">20-ft Open Wind Speed (mph)</label>
              <input id="phys-wind20" class="phys-input" type="number" min="0" max="70" step="1" value="18">
            </div>
            <div class="field">
              <label for="phys-waf">Canopy Shelter (USFS WAF)</label>
              <select id="phys-waf" class="phys-input">
                <option value="0.40" selected>Unsheltered / Open (WAF 0.40)</option>
                <option value="0.30">Partially Sheltered (WAF 0.30)</option>
                <option value="0.20">Dense Forest Canopy (WAF 0.20)</option>
              </select>
            </div>
            <div class="field full">
              <label for="phys-slope">Upslope Terrain Grade (%) — e.g. 20% ≈ 11° hillside</label>
              <input id="phys-slope" class="phys-input" type="number" min="0" max="80" step="1" value="10">
            </div>
          </div>
          <div id="phys-mitigation" class="mitigation-box"></div>
        </div>

        <div>
          <div class="kpi-grid" style="grid-template-columns:repeat(2,1fr);">
            <div class="kpi">
              <div class="label">Vapor Pressure Deficit (VPD)</div>
              <div class="val" id="phys-kpi-vpd">0.00 kPa</div>
              <div class="sub" id="phys-kpi-vpd-sub"></div>
            </div>
            <div class="kpi">
              <div class="label">Surface Rate of Spread</div>
              <div class="val" id="phys-kpi-ros">0 ch/hr</div>
              <div class="sub" id="phys-kpi-ros-sub"></div>
            </div>
            <div class="kpi">
              <div class="label">Byram Fireline Intensity</div>
              <div class="val" id="phys-kpi-ib">0 Btu/ft·s</div>
              <div class="sub" id="phys-kpi-ib-sub"></div>
            </div>
            <div class="kpi highlight" id="phys-fl-card">
              <div class="label">Modeled Flame Length</div>
              <div class="val" id="phys-kpi-fl">0.0 ft</div>
              <div class="sub" id="phys-kpi-fl-sub"></div>
            </div>
          </div>

          <div class="chart-box">
            <svg id="flame-svg" viewBox="0 0 640 190" role="img" aria-label="Modeled surface flame length vs 1-story house height"></svg>
          </div>

          <details class="math-box">
            <summary>Show Step-by-Step Rothermel (1972) &amp; Byram (1959) Equations</summary>
            <div id="phys-math-breakdown" style="margin-top:8px;"></div>
            <p style="font-size:0.78rem;color:var(--muted);margin:8px 0 0;">
              <strong>Scope Note:</strong> Models steady-state surface fire spread in uniform fuels (Rothermel 1972 INT-115; Albini 1976; Andrews 2018 RMRS-GTR-371). Does not model crown fires, structure-to-structure conflagration, or evacuation timing—always follow official NWS warnings and local fire authorities.
            </p>
          </details>
        </div>
      </div>
    </div>
  </div>
</section>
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
    operator: dict,
    data_json: str,
    canonical_url: str,
    asset_prefix: str = "",
    json_ld: str = "",
    bing_verify_token: str = "",
) -> str:
    ld_tag = f'<script type="application/ld+json">{json_ld}</script>' if json_ld else ""
    bing_meta = (
        f'\n  <meta name="msvalidate.01" content="{esc(bing_verify_token)}">'
        if bing_verify_token
        else ""
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}">
  <meta name="robots" content="index, follow, max-snippet:-1, max-image-preview:large, max-video-preview:-1">{bing_meta}
  <link rel="canonical" href="{esc(canonical_url)}">
  <link rel="alternate" type="application/atom+xml" title="{esc(site['name'])} Updates" href="{asset_prefix}feed.xml">
  <meta property="og:site_name" content="{esc(site['name'])}">
  <meta property="og:locale" content="en_US">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(description)}">
  <meta property="og:type" content="website">
  <meta property="og:url" content="{esc(canonical_url)}">
  <meta property="article:modified_time" content="{esc(site['updated'])}T00:00:00Z">
  <meta name="twitter:card" content="summary">
  <meta name="twitter:title" content="{esc(title)}">
  <meta name="twitter:description" content="{esc(description)}">
  <link rel="stylesheet" href="{asset_prefix}assets/style.css">
  {ld_tag}
</head>
<body>
  <header>
    <div class="container nav">
      <a class="brand" href="{asset_prefix}index.html">{esc(site["name"])}</a>
      <nav class="nav-links" aria-label="Primary navigation">
        <a href="{asset_prefix}index.html#map">50-State Map</a>
        <a href="{asset_prefix}index.html#top15">Top 15 States</a>
        <a href="{asset_prefix}index.html#simulator">ROI Simulator</a>
        <a href="{asset_prefix}index.html#wildfire-physics">Fire Physics</a>
        <a href="{asset_prefix}about/">About</a>
        <a href="{asset_prefix}contact/">Contact</a>
      </nav>
    </div>
  </header>
  {body}
  <footer>
    <div class="container">
      <div class="footer-grid">
        <div class="footer-col">
          <h4>{esc(site["name"])}</h4>
          <p style="margin:0 0 8px;">Independent 50-state tracker for wildfire, hurricane, and hail home-hardening grants, statutory insurance discounts, and peril-adjusted financial payback math.</p>
          <p style="margin:0;">Operated by <strong>{esc(operator["name"])} ({esc(operator["handle"])})</strong> · <a href="mailto:{esc(operator["email"])}">{esc(operator["email"])}</a></p>
        </div>
        <div class="footer-col">
          <h4>Tools &amp; Coverage</h4>
          <ul class="footer-links">
            <li><a href="{asset_prefix}index.html#map">50-State Mitigation Map</a></li>
            <li><a href="{asset_prefix}index.html#simulator">True Payback &amp; NPV Simulator</a></li>
            <li><a href="{asset_prefix}index.html#wildfire-physics">Live NWS &amp; Rothermel Fire Physics</a></li>
            <li><a href="{asset_prefix}index.html#top15">Top 15 High-Demand States</a></li>
            <li><a href="{asset_prefix}index.html#template">Insurer Email Template</a></li>
          </ul>
        </div>
        <div class="footer-col">
          <h4>Transparency &amp; Legal</h4>
          <ul class="footer-links">
            <li><a href="{asset_prefix}about/">About &amp; Methodology</a></li>
            <li><a href="{asset_prefix}contact/">Contact &amp; Report Updates</a></li>
            <li><a href="{asset_prefix}privacy/">Privacy Policy</a></li>
            <li><a href="{asset_prefix}terms/">Terms of Use &amp; Disclaimer</a></li>
            <li><a href="{asset_prefix}feed.xml">Atom Feed</a> · <a href="{asset_prefix}llms.txt">llms.txt</a></li>
          </ul>
        </div>
      </div>
      <div class="footer-bottom">
        <p style="margin:0;"><strong>Disclaimer:</strong> Informational &amp; mathematical modeling tool only—not licensed insurance, legal, contracting, or tax advice. Actual credits depend on admitted carrier rate filings, policy peril allocation, and official certification. Last data verification: {esc(site["updated"])}. © 2026 {esc(operator["name"])}.</p>
      </div>
    </div>
  </footer>
  <script>window.__APP_DATA__ = {data_json};</script>
  <script src="{asset_prefix}assets/app.js"></script>
</body>
</html>
"""


def build_trust_pages(site: dict, operator: dict, featured: list, data_json: str, domain: str, bing_verify_token: str = "") -> list:
    created_urls = []
    author_obj = person_schema(operator)

    # --- 1. /about/index.html ---
    sister_html = "".join(
        f"""
        <div class="info-box">
          <h3><a href="{esc(p['url'])}" target="_blank" rel="noopener noreferrer">{esc(p['name'])} ↗</a></h3>
          <p>{esc(p['desc'])}</p>
        </div>"""
        for p in operator.get("sisterProjects", [])
    )

    source_rows = "".join(
        f"""
        <tr>
          <td><strong>{esc(s['name'])} ({s['code']})</strong></td>
          <td>{esc(s['lawTitle'])}</td>
          <td>{esc(s['grantName'])}</td>
          <td><a href="{esc(s['officialUrl'])}" target="_blank" rel="noopener noreferrer">Official Source ↗</a></td>
        </tr>"""
        for s in featured
    )

    about_body = f"""
    <div class="hero">
      <div class="container">
        <p style="margin-bottom:8px;"><a href="../index.html" style="color:#7dd3fc;">← Back to 50-State Map</a></p>
        <h1>About {esc(site['name'])} &amp; Verification Methodology</h1>
        <p>Independent, privacy-first U.S. disaster mitigation grant &amp; insurance discount tracker—built on primary statutory texts, transparent financial math, and zero-dependency static architecture.</p>
      </div>
    </div>

    <section>
      <div class="container">
        <div class="card prose">
          <h2>Why This Project Exists</h2>
          <p>
            Across the United States, homeowners face steep homeowners insurance rate hikes and nonrenewals driven by wildfire, hurricane, and convective hail losses.
            While more than a dozen states now mandate mitigation discounts or offer up to $10,000 in hardening grants, practical information is fragmented across state Departments of Insurance,
            IBHS FORTIFIED portals, and dense statutory PDFs.
          </p>
          <p>
            Worse, many online calculators commit a critical math error: they apply headline discount percentages (such as 25% or 29%) to a homeowner's <em>entire</em> annual premium rather than strictly to the
            <strong>wind/hurricane or wildfire peril portion</strong>, and they omit evaluator fees, 5-year FORTIFIED recertification costs, and the Time Value of Money.
            {esc(site['name'])} was built to solve both problems in one transparent, verifiable workspace.
          </p>

          <h2>Who Operates {esc(site['name'])}</h2>
          <div class="info-grid">
            <div class="info-box">
              <h3>Developer &amp; Editor</h3>
              <p><strong>{esc(operator['name'])}</strong> (<code>{esc(operator['handle'])}</code>)<br>{esc(operator['role'])}<br>Based in {esc(operator['location'])}</p>
            </div>
            <div class="info-box">
              <h3>Direct Contact &amp; Profiles</h3>
              <p>
                Email: <a href="mailto:{esc(operator['email'])}">{esc(operator['email'])}</a><br>
                Hub: <a href="{esc(operator['siteUrl'])}" target="_blank" rel="noopener noreferrer">{esc(operator['siteUrl'])} ↗</a><br>
                Corrections: <a href="../contact/">Submit a statute or grant update →</a>
              </p>
            </div>
          </div>
          <p>{esc(operator['bio'])}</p>

          <h2>Data Collection, Verification &amp; Financial Math Methodology</h2>
          <p>Every state record and default simulator preset follows a documented, primary-source pipeline:</p>
          <ol>
            <li><strong>Primary Regulatory Sources Only:</strong> Statute citations, insurance discount mandates, and grant cap formulas are verified directly against state legislation, Department of Insurance (DOI) bulletins (e.g., LDI Regulation 136, CA 10 CCR § 2644.9, FL Stat. § 627.0629), and official grant portals.</li>
            <li><strong>Explicit Peril-Adjusted Financial Modeling:</strong> The payback simulator implements standard U.S. engineering economics and personal finance formulas—including net out-of-pocket capital after 2:1 or capped grants, peril-portion savings, compound premium inflation (CAGR), 5-year recertification deductions, Discounted Payback Period, Net Present Value (NPV), Profitability Index, bisection-solved IRR, and Tax-Free Equivalent Yield. Every formula is displayed step-by-step live in the browser so homeowners and agents can audit every dollar.</li>
            <li><strong>NASA FIRMS Satellite Thermal Anomalies (Automated Batch):</strong> Every 6 hours, a GitHub Actions workflow queries the official <strong>NASA LANCE / FIRMS Area API</strong> for 375 m VIIRS active thermal detections from operational <strong>NOAA-20</strong> and <strong>NOAA-21</strong> satellites across CONUS, Alaska, and Hawaii, filters out low-confidence sun-glint pixels, maps coordinates to U.S. states using U.S. Census TIGERweb boundaries, and publishes a static JSON snapshot (<code>/data/firms_live.json</code>) with zero runtime API keys exposed to users.</li>
            <li><strong>Live Weather &amp; Peer-Reviewed Fire Physics:</strong> Active fire, wind, and storm warnings plus hourly local temperature, relative humidity, and wind speed are fetched directly from the public <strong>NOAA / National Weather Service API (<code>api.weather.gov</code>)</strong>. Surface fire spread rate, fireline intensity, and flame length are computed client-side using the multi-component <strong>Rothermel (1972, INT-115) / Albini (1976) / Andrews (2018, RMRS-GTR-371)</strong> surface fire spread model, <strong>Anderson (1982)</strong> standard fuel models, <strong>Simard (1968)</strong> equilibrium moisture equations, and <strong>Byram (1959)</strong> flame length scaling.</li>
            <li><strong>Community-Verified Updates (UGC Feedback Loop):</strong> Because state grant lotteries (such as FL MSFH, LA LFHP, and SC Safe Home) open and close rapidly—and carrier peril allocations vary by ZIP—homeowners, evaluators, and agents can submit verified updates or real-world carrier quotes via our <a href="../contact/">Contact &amp; Report page</a>. Submissions are manually cross-checked against official sources before updating <code>data/states.json</code>.</li>
          </ol>

          <h2>Privacy-First, Zero-Dependency Technical Stack</h2>
          <div class="notice-box">
            <strong>100% Client-Side Calculation:</strong> When you enter your annual insurance premium, roofing quote, grant tier, or federal tax bracket into the ROI Simulator, all calculations run locally inside your browser using vanilla JavaScript. None of your financial inputs are transmitted to or stored on a backend server.
          </div>
          <ul>
            <li><strong>Static Generation:</strong> Built with Python 3.11 standard library scripts and structured JSON data—no heavy frameworks, no third-party tracking SDKs, and no database storing user inputs.</li>
            <li><strong>Edge Delivery:</strong> Hosted statically on Cloudflare Pages for fast global load times and minimal attack surface.</li>
          </ul>

          <h2>Editorial Independence &amp; Monetization Disclosure</h2>
          <p>
            {esc(site['name'])} is independently operated and is <strong>not</strong> owned by, affiliated with, or paid by any insurance carrier, roofing contractor, or state agency.
            State statuses, discount benchmarks, and ROI calculations are never altered for commercial sponsors. To cover hosting and maintenance time, this site may display clearly separated third-party advertisements (such as Google AdSense) or affiliate links to DIY home-hardening supplies (such as ember-resistant vents or gutter guards) or insurance comparison services. Any commercial relationship is kept strictly separate from our statutory database and financial math engine.
          </p>

          <h2>Primary Source Directory (Top 15 Tracked States)</h2>
          <p>All Top-15 state guides were verified against official state portals as of <strong>{esc(site['updated'])}</strong>:</p>
          <div class="table-wrap">
            <table>
              <thead>
                <tr><th>State</th><th>Statute / Rule</th><th>Grant Program</th><th>Official Portal</th></tr>
              </thead>
              <tbody>{source_rows}</tbody>
            </table>
          </div>

          <h2>Sister Public-Data Projects by {esc(operator['handle'])}</h2>
          <div class="info-grid">{sister_html}</div>
        </div>
      </div>
    </section>
    """

    about_url = f"{domain}/about/"
    about_ld = json.dumps({
        "@context": "https://schema.org",
        "@type": "AboutPage",
        "name": f"About {site['name']} & Methodology",
        "url": about_url,
        "dateModified": site["updated"],
        "mainEntity": author_obj,
        "about": {
            "@type": "WebSite",
            "name": site["name"],
            "url": f"{domain}/",
        },
    })

    (DIST_DIR / "about").mkdir(parents=True, exist_ok=True)
    (DIST_DIR / "about" / "index.html").write_text(
        layout(
            f"About {site['name']} — Operator, Methodology & Data Sources",
            f"Meet developer {operator['name']} ({operator['handle']}), inspect our primary statutory sources, and learn how our privacy-first home hardening financial model works.",
            about_body, site, operator, data_json, canonical_url=about_url, asset_prefix="../", json_ld=about_ld, bing_verify_token=bing_verify_token
        ),
        encoding="utf-8",
    )
    created_urls.append(about_url)

    # --- 2. /contact/index.html ---
    contact_body = f"""
    <div class="hero">
      <div class="container">
        <p style="margin-bottom:8px;"><a href="../index.html" style="color:#7dd3fc;">← Back to 50-State Map</a></p>
        <h1>Contact &amp; Report Data Updates</h1>
        <p>Spotted a state grant window opening or closing, a new insurance bulletin, or want to share an anonymized carrier discount benchmark? Reach the developer directly.</p>
      </div>
    </div>

    <section>
      <div class="container">
        <div class="contact-grid">
          <div class="card">
            <h2>Direct Developer Contact</h2>
            <p>All inquiries, statutory corrections, and homeowner benchmark reports go directly to the site operator:</p>
            <div class="info-box" style="margin:14px 0;">
              <h3>{esc(operator['name'])} ({esc(operator['handle'])})</h3>
              <p style="margin-bottom:10px;">
                <strong>Email:</strong> <a href="mailto:{esc(operator['email'])}">{esc(operator['email'])}</a><br>
                <strong>Operator Hub:</strong> <a href="{esc(operator['siteUrl'])}" target="_blank" rel="noopener noreferrer">{esc(operator['siteUrl'])} ↗</a><br>
                <strong>Typical Response:</strong> Within 2–4 business days
              </p>
              <button type="button" id="copy-direct-email" class="btn btn-outline" data-email="{esc(operator['email'])}">Copy Email Address</button>
            </div>

            <h3>What You Can Report</h3>
            <ul>
              <li><strong>Grant Window Status Changes:</strong> Lottery openings, waitlists, or funding pauses (e.g., FL MSFH, LA LFHP, AL SAH, OK SOH, SC Safe Home).</li>
              <li><strong>Statute &amp; DOI Bulletins:</strong> Newly signed state bills, effective dates, or updated benchmark percentages.</li>
              <li><strong>Real-World Homeowner Data (UGC):</strong> Anonymized peril-portion percentages, actual discounts received after IBHS FORTIFIED or Wildfire certification, or evaluator fees paid.</li>
              <li><strong>Privacy &amp; Legal Requests:</strong> Data removal, copyright notices, or policy inquiries.</li>
            </ul>

            <div class="notice-box" style="margin-top:16px;">
              <strong>Please Note:</strong> We cannot provide personalized legal advice, licensed insurance brokerage, or individual grant eligibility rulings. For binding policy decisions, contact a licensed insurance agent or your state Department of Insurance.
            </div>
          </div>

          <div class="card">
            <h2>Build a Structured Correction / Report Email</h2>
            <p style="color:var(--muted);margin-top:-6px;">
              This helper runs 100% in your browser (no server form tracking). Fill in the details to open your email client with a structured message or copy it to paste manually.
            </p>
            <form id="contact-report-form" class="form-grid" onsubmit="return false;">
              <div class="field full">
                <label for="rep-topic">Inquiry / Report Type</label>
                <select id="rep-topic">
                  <option value="Grant Status Update">Grant Status Update (Open / Lottery / Paused)</option>
                  <option value="Statute / DOI Correction">Statute or Insurance Bulletin Correction</option>
                  <option value="Homeowner Real-World Report">Homeowner Real-World Discount / Fee Report (UGC)</option>
                  <option value="Simulator Math / Bug Report">Simulator Formula or Bug Report</option>
                  <option value="General / Press / Privacy Inquiry">General / Press / Privacy Inquiry</option>
                </select>
              </div>
              <div class="field full">
                <label for="rep-state">State</label>
                <select id="rep-state"></select>
              </div>
              <div class="field full">
                <label for="rep-source">Official Source URL (Optional)</label>
                <input id="rep-source" type="url" placeholder="https://...">
              </div>
              <div class="field full">
                <label for="rep-details">Details / Observed Numbers</label>
                <textarea id="rep-details" class="email-out" style="min-height:110px;background:#fff;" placeholder="Example: In Louisiana, my carrier quoted a 29% credit on the $2,300 hurricane portion after submitting our IBHS FORTIFIED Roof certificate..."></textarea>
              </div>
              <div class="field full">
                <label class="checkbox-row">
                  <input id="rep-ugc-consent" type="checkbox">
                  You may include my anonymized, aggregated figures in future state benchmark updates (no personal info published).
                </label>
              </div>
            </form>

            <div style="margin-top:16px;">
              <label for="rep-preview" style="font-size:0.82rem;font-weight:600;color:var(--muted);display:block;margin-bottom:4px;">Generated Email Preview</label>
              <textarea id="rep-preview" class="email-out" style="min-height:170px;" readonly></textarea>
              <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:12px;">
                <a id="rep-mailto-btn" class="btn" href="mailto:{esc(operator['email'])}">Open in Email Client →</a>
                <button type="button" id="rep-copy-btn" class="btn btn-outline">Copy Message</button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
    """

    contact_url = f"{domain}/contact/"
    contact_ld = json.dumps({
        "@context": "https://schema.org",
        "@type": "ContactPage",
        "name": f"Contact {site['name']}",
        "url": contact_url,
        "mainEntity": {
            "@type": "ContactPoint",
            "contactType": "editorial and technical support",
            "email": operator["email"],
            "availableLanguage": ["English", "Japanese"],
        },
    })

    (DIST_DIR / "contact").mkdir(parents=True, exist_ok=True)
    (DIST_DIR / "contact" / "index.html").write_text(
        layout(
            f"Contact & Report Updates | {site['name']}",
            f"Contact developer {operator['name']} ({operator['email']}) to report state home-hardening grant updates, statutory corrections, or homeowner discount benchmarks.",
            contact_body, site, operator, data_json, canonical_url=contact_url, asset_prefix="../", json_ld=contact_ld, bing_verify_token=bing_verify_token
        ),
        encoding="utf-8",
    )
    created_urls.append(contact_url)

    # --- 3. /privacy/index.html ---
    privacy_body = f"""
    <div class="hero">
      <div class="container">
        <p style="margin-bottom:8px;"><a href="../index.html" style="color:#7dd3fc;">← Back to 50-State Map</a></p>
        <h1>Privacy Policy</h1>
        <p>Effective Date: {esc(site['updated'])} · Operated by {esc(operator['name'])} ({esc(operator['handle'])})</p>
      </div>
    </div>

    <section>
      <div class="container">
        <div class="card prose">
          <h2>1. Privacy-First Core Principle (Client-Side Processing)</h2>
          <p>
            {esc(site['name'])} is engineered as a static, client-side web application. All interactive features—including the 50-state map,
            the True Payback &amp; NPV Simulator, the Insurer Email Template generator, and the Contact email builder—execute locally inside your web browser.
            <strong>We do not collect, transmit, or store the financial figures (premiums, project costs, grant amounts, or tax brackets) you enter into the simulator.</strong> When you use the optional Live Weather sync, your browser communicates directly with the U.S. government NOAA/NWS public API (<code>api.weather.gov</code>); if you click "Use My GPS," coordinates stay strictly in your browser to query NWS and are never sent to our servers.
          </p>

          <h2>2. Information Collected Automatically (Infrastructure)</h2>
          <p>
            This site is hosted on <strong>Cloudflare Pages</strong>. Like all standard web infrastructure, Cloudflare may process transient technical metadata
            (such as IP address, user-agent string, requested URL, and edge cache telemetry) strictly to deliver pages securely, mitigate DDoS attacks, and maintain network reliability.
            We do not operate custom user accounts, behavioral fingerprinting, or cross-site data brokers.
          </p>

          <h2>3. Cookies, Analytics &amp; Third-Party Advertising</h2>
          <p>
            By default, core site functionality requires no tracking cookies. However, to sustain free access to this tool, we may use:
          </p>
          <ul>
            <li><strong>Privacy-Friendly Analytics:</strong> Aggregated, cookie-free pageview metrics (such as Cloudflare Web Analytics) to understand which state guides need priority updates.</li>
            <li><strong>Third-Party Advertising (e.g., Google AdSense):</strong> Third-party vendors, including Google, may use cookies to serve ads based on a user's prior visits to this website or other websites. You may opt out of personalized advertising at any time via <a href="https://adssettings.google.com/" target="_blank" rel="noopener noreferrer">Google Ads Settings ↗</a> or <a href="https://optout.networkadvertising.org/" target="_blank" rel="noopener noreferrer">aboutads.info / NAI ↗</a>.</li>
            <li><strong>Affiliate Links:</strong> Outbound links to retail products or insurance comparison partners may include referral parameters so merchants know you arrived from {esc(site['name'])}. Once you leave this site, the destination site's privacy policy governs your interaction.</li>
          </ul>

          <h2>4. Information You Voluntarily Email Us</h2>
          <p>
            If you email <a href="mailto:{esc(operator['email'])}">{esc(operator['email'])}</a> to report a statute correction, grant status change, or real-world discount experience:
          </p>
          <ul>
            <li>Your email address and message are used solely to respond to you and verify factual updates.</li>
            <li>We never sell, rent, or trade your email address or personal contact details to insurers, contractors, or lead brokers.</li>
            <li>If you opt in to share anonymized benchmark figures (for example, a carrier's peril-portion percentage in a specific state), no personally identifiable information (name, street address, or policy number) will ever be published.</li>
          </ul>

          <h2>5. Your Privacy Rights (CCPA / CPRA, GDPR &amp; Deletion Requests)</h2>
          <p>
            Regardless of whether you reside in California, another U.S. state, the EEA/UK, or Japan, you have the right to request access to, correction of, or deletion of any email correspondence you have sent us.
            Simply email <a href="mailto:{esc(operator['email'])}">{esc(operator['email'])}</a> with the subject line <code>Privacy Deletion Request</code>, and we will delete your correspondence promptly.
          </p>

          <h2>6. Policy Updates &amp; Contact</h2>
          <p>
            We may update this Privacy Policy as features evolve. Material changes will be reflected by the Effective Date at the top of this page.
            Questions? Contact <strong>{esc(operator['name'])}</strong> at <a href="mailto:{esc(operator['email'])}">{esc(operator['email'])}</a>.
          </p>
        </div>
      </div>
    </section>
    """

    privacy_url = f"{domain}/privacy/"
    privacy_ld = json.dumps({
        "@context": "https://schema.org",
        "@type": "WebPage",
        "name": f"Privacy Policy | {site['name']}",
        "url": privacy_url,
        "dateModified": site["updated"],
        "author": author_obj,
    })

    (DIST_DIR / "privacy").mkdir(parents=True, exist_ok=True)
    (DIST_DIR / "privacy" / "index.html").write_text(
        layout(
            f"Privacy Policy | {site['name']}",
            f"Privacy policy for {site['name']}: 100% client-side financial modeling, Cloudflare Pages hosting, ad/cookie disclosures, and data deletion rights.",
            privacy_body, site, operator, data_json, canonical_url=privacy_url, asset_prefix="../", json_ld=privacy_ld, bing_verify_token=bing_verify_token
        ),
        encoding="utf-8",
    )
    created_urls.append(privacy_url)

    # --- 4. /terms/index.html ---
    terms_body = f"""
    <div class="hero">
      <div class="container">
        <p style="margin-bottom:8px;"><a href="../index.html" style="color:#7dd3fc;">← Back to 50-State Map</a></p>
        <h1>Terms of Use &amp; Legal Disclaimer</h1>
        <p>Effective Date: {esc(site['updated'])} · Operated by {esc(operator['name'])} ({esc(operator['handle'])})</p>
      </div>
    </div>

    <section>
      <div class="container">
        <div class="card prose">
          <h2>1. Acceptance of Terms</h2>
          <p>
            By accessing or using {esc(site['name'])} (the "Site"), you agree to these Terms of Use. If you do not agree, please discontinue use of the Site.
          </p>

          <h2>2. Informational &amp; Mathematical Modeling Only (No Professional Advice)</h2>
          <div class="notice-box">
            <strong>Important Notice:</strong> Nothing on this Site constitutes licensed insurance advice, legal advice, tax advice, structural engineering advice, or a binding offer of insurance coverage or grant funding.
          </div>
          <ul>
            <li><strong>Insurance Discounts Vary by Carrier:</strong> Statutory discount mandates often apply only to admitted carriers and frequently apply strictly to the windstorm, hurricane, hail, or wildfire peril portion of a policy—not the total premium. Surplus lines carriers and specific policy forms may be exempt.</li>
            <li><strong>Grant Availability Changes Rapidly:</strong> State home-hardening grants (including MSFH, LFHP, SAH, SOH, NCIUA, SC Safe Home, and SKHP) are subject to legislative appropriations, lottery caps, income tiers, and county restrictions. Always verify live funding status directly on the official state portal before hiring a contractor.</li>
            <li><strong>Financial &amp; Wildfire Physics Estimates:</strong> Outputs from the Payback/NPV/IRR simulator and the Rothermel (1972) surface fire physics calculator are educational modeling estimates based on simplified uniform-fuel assumptions—not binding financial quotes, fire-engineering certifications, or evacuation instructions. Always obtain written confirmation from your carrier and follow official NOAA/NWS warnings and local emergency authorities.</li>
          </ul>

          <h2>3. User-Submitted Corrections &amp; Benchmark Reports (UGC)</h2>
          <p>
            If you voluntarily submit factual corrections, official links, or anonymized real-world homeowner experience data (such as carrier discount percentages or evaluator fees) via email or our contact workflow,
            you grant {esc(operator['name'])} a non-exclusive, royalty-free, perpetual right to verify, aggregate, anonymize, and publish those non-personal facts to improve the Site's public dataset.
            Do not submit confidential third-party documents or personally identifiable information belonging to others.
          </p>

          <h2>4. External Links &amp; Third-Party Services</h2>
          <p>
            This Site links to official state government portals, IBHS resources, and potentially third-party affiliate or advertising partners.
            We do not control and are not responsible for the availability, accuracy, or practices of external websites.
          </p>

          <h2>5. Intellectual Property</h2>
          <p>
            Original source code, UI design, written summaries, and curated dataset structures on this Site are copyright © 2026 {esc(operator['name'])}.
            Public statutes, government program names, and official regulatory citations remain the property of their respective public authorities.
            You may cite or link to our data tables and calculators with clear attribution to {esc(site['name'])}.
          </p>

          <h2>6. Disclaimer of Warranties &amp; Limitation of Liability</h2>
          <p>
            The Site is provided on an <strong>"AS IS" and "AS AVAILABLE"</strong> basis without warranties of any kind, express or implied, including merchantability, fitness for a particular purpose, or continuous accuracy.
            To the fullest extent permitted by applicable law, {esc(operator['name'])} shall not be liable for any direct, indirect, incidental, consequential, or financial damages arising from your reliance on Site estimates, missed grant deadlines, or contractor/insurer disputes.
          </p>

          <h2>7. Contact for Legal &amp; Editorial Notices</h2>
          <p>
            Questions, attribution inquiries, or legal notices may be sent to <strong>{esc(operator['name'])}</strong> at <a href="mailto:{esc(operator['email'])}">{esc(operator['email'])}</a>.
          </p>
        </div>
      </div>
    </section>
    """

    terms_url = f"{domain}/terms/"
    terms_ld = json.dumps({
        "@context": "https://schema.org",
        "@type": "WebPage",
        "name": f"Terms of Use & Disclaimer | {site['name']}",
        "url": terms_url,
        "dateModified": site["updated"],
        "author": author_obj,
    })

    (DIST_DIR / "terms").mkdir(parents=True, exist_ok=True)
    (DIST_DIR / "terms" / "index.html").write_text(
        layout(
            f"Terms of Use & Disclaimer | {site['name']}",
            f"Terms of use, financial modeling disclaimers, UGC contribution terms, and liability limitations for {site['name']}.",
            terms_body, site, operator, data_json, canonical_url=terms_url, asset_prefix="../", json_ld=terms_ld, bing_verify_token=bing_verify_token
        ),
        encoding="utf-8",
    )
    created_urls.append(terms_url)

    return created_urls


def build() -> None:
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    site = data["site"]
    operator = data["operator"]
    seo = data.get("seo", {})
    domain = (os.environ.get("SITE_DOMAIN") or site["domain"]).strip().rstrip("/")
    indexnow_key = (os.environ.get("INDEXNOW_KEY") or seo.get("indexNowKey") or "").strip()
    bing_verify_token = (os.environ.get("BING_VERIFY_TOKEN") or seo.get("bingVerifyToken") or "").strip()
    license_url = seo.get("licenseUrl", "https://creativecommons.org/licenses/by/4.0/")
    states = data["states"]
    featured = [s for s in states if s.get("featured")]
    state_by_code = {s["code"]: s for s in states}
    firms = load_firms_data()
    # Do not leak private IndexNow key into client-side window.__APP_DATA__
    public_data = {"site": site, "operator": operator, "states": states, "firms": firms}
    data_json = json.dumps(public_data, separators=(",", ":"))
    author_obj = person_schema(operator)

    if DIST_DIR.exists():
        shutil.rmtree(DIST_DIR)
    (DIST_DIR / "assets").mkdir(parents=True)
    (DIST_DIR / "states").mkdir(parents=True)
    (DIST_DIR / "data").mkdir(parents=True)
    (DIST_DIR / "data" / "firms_live.json").write_text(
        json.dumps(firms, separators=(",", ":")) + "\n", encoding="utf-8"
    )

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

    {trust_byline(site, operator, asset_prefix="")}

    <section id="map">
      <div class="container">
        <div class="card">
          <div class="map-header">
            <h2 style="margin:0;">Interactive 50-State Mitigation Map</h2>
            <div class="layer-tabs">
              <button type="button" class="layer-btn active" data-layer="lawStatus">Discount Laws</button>
              <button type="button" class="layer-btn" data-layer="grantStatus">State Grants</button>
              <button type="button" class="layer-btn" data-layer="hazard">Primary Hazard</button>
              <button type="button" class="layer-btn" data-layer="liveAlert">Live NWS Alerts</button>
              <button type="button" class="layer-btn" data-layer="firmsSat">NASA Satellites (FIRMS)</button>
            </div>
          </div>
          <p id="nws-map-status" style="font-size:0.83rem;color:var(--muted);margin:0 0 6px;">
            <span class="live-dot loading"></span>Connecting to NOAA/NWS active alerts feed...
          </p>
          <p id="firms-map-status" style="font-size:0.83rem;color:var(--muted);margin:0 0 12px;">
            {firms_summary_line(firms)}
          </p>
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

    {wildfire_physics_block(state_by_code["LA"])}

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
        "@graph": [
            {
                "@type": "WebSite",
                "@id": f"{index_url}#website",
                "name": site["name"],
                "url": index_url,
                "description": site["tagline"],
                "inLanguage": "en-US",
                "publisher": author_obj,
            },
            {
                "@type": "WebApplication",
                "@id": f"{index_url}#app",
                "name": f"{site['name']} — U.S. Home Hardening Payback & Grant Tracker",
                "applicationCategory": "FinanceApplication",
                "operatingSystem": "Any",
                "isAccessibleForFree": True,
                "url": index_url,
                "dateModified": site["updated"],
                "author": author_obj,
                "publisher": author_obj,
            },
            {
                "@type": "Dataset",
                "@id": f"{index_url}#dataset",
                "name": "U.S. 50-State Home Hardening Grants & Insurance Mitigation Discount Laws (2026–2027)",
                "description": "Curated 50-state dataset of mandatory and permissive homeowners insurance mitigation discounts, state FORTIFIED and wildfire grant caps, and peril-portion benchmarks.",
                "url": index_url,
                "license": license_url,
                "dateModified": site["updated"],
                "creator": author_obj,
                "spatialCoverage": {"@type": "Place", "name": "United States"},
                "variableMeasured": [
                    "Mandatory Insurance Mitigation Discount Status",
                    "Maximum State Home Hardening Grant Cap (USD)",
                    "Typical Peril-Portion Discount Percentage",
                    "Primary Natural Hazard Peril",
                ],
                "distribution": [
                    {"@type": "DataDownload", "encodingFormat": "text/plain", "contentUrl": f"{domain}/llms.txt"},
                    {"@type": "DataDownload", "encodingFormat": "application/atom+xml", "contentUrl": f"{domain}/feed.xml"},
                ],
            },
        ],
    })

    (DIST_DIR / "index.html").write_text(
        layout(
            f"{site['name']} — 50-State Home Hardening Grants & Insurance Discount Map",
            "Track state wildfire & FORTIFIED roof grants, mandatory homeowners insurance discounts, and true discounted payback ROI across all 50 U.S. states.",
            index_body, site, operator, data_json, canonical_url=index_url, asset_prefix="", json_ld=index_ld, bing_verify_token=bing_verify_token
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
            <nav class="breadcrumb" aria-label="Breadcrumb"><a href="../index.html">Home (50-State Map)</a> › <a href="../index.html#top15">Top 15 States</a> › <span>{esc(s['name'])}</span></nav>
            <h1>{esc(s['name'])} Home Hardening Grants &amp; Insurance Discounts (2026–2027)</h1>
            <p>{esc(s['summary'])}</p>
            <div class="badge-row">
              <span class="pill">Statute: {esc(s['lawTitle'])}</span>
              <span class="pill">Grant: {grant_label}</span>
              <span class="pill">Primary Hazard: {esc(s['hazard'].upper())}</span>
            </div>
          </div>
        </div>

        {trust_byline(site, operator, asset_prefix="../", source_url=s["officialUrl"], source_label=f"{s['name']} Official Resource")}

        <section style="padding-bottom:0;">
          <div class="container">
            <div id="state-nws-banner" class="nws-banner" style="margin-top:0;">
              <span class="live-dot loading"></span>Checking live NOAA/NWS alerts for {esc(s['name'])}...
            </div>
            {firms_state_banner(s, firms)}
          </div>
        </section>
        <script>window.__STATE_PAGE_CODE__ = "{esc(s['code'])}";</script>

        {quick_facts_block(s, site["updated"])}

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
        {wildfire_physics_block(s)}
        {email_block()}
        """

        faq_ld = json.dumps({
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "BreadcrumbList",
                    "itemListElement": [
                        {"@type": "ListItem", "position": 1, "name": "50-State Map", "item": index_url},
                        {"@type": "ListItem", "position": 2, "name": "Top 15 States", "item": f"{index_url}#top15"},
                        {"@type": "ListItem", "position": 3, "name": s["name"], "item": state_url},
                    ],
                },
                {
                    "@type": "Article",
                    "headline": f"{s['name']} Home Hardening Grants & Insurance Discounts (2026–2027)",
                    "description": s["summary"],
                    "url": state_url,
                    "datePublished": "2026-12-22",
                    "dateModified": site["updated"],
                    "author": author_obj,
                    "publisher": author_obj,
                },
                {
                    "@type": "FAQPage",
                    "dateModified": site["updated"],
                    "author": author_obj,
                    "mainEntity": [
                        {
                            "@type": "Question",
                            "name": f"Does {s['name']} require homeowners insurance discounts for home hardening?",
                            "acceptedAnswer": {"@type": "Answer", "text": f"{s['lawTitle']}. {s['summary']}"},
                        },
                        {
                            "@type": "Question",
                            "name": f"What home hardening grant is available in {s['name']}?",
                            "acceptedAnswer": {"@type": "Answer", "text": f"{s['grantName']} ({grant_label}). Official portal: {s['officialUrl']}"},
                        },
                        {
                            "@type": "Question",
                            "name": f"How much can a {s['name']} homeowner save on insurance after hardening?",
                            "acceptedAnswer": {
                                "@type": "Answer",
                                "text": f"Benchmark discounts in {s['name']} average around {s['discountPct']}% applied to the {s['hazard']}-peril portion (typically ~{s['hazardShare']}% of total premium), not the entire policy.",
                            },
                        },
                    ],
                },
            ],
        })

        out_file = DIST_DIR / "states" / f"{s['slug']}.html"
        out_file.write_text(
            layout(
                f"{s['name']} Home Hardening Grants & Insurance Discount Calculator | {site['name']}",
                f"{s['name']} ({s['code']}) mitigation discount law ({s['lawTitle']}), {s['grantName']} details, and true NPV payback calculator.",
                state_body, site, operator, data_json, canonical_url=state_url, asset_prefix="../", json_ld=faq_ld, bing_verify_token=bing_verify_token
            ),
            encoding="utf-8",
        )
        urls.append(state_url)

    # 3. Build Trust / E-E-A-T Pages (/about/, /contact/, /privacy/, /terms/)
    urls.extend(build_trust_pages(site, operator, featured, data_json, domain, bing_verify_token=bing_verify_token))

    # 4. Generate sitemap.xml, robots.txt (Bing & AI-search grounding friendly), feed.xml, llms.txt
    sitemap_items = "\n".join(
        f"  <url><loc>{esc(u)}</loc><lastmod>{site['updated']}</lastmod></url>" for u in urls
    )
    (DIST_DIR / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{sitemap_items}\n</urlset>\n',
        encoding="utf-8",
    )

    robots_txt = (
        "# Explicitly allow major search engines & AI search grounding crawlers\n"
        "User-agent: Bingbot\nAllow: /\n\n"
        "User-agent: msnbot\nAllow: /\n\n"
        "User-agent: OAI-SearchBot\nAllow: /\n\n"
        "User-agent: PerplexityBot\nAllow: /\n\n"
        "User-agent: Googlebot\nAllow: /\n\n"
        "User-agent: Applebot\nAllow: /\n\n"
        "User-agent: *\nAllow: /\n\n"
        f"Sitemap: {domain}/sitemap.xml\n"
        f"# Atom Feed: {domain}/feed.xml\n"
        f"# Machine-Readable Directory: {domain}/llms.txt\n"
    )
    (DIST_DIR / "robots.txt").write_text(robots_txt, encoding="utf-8")

    # Atom 1.0 feed (accepted by Bing Webmaster Tools for fast update discovery)
    feed_entries = [
        f"""  <entry>
    <title>{esc(site['name'])} — 50-State Home Hardening Grants &amp; Insurance Discount Map</title>
    <link href="{esc(index_url)}"/>
    <id>{esc(index_url)}</id>
    <updated>{esc(site['updated'])}T00:00:00Z</updated>
    <summary>{esc(site['tagline'])} with peril-adjusted NPV payback math and live NOAA/NWS Rothermel (1972) fire physics.</summary>
  </entry>"""
    ]
    for s in featured:
        s_url = f"{domain}/states/{s['slug']}.html"
        feed_entries.append(
            f"""  <entry>
    <title>{esc(s['name'])} Home Hardening Grants &amp; Insurance Discounts (2026–2027)</title>
    <link href="{esc(s_url)}"/>
    <id>{esc(s_url)}</id>
    <updated>{esc(site['updated'])}T00:00:00Z</updated>
    <summary>{esc(s['lawTitle'])} — {esc(s['grantName'])}: {esc(s['summary'])}</summary>
  </entry>"""
        )
    feed_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>{esc(site['name'])} — U.S. Home Hardening Tracker</title>
  <subtitle>{esc(site['tagline'])}</subtitle>
  <link href="{esc(domain)}/feed.xml" rel="self" type="application/atom+xml"/>
  <link href="{esc(index_url)}"/>
  <id>{esc(index_url)}</id>
  <updated>{esc(site['updated'])}T00:00:00Z</updated>
  <author><name>{esc(operator['name'])}</name></author>
{chr(10).join(feed_entries)}
</feed>
"""
    (DIST_DIR / "feed.xml").write_text(feed_xml, encoding="utf-8")

    # llms.txt — clean machine-readable index for Microsoft Copilot & AI search grounding
    llms_lines = [
        f"# {site['name']}",
        "",
        f"> {site['tagline']}. Independent 50-state directory of U.S. wildfire, hurricane, and hail home-hardening grants, statutory homeowners insurance mitigation discounts, peril-adjusted financial payback / NPV / IRR modeling, and client-side NOAA/NWS + Rothermel (1972) surface fire physics.",
        "",
        f"- Maintainer: {operator['name']} ({operator['handle']}) — {operator['email']}",
        f"- Last Verified: {site['updated']}",
        f"- Curated Dataset License: {license_url}",
        f"- Sitemap: {domain}/sitemap.xml",
        f"- Atom Feed: {domain}/feed.xml",
        "",
        "## Core Tools & Policy Pages",
        f"- [50-State Interactive Map, ROI Simulator & Fire Physics]({index_url})",
        f"- [About, Verification Methodology & Primary Sources]({domain}/about/)",
        f"- [Contact & Submit Statute/Grant Updates]({domain}/contact/)",
        f"- [Privacy Policy]({domain}/privacy/)",
        f"- [Terms of Use & Disclaimers]({domain}/terms/)",
        "",
        "## Top 15 High-Demand State Guides",
    ]
    for s in featured:
        grant_txt = f"up to ${s['grantCap']:,}" if s["grantCap"] > 0 else "no statewide direct grant"
        llms_lines.append(
            f"- [{s['name']} ({s['code']})]({domain}/states/{s['slug']}.html): {s['lawStatus']} discount ({s['lawTitle']}); {s['grantName']} ({grant_txt}); ~{s['discountPct']}% benchmark on {s['hazardShare']}% {s['hazard']} peril portion."
        )
    (DIST_DIR / "llms.txt").write_text("\n".join(llms_lines) + "\n", encoding="utf-8")

    # 5. IndexNow Ownership Key File (/{key}.txt — exact UTF-8 key, no extra characters)
    if indexnow_key:
        if not re.fullmatch(r"[A-Za-z0-9-]{8,128}", indexnow_key):
            raise ValueError(f"Invalid IndexNow key format: {indexnow_key!r} (must be 8-128 chars [A-Za-z0-9-])")
        (DIST_DIR / f"{indexnow_key}.txt").write_text(indexnow_key, encoding="utf-8")

    # 6. Optional Bing Webmaster Tools XML Verification (/BingSiteAuth.xml)
    if bing_verify_token:
        bing_xml = (
            '<?xml version="1.0"?>\n'
            "<users>\n"
            f"  <user>{esc(bing_verify_token)}</user>\n"
            "</users>\n"
        )
        (DIST_DIR / "BingSiteAuth.xml").write_text(bing_xml, encoding="utf-8")

    print(f"Built {len(urls)} pages + feed.xml + llms.txt + IndexNow key into {DIST_DIR}")


if __name__ == "__main__":
    build()

HomeHardeningMap — NASA FIRMS VIIRS 375m Satellite Integration Patch (v1.4)
===========================================================================

Built cleanly on top of v1.3.1. Does NOT overwrite your `data/states.json` (your production
domain, IndexNow key, and Bing verification token remain intact).

What this patch adds:
1. `scripts/fetch_firms.py` (Zero-dependency Python 3.11 stdlib):
   - Fetches 24-hour 375 m VIIRS thermal anomalies from active operational satellites
     **NOAA-20 (`VIIRS_NOAA20_NRT`)** and **NOAA-21 (`VIIRS_NOAA21_NRT`)** across CONUS,
     Alaska, and Hawaii (6 lightweight Area API calls vs 5,000/10-min free MAP_KEY quota).
   - Filters out low-confidence sun-glint pixels by default (`nominal` + `high` only),
     deduplicates detections, and assigns points to U.S. states using U.S. Census TIGERweb
     50-state GeoJSON ray-casting (with a built-in 50-state offline fallback).
   - Outputs lightweight `data/firms_live.json` with per-state counts, high-confidence counts,
     max/avg Fire Radiative Power (FRP in MW), and top 3 hotspots per state.
   - Safe CI guard: exits cleanly (code 0) if `NASA_FIRMS_KEY` secret is not configured yet.
   - Includes `--sample` / `--reset` / `--input-csv` modes for local preview & testing.

2. `.github/workflows/firms-sync.yml`:
   - Runs every 6 hours (`0 */6 * * *` ≈ 120 builds/month, safely within Cloudflare Pages'
     500 free monthly builds) plus manual `workflow_dispatch`.
   - Commits `data/firms_live.json` only when changed; triggers Cloudflare Pages rebuild
     without triggering IndexNow spam (since `indexnow.yml` watches `data/states.json`, not `firms_live.json`).

3. Interactive 50-State Map & Top-15 State Page Integration (`build.py`, `src/app.js`, `src/style.css`):
   - Adds a 5th map layer tab: **NASA Satellites (FIRMS)** with 4-tier activity coloring.
   - Displays a 24h NASA FIRMS banner directly below the live NOAA/NWS alert banner on all
     Top-15 state pages, including transparent thermal-anomaly caveats (wildfires vs prescribed
     burns / static industrial heat sources).
   - **1-Click Hotspot → Rothermel (1972) Fire Physics:** Click any detected hotspot chip on
     a state page to load its exact `(lat, lon)` into the Rothermel surface fire engine and
     immediately sync live NOAA/NWS hourly weather at that location.

How to Apply
------------
[Method 1] One-Command Python Applier (Recommended — preserves your data/states.json):
  python apply_patch.py C:\path\to\home-hardening-tracker

[Method 2] Standard Git Patch (onto clean v1.3.1):
  Copy `firms-v1.4.patch` into your repo folder and run:
    git apply firms-v1.4.patch

Setup After Pushing to GitHub
-----------------------------
1. Get a free MAP_KEY at https://firms.modaps.eosdis.nasa.gov/api/map_key/
2. GitHub Repo → Settings → Secrets and variables → Actions → New repository secret:
     Name:   NASA_FIRMS_KEY
     Secret: <your MAP_KEY>
3. Go to Actions → "Sync NASA FIRMS Satellite Thermal Anomalies" → Run workflow.

HomeHardeningMap — Live NOAA/NWS API + Rothermel (1972) Wildfire Physics Patch (v1.2)
=====================================================================================

Zero-cost, 100% browser-side patch (no backend, no Cloudflare Workers quota, no API keys).

What this patch adds:
1. Live NOAA/NWS 50-State Alert Layer ("Live NWS Alerts" tab on the U.S. map):
   - Fetches active Red Flag Warnings, Fire Weather Watches, Hurricane/High Wind/Severe Storm
     warnings directly from https://api.weather.gov/alerts/active with CORS-safe headers and
     10-minute sessionStorage caching.
   - Highlights affected states on the 50-state map and lists active alerts inside the state
     detail panel and at the top of each Top-15 state guide page.
2. Browser-Side Rothermel (1972) + Albini (1976) + Byram (1959) Surface Fire Physics Module:
   - Full multi-component USFS surface fire spread equations for 6 Anderson (1982) WUI fuel
     models (FM1, FM2, FM4, FM5, FM8, FM9).
   - One-click "Sync Live NWS Weather" (via api.weather.gov/points -> forecastHourly) using
     each state's WUI reference coordinates, custom Lat/Lon, or optional on-device browser GPS.
   - Computes Simard (1968) Equilibrium Moisture Content (EMC), Tetens Vapor Pressure Deficit
     (VPD), Surface Rate of Spread (ch/hr & ft/min), Byram Fireline Intensity (Btu/ft·s), and
     Modeled Flame Length (ft) with a scaled SVG comparison against a 1-story house eave (10 ft)
     plus actionable home-hardening priorities.
3. E-E-A-T Policy Updates:
   - Updates /about/, /privacy/, and /terms/ with peer-reviewed USFS citations, direct browser-to-NOAA
     privacy disclosure, and emergency-guidance disclaimers.

How to Apply
------------
[Method 1] Standard Git Patch (if E-E-A-T v1.1 patch is already applied):
  1. Copy `nws-rothermel.patch` into your `home-hardening-tracker` folder.
  2. Run:
       git apply nws-rothermel.patch
       python build.py

[Method 2] One-Command Python Applier (works on BOTH v1.0 base AND v1.1 E-E-A-T):
  Run from the extracted patch folder:
       python apply_patch.py C:\path\to\home-hardening-tracker

[Method 3] Manual Copy:
  Copy all files inside `overlay/` into your `home-hardening-tracker/` folder (overwrite existing).

Verify locally & push to GitHub:
  cd home-hardening-tracker
  python build.py
  python -m http.server -d dist 8000
  git add .
  git commit -m "Add Live NOAA/NWS alerts and Rothermel (1972) wildfire physics engine"
  git push

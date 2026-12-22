HomeHardeningMap — E-E-A-T & Transparency Patch (About / Contact / Privacy / Terms)
===================================================================================

What this patch adds:
1. /about/   — Operator bio (Kazutaka Kobayashi / webmaster-kazu), verification methodology,
               primary source directory (all Top-15 states), privacy-first architecture overview,
               editorial independence disclosure, sister projects, and AboutPage + Person JSON-LD.
2. /contact/ — Direct developer email (webmaster.kazu@gmail.com) with copy button + zero-backend
               structured email builder for statute/grant updates & anonymized homeowner UGC reports
               + ContactPage JSON-LD.
3. /privacy/ — 100% client-side financial modeling guarantee, Cloudflare Pages logs, AdSense/cookie
               disclosure, voluntary email handling, and CCPA/GDPR deletion rights.
4. /terms/   — Informational/modeling disclaimer, carrier peril-portion & grant caveats, UGC license,
               IP, and limitation of liability.
5. Site-wide — E-E-A-T trust & verification byline bar on Home + all 15 state guides, upgraded Header
               & 3-column Footer, author JSON-LD across all pages, sitemap.xml (20 URLs), and CI checks.

How to Apply (Choose any 1 of 3 methods)
----------------------------------------

[Method 1] Standard Git Patch (git apply):
  1. Copy `eeat-transparency.patch` into your `home-hardening-tracker` folder.
  2. Run:
       git apply eeat-transparency.patch
       python build.py

[Method 2] One-Command Python Applier (Windows / macOS / Linux):
  Run from the extracted patch folder:
       python apply_patch.py C:\path\to\home-hardening-tracker

[Method 3] Manual Copy:
  Copy all files inside `overlay/` into your `home-hardening-tracker/` folder (overwrite existing).

After applying, verify & push to GitHub:
  cd home-hardening-tracker
  python build.py
  python -m http.server -d dist 8000
  git add .
  git commit -m "Add E-E-A-T trust pages (About, Contact, Privacy, Terms) and author schema"
  git push

# HomeHardeningMap

Zero-dependency static web application tracking U.S. 50-state home hardening grants, disaster mitigation insurance discount laws, and a peril-adjusted financial payback / NPV / IRR simulator.

Designed for **Cloudflare Pages free tier** (Python 3.11 standard library + vanilla HTML/CSS/JS).

## Project Structure

```text
home-hardening-tracker/
├── data/states.json                   # 50-state tile coordinates + Top-15 state statutes & defaults
├── src/style.css                      # Responsive UI & 50-state CSS grid map
├── src/app.js                         # Interactive map, Live NWS API, Rothermel (1972) fire physics, TVM math & SVG charts
├── build.py                           # Static site generator (index + 15 state guides + About/Contact/Privacy/Terms + sitemap/robots)
├── _headers                           # Cloudflare Pages security & cache headers
├── .gitignore
└── .github/workflows/verify-build.yml # CI build check on GitHub push
```

## Local Preview (Windows / macOS / Linux)

```bash
python build.py
python -m http.server -d dist 8000
```

Open `http://localhost:8000` in your browser.

## Push to GitHub

```bash
git init
git add .
git commit -m "Initial commit: 50-state home hardening map & payback simulator"
git branch -M main
git remote add origin https://github.com/<YOUR_USERNAME>/<YOUR_REPO>.git
git push -u origin main
```

## Deploy on Cloudflare Pages (Free Tier)

1. Go to **Cloudflare Dashboard → Workers & Pages → Create → Pages → Connect to Git**.
2. Select your GitHub repository.
3. Configure build settings:
   - **Build command:** `python3 build.py`
   - **Build output directory:** `dist`
4. After your custom domain or `*.pages.dev` URL is assigned, update `site.domain` in `data/states.json` and push to regenerate `sitemap.xml`, `robots.txt`, and canonical URLs automatically.

## Bing Search, Copilot Grounding & IndexNow Setup

This repository is pre-wired for fast Bing / Microsoft Copilot discovery:

1. **Generate your private IndexNow key (recommended once before launch):**
   ```bash
   python scripts/indexnow_submit.py --generate-key
   ```
   `build.py` automatically publishes `dist/<your-key>.txt` at the site root.
2. **Set your production domain** in `data/states.json` (`site.domain`), then push to `main`.
   - `.github/workflows/indexnow.yml` automatically waits for Cloudflare Pages to deploy and submits **only changed URLs** to `https://api.indexnow.org/indexnow` (Bing, Naver, Yandex, Seznam, Yep, Amazon).
   - For first-time indexing of all 20 URLs, run `Actions → IndexNow Instant Indexing → Run workflow (mode: all)` or run locally:
     ```bash
     python scripts/indexnow_submit.py --check-key
     python scripts/indexnow_submit.py --all
     ```
3. **Bing Webmaster Tools Verification & AI Performance:**
   - Either import directly from Google Search Console, **or** paste your Bing XML/meta verification code into `data/states.json` (`seo.bingVerifyToken`) to auto-generate both `/BingSiteAuth.xml` and `<meta name="msvalidate.01">`.
   - Submit both `https://<your-domain>/sitemap.xml` and `https://<your-domain>/feed.xml` in Bing Webmaster Tools.
   - In Cloudflare Dashboard (**Caching → Configuration**), enable **Crawler Hints** for zero-effort edge-level IndexNow signals alongside GitHub Actions.

## NASA FIRMS Satellite Thermal Anomalies Setup (Free Tier)

This repository includes an automated 6-hour batch pipeline (`.github/workflows/firms-sync.yml` + `scripts/fetch_firms.py`) fetching 375 m VIIRS thermal anomalies from NASA LANCE / FIRMS (**NOAA-20** & **NOAA-21**):

1. Request a free `MAP_KEY` at `https://firms.modaps.eosdis.nasa.gov/api/map_key/`.
2. In your GitHub repository, go to **Settings → Secrets and variables → Actions → New repository secret**:
   - Name: `NASA_FIRMS_KEY`
   - Secret: `<your-32-char-MAP_KEY>`
3. Trigger an immediate sync via **Actions → Sync NASA FIRMS Satellite Thermal Anomalies → Run workflow** (thereafter runs automatically every 6 hours, ~120 builds/month—well inside Cloudflare Pages' 500 free monthly builds, and does **not** trigger IndexNow spam).
4. Optional local preview before registering a key:
   ```bash
   python scripts/fetch_firms.py --sample
   python build.py
   # Reset back when done previewing:
   python scripts/fetch_firms.py --reset
   ```

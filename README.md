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

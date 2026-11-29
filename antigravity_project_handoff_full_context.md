# Paris 15e · Immo Radar — Project Handoff & Context for Google Antigravity

## 1. Project Overview & Goal
We are building a **Paris 15th Arrondissement Real Estate Aggregator & Polygon Tracker** (`Paris 15e · Immo Radar`) hosted via GitHub (`https://github.com/dllanas/paris15-immo-radar`) and cloned locally at:
`C:\Users\damie\Documents\GitHub\paris15-immo-radar`

The system automatically scans **26 public, login-free Paris 15e real estate portals and local agency websites every 30 minutes** via GitHub Actions, filters apartments strictly against our non-negotiable buying criteria, geocodes their street addresses, verifies that they fall inside our exact custom Paris 15e perimeter, and publishes matches to `listings.json` for our single-page web app (`index.html`).

---

## 2. Non-Negotiable Apartment Filtering Criteria (Strict Gatekeeper)
Every listing—whether scraped automatically by `scraper.py` or added manually via the UI—must pass **all four** hard rules:
1. **Minimum Surface:** `surface >= 60` ($60\text{ m}^2$ or larger; updated from $65\text{ m}^2$).
2. **Floor Level (No Ground Floor):** `floor >= 1` (strictly excludes *Rez-de-chaussée / RDC / Souplex*; must be at least 1st floor).
3. **Elevator Required:** `elevator == True` (*Ascenseur: Oui* mandatory).
4. **Geographic Perimeter:** Coordinates `(lat, lng)` must fall strictly inside our custom Paris 15e polygon (bounded roughly by Boulevard Garibaldi / La Motte-Picquet / Cambronne / Sèvres-Lecourbe on the north-east, Pasteur / Volontaires / Vaugirard / Convention on the south-east, Boucicaut / Félix Faure / Commerce on the west).

### Exact Target Polygon Coordinates (`[lat, lng]`)
```json
[
  [48.8489, 2.2981],
  [48.8474, 2.3031],
  [48.8456, 2.3092],
  [48.8431, 2.3126],
  [48.8414, 2.3081],
  [48.8396, 2.3014],
  [48.8375, 2.2963],
  [48.8410, 2.2879],
  [48.8433, 2.2918],
  [48.8450, 2.2940]
]
```
*(Note: In Shapely `scraper.py`, coordinates are `(lng, lat)`; in Leaflet `index.html`, they are `[lat, lng]`.)*

---

## 3. Repository Structure & Existing Files
The repository at `C:\Users\damie\Documents\GitHub\paris15-immo-radar` uses a zero-build static frontend + Python GitHub Actions cron architecture:

```text
C:\Users\damie\Documents\GitHub\paris15-immo-radar\
├── index.html                        # Self-contained frontend (Tailwind CSS + Leaflet.js + Lucide Icons)
├── scraper.py                        # Python scanner (BeautifulSoup4 + Shapely + api-adresse.data.gouv.fr)
├── listings.json                     # Live JSON feed committed every 30 mins and fetched by index.html
└── .github/
    └── workflows/
        └── hourly_scan.yml           # GitHub Actions cron ('*/30 * * * *') that runs scraper.py & commits
```

---

## 4. Target Sources (26 Login-Free Public Portals & Paris 15e Agencies)
We intentionally **excluded** login-walled or heavy anti-bot portals (*Jinka, Leboncoin, Bien'ici, Gens de Confiance*) so the scraper runs 100% autonomously without user credentials.

### Public Portals & Pre-Filtered Links
1. **Breteuil Homes (15e ≥60m²):** `https://breteuilhomes.com/achat/paris?surface=60&subAreas=15eme`
2. **Agence Blomet (Ventes):** `https://www.agenceblomet.fr/annonces/transaction/Vente.html`
3. **SeLoger:** `https://www.seloger.com/list.htm?projects=2&types=1&places=[{ci:750115}]&surface=60/NaN`
4. **PAP:** `https://www.pap.fr/annonce/vente-appartement-paris-15e-g37782-a-partir-de-60-m2`
5. **Logic-Immo:** `https://www.logic-immo.com/`
6. **Figaro Immobilier:** `https://immobilier.lefigaro.fr/annonces/immobilier-vente-appartement-paris+15eme+75015.html?surfaceMin=60`
7. **Hosman:** `https://www.hosman.co/acheter/paris-15e`
8. **Orpi Paris 15e:** `https://www.orpi.com/recherche/buy?realEstateTypes[]=appartement&locations[0][value]=75015&surface[min]=60`
9. **Laforêt Paris 15e:** `https://www.laforet.com/acheter/rechercher?filter[types][]=apartment&filter[cities][]=75115&filter[surface_min]=60`

### Local Paris 15e Independent & Franchise Agencies
10. **L'Agence du 15:** `https://www.lagencedu15.fr/lagence/`
11. **Agence Immotec:** `https://agence-immotec.com/`
12. **S. Mayorkas Immobilier:** `https://www.s-mayorkas.com/contact.html`
13. **Agence Immobilière Paris 15:** `https://www.agenceimmobiliereparis15.fr/contact.html`
14. **Immobilière Paris 15:** `https://www.immobiliereparis15.fr/contact`
15. **City 15 Immobilier:** `https://www.city-15-immobilier.fr/agence-immobiliere-paris15`
16. **Lévine Immobilier:** `https://levine-immobilier.fr/`
17. **Cabinet Bonvallet:** `https://cabinet-bonvallet.com/fr/`
18. **Conseil Richou Immobilier:** `https://www.conseil-richou-immobilier.fr/content/3/qui-sommes-nous.html`
19. **La Bonne Agence:** `https://la-bonne-agence.com/index.php/contact/`
20. **Groupe Marnie Immobilier:** `https://www.marnieimmobilier.com/content/3/le-groupe-marnie-immobilier-a-vos-cotes-depuis-1993.html`
21. **Fredélion Paris 15 Convention:** `https://paris-15-convention.fredelion.com/fr/nous-contacter`
22. **Fredélion Paris 15 Saint-Charles:** `https://www.fredelion.com/fr/nos-agences/fredelion-paris-15-saint-charles/`
23. **Fredélion Paris 15 Sèvres-Lecourbe:** `https://www.fredelion.com/fr/nos-agences/fredelion-paris-15-sevres-lecourbe/`
24. **Century 21 Charles Michels:** `https://century21-paris.fr/agences/charles-michels/`
25. **Century 21 Farré La Motte-Picquet:** `https://century21-paris.fr/agences/farre-la-motte-picquet/`
26. **Citya Immobilier:** `https://www.citya.com/nous-contacter`

---

## 5. Current Technical Architecture & Key Details
- **Frontend (`index.html`):**
  - Renders an interactive **Leaflet.js** map with the red target polygon and Paris Métro station pins (`M6`, `M8`, `M10`, `M12`).
  - Fetches `./listings.json?t=<timestamp>` on page load and polls every 10 minutes.
  - Combines auto-scraped listings (`listings.json`), user-added listings (`localStorage`), and sample benchmark cards (with a toggle to inspect auto-rejected listings).
  - Includes a **Smart Paste Parser** modal (`Add / Paste Listing`) that extracts URL, price, surface, floor, elevator, and street from pasted French listing text, plus a **26-Source Daily Checklist** modal.
- **Scraper (`scraper.py`):**
  - Uses a persistent `requests.Session()` with realistic French browser headers, randomized source ordering, 3–8 second jitter delays, and `ETag` (`If-None-Match` / `304 Not Modified`) caching to avoid blocks.
  - Geocodes street names via the free French government API: `https://api-adresse.data.gouv.fr/search/?q=<street>, 75015 Paris&postcode=75015&limit=1`.
  - Validates `Point(lng, lat)` inside `TARGET_POLYGON` using `shapely`.
- **Automation (`.github/workflows/hourly_scan.yml`):**
  - Scheduled via `cron: '*/30 * * * *'` (every 30 minutes) + `workflow_dispatch` for manual runs.
  - Commits and pushes updates to `listings.json` using `github-actions[bot]`.

---

## 6. Immediate Next Steps for Antigravity Agent
When opening `C:\Users\damie\Documents\GitHub\paris15-immo-radar` in Google Antigravity, please help with:
1. **Verify & Commit Local Files:** Ensure `index.html`, `scraper.py`, `listings.json`, and `.github/workflows/hourly_scan.yml` are saved cleanly in the repository root and push them to `origin/main` (note: Windows PowerShell doesn't have `git` on PATH, so use GitHub Desktop's bundled `git.exe` or Antigravity's Git integration).
2. **Test `scraper.py` Locally & Refine Agency Selectors:** Run `python scraper.py` locally, inspect which of the 26 agency URLs return actual listing pages vs. contact pages (e.g., updating `/contact` URLs to each agency's `/achat` or `/vente` listing catalog URLs), and tailor HTML/CSS selectors per agency so real apartment listings are extracted accurately.
3. **Remove Sample Benchmarks Once Live Data Flows:** Once `listings.json` populates with real scraped apartments, optionally remove or hide `DEFAULT_LISTINGS` in `index.html` so only live matches appear.
4. **Deploy Frontend:** Connect the private GitHub repo to Netlify (or configure GitHub Pages) so the dashboard is accessible online and updates automatically every 30 minutes.
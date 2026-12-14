# Raid attacker rankings

Unofficial Pokémon GO raid attacker rankings from an in-house simulator. Static site — rankings are computed in the browser from CSV files.

## Live site (GitHub Pages)

1. Push this repo to GitHub (public repo for free Pages).
2. **Settings → Pages → Build and deployment**
   - Source: **Deploy from a branch**
   - Branch: `main` (or `master`), folder: **/ (root)**
3. After a minute, open:

   `https://<your-username>.github.io/<repo-name>/`

The root page redirects to `site/`. The app loads CSVs from `data/` and `data/site/`.

## Local preview

```bash
python3 -m http.server 8765
```

Then open [http://127.0.0.1:8765/site/](http://127.0.0.1:8765/site/).

## What is published

| Path | Role |
|------|------|
| `site/` | UI (`index.html`, `app.js`, `styles.css`) |
| `data/site/` | Boss and type ranking CSVs |
| `data/pokemon.csv` | Species metadata for filters |

Large raw sim dumps (`data/raid_damage_results.csv`, `data/raw/`) are gitignored and not required for the site.

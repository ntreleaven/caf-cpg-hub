# JTS CPG Study Hub

Unofficial study aid for the Joint Trauma System Clinical Practice Guidelines
(https://jts.health.mil/index.cfm/CPGs/cpgs): one podcast episode, a one-page summary
and a lean Anki deck per CPG. AI-assisted; always check the current CPG.

- `content/<cluster>.json` – summaries and cards
- `scripts/<cluster>/` – NotebookLM podcast scripts
- `site/audio/<cluster>/<slug>.m4a` – episodes
- `python3 tools/build.py --base-url https://ntreleaven.github.io/caf-cpg-hub/` – rebuilds `site/`

Pushing to `main` deploys `site/` to GitHub Pages.

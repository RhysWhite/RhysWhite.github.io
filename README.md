# Rhys White — personal website

Framework-free GitHub Pages site for `https://rhyswhite.github.io/`.

The site is plain HTML, CSS and a small amount of JavaScript. There is no Jekyll theme, Ruby environment, Node package tree or site-build dependency. GitHub Pages can publish the repository root directly.

## Site structure

- `index.html` — homepage
- `research/index.html` — research programme
- `publications/index.html` — generated publication record + live Altmetric badges
- `software/index.html` — research software and recent observations
- `software/impact/index.html` — research software impact dashboard
- `cv/index.html` — generated browser-native CV; **Print / save PDF** uses the browser print engine
- `about/index.html` — short professional profile
- `data/publications.json` — single publication dataset used by both Publications and CV
- `data/publication-overrides.json` — curated topic labels kept separate from bibliographic metadata
- `data/impact/projects.json` — explicit repository, package, publication and archive identities
- `data/impact/history.json` and `history.csv` — timestamped observations, including failed requests
- `data/impact/{nexcision,branchsnv}.json` — last-known-good values and attempt status
- `impact/snapshots/` and `impact/legacy/` — original boast records and configuration (archived)
- `scripts/` — publication/metric update scripts
- `.github/workflows/` — scheduled publication and software-reach refreshes

## Publish with GitHub Pages

In the GitHub repository:

1. Open **Settings → Pages**.
2. Under **Build and deployment**, choose **GitHub Actions**.
3. The existing `Deploy website` workflow deploys the `master` branch.
4. Save.

The committed `.nojekyll` file ensures GitHub serves the static files directly.

## Automatic publications: ORCID → site

`publications/index.html` and the publication section of `cv/index.html` are generated from the same `data/publications.json` file.

`.github/workflows/publications-sync.yml` runs weekly. It:

1. reads public DOI-bearing works from ORCID `0000-0001-6620-758X`;
2. enriches DOI metadata with Crossref when available;
3. merges curated local topic labels;
4. preserves the previous data if a provider is unavailable;
5. re-renders both Publications and CV;
6. commits only if something changed.

### One-time ORCID setup

The supported ORCID Public API uses a read-only `/read-public` access token. Register a Public API client in ORCID, then add `ORCID_CLIENT_ID` and `ORCID_CLIENT_SECRET` under **Settings → Secrets and variables → Actions**. The workflow obtains the long-lived read-public token automatically.

Alternatively, if you already have a `/read-public` token, add it as `ORCID_ACCESS_TOKEN`.

After that, publication discovery is automatic. To test it immediately, open **Actions → Refresh publications → Run workflow**.

Curated publications without a DOI are retained locally during ORCID refreshes, so a legitimate non-DOI article cannot disappear simply because ORCID discovery is DOI-based.

### Curating publication topics

Bibliographic metadata is automated; scientific categorisation is not delegated to an API.

Edit `data/publication-overrides.json` to assign site filters and compact labels to a DOI. The public filters are deliberately scientific rather than bibliometric: **Outbreak genomics**, **AMR & mobile elements**, **Nanopore implementation**, **Bacterial population genomics**, **Comparative / veterinary genomics**, and **Methods / software**. Publications can belong to more than one theme. New ORCID works without an override receive conservative title-based tags until you curate them. Use `"exclude": true` for a DOI that should remain in ORCID but not appear on the website.

Run locally after changing data:

```bash
python scripts/render_publications.py
```

## Altmetric

The Publications page uses Altmetric's official DOI badge embed. Badges are live and hide themselves when an output has no tracked mentions. Scores are **not** copied into the repository, so they cannot become stale.

No Altmetric API key is required for those visible badges.

## Research software impact

`/software/impact/` displays NEXCISION and BRANCHSNV metrics. The existing **Research software reach** workflow runs on the first day of each month, refreshes external GitHub engagement weekly, and searches Europe PMC for candidate studies once per calendar quarter (retrying failed searches on subsequent full runs). A manual dispatch runs the full collection. The existing `Deploy website` workflow listens for its successful completion and deploys from `master`, including bot-authored data commits.

The dependency-free collector uses GitHub REST API (the workflow's built-in read token for public repositories), PyPI Stats (`last_month`, trailing 30 days), Anaconda.org (package-level cumulative downloads), Zenodo (unique views/downloads for all versions of one archive), and Crossref (journal DOI citations). Zenodo software and benchmarking records are not added together. External GitHub activity excludes the configured owner, anonymous accounts and identifiable bots; it does not identify all automated or affiliated accounts. GitHub repository notifications remain the way to follow new activity as it occurs. BRANCHSNV has no journal DOI or benchmarking archive configured, so those measures are not represented as zero.

No extra API credentials are required for these public endpoints. The existing ORCID/OpenAlex publication workflows are independent. Metrics for the journal article on the Publications page use OpenAlex; the impact dashboard uses Crossref and labels its source explicitly. Their counts need not agree.

**Data and interpretation:** `data/impact/history.json` is the append-preserved long-form observation log; `history.csv` is its downloadable equivalent. Each row identifies project, metric, UTC observation, count or null, status, provider, source URL, measurement window and details. A provider failure generates an unavailable row and retains the last successful value with its original date. GitHub Actions issues a warning instead of aborting deployment of other successful metrics. The dashboard also marks older observations. A genuine zero is displayed as zero. Rolling PyPI counts must not be summed to estimate calendar-year downloads. Date filters show observed endpoints and net changes for non-rolling measures, not a reconstructed daily series. The period-summary CSV exports the first and last available observations for every metric and both projects in the selected date range, with no inferred totals for missing observations. Downloads are not users or installations. Provider corrections can decrease cumulative counts.

The original boast snapshots (August–December 2026) remain unchanged in `impact/snapshots/`. Only equivalent historical GitHub stars/forks, PyPI trailing 30-day downloads, and Bioconda cumulative downloads are imported. Previous preprint or software archive citation counts are excluded from the new journal article series. `impact/legacy/` contains the original boast manifests and converter for provenance only; do not use them to overwrite the current data.

**Published use:** quarterly Europe PMC search candidates are saved to `data/impact/study-candidates.json` (up to 1,000 hits per project, with an explicit truncation flag). Search hits are not counted as use. Review the methods/full text, exclude the tool paper, preprints, duplicate versions, self-use and mentions that do not establish use. Update `data/impact/verified-studies.json` manually, setting `reviewed_on` to the UTC date of the review and recording each independent journal article with `doi` (bare DOI), `title`, and `evidence` (a concise description of where actual use was established). If a review finds none, use an empty studies list with a review date; without a review date the website says not reviewed. The public register is a lower bound. To rebuild after a manual review:

```bash
python scripts/collect_software_metrics.py --offline
```

To test or collect locally:

```bash
python -m unittest discover -s scripts/tests -v
python scripts/collect_software_metrics.py --offline
# Optional: actual public API requests, not required for local preview.
python scripts/collect_software_metrics.py
python -m http.server 8000
```

Visit `http://localhost:8000/software/impact/` (serve the repository root). To initialise current metrics on GitHub, open **Actions → Research software reach → Run workflow** on `master`. If scheduled workflows were disabled because of inactivity, re-enable this workflow first. Watch the run for provider warnings and then check **Deploy website** and the dashboard. Add future public tools deliberately via `projects.json`, the review register and the website links; do not include unpublished or unlisted projects.

## Google Scholar

Google Scholar remains prominently linked as the citation-profile destination. The site does not scrape Scholar: there is no supported public Google Scholar API suitable for a maintainable publication sync.

## Updating core content

The main narrative pages remain intentionally hand-curated:

- `index.html`
- `research/index.html`
- `software/index.html`
- `about/index.html`

This keeps scientific claims deliberate while allowing bibliographic and reach data to update automatically.

## Portrait

Replace `assets/img/rhys-white.jpg` with a new image using the same filename to update the portrait everywhere it is used.

## Website provenance

The current website was rebuilt in 2026 as a framework-free static site using bespoke HTML, CSS, JavaScript and Python tooling. The repository previously used an Academic Pages/Minimal Mistakes-derived site; a repository provenance audit found no substantial retained code or code assets from that theme in the current implementation.

External services and tools used by the current site include GitHub Pages, ORCID, OpenAlex, Altmetric, Crossref, PyPI Stats, Anaconda.org, Zenodo, Europe PMC and historical `boast` snapshots. Relevant acknowledgements are provided on the website and in the repository where appropriate.

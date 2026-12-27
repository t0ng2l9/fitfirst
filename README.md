# FitFirst — try it on, size it right, return less

HackTheFashion Global ’26 entry (track: **Fashion for Everyone**, also fits
Try-On Commerce). An explainable fit engine with a **parametric fit
preview** that runs entirely locally — no photo, no external API key —
because a pretty preview in the wrong size still comes back as a return.
(An optional Clothsy photo try-on client remains in the code, mock-tested
only; this entry never obtained a key, that login path was abandoned and
is not retried, and nothing in the core flow depends on it.)

## What it does
1. **Pick a garment** from the catalog (8 garments, sample size charts,
   labelled as such; per-category dimension weights — trousers ignore chest).
2. **Size recommendation** — deterministic engine over chest/waist/hip,
   preferred ease, fabric stretch (modelled as expanding the circumference
   a size accommodates) and seated-fit allowance. Tape error is modelled
   probabilistically (independent Gaussian per dimension, σ = your
   uncertainty, integrated with a deterministic 128-point Halton
   quasi-Monte Carlo rule): every size gets a **P(best)** and expected
   fit, the recommended size is the **robust pick** (max expected fit,
   which differs from the point-estimate pick for ~1 in 12 synthetic
   shoppers), and the answer ends in an explicit **single / bracket /
   re-measure decision** instead of false precision. Also outputs
   per-dimension ease in cm, a return-risk score with plain-language
   reasons, and accessibility decomposed into dexterity / sensory /
   seated subscores (score averages only the needs you flag). No black
   box, no invented accuracy claims; confidence calibration against
   fresh synthetic noise is in `docs/EVIDENCE.md`.
3. **Rank the whole rack** — `POST /api/rank` scores every garment for one
   shopper (55% fit + 25% low return risk + 20% accessibility, weights
   stated, components shown), so "this one is hard to fasten" comes with
   a better alternative, not just a warning.
4. **Bring your own retailer chart** — `POST /api/import-chart` ingests a
   retailer size-chart CSV (cm or inches), strictly validated server-side
   (inverted/non-monotonic/duplicate bands rejected; overlaps and gaps
   reported as warnings, not hidden), then scored via
   `POST /api/recommend` with `custom_garment` (re-validated on echo,
   marked `sample_data: false`). UI section 2b does the same flow.
5. **Parametric fit preview** — `POST /api/preview` renders a
   deterministic, to-scale SVG schematic (body outline vs garment
   outline, widths proportional to circumference) for the recommended
   vs runner-up size, with per-dimension ease, compression flags,
   closure markers and a seated-posture variant. It shows *room*, not
   drape or appearance, is labelled "not a photorealistic AI try-on",
   and needs no photo — which also removes the consent/minor-image
   surface. Auto-shown after a recommendation in the UI; screenshot
   assets in `docs/assets/preview-*.svg`.
6. **Optional photo try-on (unproven)** — a Clothsy client
   (`POST /images` → `POST /tryons` with consent + idempotency key →
   poll, per-session cap) sits behind a collapsed UI section. It has
   never run against the live API for this entry; without a key it
   returns a labelled schematic, never a fake AI result.

## Run
```bash
python3 app.py 8000            # local mode: full flow, no key/photo
CLOTHSY_API_KEY=<your key> python3 app.py 8000   # live Clothsy try-ons
python3 -m unittest discover -s tests -v          # 45 tests
python3 scripts/evaluate.py                       # -> docs/EVIDENCE.md
python3 scripts/make_demo_assets.py               # -> docs/assets/*.svg
python3 scripts/make_preview_assets.py            # -> docs/assets/preview-*.svg
python3 scripts/make_demo_video.py                # -> docs/assets/fitfirst-demo.mp4/.srt/poster (needs Pillow+ffmpeg, dev-only)
```
Python 3.10+ standard library only — no installs. Hosted deployment:
`Dockerfile` included (non-root, healthcheck); the server binds
loopback by default and honours `HOST=0.0.0.0` / `PORT` env vars on a
hosting platform. Not yet deployed — no hosted URL exists as of
2026-12-27 (clean-copy run of the Dockerfile layout verified locally;
the image itself was not built — no Docker on this machine). No API
key is needed for the core flow.

## Privacy & responsible AI
- The core flow takes no photo at all. The optional photo try-on keeps
  its adult + consent gate; minors' images are prohibited.
- FitFirst stores no photos.
- Nothing fakes an AI result: previews are labelled schematics.
- **AI disclosure:** this project was built with AI coding assistance
  (Muse). The Clothsy client is implemented and mock-tested but has
  **never run against the live API** (no API key obtained; login path
  abandoned, not retried); the local parametric preview is the
  verified visual path. The fit engine is hand-specified
  heuristics, not a model. Synthetic self-consistency evidence (coverage,
  measurement-noise flip rates — explicitly not accuracy or user
  validation) is in `docs/EVIDENCE.md`.

## Layout
`app.py` server · `fitfirst/engine.py` fit/risk/accessibility ·
`fitfirst/preview.py` parametric preview ·
`fitfirst/clothsy.py` optional API client (unproven) · `fitfirst/catalog.py` sample catalog ·
`fitfirst/chart_import.py` retailer CSV ingestion · `fitfirst/store.py`
session cap/idempotency (in-memory default; `FITFIRST_STATE_DB=...sqlite3`
for hosted persistence across restarts) ·
`static/index.html` UI · `Dockerfile` deployment · `tests/` 45 tests (engine,
probabilistic confidence vs brute-force Monte Carlo, ranking, validation,
chart import, persistent store, deployment bind config,
parametric preview geometry/labelling, Clothsy flow against a mock
transport, HTTP integration incl. consent gate / session cap /
idempotency / preview endpoint) · `scripts/` evidence + demo assets ·
`docs/assets/` labelled schematic fit cards + 72 s captioned demo video
(`fitfirst-demo.mp4`, real engine output, local mode labelled;
regenerated 2026-12-27 to cover probability UI + parametric preview) from real output

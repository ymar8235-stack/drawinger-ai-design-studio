# Architecture

```
Telegram  <->  bot/client.py (HTTP long polling)
                  |
              bot/app.py  menus, AR/EN, wizards, uploads, confirm step, rate limit
                  |
              bot/queue.py  worker threads: heavy jobs never block the menu
                  |
              engines/__init__.py  auto-discovers engines/tool_NN_*.py
                  |  run(input_paths, options, workdir) -> {files, preview, report}
     +------------+-------------------------------+
  engines/ 01-10 (branding, vector)         engines/cat2/ 11-20 (imaging, Worker B)
  common/: vecdoc (paths), bezier, curvefit,  cat2/common: io, ops, models, qa
  raster, svgwriter, pdfwriter, fonts,        one model session at a time (2 GB RAM)
  palette, validation, qa, export
                  |
              bot/storage.py  per-user work dirs, 6 h retention sweeper, session JSON
```
Rules enforced in code: every engine validates input (type, size 20 MB, side 8000 px, corrupt files), returns a report with warnings, and the bot only says "done" after files exist. Vector outputs are real paths (SVG and PDF written from the same VecDoc). No raster is embedded in an SVG.

## Algorithms per tool
| # | Tool | Method |
|---|---|---|
| 1 | Logo Builder | Parametric geometry + HarfBuzz outlines for Arabic/Latin names, palette by industry |
| 2 | Image Trace | Colour quantisation, contour tracing, Bezier curve fitting, shape merging |
| 3 | Logo Refinement | Curve refit, node reduction, symmetry/alignment cleanup, keeps original if not smaller |
| 4 | Logo Variations | Symbol/type split by spacing, mono, reversed, horizontal/vertical, on-light/dark |
| 5 | Colour Extractor | Clustering in Lab, role assignment, contrast pairs, HEX/RGB/CMYK, JSON/CSV |
| 6 | Brand Identity | Tools 4, 5, 9 + flat vector layouts |
| 7 | Pattern Generator | Grid/half-drop/scatter repeats of the user's symbol, seamless tile |
| 8 | Mockup Generator | Procedural scenes, perspective/cylinder/cloth warps of the user's logo, shadows |
| 9 | Typography Assistant | Curated pairing rules, measured Arabic/Latin size match |
| 10 | Guidelines Generator | Tools 4-9 + measured construction/clear space, multi-page vector PDF |
| 11-20 | See FEATURE_COMPLETION.md and engines/cat2/MODEL notes | B's engines |

## Not done
No hosting, no database server, no Redis/Celery (a thread queue is enough for one PC), no GPU path.

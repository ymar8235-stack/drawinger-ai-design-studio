# Dependencies (all free, commercial use allowed)

## Python libraries
| Library | Use | Licence |
|---|---|---|
| numpy, scipy, scikit-image | image maths, filters | BSD |
| Pillow | image I/O, resizing | HPND (MIT-like) |
| opencv (contrib, headless) | warps, inpainting, filters | Apache-2.0 |
| onnxruntime | runs U2-Net and Real-ESRGAN on CPU | MIT |
| mediapipe | face landmarks, selfie segmentation | Apache-2.0 |
| uharfbuzz, fonttools | Arabic/Latin text shaping and outlines | Apache-2.0 / MIT |
| reportlab | vector PDF output (own writer in engines/common/pdfwriter.py) | BSD |
| requests | Telegram HTTP API (own thin client in bot/client.py) | Apache-2.0 |

No paid API, no cloud AI service, no GPU needed.

## Model weights (tools/download_models.sh, not in the zip)
face_landmarker.task, selfie_multiclass.tflite (Apache-2.0, Google MediaPipe); u2net.onnx, u2net_human_seg.onnx (Apache-2.0, U-2-Net); realesr-general-x4v3.onnx (BSD-3, Real-ESRGAN). Details: engines/cat2/models/README.md. LaMa weights are deliberately not used (licence unclear).

## Fonts (bundled)
Noto Kufi/Naskh/Sans Arabic, Amiri, Tajawal, Almarai, IBM Plex Sans Arabic, Poppins, DM Serif Display, PT Serif, Bebas Neue, Liberation, DejaVu. All OFL or equivalent. See assets/fonts/LICENSES.md.

## System
Python 3.10-3.12, about 2 GB RAM, about 1 GB disk with models. Windows, Linux and macOS work. The model download script needs bash and curl (Git Bash or WSL on Windows). No poppler is needed.

## Environment variables
BOT_TOKEN (required, never stored in files), DRAWINGER_DATA, DRAWINGER_RETENTION_H (default 6), DRAWINGER_RATE_JOBS (default 6 per window), DRAWINGER_RATE_WINDOW_M (default 10).

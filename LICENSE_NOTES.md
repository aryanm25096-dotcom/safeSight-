# License Notes (Important for Commercial Use)

This repository is a **same-day functional demo**. Before using any part of it in a commercial product or SaaS offering, review the following license obligations:

## 1. Ultralytics & Pre-trained YOLOv8 Weights — **AGPL-3.0**
- **Library:** `ultralytics` is licensed under **AGPL-3.0** (unless you purchase an Ultralytics Commercial Enterprise License).
- **PPE Model:** `Hansung-Cho/yolov8-ppe-detection` (YOLOv8n) — **AGPL-3.0**.
- **Fire/Smoke Model:** `rabahdev/fire-smoke-yolov8n` (YOLOv8n, trained on D-Fire) — **AGPL-3.0**.

### Commercial Implication
AGPL-3.0 is a strong network copyleft license. If you deploy `ultralytics` or AGPL-3.0 weights inside a networked/SaaS backend (e.g., FastAPI + React dashboard), you must either:
1. Purchase a commercial license from Ultralytics, **OR**
2. Replace `DualYOLODetector` (behind the `Detector.detect(frame)` interface in `src/safety_demo/detector.py`) with a **permissive Apache-2.0 / MIT** detector & runtime (e.g., **RT-DETR**, **RF-DETR**, **D-FINE**, or **YOLOX** exported to **ONNX Runtime** `[MIT]` or **CoreML**).

## 2. Other Demo Dependencies (Commercial-Safe)
- `torch` — BSD-3-Clause
- `opencv-python` — Apache-2.0
- `streamlit` — Apache-2.0
- `huggingface-hub` — Apache-2.0
- `pyyaml`, `python-dotenv`, `requests` — MIT / BSD / Apache-2.0

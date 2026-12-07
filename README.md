# Factory Safety Monitoring Demo

Real-time PPE compliance (helmet, safety vest) and early fire/smoke detection using live webcam (primary) or video file fallback, ByteTrack tracking, SQLite incident logging with snapshots, and a Streamlit live dashboard.

## Models Used
- **PPE Detection:** [`Hansung-Cho/yolov8-ppe-detection`](https://huggingface.co/Hansung-Cho/yolov8-ppe-detection) (YOLOv8n, `AGPL-3.0`) — detects `Person`, `Hardhat`, `NO-Hardhat`, `Safety Vest`, `NO-Safety Vest`, etc.
- **Fire & Smoke Detection:** [`rabahdev/fire-smoke-yolov8n`](https://huggingface.co/rabahdev/fire-smoke-yolov8n) (YOLOv8n trained on D-Fire, `AGPL-3.0`) — detects `fire`, `smoke`.

See [LICENSE_NOTES.md](LICENSE_NOTES.md) for commercial licensing details before production use.

---

## Setup (Python 3.12 via `uv`)

```bash
cd factory-safety-demo
uv sync --python 3.12
```

*(Optional)* For Telegram alerts, copy `.env.example` to `.env` and fill in `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`:

```bash
cp .env.example .env
```

---

## Step-by-Step Verification Commands

### 1. Verify Live Camera + Model (10-second pitch check)
```bash
uv run python scripts/test_camera.py
```
- Uses Apple Silicon **MPS** automatically if available (otherwise CPU).
- If macOS denies camera access, enable your terminal/IDE in:
  `System Settings > Privacy & Security > Camera`

### 2. Run Full Pipeline on a Sample Video (Fallback / Offline Test)
```bash
uv run python scripts/run_video.py --video path/to/sample.mp4 --demo-mode --show
```
- Logs incidents to `data/incidents.db` and saves annotated snapshots to `snapshots/`.

### 3. Launch Live Streamlit Dashboard
```bash
uv run streamlit run app.py
```
- Toggle **webcam | video** in the sidebar.
- Toggle **Demo Mode** (`~1s` persistence) for fast stage demos, or adjust the **Persistence Window** slider (`0.5s–3.0s`) and per-class confidence sliders live.

---

## Pitch Day Checklist

1. **Prefetch models for offline stage reliability:**
   ```bash
   uv run python scripts/prefetch_models.py
   ```
2. **Grant macOS Camera permission:**
   Open `System Settings > Privacy & Security > Camera` and enable your Terminal / IDE / Python.
3. **Run the 10-second camera & model check:**
   ```bash
   uv run python scripts/test_camera.py
   ```
   Confirm `MPS` is active, FPS is smooth, and per-class detection counts/confidences look reasonable.
4. **Launch the dashboard:**
   ```bash
   uv run streamlit run app.py
   ```
   Click **Start** in the sidebar (or use **Switch to Video File Mode** if needed).
5. **Verify alerts & clean state:**
   Press **Test alert** in the sidebar to confirm the incident table, snapshot preview, and Telegram alert (if enabled), then press **Reset incidents** before going on stage.

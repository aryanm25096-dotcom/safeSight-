"""Starlette backend serving live MJPEG AI stream, REST API, and React UI."""

from __future__ import annotations

import asyncio
import threading
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
    StreamingResponse,
)
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from safety_demo.alerts import TelegramAlerter
from safety_demo.camera import LatestFrameCapture
from safety_demo.config import DEFAULT_CLASS_THRESHOLDS, PROJECT_ROOT, AppConfig, load_config
from safety_demo.detector import DualYOLODetector
from safety_demo.pipeline import SafetyPipeline
from safety_demo.storage import IncidentStore
from safety_demo.tracker import IncidentEvent, SafetyRuleEngine


def _make_test_snapshot(camera_id: str, ts: str) -> np.ndarray:
    img = np.zeros((360, 640, 3), dtype=np.uint8)
    img[:] = (20, 25, 35)
    cv2.rectangle(img, (20, 20), (620, 340), (22, 115, 249), 3)
    cv2.putText(
        img,
        "TEST ALERT: NO_HELMET",
        (45, 160),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.1,
        (243, 246, 250),
        3,
        cv2.LINE_AA,
    )
    cv2.putText(
        img,
        f"Camera: {camera_id} | {ts}",
        (45, 215),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        (154, 166, 184),
        2,
        cv2.LINE_AA,
    )
    return img


class SafetyRuntime:
    """Thread-safe holder for detector, capture loop, pipeline, and live telemetry."""

    def __init__(self, cfg: AppConfig) -> None:
        self.cfg = cfg
        self.started_at = time.monotonic()
        self.detector = DualYOLODetector(cfg.models, tracker=cfg.rules.tracker)
        self.rules = SafetyRuleEngine(camera_id=cfg.camera_id, rules=cfg.rules)
        self.store = IncidentStore(
            db_path=cfg.resolve_path(cfg.storage.db_path),
            snapshots_dir=cfg.resolve_path(cfg.storage.snapshots_dir),
        )
        self.alerter = TelegramAlerter(
            bot_token=cfg.alerts.telegram_bot_token,
            chat_id=cfg.alerts.telegram_chat_id,
            enabled=cfg.alerts.telegram_enabled,
        )
        self.pipeline = SafetyPipeline(
            detector=self.detector,
            rules=self.rules,
            store=self.store,
            alerter=self.alerter,
            debug_overlay=cfg.rules.debug_overlay,
        )

        self.site_name: str = "Plant 1 — Main Floor"
        self.in_docker: bool = Path("/.dockerenv").exists()
        self._lock = threading.RLock()
        self._infer_lock = threading.Lock()
        self._capture: LatestFrameCapture | None = None
        self._worker: threading.Thread | None = None
        self._running: bool = False

        self._latest_jpeg: bytes | None = None
        self._frame_seq: int = 0
        self._state: dict[str, Any] = {
            "running": False,
            "source": cfg.source,
            "webcam_index": cfg.webcam_index,
            "video_path": cfg.video_path,
            "device": self.detector.device,
            "status": "clear",
            "fps": 0.0,
            "ppe_ms": 0.0,
            "fire_ms": 0.0,
            "fire_cached": False,
            "workers_in_view": 0,
            "total_workers_seen": 0,
            "compliance_pct": 100.0,
            "camera_error": None,
        }

    def start_stream(
        self,
        source: str | None = None,
        webcam_index: int | None = None,
        video_path: str | None = None,
    ) -> dict[str, Any]:
        self.stop_stream()
        with self._lock:
            if source in {"webcam", "video"}:
                self.cfg.source = source  # type: ignore[assignment]
            if webcam_index is not None:
                self.cfg.webcam_index = int(webcam_index)
            if video_path is not None:
                self.cfg.video_path = str(video_path)

            if self.cfg.source == "webcam" and self.in_docker:
                self._running = True
                self._state["running"] = True
                self._state["source"] = "webcam"
                self._state["camera_error"] = None
                return self.get_state()

            resolved_video = self.cfg.resolve_path(self.cfg.video_path)
            self._capture = LatestFrameCapture(
                source=self.cfg.source,
                webcam_index=self.cfg.webcam_index,
                video_path=resolved_video,
                loop_video=True,
            )
            self._capture.start()
            self._running = True
            self._state["running"] = True
            self._state["source"] = self.cfg.source
            self._state["webcam_index"] = self.cfg.webcam_index
            self._state["video_path"] = self.cfg.video_path
            self._state["camera_error"] = None
            self._worker = threading.Thread(target=self._run_loop, daemon=True)
            self._worker.start()
        return self.get_state()

    def stop_stream(self) -> dict[str, Any]:
        self._running = False
        if self._worker is not None and self._worker.is_alive():
            self._worker.join(timeout=2.0)
        self._worker = None
        if self._capture is not None:
            self._capture.stop()
            self._capture = None
        with self._lock:
            self._state["running"] = False
            self._state["fps"] = 0.0
        return self.get_state()

    def _run_loop(self) -> None:
        last_seq = 0
        fps = 0.0
        t_prev = time.monotonic()
        frames_count = 0
        while self._running and self._capture is not None:
            if self._capture.error_message:
                with self._lock:
                    self._state["camera_error"] = self._capture.error_message
                time.sleep(0.2)
                continue

            seq, frame = self._capture.get_latest_frame(last_seq)
            if frame is None:
                time.sleep(0.005)
                continue
            last_seq = seq

            t_now = time.monotonic()
            dt = max(1e-4, t_now - t_prev)
            fps = 0.8 * fps + 0.2 * (1.0 / dt) if frames_count > 0 else (1.0 / dt)
            t_prev = t_now

            out = self.pipeline.process_frame(frame, fps=fps)
            frames_count += 1

            ok, buf = cv2.imencode(".jpg", out.annotated_frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
            if ok:
                jpeg_bytes = buf.tobytes()
            else:
                jpeg_bytes = None

            if out.eval_result.fire_detections:
                live_status = "fire"
            elif any(not w.is_compliant for w in out.eval_result.workers):
                live_status = "ppe"
            else:
                live_status = "clear"

            with self._lock:
                if jpeg_bytes is not None:
                    self._latest_jpeg = jpeg_bytes
                    self._frame_seq += 1
                self._state.update(
                    {
                        "running": True,
                        "status": live_status,
                        "fps": round(fps, 1),
                        "ppe_ms": round(self.detector.last_ppe_ms, 1),
                        "fire_ms": round(self.detector.last_fire_ms, 1),
                        "fire_cached": self.detector.last_fire_cached,
                        "workers_in_view": len(out.eval_result.workers),
                        "total_workers_seen": out.eval_result.total_workers_seen,
                        "compliance_pct": out.eval_result.compliance_pct,
                        "camera_error": None,
                    }
                )

    def get_latest_frame(self, last_seq: int) -> tuple[int, bytes | None]:
        with self._lock:
            if self._frame_seq != last_seq and self._latest_jpeg is not None:
                return self._frame_seq, self._latest_jpeg
            return self._frame_seq, None

    def process_external_frame(self, frame: np.ndarray, fps: float = 0.0) -> dict[str, Any]:
        """Run pipeline on a single uploaded frame (for browser-webcam -> cloud backend)."""
        with self._infer_lock:
            out = self.pipeline.process_frame(frame, fps=fps)

        if out.eval_result.fire_detections:
            live_status = "fire"
        elif any(not w.is_compliant for w in out.eval_result.workers):
            live_status = "ppe"
        else:
            live_status = "clear"

        with self._lock:
            self._state.update(
                {
                    "status": live_status,
                    "fps": round(fps, 1) if fps > 0 else self._state["fps"],
                    "ppe_ms": round(self.detector.last_ppe_ms, 1),
                    "fire_ms": round(self.detector.last_fire_ms, 1),
                    "fire_cached": self.detector.last_fire_cached,
                    "workers_in_view": len(out.eval_result.workers),
                    "total_workers_seen": out.eval_result.total_workers_seen,
                    "compliance_pct": out.eval_result.compliance_pct,
                    "camera_error": None,
                }
            )

        raw_list = (
            [
                {
                    "bbox": list(d.bbox),
                    "label": d.label,
                    "raw_label": d.raw_label,
                    "confidence": round(d.confidence, 3),
                    "model_source": d.model_source,
                }
                for d in getattr(self.detector, "last_raw_detections", [])
            ]
            if self.pipeline.debug_overlay
            else []
        )

        return {
            "frame_size": [int(frame.shape[1]), int(frame.shape[0])],
            "workers": [
                {
                    "track_id": w.track_id,
                    "bbox": list(w.bbox),
                    "has_helmet": w.has_helmet,
                    "has_vest": w.has_vest,
                    "missing_helmet": w.missing_helmet,
                    "missing_vest": w.missing_vest,
                    "is_compliant": w.is_compliant,
                    "confidence": round(w.confidence, 3),
                }
                for w in out.eval_result.workers
            ],
            "fire_detections": [
                {
                    "bbox": list(f.bbox),
                    "label": f.label,
                    "confidence": round(f.confidence, 3),
                }
                for f in out.eval_result.fire_detections
            ],
            "raw_detections": raw_list,
            "saved_events": [
                {
                    "id": row_id,
                    "type": ev.incident_type,
                    "confidence": ev.confidence,
                    "timestamp": ev.timestamp,
                }
                for row_id, ev, _ in out.saved_events
            ],
            "state": self.get_state(),
        }

    def get_state(self) -> dict[str, Any]:
        by_status = self.store.counts_by_status()
        by_type = self.store.counts_by_type()
        with self._lock:
            state = dict(self._state)
        state["open_incidents"] = by_status.get("Open", 0)
        state["incidents_today"] = sum(by_type.values())
        state["by_type"] = by_type
        state["by_status"] = by_status
        state["site_name"] = self.site_name
        state["zone_name"] = self.rules.zone_name
        state["uptime_seconds"] = int(time.monotonic() - self.started_at)
        state["in_docker"] = self.in_docker
        return state

    def get_settings(self) -> dict[str, Any]:
        return {
            "source": self.cfg.source,
            "webcam_index": self.cfg.webcam_index,
            "video_path": self.cfg.video_path,
            "site_name": self.site_name,
            "zone_name": self.rules.zone_name,
            "imgsz": self.detector.cfg.imgsz,
            "fire_every_n_frames": self.detector.cfg.fire_every_n_frames,
            "class_thresholds": dict(self.detector.cfg.class_thresholds),
            "demo_mode": self.rules.demo_mode,
            "persistence_seconds": self.rules.rules.persistence_seconds,
            "active_persistence_seconds": self.rules.persistence_seconds,
            "debug_overlay": self.pipeline.debug_overlay,
            "require_helmet": self.rules.require_helmet,
            "require_vest": self.rules.require_vest,
            "fire_monitoring": self.rules.fire_monitoring,
            "telegram_configured": self.alerter.is_configured,
            "telegram_enabled": self.alerter.enabled,
            "telegram_last_error": self.alerter.last_error,
        }

    def update_settings(self, payload: dict[str, Any]) -> dict[str, Any]:
        if "site_name" in payload:
            self.site_name = str(payload["site_name"])
        if "zone_name" in payload:
            self.rules.zone_name = str(payload["zone_name"])
        if "imgsz" in payload:
            self.detector.cfg.imgsz = int(payload["imgsz"])
        if "fire_every_n_frames" in payload:
            self.detector.cfg.fire_every_n_frames = max(1, int(payload["fire_every_n_frames"]))
        if "class_thresholds" in payload and isinstance(payload["class_thresholds"], dict):
            for k, v in payload["class_thresholds"].items():
                self.detector.cfg.class_thresholds[str(k)] = float(v)
        if "demo_mode" in payload:
            self.rules.demo_mode = bool(payload["demo_mode"])
        if "persistence_seconds" in payload:
            self.rules.rules.persistence_seconds = float(payload["persistence_seconds"])
        if "debug_overlay" in payload:
            self.pipeline.debug_overlay = bool(payload["debug_overlay"])
        if "require_helmet" in payload:
            self.rules.require_helmet = bool(payload["require_helmet"])
        if "require_vest" in payload:
            self.rules.require_vest = bool(payload["require_vest"])
        if "fire_monitoring" in payload:
            self.rules.fire_monitoring = bool(payload["fire_monitoring"])
        if "telegram_enabled" in payload:
            self.alerter.enabled = bool(payload["telegram_enabled"]) and self.alerter.is_configured
        return self.get_settings()

    def reset_settings(self) -> dict[str, Any]:
        fresh = load_config()
        self.detector.cfg.imgsz = fresh.models.imgsz
        self.detector.cfg.fire_every_n_frames = fresh.models.fire_every_n_frames
        self.detector.cfg.class_thresholds = dict(
            fresh.models.class_thresholds or DEFAULT_CLASS_THRESHOLDS
        )
        self.rules.demo_mode = fresh.rules.demo_mode
        self.rules.rules.persistence_seconds = fresh.rules.persistence_seconds
        self.pipeline.debug_overlay = fresh.rules.debug_overlay
        return self.get_settings()


def _serialize_incident(row: dict[str, Any]) -> dict[str, Any]:
    snap = Path(row["snapshot_path"])
    item = dict(row)
    item["snapshot_url"] = f"/snapshots/{snap.name}" if snap.exists() else None
    return item


def create_app(cfg: AppConfig | None = None) -> Starlette:
    cfg = cfg or load_config()
    runtime = SafetyRuntime(cfg)

    async def api_health(_: Request) -> JSONResponse:
        return JSONResponse(
            {
                "ok": True,
                "device": runtime.detector.device,
                "uptime_seconds": int(time.monotonic() - runtime.started_at),
            }
        )

    async def api_state(_: Request) -> JSONResponse:
        return JSONResponse(runtime.get_state())

    async def api_stream_start(request: Request) -> JSONResponse:
        body = await request.json() if await request.body() else {}
        state = runtime.start_stream(
            source=body.get("source"),
            webcam_index=body.get("webcam_index"),
            video_path=body.get("video_path"),
        )
        return JSONResponse(state)

    async def api_stream_stop(_: Request) -> JSONResponse:
        return JSONResponse(runtime.stop_stream())

    async def api_stream(_: Request) -> StreamingResponse:
        async def mjpeg_gen():
            last_seq = -1
            while True:
                seq, jpg = runtime.get_latest_frame(last_seq)
                if jpg is not None:
                    last_seq = seq
                    yield (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
                    )
                await asyncio.sleep(0.02)

        return StreamingResponse(
            mjpeg_gen(),
            media_type="multipart/x-mixed-replace; boundary=frame",
        )

    async def api_get_settings(_: Request) -> JSONResponse:
        return JSONResponse(runtime.get_settings())

    async def api_post_settings(request: Request) -> JSONResponse:
        body = await request.json()
        return JSONResponse(runtime.update_settings(body))

    async def api_reset_settings(_: Request) -> JSONResponse:
        return JSONResponse(runtime.reset_settings())

    async def api_list_incidents(request: Request) -> JSONResponse:
        qp = request.query_params
        rows = runtime.store.list_incidents(
            limit=int(qp.get("limit", 100)),
            status=qp.get("status"),
            incident_type=qp.get("type"),
            search=qp.get("search"),
        )
        return JSONResponse(
            {
                "incidents": [_serialize_incident(r) for r in rows],
                "counts_by_status": runtime.store.counts_by_status(),
                "counts_by_type": runtime.store.counts_by_type(),
            }
        )

    async def api_get_incident(request: Request) -> JSONResponse:
        inc_id = int(request.path_params["incident_id"])
        row = runtime.store.get_incident(inc_id)
        if not row:
            return JSONResponse({"error": "Not found"}, status_code=404)
        return JSONResponse(_serialize_incident(row))

    async def api_ack_incident(request: Request) -> JSONResponse:
        inc_id = int(request.path_params["incident_id"])
        row = runtime.store.update_incident_status(inc_id, "Acknowledged")
        if not row:
            return JSONResponse({"error": "Not found"}, status_code=404)
        return JSONResponse(_serialize_incident(row))

    async def api_resolve_incident(request: Request) -> JSONResponse:
        inc_id = int(request.path_params["incident_id"])
        row = runtime.store.update_incident_status(inc_id, "Resolved")
        if not row:
            return JSONResponse({"error": "Not found"}, status_code=404)
        return JSONResponse(_serialize_incident(row))

    async def api_false_alarm(request: Request) -> JSONResponse:
        inc_id = int(request.path_params["incident_id"])
        row = runtime.store.update_incident_status(inc_id, "False Alarm")
        if not row:
            return JSONResponse({"error": "Not found"}, status_code=404)
        return JSONResponse(_serialize_incident(row))

    async def api_note_incident(request: Request) -> JSONResponse:
        inc_id = int(request.path_params["incident_id"])
        body = await request.json()
        row = runtime.store.update_incident_note(
            inc_id,
            assigned_to=body.get("assigned_to"),
            notes=body.get("notes"),
        )
        if not row:
            return JSONResponse({"error": "Not found"}, status_code=404)
        return JSONResponse(_serialize_incident(row))

    async def api_test_incident(_: Request) -> JSONResponse:
        ts_now = time.strftime("%Y-%m-%d %H:%M:%S")
        ev = IncidentEvent(
            timestamp=ts_now,
            camera_id=runtime.cfg.camera_id,
            incident_type="NO_HELMET",
            confidence=0.92,
            track_id=999,
            zone=runtime.rules.zone_name,
            duration_seconds=1.2,
        )
        snap_frame = _make_test_snapshot(runtime.cfg.camera_id, ts_now)
        row_id, snap_path = runtime.store.save_incident(ev, snap_frame)
        if runtime.alerter.enabled:
            runtime.alerter.send_alert_async(
                snap_path,
                f"🚨 [TEST] {ev.incident_type} on {ev.camera_id}\nTime: {ts_now}",
            )
        row = runtime.store.get_incident(row_id)
        return JSONResponse(_serialize_incident(row) if row else {"id": row_id})

    async def api_reset_incidents(_: Request) -> JSONResponse:
        runtime.store.clear_incidents()
        runtime.rules.reset_stats()
        return JSONResponse({"ok": True})

    async def api_export_incidents(_: Request) -> Response:
        csv_text = runtime.store.export_csv()
        return PlainTextResponse(
            csv_text,
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="safesight_incidents.csv"'},
        )

    async def api_analytics(_: Request) -> JSONResponse:
        return JSONResponse(runtime.store.analytics_summary())

    async def api_detect_frame(request: Request) -> JSONResponse:
        content_type = request.headers.get("content-type", "")
        raw_bytes = b""
        fps = 0.0
        if "multipart/form-data" in content_type:
            form = await request.form()
            upload = form.get("file")
            if upload is not None and hasattr(upload, "read"):
                raw_bytes = await upload.read()
            fps_val = form.get("fps")
            if fps_val is not None:
                try:
                    fps = float(fps_val)
                except ValueError:
                    fps = 0.0
        else:
            raw_bytes = await request.body()

        if not raw_bytes:
            return JSONResponse({"error": "Empty frame"}, status_code=400)

        arr = np.frombuffer(raw_bytes, dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            return JSONResponse({"error": "Invalid image"}, status_code=400)

        result = await asyncio.to_thread(runtime.process_external_frame, frame, fps)
        return JSONResponse(result)

    async def serve_snapshot(request: Request) -> Response:
        filename = Path(request.path_params["filename"]).name
        path = runtime.store.snapshots_dir / filename
        if not path.exists():
            return JSONResponse({"error": "Snapshot not found"}, status_code=404)
        return FileResponse(path)

    routes: list[Route | Mount] = [
        Route("/api/health", api_health, methods=["GET"]),
        Route("/api/state", api_state, methods=["GET"]),
        Route("/api/stream", api_stream, methods=["GET"]),
        Route("/api/stream/start", api_stream_start, methods=["POST"]),
        Route("/api/stream/stop", api_stream_stop, methods=["POST"]),
        Route("/api/settings", api_get_settings, methods=["GET"]),
        Route("/api/settings", api_post_settings, methods=["POST"]),
        Route("/api/settings/reset", api_reset_settings, methods=["POST"]),
        Route("/api/incidents", api_list_incidents, methods=["GET"]),
        Route("/api/incidents/test", api_test_incident, methods=["POST"]),
        Route("/api/incidents/reset", api_reset_incidents, methods=["POST"]),
        Route("/api/incidents/export", api_export_incidents, methods=["GET"]),
        Route("/api/incidents/{incident_id:int}", api_get_incident, methods=["GET"]),
        Route("/api/incidents/{incident_id:int}/acknowledge", api_ack_incident, methods=["POST"]),
        Route("/api/incidents/{incident_id:int}/resolve", api_resolve_incident, methods=["POST"]),
        Route("/api/incidents/{incident_id:int}/false-alarm", api_false_alarm, methods=["POST"]),
        Route("/api/incidents/{incident_id:int}/note", api_note_incident, methods=["POST"]),
        Route("/api/analytics", api_analytics, methods=["GET"]),
        Route("/api/detect-frame", api_detect_frame, methods=["POST"]),
        Route("/snapshots/{filename:str}", serve_snapshot, methods=["GET"]),
    ]

    ui_dist = PROJECT_ROOT / "Factory Safety Dashboard UI" / "dist"
    if ui_dist.exists():
        routes.append(Mount("/", app=StaticFiles(directory=str(ui_dist), html=True), name="ui"))

    class _PNAMiddleware:
        def __init__(self, app):
            self.app = app

        async def __call__(self, scope, receive, send):
            if scope["type"] != "http":
                await self.app(scope, receive, send)
                return

            async def send_with_pna(message):
                if message["type"] == "http.response.start":
                    headers = list(message.get("headers", []))
                    headers.append((b"access-control-allow-private-network", b"true"))
                    message["headers"] = headers
                await send(message)

            await self.app(scope, receive, send_with_pna)

    return Starlette(
        routes=routes,
        middleware=[
            Middleware(_PNAMiddleware),
            Middleware(
                CORSMiddleware,
                allow_origins=["*"],
                allow_methods=["*"],
                allow_headers=["*"],
            ),
        ],
    )

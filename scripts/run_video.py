"""Run the full safety pipeline end-to-end on a video file."""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import cv2

from safety_demo.alerts import TelegramAlerter
from safety_demo.config import load_config
from safety_demo.detector import DualYOLODetector
from safety_demo.pipeline import SafetyPipeline
from safety_demo.storage import IncidentStore
from safety_demo.tracker import SafetyRuleEngine


def main() -> int:
    parser = argparse.ArgumentParser(description="Run full pipeline on a video file.")
    parser.add_argument("--video", type=str, default=None, help="Path to input video file")
    parser.add_argument("--demo-mode", action="store_true", help="Use ~1s persistence window")
    parser.add_argument("--show", action="store_true", help="Show live OpenCV window")
    parser.add_argument("--max-frames", type=int, default=0, help="Optional frame limit (0 = all)")
    args = parser.parse_args()

    cfg = load_config()
    if args.demo_mode:
        cfg.rules.demo_mode = True

    video_path = Path(args.video) if args.video else cfg.resolve_path(cfg.video_path)
    if not video_path.exists():
        print(f"ERROR: Video file not found: {video_path}")
        print("Pass --video /path/to/factory.mp4 or update video_path in config.yaml.")
        return 1

    detector = DualYOLODetector(cfg.models, tracker=cfg.rules.tracker)
    print(f"Device: {detector.device.upper()} | Video: {video_path}")

    rules = SafetyRuleEngine(camera_id=cfg.camera_id, rules=cfg.rules)
    store = IncidentStore(
        db_path=cfg.resolve_path(cfg.storage.db_path),
        snapshots_dir=cfg.resolve_path(cfg.storage.snapshots_dir),
    )
    alerter = TelegramAlerter(
        bot_token=cfg.alerts.telegram_bot_token,
        chat_id=cfg.alerts.telegram_chat_id,
        enabled=cfg.alerts.telegram_enabled,
    )
    pipeline = SafetyPipeline(
        detector=detector,
        rules=rules,
        store=store,
        alerter=alerter,
        debug_overlay=cfg.rules.debug_overlay,
    )

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        print(f"ERROR: Could not open video: {video_path}")
        return 1

    frames = 0
    total_events = 0
    t0 = time.monotonic()

    try:
        while True:
            ret, frame = cap.read()
            if not ret or frame is None:
                break
            frames += 1
            elapsed = max(1e-4, time.monotonic() - t0)
            fps = frames / elapsed

            out = pipeline.process_frame(frame, fps=fps)
            for row_id, ev, snap in out.saved_events:
                total_events += 1
                print(
                    f"[INCIDENT #{row_id}] {ev.timestamp} | {ev.incident_type} | "
                    f"conf={ev.confidence:.2f} | snapshot={snap}"
                )

            if args.show:
                cv2.imshow("Factory Safety - Video Pipeline", out.annotated_frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

            if args.max_frames and frames >= args.max_frames:
                break
    finally:
        cap.release()
        if args.show:
            cv2.destroyAllWindows()

    total_time = max(1e-4, time.monotonic() - t0)
    print(
        f"\nFinished {frames} frames in {total_time:.1f}s ({frames / total_time:.1f} FPS). "
        f"Logged {total_events} new incident(s) to {cfg.storage.db_path}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Quick 10-second live webcam + model verification script before a pitch."""

from __future__ import annotations

import argparse
import time
from collections import defaultdict

import cv2

from safety_demo.camera import LatestFrameCapture
from safety_demo.config import load_config
from safety_demo.detector import DualYOLODetector
from safety_demo.pipeline import SafetyPipeline
from safety_demo.tracker import SafetyRuleEngine


def main() -> int:
    parser = argparse.ArgumentParser(description="Test live camera + PPE/fire detection for 10s.")
    parser.add_argument("--index", type=int, default=None, help="Camera index (default from config.yaml)")
    parser.add_argument("--seconds", type=float, default=10.0, help="Duration to run in seconds")
    parser.add_argument("--headless", action="store_true", help="Run without cv2.imshow window")
    parser.add_argument("--debug-overlay", action="store_true", help="Draw raw detections overlay")
    args = parser.parse_args()

    cfg = load_config()
    cam_index = cfg.webcam_index if args.index is None else args.index
    debug_overlay = args.debug_overlay or cfg.rules.debug_overlay

    print("[1/3] Loading PPE and Fire/Smoke models...")
    detector = DualYOLODetector(cfg.models, tracker=cfg.rules.tracker)
    print(f"      Active compute device: {detector.device.upper()}")

    rules = SafetyRuleEngine(camera_id=cfg.camera_id, rules=cfg.rules)
    pipeline = SafetyPipeline(
        detector=detector,
        rules=rules,
        debug_overlay=debug_overlay,
    )

    print(f"[2/3] Opening webcam index {cam_index}...")
    cap = LatestFrameCapture(source="webcam", webcam_index=cam_index)
    cap.start()

    start = time.monotonic()
    last_seq = 0
    frames_processed = 0
    fps = 0.0
    t_prev = time.monotonic()
    class_counts: dict[str, int] = defaultdict(int)
    class_conf_sum: dict[str, float] = defaultdict(float)

    print(f"[3/3] Running live detection for {args.seconds:.0f}s (press 'q' to quit early)...")
    try:
        while (time.monotonic() - start) < args.seconds:
            if cap.error_message:
                print(f"\n[CAMERA ERROR] {cap.error_message}")
                time.sleep(0.5)
                continue

            seq, frame = cap.get_latest_frame(last_seq)
            if frame is None:
                time.sleep(0.005)
                continue
            last_seq = seq

            t_now = time.monotonic()
            dt = max(1e-4, t_now - t_prev)
            fps = 0.8 * fps + 0.2 * (1.0 / dt) if frames_processed > 0 else (1.0 / dt)
            t_prev = t_now

            out = pipeline.process_frame(frame, fps=fps)
            frames_processed += 1

            for det in getattr(detector, "last_raw_detections", []):
                class_counts[det.raw_label] += 1
                class_conf_sum[det.raw_label] += det.confidence

            if frames_processed % 15 == 0:
                print(
                    f"  FPS: {fps:.1f} | Workers: {len(out.eval_result.workers)} | "
                    f"Fire/Smoke: {len(out.eval_result.fire_detections)}"
                )

            if not args.headless:
                cv2.imshow("Factory Safety - Camera Test (10s)", out.annotated_frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    finally:
        cap.stop()
        if not args.headless:
            cv2.destroyAllWindows()

    print(
        f"\nDone. Processed {frames_processed} frames at ~{fps:.1f} FPS "
        f"on {detector.device.upper()}."
    )
    print("\n--- Per-Class Detection Summary (raw model outputs) ---")
    if not class_counts:
        print("  (No detections recorded)")
    else:
        for cls_name in sorted(class_counts):
            cnt = class_counts[cls_name]
            avg_c = class_conf_sum[cls_name] / cnt
            print(f"  {cls_name:<18} count={cnt:<6} avg_conf={avg_c:.3f}")
    return 0 if frames_processed > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

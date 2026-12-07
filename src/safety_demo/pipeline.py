"""Frame processing pipeline: detection -> rules -> annotation -> storage -> alerts."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from safety_demo.alerts import TelegramAlerter
from safety_demo.detector import Detection, Detector
from safety_demo.storage import IncidentStore
from safety_demo.tracker import IncidentEvent, RuleEvalResult, SafetyRuleEngine


@dataclass
class FrameOutput:
    annotated_frame: np.ndarray
    eval_result: RuleEvalResult
    saved_events: list[tuple[int, IncidentEvent, str]]  # (row_id, event, snapshot_path)


def annotate_frame(
    frame: np.ndarray,
    detections: list[Detection],
    eval_result: RuleEvalResult,
    fps: float,
    device: str,
    demo_mode: bool,
    debug_overlay: bool = False,
    raw_detections: list[Detection] | None = None,
    ppe_ms: float = 0.0,
    fire_ms: float = 0.0,
    fire_cached: bool = False,
    persistence_seconds: float | None = None,
) -> np.ndarray:
    """Draw worker PPE status, PPE items, fire/smoke boxes, and live HUD onto a frame."""
    out = frame.copy()

    # Debug overlay: draw ALL raw detections from both models before filtering/tracking/rules
    if debug_overlay and raw_detections is not None:
        for d in raw_detections:
            x1, y1, x2, y2 = d.bbox
            is_fire = d.model_source == "fire"
            color = (255, 0, 255) if is_fire else (255, 255, 0)  # Magenta=Fire, Cyan=PPE
            tag = "FIRE" if is_fire else "PPE"
            cv2.rectangle(out, (x1, y1), (x2, y2), color, 1)
            cv2.putText(
                out,
                f"[{tag}] {d.raw_label} {d.confidence:.2f}",
                (x1, min(out.shape[0] - 6, y2 + 14)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                color,
                1,
                cv2.LINE_AA,
            )

    # Draw helmet / vest / no-helmet / no-vest boxes
    for d in detections:
        if d.label in {"helmet", "vest"}:
            x1, y1, x2, y2 = d.bbox
            color = (255, 220, 0) if d.label == "helmet" else (0, 220, 220)
            cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
            cv2.putText(
                out,
                f"{d.label} {d.confidence:.2f}",
                (x1, max(16, y1 - 6)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                color,
                1,
                cv2.LINE_AA,
            )

    # Draw per-worker compliance boxes
    for w in eval_result.workers:
        x1, y1, x2, y2 = w.bbox
        if w.is_compliant:
            color = (40, 200, 60)
            status_txt = "COMPLIANT"
        else:
            color = (0, 40, 255)
            missing = []
            if w.missing_helmet:
                missing.append("NO HELMET")
            if w.missing_vest:
                missing.append("NO VEST")
            status_txt = " + ".join(missing)

        id_txt = f"ID {w.track_id}" if w.track_id >= 0 else "Worker"
        label = f"{id_txt} | {status_txt}"
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
        cv2.rectangle(out, (x1, max(0, y1 - th - 10)), (x1 + tw + 8, y1), color, -1)
        cv2.putText(
            out,
            label,
            (x1 + 4, max(14, y1 - 5)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )

    # Draw fire / smoke detections
    for fdet in eval_result.fire_detections:
        x1, y1, x2, y2 = fdet.bbox
        color = (0, 100, 255) if fdet.label == "fire" else (180, 180, 255)
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 3)
        cv2.putText(
            out,
            f"{fdet.label.upper()} {fdet.confidence:.2f}",
            (x1, max(20, y1 - 8)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            color,
            2,
            cv2.LINE_AA,
        )

    # Top HUD bar
    p_sec = persistence_seconds if persistence_seconds is not None else (1.0 if demo_mode else 2.0)
    mode_tag = f"DEMO ({p_sec:.1f}s)" if demo_mode else f"STD ({p_sec:.1f}s)"
    fire_tag = f"{fire_ms:.0f}ms*" if fire_cached else f"{fire_ms:.0f}ms"
    dbg_tag = " | DBG" if debug_overlay else ""
    hud = (
        f"{device.upper()} | FPS: {fps:.1f} | PPE: {ppe_ms:.0f}ms | Fire: {fire_tag} | "
        f"Workers: {len(eval_result.workers)} | {eval_result.compliance_pct:.0f}% | {mode_tag}{dbg_tag}"
    )
    cv2.rectangle(out, (0, 0), (out.shape[1], 34), (20, 20, 20), -1)
    cv2.putText(
        out,
        hud,
        (10, 23),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.52,
        (240, 240, 240),
        1,
        cv2.LINE_AA,
    )

    if eval_result.fire_detections:
        cv2.rectangle(out, (0, 34), (out.shape[1], 66), (0, 0, 200), -1)
        cv2.putText(
            out,
            "ALERT: FIRE / SMOKE DETECTED",
            (10, 56),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )

    return out


class SafetyPipeline:
    """End-to-end frame processor combining detector, rule engine, SQLite store, and alerts."""

    def __init__(
        self,
        detector: Detector,
        rules: SafetyRuleEngine,
        store: IncidentStore | None = None,
        alerter: TelegramAlerter | None = None,
        debug_overlay: bool = False,
    ) -> None:
        self.detector = detector
        self.rules = rules
        self.store = store
        self.alerter = alerter
        self.debug_overlay = debug_overlay

    def process_frame(self, frame: np.ndarray, fps: float = 0.0) -> FrameOutput:
        if hasattr(self.detector, "debug_mode"):
            self.detector.debug_mode = self.debug_overlay

        detections = self.detector.detect(frame)
        eval_result = self.rules.evaluate(detections)
        raw_detections = getattr(self.detector, "last_raw_detections", detections)
        ppe_ms = float(getattr(self.detector, "last_ppe_ms", 0.0))
        fire_ms = float(getattr(self.detector, "last_fire_ms", 0.0))
        fire_cached = bool(getattr(self.detector, "last_fire_cached", False))

        annotated = annotate_frame(
            frame=frame,
            detections=detections,
            eval_result=eval_result,
            fps=fps,
            device=self.detector.device,
            demo_mode=self.rules.demo_mode,
            debug_overlay=self.debug_overlay,
            raw_detections=raw_detections,
            ppe_ms=ppe_ms,
            fire_ms=fire_ms,
            fire_cached=fire_cached,
            persistence_seconds=self.rules.persistence_seconds,
        )

        saved_events: list[tuple[int, IncidentEvent, str]] = []
        if self.store is not None:
            for ev in eval_result.events:
                row_id, snap_path = self.store.save_incident(ev, annotated)
                saved_events.append((row_id, ev, str(snap_path)))
                if self.alerter is not None:
                    caption = (
                        f"🚨 {ev.incident_type} on {ev.camera_id}\n"
                        f"Time: {ev.timestamp} | Conf: {ev.confidence:.2f}"
                    )
                    self.alerter.send_alert_async(snap_path, caption)

        return FrameOutput(
            annotated_frame=annotated,
            eval_result=eval_result,
            saved_events=saved_events,
        )

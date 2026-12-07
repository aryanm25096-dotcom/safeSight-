"""Per-worker spatial PPE association, ByteTrack persistence, and alert cooldowns."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from safety_demo.config import RulesConfig
from safety_demo.detector import Detection


@dataclass(frozen=True)
class WorkerStatus:
    track_id: int
    bbox: tuple[int, int, int, int]
    has_helmet: bool
    has_vest: bool
    missing_helmet: bool
    missing_vest: bool
    confidence: float

    @property
    def is_compliant(self) -> bool:
        return not (self.missing_helmet or self.missing_vest)


@dataclass(frozen=True)
class IncidentEvent:
    timestamp: str
    camera_id: str
    incident_type: str  # NO_HELMET, NO_VEST, FIRE, SMOKE
    confidence: float
    track_id: int | None = None
    zone: str = "Assembly Floor"
    duration_seconds: float = 0.0


@dataclass
class RuleEvalResult:
    workers: list[WorkerStatus] = field(default_factory=list)
    fire_detections: list[Detection] = field(default_factory=list)
    events: list[IncidentEvent] = field(default_factory=list)
    total_workers_seen: int = 0
    compliant_workers_now: int = 0
    compliance_pct: float = 100.0


def _box_center(b: tuple[int, int, int, int]) -> tuple[float, float]:
    return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)


def _overlap_ratio(inner: tuple[int, int, int, int], region: tuple[int, int, int, int]) -> float:
    ix1 = max(inner[0], region[0])
    iy1 = max(inner[1], region[1])
    ix2 = min(inner[2], region[2])
    iy2 = min(inner[3], region[3])
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0
    inter = (ix2 - ix1) * (iy2 - iy1)
    area = max(1, (inner[2] - inner[0]) * (inner[3] - inner[1]))
    return inter / area


def _in_region(item_box: tuple[int, int, int, int], region: tuple[int, int, int, int]) -> bool:
    cx, cy = _box_center(item_box)
    if region[0] <= cx <= region[2] and region[1] <= cy <= region[3]:
        return True
    return _overlap_ratio(item_box, region) >= 0.15


class SafetyRuleEngine:
    """Evaluates per-worker PPE compliance and fire/smoke persistence rules."""

    def __init__(self, camera_id: str, rules: RulesConfig) -> None:
        self.camera_id = camera_id
        self.rules = rules
        self.demo_mode = rules.demo_mode
        self.zone_name: str = "Assembly Floor"
        self.require_helmet: bool = True
        self.require_vest: bool = True
        self.fire_monitoring: bool = True

        # Trackers for persistence: key -> first_seen_monotonic
        self._violation_start: dict[tuple[int, str], float] = {}
        self._last_seen: dict[tuple[int, str], float] = {}
        self._last_person_alert: dict[tuple[int, str], float] = {}

        self._hazard_start: dict[str, float] = {}
        self._last_hazard_alert: dict[str, float] = {}

        self._unique_workers_seen: set[int] = set()
        self._non_compliant_workers_seen: set[int] = set()

    @property
    def persistence_seconds(self) -> float:
        return (
            self.rules.demo_persistence_seconds
            if self.demo_mode
            else self.rules.persistence_seconds
        )

    def reset_stats(self) -> None:
        self._violation_start.clear()
        self._last_seen.clear()
        self._last_person_alert.clear()
        self._hazard_start.clear()
        self._last_hazard_alert.clear()
        self._unique_workers_seen.clear()
        self._non_compliant_workers_seen.clear()

    def evaluate(self, detections: list[Detection], now: float | None = None) -> RuleEvalResult:
        now = time.monotonic() if now is None else now
        ts_iso = time.strftime("%Y-%m-%d %H:%M:%S")

        persons = [d for d in detections if d.label == "person"]
        helmets = [d for d in detections if d.label == "helmet"]
        no_helmets = [d for d in detections if d.label == "no_helmet"]
        vests = [d for d in detections if d.label == "vest"]
        no_vests = [d for d in detections if d.label == "no_vest"]
        hazards = [d for d in detections if d.label in {"fire", "smoke"}]

        workers: list[WorkerStatus] = []
        active_violation_keys: set[tuple[int, str]] = set()
        events: list[IncidentEvent] = []

        for idx, p in enumerate(persons):
            px1, py1, px2, py2 = p.bbox
            w = max(1, px2 - px1)
            h = max(1, py2 - py1)
            track_id = p.track_id if p.track_id is not None else -(idx + 1)

            if p.track_id is not None:
                self._unique_workers_seen.add(p.track_id)

            # Head region: top 35% of person box (with slight horizontal/top margin)
            head_region = (
                int(px1 - 0.10 * w),
                int(py1 - 0.10 * h),
                int(px2 + 0.10 * w),
                int(py1 + 0.35 * h),
            )
            # Torso region: 20% to 75% vertical span of person box
            torso_region = (
                px1,
                int(py1 + 0.20 * h),
                px2,
                int(py1 + 0.75 * h),
            )

            has_helmet = any(_in_region(b.bbox, head_region) for b in helmets)
            explicit_no_helmet = any(_in_region(b.bbox, head_region) for b in no_helmets)
            has_vest = any(_in_region(b.bbox, torso_region) for b in vests)
            explicit_no_vest = any(_in_region(b.bbox, torso_region) for b in no_vests)

            missing_helmet = self.require_helmet and (explicit_no_helmet or (not has_helmet))
            missing_vest = self.require_vest and (explicit_no_vest or (not has_vest))

            status = WorkerStatus(
                track_id=track_id,
                bbox=p.bbox,
                has_helmet=has_helmet,
                has_vest=has_vest,
                missing_helmet=missing_helmet,
                missing_vest=missing_vest,
                confidence=p.confidence,
            )
            workers.append(status)

            if not status.is_compliant and p.track_id is not None:
                self._non_compliant_workers_seen.add(p.track_id)

            # Only persist/dedupe tracked persons (positive ByteTrack IDs)
            if p.track_id is None:
                continue

            for vtype, is_violating in (("NO_HELMET", missing_helmet), ("NO_VEST", missing_vest)):
                if not is_violating:
                    continue
                key = (p.track_id, vtype)
                active_violation_keys.add(key)
                self._last_seen[key] = now
                if key not in self._violation_start:
                    self._violation_start[key] = now

                elapsed = now - self._violation_start[key]
                last_alert = self._last_person_alert.get(key, 0.0)
                if (
                    elapsed >= self.persistence_seconds
                    and (now - last_alert) >= self.rules.person_cooldown_seconds
                ):
                    self._last_person_alert[key] = now
                    events.append(
                        IncidentEvent(
                            timestamp=ts_iso,
                            camera_id=self.camera_id,
                            incident_type=vtype,
                            confidence=round(p.confidence, 3),
                            track_id=p.track_id,
                            zone=self.zone_name,
                            duration_seconds=round(elapsed, 1),
                        )
                    )

        # Reset persistence for workers who became compliant or left frame > 1.5s
        stale_keys = [
            k
            for k in list(self._violation_start.keys())
            if k not in active_violation_keys and (now - self._last_seen.get(k, 0.0)) > 1.5
        ]
        for k in stale_keys:
            self._violation_start.pop(k, None)
            self._last_seen.pop(k, None)

        # Fire & Smoke persistence + cooldown
        if self.fire_monitoring:
            for htype in ("fire", "smoke"):
                matching = [d for d in hazards if d.label == htype]
                if matching:
                    best_conf = max(d.confidence for d in matching)
                    if htype not in self._hazard_start:
                        self._hazard_start[htype] = now
                    elapsed = now - self._hazard_start[htype]
                    last_alert = self._last_hazard_alert.get(htype, 0.0)
                    if (
                        elapsed >= self.persistence_seconds
                        and (now - last_alert) >= self.rules.fire_cooldown_seconds
                    ):
                        self._last_hazard_alert[htype] = now
                        events.append(
                            IncidentEvent(
                                timestamp=ts_iso,
                                camera_id=self.camera_id,
                                incident_type=htype.upper(),
                                confidence=round(best_conf, 3),
                                track_id=None,
                                zone=self.zone_name,
                                duration_seconds=round(elapsed, 1),
                            )
                        )
                else:
                    self._hazard_start.pop(htype, None)
        else:
            hazards = []

        total_seen = max(len(self._unique_workers_seen), len(workers))
        compliant_now = sum(1 for w in workers if w.is_compliant)
        if workers:
            compliance_pct = round(100.0 * compliant_now / len(workers), 1)
        elif total_seen > 0:
            compliant_seen = max(0, total_seen - len(self._non_compliant_workers_seen))
            compliance_pct = round(100.0 * compliant_seen / total_seen, 1)
        else:
            compliance_pct = 100.0

        return RuleEvalResult(
            workers=workers,
            fire_detections=hazards,
            events=events,
            total_workers_seen=total_seen,
            compliant_workers_now=compliant_now,
            compliance_pct=compliance_pct,
        )

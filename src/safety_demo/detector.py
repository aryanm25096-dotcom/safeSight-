"""Detector interface and Ultralytics dual-model implementation (PPE + Fire/Smoke)."""

from __future__ import annotations

import os
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass

# Avoid flaky hf-xet CAS downloads on restricted/macOS networks
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

import numpy as np
import torch
from huggingface_hub import hf_hub_download, try_to_load_from_cache
from ultralytics import YOLO

from safety_demo.config import ModelsConfig


@dataclass(frozen=True)
class Detection:
    """Normalized detection output independent of the underlying model."""

    bbox: tuple[int, int, int, int]  # (x1, y1, x2, y2)
    label: str  # canonical label: person, helmet, no_helmet, vest, no_vest, fire, smoke
    raw_label: str
    confidence: float
    track_id: int | None = None
    model_source: str = "ppe"  # "ppe" or "fire"


class Detector(ABC):
    """Swappable detector interface so AGPL-3.0 Ultralytics can be replaced later."""

    @property
    @abstractmethod
    def device(self) -> str:
        """Compute device in use (e.g. 'mps' or 'cpu')."""

    @abstractmethod
    def detect(self, frame: np.ndarray) -> list[Detection]:
        """Run detection (and optional tracking) on a single BGR frame."""


def select_device(requested: str = "auto") -> str:
    """Choose Apple Silicon MPS when available, otherwise CPU."""
    if requested != "auto":
        return requested
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def _normalize_ppe_label(raw: str) -> str:
    s = raw.strip().lower().replace("_", "-").replace(" ", "-")
    if s in {"person", "worker"}:
        return "person"
    if s in {"no-hardhat", "no-helmet", "without-helmet", "nohardhat"}:
        return "no_helmet"
    if s in {"hardhat", "helmet", "safety-helmet"}:
        return "helmet"
    if s in {"no-safety-vest", "no-vest", "without-vest", "nosafety-vest"}:
        return "no_vest"
    if s in {"safety-vest", "vest", "reflective-vest"}:
        return "vest"
    if s in {"no-mask", "without-mask"}:
        return "no_mask"
    if s == "mask":
        return "mask"
    return s.replace("-", "_")


def _normalize_fire_label(raw: str) -> str:
    s = raw.strip().lower()
    if "fire" in s or "flame" in s:
        return "fire"
    if "smoke" in s:
        return "smoke"
    return s


def _resolve_weights(repo_id: str, filename: str) -> str:
    """Load weights from local HF cache offline when available, else download."""
    cached = try_to_load_from_cache(repo_id=repo_id, filename=filename)
    if isinstance(cached, str) and os.path.exists(cached):
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        return hf_hub_download(repo_id=repo_id, filename=filename, local_files_only=True)
    return hf_hub_download(repo_id=repo_id, filename=filename)


class DualYOLODetector(Detector):
    """Runs a PPE YOLOv8 model (with ByteTrack) and a Fire/Smoke YOLOv8 model."""

    def __init__(self, cfg: ModelsConfig, tracker: str = "bytetrack.yaml") -> None:
        self.cfg = cfg
        self.tracker = tracker
        self._device = select_device(cfg.device)
        self.debug_mode: bool = False

        ppe_weights = _resolve_weights(cfg.ppe_repo, cfg.ppe_filename)
        fire_weights = _resolve_weights(cfg.fire_repo, cfg.fire_filename)

        self.ppe_model = YOLO(ppe_weights)
        self.fire_model = YOLO(fire_weights)

        self._frame_idx: int = 0
        self._cached_fire_raw: list[Detection] = []
        self._has_fire_cache: bool = False
        self.last_raw_detections: list[Detection] = []
        self.last_ppe_ms: float = 0.0
        self.last_fire_ms: float = 0.0
        self.last_fire_cached: bool = False

    @property
    def device(self) -> str:
        return self._device

    def _threshold_for(self, raw_label: str, canonical: str, model_source: str) -> float:
        thresholds = self.cfg.class_thresholds
        if raw_label in thresholds:
            return thresholds[raw_label]
        norm_key = raw_label.strip().lower().replace("_", "-").replace(" ", "-")
        for k, v in thresholds.items():
            if k.strip().lower().replace("_", "-").replace(" ", "-") == norm_key:
                return v
        # Fallback by canonical label
        canonical_map = {
            "person": "Person",
            "helmet": "Hardhat",
            "no_helmet": "NO-Hardhat",
            "vest": "Safety Vest",
            "no_vest": "NO-Safety Vest",
            "fire": "fire",
            "smoke": "smoke",
        }
        mapped = canonical_map.get(canonical)
        if mapped and mapped in thresholds:
            return thresholds[mapped]
        return self.cfg.fire_conf if model_source == "fire" else self.cfg.ppe_conf

    def detect(self, frame: np.ndarray) -> list[Detection]:
        self._frame_idx += 1
        raw_detections: list[Detection] = []
        filtered: list[Detection] = []

        # Determine minimum confidence to request from each model
        ppe_classes = ("Person", "Hardhat", "NO-Hardhat", "Safety Vest", "NO-Safety Vest")
        fire_classes = ("fire", "smoke")
        min_ppe_conf = min(
            [self.cfg.class_thresholds.get(c, self.cfg.ppe_conf) for c in ppe_classes]
        )
        min_fire_conf = min(
            [self.cfg.class_thresholds.get(c, self.cfg.fire_conf) for c in fire_classes]
        )
        ppe_query_conf = min(0.10, min_ppe_conf) if self.debug_mode else min_ppe_conf
        fire_query_conf = min(0.10, min_fire_conf) if self.debug_mode else min_fire_conf

        # 1. PPE + Person detection with ByteTrack (runs every frame)
        t0 = time.perf_counter()
        ppe_results = self.ppe_model.track(
            frame,
            persist=True,
            tracker=self.tracker,
            conf=ppe_query_conf,
            imgsz=self.cfg.imgsz,
            device=self._device,
            verbose=False,
        )
        self.last_ppe_ms = (time.perf_counter() - t0) * 1000.0

        for res in ppe_results:
            if res.boxes is None:
                continue
            names = res.names
            ids = res.boxes.id
            for idx, box in enumerate(res.boxes):
                cls_id = int(box.cls[0])
                raw_label = str(names.get(cls_id, cls_id))
                canonical = _normalize_ppe_label(raw_label)
                conf = float(box.conf[0])
                x1, y1, x2, y2 = (int(v) for v in box.xyxy[0].tolist())
                track_id = int(ids[idx]) if ids is not None else None
                det = Detection(
                    bbox=(x1, y1, x2, y2),
                    label=canonical,
                    raw_label=raw_label,
                    confidence=conf,
                    track_id=track_id,
                    model_source="ppe",
                )
                raw_detections.append(det)
                if conf >= self._threshold_for(raw_label, canonical, "ppe"):
                    filtered.append(det)

        # 2. Fire / Smoke detection (runs every Nth frame; reuses cached results in between)
        every_n = max(1, int(self.cfg.fire_every_n_frames))
        run_fire = (self._frame_idx - 1) % every_n == 0 or not self._has_fire_cache
        if run_fire:
            t1 = time.perf_counter()
            fire_results = self.fire_model.predict(
                frame,
                conf=fire_query_conf,
                imgsz=self.cfg.imgsz,
                device=self._device,
                verbose=False,
            )
            self.last_fire_ms = (time.perf_counter() - t1) * 1000.0
            self.last_fire_cached = False
            fire_raw: list[Detection] = []
            for res in fire_results:
                if res.boxes is None:
                    continue
                names = res.names
                for box in res.boxes:
                    cls_id = int(box.cls[0])
                    raw_label = str(names.get(cls_id, cls_id))
                    canonical = _normalize_fire_label(raw_label)
                    conf = float(box.conf[0])
                    x1, y1, x2, y2 = (int(v) for v in box.xyxy[0].tolist())
                    fire_raw.append(
                        Detection(
                            bbox=(x1, y1, x2, y2),
                            label=canonical,
                            raw_label=raw_label,
                            confidence=conf,
                            track_id=None,
                            model_source="fire",
                        )
                    )
            self._cached_fire_raw = fire_raw
            self._has_fire_cache = True
        else:
            self.last_fire_cached = True

        for det in self._cached_fire_raw:
            raw_detections.append(det)
            if det.confidence >= self._threshold_for(det.raw_label, det.label, "fire"):
                filtered.append(det)

        self.last_raw_detections = raw_detections
        return filtered

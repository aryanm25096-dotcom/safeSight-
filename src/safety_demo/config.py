"""Configuration loader for config.yaml and .env secrets."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import yaml
from dotenv import load_dotenv

_PKG_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = _PKG_ROOT if (_PKG_ROOT / "config.yaml").exists() else Path.cwd()


DEFAULT_CLASS_THRESHOLDS: dict[str, float] = {
    "Person": 0.35,
    "Hardhat": 0.35,
    "NO-Hardhat": 0.55,
    "Safety Vest": 0.35,
    "NO-Safety Vest": 0.55,
    "fire": 0.50,
    "smoke": 0.50,
}


@dataclass
class ModelsConfig:
    ppe_repo: str = "Hansung-Cho/yolov8-ppe-detection"
    ppe_filename: str = "best.pt"
    fire_repo: str = "rabahdev/fire-smoke-yolov8n"
    fire_filename: str = "best.pt"
    device: str = "auto"
    imgsz: int = 640
    ppe_conf: float = 0.35
    fire_conf: float = 0.40
    fire_every_n_frames: int = 4
    class_thresholds: dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_CLASS_THRESHOLDS)
    )


@dataclass
class RulesConfig:
    tracker: str = "bytetrack.yaml"
    debug_overlay: bool = False
    persistence_seconds: float = 2.0
    demo_mode: bool = False
    demo_persistence_seconds: float = 1.0
    person_cooldown_seconds: float = 30.0
    fire_cooldown_seconds: float = 20.0

    @property
    def active_persistence_seconds(self) -> float:
        return self.demo_persistence_seconds if self.demo_mode else self.persistence_seconds


@dataclass
class StorageConfig:
    db_path: str = "data/incidents.db"
    snapshots_dir: str = "snapshots"


@dataclass
class AlertsConfig:
    telegram_enabled: bool = False
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""


@dataclass
class AppConfig:
    camera_id: str = "cam-01"
    source: Literal["webcam", "video"] = "webcam"
    webcam_index: int = 0
    video_path: str = "data/sample_factory.mp4"
    models: ModelsConfig = field(default_factory=ModelsConfig)
    rules: RulesConfig = field(default_factory=RulesConfig)
    storage: StorageConfig = field(default_factory=StorageConfig)
    alerts: AlertsConfig = field(default_factory=AlertsConfig)

    def resolve_path(self, raw_path: str) -> Path:
        p = Path(raw_path)
        return p if p.is_absolute() else PROJECT_ROOT / p


def load_config(config_path: str | Path | None = None) -> AppConfig:
    """Load configuration from config.yaml and environment variables (.env)."""
    load_dotenv(PROJECT_ROOT / ".env")
    path = Path(config_path) if config_path else PROJECT_ROOT / "config.yaml"

    raw: dict = {}
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}

    models_raw = raw.get("models", {})
    rules_raw = raw.get("rules", {})
    storage_raw = raw.get("storage", {})
    alerts_raw = raw.get("alerts", {})

    raw_thresholds = models_raw.get("class_thresholds") or {}
    merged_thresholds = dict(DEFAULT_CLASS_THRESHOLDS)
    for k, v in raw_thresholds.items():
        merged_thresholds[str(k)] = float(v)

    return AppConfig(
        camera_id=str(raw.get("camera_id", "cam-01")),
        source="video" if raw.get("source") == "video" else "webcam",
        webcam_index=int(raw.get("webcam_index", 0)),
        video_path=str(raw.get("video_path", "data/sample_factory.mp4")),
        models=ModelsConfig(
            ppe_repo=str(models_raw.get("ppe_repo", "Hansung-Cho/yolov8-ppe-detection")),
            ppe_filename=str(models_raw.get("ppe_filename", "best.pt")),
            fire_repo=str(models_raw.get("fire_repo", "rabahdev/fire-smoke-yolov8n")),
            fire_filename=str(models_raw.get("fire_filename", "best.pt")),
            device=str(models_raw.get("device", "auto")),
            imgsz=int(models_raw.get("imgsz", 640)),
            ppe_conf=float(models_raw.get("ppe_conf", 0.35)),
            fire_conf=float(models_raw.get("fire_conf", 0.40)),
            fire_every_n_frames=max(1, int(models_raw.get("fire_every_n_frames", 4))),
            class_thresholds=merged_thresholds,
        ),
        rules=RulesConfig(
            tracker=str(rules_raw.get("tracker", "bytetrack.yaml")),
            debug_overlay=bool(rules_raw.get("debug_overlay", False)),
            persistence_seconds=float(rules_raw.get("persistence_seconds", 2.0)),
            demo_mode=bool(rules_raw.get("demo_mode", False)),
            demo_persistence_seconds=float(rules_raw.get("demo_persistence_seconds", 1.0)),
            person_cooldown_seconds=float(rules_raw.get("person_cooldown_seconds", 30.0)),
            fire_cooldown_seconds=float(rules_raw.get("fire_cooldown_seconds", 20.0)),
        ),
        storage=StorageConfig(
            db_path=str(storage_raw.get("db_path", "data/incidents.db")),
            snapshots_dir=str(storage_raw.get("snapshots_dir", "snapshots")),
        ),
        alerts=AlertsConfig(
            telegram_enabled=bool(alerts_raw.get("telegram_enabled", False)),
            telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
            telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", "").strip(),
        ),
    )

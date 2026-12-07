"""Prefetch and cache both YOLO models locally for offline stage demos."""

from __future__ import annotations

import os

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

from huggingface_hub import hf_hub_download

from safety_demo.config import load_config


def main() -> int:
    cfg = load_config()
    print(f"[1/2] Downloading PPE model: {cfg.models.ppe_repo}/{cfg.models.ppe_filename}...")
    ppe_path = hf_hub_download(
        repo_id=cfg.models.ppe_repo,
        filename=cfg.models.ppe_filename,
    )
    print(f"      Cached at: {ppe_path}")

    print(f"[2/2] Downloading Fire/Smoke model: {cfg.models.fire_repo}/{cfg.models.fire_filename}...")
    fire_path = hf_hub_download(
        repo_id=cfg.models.fire_repo,
        filename=cfg.models.fire_filename,
    )
    print(f"      Cached at: {fire_path}")
    print("\nAll models cached. Offline mode will engage automatically.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

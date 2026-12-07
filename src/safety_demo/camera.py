"""Threaded latest-frame camera/video capture with macOS permission & reconnect handling."""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from typing import Literal

import cv2
import numpy as np

MACOS_PERMISSION_HINT = (
    "Camera permission denied or unavailable on macOS. "
    "Enable camera access in: System Settings > Privacy & Security > Camera "
    "(allow Terminal, iTerm, VS Code, or Python)."
)


class LatestFrameCapture:
    """Continuously reads frames in a background thread, retaining only the latest frame."""

    def __init__(
        self,
        source: Literal["webcam", "video"] = "webcam",
        webcam_index: int = 0,
        video_path: str | Path | None = None,
        loop_video: bool = True,
        reconnect_interval: float = 2.0,
        mirror_webcam: bool = True,
        max_width: int = 960,
    ) -> None:
        self.source = source
        self.webcam_index = webcam_index
        self.video_path = Path(video_path) if video_path else None
        self.loop_video = loop_video
        self.reconnect_interval = reconnect_interval
        self.mirror_webcam = mirror_webcam
        self.max_width = max_width

        self._lock = threading.Lock()
        self._latest_frame: np.ndarray | None = None
        self._frame_seq: int = 0
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self.error_message: str | None = None
        self.eof_reached: bool = False
        self.is_connected: bool = False

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self.eof_reached = False
        self.error_message = None
        self._thread = threading.Thread(target=self._capture_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def get_latest_frame(self, last_seq: int = 0) -> tuple[int, np.ndarray | None]:
        """Return (seq, frame_copy) if a newer frame is available, else (last_seq, None)."""
        with self._lock:
            if self._latest_frame is None or self._frame_seq == last_seq:
                return last_seq, None
            return self._frame_seq, self._latest_frame.copy()

    def _open_capture(self) -> cv2.VideoCapture | None:
        if self.source == "video":
            if self.video_path is None or not self.video_path.exists():
                self.error_message = f"Video file not found: {self.video_path}"
                return None
            cap = cv2.VideoCapture(str(self.video_path))
            if not cap.isOpened():
                self.error_message = f"Failed to open video file: {self.video_path}"
                cap.release()
                return None
            self.error_message = None
            return cap

        # Webcam
        cap = cv2.VideoCapture(self.webcam_index)
        if not cap.isOpened():
            cap.release()
            if sys.platform == "darwin":
                self.error_message = (
                    f"Cannot open camera index {self.webcam_index}. {MACOS_PERMISSION_HINT}"
                )
            else:
                self.error_message = f"Camera index {self.webcam_index} not found or in use."
            return None
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, float(self.max_width))
        self.error_message = None
        return cap

    def _capture_loop(self) -> None:
        cap: cv2.VideoCapture | None = None
        last_open_attempt = 0.0
        video_fps = 30.0

        try:
            while not self._stop_event.is_set():
                if cap is None:
                    now = time.monotonic()
                    if now - last_open_attempt < self.reconnect_interval:
                        time.sleep(0.1)
                        continue
                    last_open_attempt = now
                    cap = self._open_capture()
                    if cap is None:
                        self.is_connected = False
                        if self.source == "video":
                            # No point spinning on missing video file
                            time.sleep(0.5)
                        continue
                    self.is_connected = True
                    if self.source == "video":
                        fps = cap.get(cv2.CAP_PROP_FPS)
                        video_fps = fps if fps and fps > 1.0 else 30.0

                ret, frame = cap.read()
                if not ret or frame is None:
                    if self.source == "video":
                        if self.loop_video:
                            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                            continue
                        self.eof_reached = True
                        break
                    # Webcam disconnected -> release and attempt reconnect
                    self.is_connected = False
                    self.error_message = (
                        f"Camera {self.webcam_index} disconnected. Reconnecting..."
                    )
                    cap.release()
                    cap = None
                    continue

                if self.source == "webcam" and self.mirror_webcam:
                    frame = cv2.flip(frame, 1)
                if self.max_width > 0 and frame.shape[1] > self.max_width:
                    scale = self.max_width / frame.shape[1]
                    frame = cv2.resize(
                        frame,
                        (self.max_width, max(1, int(frame.shape[0] * scale))),
                        interpolation=cv2.INTER_AREA,
                    )

                with self._lock:
                    self._latest_frame = frame
                    self._frame_seq += 1

                if self.source == "video":
                    time.sleep(1.0 / video_fps)
        finally:
            self.is_connected = False
            if cap is not None:
                cap.release()

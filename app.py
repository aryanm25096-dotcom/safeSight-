"""Streamlit live dashboard for SafeSight AI — Factory Safety Monitoring."""

from __future__ import annotations

import base64
import html
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import streamlit as st

from safety_demo.alerts import TelegramAlerter
from safety_demo.camera import LatestFrameCapture
from safety_demo.config import DEFAULT_CLASS_THRESHOLDS, AppConfig, load_config
from safety_demo.detector import DualYOLODetector
from safety_demo.pipeline import SafetyPipeline
from safety_demo.storage import IncidentStore
from safety_demo.tracker import IncidentEvent, SafetyRuleEngine

st.set_page_config(
    page_title="SafeSight AI — Safety Monitor",
    layout="wide",
    initial_sidebar_state="expanded",
)

CLASS_ORDER = [
    "Person",
    "Hardhat",
    "NO-Hardhat",
    "Safety Vest",
    "NO-Safety Vest",
    "fire",
    "smoke",
]

CUSTOM_CSS = """
<style>
:root {
    --bg-canvas: #0B0E14;
    --bg-surface: #141923;
    --bg-elevated: #1C2331;
    --border-subtle: #273142;
    --text-primary: #F3F6FA;
    --text-secondary: #9AA6B8;
    --text-muted: #6B778D;
    --accent-orange: #F97316;
    --status-clear: #16A34A;
    --status-warn: #F59E0B;
    --status-critical: #EF4444;
    --sp-1: 8px;
    --sp-2: 12px;
    --sp-3: 16px;
    --sp-4: 24px;
    --radius-card: 10px;
    --radius-pill: 999px;
}

.stApp {
    background-color: var(--bg-canvas);
    color: var(--text-primary);
}

.block-container {
    padding-top: 1.25rem;
    padding-bottom: 1.5rem;
    max-width: 100%;
}

section[data-testid="stSidebar"] {
    background-color: var(--bg-surface);
    border-right: 1px solid var(--border-subtle);
}

.fg-header-title {
    font-size: 1.85rem;
    font-weight: 800;
    letter-spacing: -0.02em;
    color: var(--text-primary);
    margin: 0;
    line-height: 1.15;
}
.fg-header-accent {
    color: var(--accent-orange);
}
.fg-header-sub {
    font-size: 0.9rem;
    color: var(--text-secondary);
    margin-top: 4px;
}

.fg-runtime-strip {
    display: flex;
    flex-wrap: wrap;
    gap: var(--sp-1);
    margin-top: var(--sp-2);
    margin-bottom: var(--sp-3);
}
.fg-chip {
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    color: var(--text-secondary);
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 0.78rem;
    padding: 4px 10px;
    border-radius: var(--radius-pill);
}
.fg-chip strong {
    color: var(--text-primary);
}

.fg-badge-wrap {
    display: flex;
    justify-content: flex-end;
    align-items: center;
    padding-top: 6px;
}
.fg-status-badge {
    display: inline-flex;
    align-items: center;
    gap: 10px;
    padding: 10px 20px;
    border-radius: var(--radius-pill);
    font-weight: 800;
    font-size: 1.05rem;
    letter-spacing: 0.02em;
    color: #FFFFFF;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.35);
}
.fg-badge-clear {
    background: rgba(22, 163, 74, 0.22);
    border: 1.5px solid var(--status-clear);
    color: #86EFAC;
}
.fg-badge-ppe {
    background: rgba(245, 158, 11, 0.22);
    border: 1.5px solid var(--status-warn);
    color: #FDE68A;
}
.fg-badge-fire {
    background: rgba(239, 68, 68, 0.26);
    border: 1.5px solid var(--status-critical);
    color: #FCA5A5;
}
.fg-pulse-dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    display: inline-block;
}
.fg-dot-clear { background: var(--status-clear); }
.fg-dot-ppe { background: var(--status-warn); }
.fg-dot-fire { background: var(--status-critical); }

.fg-kpi-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: var(--sp-2);
    margin-bottom: var(--sp-2);
}
.fg-kpi-card {
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    border-radius: var(--radius-card);
    padding: 14px 16px;
}
.fg-kpi-label {
    font-size: 0.72rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--text-secondary);
    margin-bottom: 4px;
}
.fg-kpi-value {
    font-size: 2rem;
    font-weight: 800;
    line-height: 1.1;
    color: var(--text-primary);
    font-variant-numeric: tabular-nums;
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}
.fg-type-pills {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-bottom: var(--sp-3);
}
.fg-type-pill {
    background: var(--bg-elevated);
    border: 1px solid var(--border-subtle);
    color: var(--text-secondary);
    font-size: 0.76rem;
    padding: 3px 9px;
    border-radius: var(--radius-pill);
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}

.fg-latest-card {
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    border-left: 4px solid var(--accent-orange);
    border-radius: var(--radius-card);
    padding: var(--sp-2) var(--sp-3);
    margin-bottom: var(--sp-3);
}
.fg-latest-card.is-critical {
    border-left-color: var(--status-critical);
}
.fg-latest-card.is-warn {
    border-left-color: var(--status-warn);
}
.fg-latest-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 8px;
}
.fg-latest-title {
    font-size: 0.78rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--text-secondary);
}
.fg-latest-meta {
    font-size: 0.85rem;
    color: var(--text-secondary);
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    margin-top: 6px;
}

.fg-sev-pill {
    display: inline-block;
    padding: 2px 9px;
    border-radius: var(--radius-pill);
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.03em;
    text-transform: uppercase;
}
.fg-sev-critical {
    background: rgba(239, 68, 68, 0.2);
    color: #FCA5A5;
    border: 1px solid rgba(239, 68, 68, 0.6);
}
.fg-sev-warn {
    background: rgba(245, 158, 11, 0.2);
    color: #FDE68A;
    border: 1px solid rgba(245, 158, 11, 0.6);
}

.fg-feed-list {
    display: flex;
    flex-direction: column;
    gap: 8px;
    max-height: 320px;
    overflow-y: auto;
    padding-right: 2px;
}
.fg-feed-row {
    display: grid;
    grid-template-columns: 56px 1fr auto;
    align-items: center;
    gap: 12px;
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    border-left: 3px solid var(--status-warn);
    border-radius: 8px;
    padding: 8px 10px;
}
.fg-feed-row.is-critical {
    border-left-color: var(--status-critical);
}
.fg-feed-thumb {
    width: 56px;
    height: 40px;
    object-fit: cover;
    border-radius: 5px;
    border: 1px solid var(--border-subtle);
    background: var(--bg-canvas);
}
.fg-feed-thumb-empty {
    width: 56px;
    height: 40px;
    border-radius: 5px;
    border: 1px dashed var(--border-subtle);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 0.65rem;
    color: var(--text-muted);
}
.fg-feed-main {
    min-width: 0;
}
.fg-feed-top {
    display: flex;
    align-items: center;
    gap: 8px;
    font-weight: 700;
    font-size: 0.88rem;
    color: var(--text-primary);
}
.fg-feed-sub {
    font-size: 0.76rem;
    color: var(--text-secondary);
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    margin-top: 2px;
}
.fg-feed-time {
    font-size: 0.76rem;
    color: var(--text-muted);
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    white-space: nowrap;
}
</style>
"""


@st.cache_resource
def get_detector(
    ppe_repo: str,
    ppe_filename: str,
    fire_repo: str,
    fire_filename: str,
    device: str,
    tracker: str,
) -> DualYOLODetector:
    cfg = load_config()
    cfg.models.ppe_repo = ppe_repo
    cfg.models.ppe_filename = ppe_filename
    cfg.models.fire_repo = fire_repo
    cfg.models.fire_filename = fire_filename
    cfg.models.device = device
    return DualYOLODetector(cfg.models, tracker=tracker)


def _relative_time(ts_str: str) -> str:
    try:
        dt = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
        delta = max(0, int((datetime.now() - dt).total_seconds()))
    except ValueError:
        return ts_str
    if delta < 10:
        return "just now"
    if delta < 60:
        return f"{delta}s ago"
    if delta < 3600:
        return f"{delta // 60}m ago"
    if delta < 86400:
        return f"{delta // 3600}h ago"
    return f"{delta // 86400}d ago"


def _thumb_data_uri(snap_path: Path) -> str | None:
    if not snap_path.exists():
        return None
    try:
        raw = snap_path.read_bytes()
        b64 = base64.b64encode(raw).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"
    except OSError:
        return None


def _render_status_badge(placeholder: st.delta_generator.DeltaGenerator, status: str) -> None:
    styles = {
        "fire": ("Fire/smoke detected", "fg-badge-fire", "fg-dot-fire"),
        "ppe": ("PPE violation", "fg-badge-ppe", "fg-dot-ppe"),
        "clear": ("All clear", "fg-badge-clear", "fg-dot-clear"),
    }
    label, badge_cls, dot_cls = styles.get(status, styles["clear"])
    placeholder.markdown(
        f"""
        <div class="fg-badge-wrap">
            <span class="fg-status-badge {badge_cls}">
                <span class="fg-pulse-dot {dot_cls}"></span>
                {label}
            </span>
        </div>
        """,
        unsafe_allow_html=True,
    )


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


def render_dashboard() -> None:
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    cfg: AppConfig = load_config()

    # Handle deferred state transitions before instantiating widgets
    if st.session_state.pop("_switch_to_video", False):
        st.session_state["source_radio"] = "video"
        st.session_state["running"] = True

    if st.session_state.pop("_reset_defaults", False):
        for cls_name in CLASS_ORDER:
            st.session_state[f"thr_{cls_name}"] = float(
                cfg.models.class_thresholds.get(cls_name, DEFAULT_CLASS_THRESHOLDS[cls_name])
            )
        st.session_state["persistence_slider"] = float(cfg.rules.persistence_seconds)

    # Header with product name + live status badge
    h_left, h_right = st.columns([3, 1])
    with h_left:
        st.markdown(
            """
            <h1 class="fg-header-title">
                SafeSight <span class="fg-header-accent">AI</span>
            </h1>
            <div class="fg-header-sub">
                Live Industrial PPE Compliance &amp; Fire/Smoke Telemetry
            </div>
            """,
            unsafe_allow_html=True,
        )
    with h_right:
        badge_placeholder = st.empty()
    _render_status_badge(badge_placeholder, st.session_state.get("live_status", "clear"))

    store = IncidentStore(
        db_path=cfg.resolve_path(cfg.storage.db_path),
        snapshots_dir=cfg.resolve_path(cfg.storage.snapshots_dir),
    )

    # Sidebar Controls (grouped: Source, Performance, Detection Thresholds, Demo & Alerts)
    with st.sidebar:
        st.header("1. Source & Mode")
        if "source_radio" not in st.session_state:
            st.session_state["source_radio"] = cfg.source
        source = st.radio(
            "Video Source",
            options=["webcam", "video"],
            key="source_radio",
            horizontal=True,
        )
        webcam_index = st.number_input(
            "Camera Index", min_value=0, max_value=10, value=cfg.webcam_index, step=1
        )
        video_path_str = st.text_input("Video File Path (fallback)", value=cfg.video_path)

        st.header("2. Performance")
        imgsz = st.selectbox(
            "Inference Image Size",
            options=[640, 480],
            index=0 if cfg.models.imgsz == 640 else 1,
        )
        fire_every_n = st.slider(
            "Fire/Smoke Interval (every N frames)",
            min_value=1,
            max_value=10,
            value=int(cfg.models.fire_every_n_frames),
            step=1,
        )

        st.header("3. Detection Thresholds")
        class_thresholds: dict[str, float] = {}
        for cls_name in CLASS_ORDER:
            default_val = float(
                cfg.models.class_thresholds.get(cls_name, DEFAULT_CLASS_THRESHOLDS[cls_name])
            )
            class_thresholds[cls_name] = st.slider(
                cls_name,
                min_value=0.10,
                max_value=0.90,
                value=float(st.session_state.get(f"thr_{cls_name}", default_val)),
                step=0.05,
                key=f"thr_{cls_name}",
            )
        if st.button("Reset to defaults", use_container_width=True):
            st.session_state["_reset_defaults"] = True
            st.rerun()

        st.header("4. Demo & Alerts")
        demo_mode = st.toggle(
            "Demo Mode (~1s violation trigger)",
            value=cfg.rules.demo_mode,
            help="Lowers violation persistence from ~2s to ~1s for stage demos.",
        )
        persistence_seconds = st.slider(
            "Persistence Window (s)",
            min_value=0.5,
            max_value=3.0,
            value=float(st.session_state.get("persistence_slider", cfg.rules.persistence_seconds)),
            step=0.1,
            key="persistence_slider",
            disabled=demo_mode,
            help="Seconds a violation must persist before logging an incident (overridden to 1.0s in Demo Mode).",
        )
        debug_overlay = st.toggle(
            "Debug Overlay (raw detections)",
            value=cfg.rules.debug_overlay,
            help="Draw ALL raw detections from both models (Cyan=PPE, Magenta=Fire) before filtering or tracking.",
        )
        telegram_available = bool(
            cfg.alerts.telegram_bot_token and cfg.alerts.telegram_chat_id
        )
        telegram_enabled = st.toggle(
            "Telegram Snapshot Alerts",
            value=cfg.alerts.telegram_enabled and telegram_available,
            disabled=not telegram_available,
            help="Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env to enable.",
        )

        col_start, col_stop = st.columns(2)
        if col_start.button("Start", type="primary", use_container_width=True):
            st.session_state["running"] = True
        if col_stop.button("Stop", use_container_width=True):
            st.session_state["running"] = False

        col_test, col_reset = st.columns(2)
        test_alert_clicked = col_test.button("Test alert", use_container_width=True)
        reset_incidents_clicked = col_reset.button("Reset incidents", use_container_width=True)

    alerter = TelegramAlerter(
        bot_token=cfg.alerts.telegram_bot_token,
        chat_id=cfg.alerts.telegram_chat_id,
        enabled=telegram_enabled,
    )

    if reset_incidents_clicked:
        store.clear_incidents()
        st.session_state["live_status"] = "clear"
        st.rerun()

    if test_alert_clicked:
        ts_now = time.strftime("%Y-%m-%d %H:%M:%S")
        test_ev = IncidentEvent(
            timestamp=ts_now,
            camera_id=cfg.camera_id,
            incident_type="NO_HELMET",
            confidence=0.92,
            track_id=999,
        )
        snap_frame = _make_test_snapshot(cfg.camera_id, ts_now)
        row_id, snap_path = store.save_incident(test_ev, snap_frame)
        if alerter.enabled:
            alerter.send_alert_async(
                snap_path,
                f"🚨 [TEST] {test_ev.incident_type} on {test_ev.camera_id}\nTime: {ts_now}",
            )
        st.session_state["live_status"] = "ppe"
        st.toast(f"Logged test incident #{row_id} ({snap_path.name})")

    # Load Detector (cached weights) and apply live config parameters immediately
    with st.spinner("Loading PPE + Fire/Smoke models..."):
        detector = get_detector(
            cfg.models.ppe_repo,
            cfg.models.ppe_filename,
            cfg.models.fire_repo,
            cfg.models.fire_filename,
            cfg.models.device,
            cfg.rules.tracker,
        )

    detector.cfg.imgsz = int(imgsz)
    detector.cfg.fire_every_n_frames = int(fire_every_n)
    detector.cfg.class_thresholds.update(class_thresholds)

    active_persistence = cfg.rules.demo_persistence_seconds if demo_mode else persistence_seconds
    st.markdown(
        f"""
        <div class="fg-runtime-strip">
            <span class="fg-chip">Device: <strong>{detector.device.upper()}</strong></span>
            <span class="fg-chip">imgsz: <strong>{imgsz}</strong></span>
            <span class="fg-chip">Fire Interval: <strong>1/{fire_every_n}</strong></span>
            <span class="fg-chip">Persistence: <strong>{active_persistence:.1f}s</strong></span>
            <span class="fg-chip">Source: <strong>{source.upper()}</strong></span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Main 2-Column Workspace
    feed_col, stats_col = st.columns([3, 2], gap="large")
    with feed_col:
        status_placeholder = st.empty()
        fallback_placeholder = st.empty()
        frame_placeholder = st.empty()

    with stats_col:
        kpi_placeholder = st.empty()
        filter_type = st.selectbox(
            "Incident Feed Filter",
            options=["All", "NO_HELMET", "NO_VEST", "FIRE", "SMOKE"],
            key="incident_filter",
        )
        incidents_placeholder = st.empty()

    def draw_stats_and_incidents(
        total_workers: int = 0,
        compliance_pct: float = 100.0,
    ) -> None:
        all_incidents = store.list_incidents(limit=100)
        by_type = store.counts_by_type()
        total_incidents = sum(by_type.values())

        with kpi_placeholder.container():
            pills_html = "".join(
                f'<span class="fg-type-pill">{html.escape(k)}: <strong>{v}</strong></span>'
                for k, v in sorted(by_type.items())
            )
            st.markdown(
                f"""
                <div class="fg-kpi-grid">
                    <div class="fg-kpi-card">
                        <div class="fg-kpi-label">Workers Seen</div>
                        <div class="fg-kpi-value">{total_workers}</div>
                    </div>
                    <div class="fg-kpi-card">
                        <div class="fg-kpi-label">Compliance</div>
                        <div class="fg-kpi-value">{compliance_pct:.0f}%</div>
                    </div>
                    <div class="fg-kpi-card">
                        <div class="fg-kpi-label">Incidents Today</div>
                        <div class="fg-kpi-value">{total_incidents}</div>
                    </div>
                </div>
                <div class="fg-type-pills">{pills_html}</div>
                """,
                unsafe_allow_html=True,
            )

        active_filter = st.session_state.get("incident_filter", filter_type)
        filtered = (
            all_incidents
            if active_filter == "All"
            else [r for r in all_incidents if r["type"] == active_filter]
        )

        with incidents_placeholder.container():
            if not all_incidents:
                st.info("No incidents logged yet.")
                return

            # Latest incident card with snapshot
            latest = filtered[0] if filtered else all_incidents[0]
            is_crit = latest["type"] in {"FIRE", "SMOKE"}
            card_cls = "is-critical" if is_crit else "is-warn"
            sev_cls = "fg-sev-critical" if is_crit else "fg-sev-warn"
            rel_latest = _relative_time(latest["timestamp"])
            st.markdown(
                f"""
                <div class="fg-latest-card {card_cls}">
                    <div class="fg-latest-head">
                        <span class="fg-latest-title">Latest Incident</span>
                        <span class="fg-sev-pill {sev_cls}">{html.escape(latest["type"])}</span>
                    </div>
                    <div class="fg-latest-meta">
                        #{latest["id"]} · conf {latest["confidence"]:.2f} · {html.escape(latest["camera_id"])} · {html.escape(rel_latest)}
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            latest_snap = Path(latest["snapshot_path"])
            if latest_snap.exists():
                st.image(str(latest_snap), use_container_width=True)

            # Incident feed with severity badges, thumbnails, and relative timestamps
            if not filtered:
                st.info(f"No incidents matching filter: {active_filter}")
                return

            rows_html = []
            for row in filtered[:20]:
                row_crit = row["type"] in {"FIRE", "SMOKE"}
                r_cls = "is-critical" if row_crit else ""
                r_sev = "fg-sev-critical" if row_crit else "fg-sev-warn"
                uri = _thumb_data_uri(Path(row["snapshot_path"]))
                thumb_html = (
                    f'<img class="fg-feed-thumb" src="{uri}" alt="snapshot" />'
                    if uri
                    else '<div class="fg-feed-thumb-empty">No img</div>'
                )
                rel = _relative_time(row["timestamp"])
                rows_html.append(
                    f"""
                    <div class="fg-feed-row {r_cls}">
                        {thumb_html}
                        <div class="fg-feed-main">
                            <div class="fg-feed-top">
                                <span>#{row["id"]}</span>
                                <span class="fg-sev-pill {r_sev}">{html.escape(row["type"])}</span>
                            </div>
                            <div class="fg-feed-sub">
                                conf {row["confidence"]:.2f} · {html.escape(row["camera_id"])}
                            </div>
                        </div>
                        <div class="fg-feed-time">{html.escape(rel)}</div>
                    </div>
                    """
                )
            st.markdown(
                f'<div class="fg-feed-list">{"".join(rows_html)}</div>',
                unsafe_allow_html=True,
            )

    draw_stats_and_incidents()

    if not st.session_state.get("running", False):
        status_placeholder.info("Click **Start** in the sidebar to begin live monitoring.")
        return

    cfg.rules.demo_mode = demo_mode
    cfg.rules.persistence_seconds = float(persistence_seconds)
    cfg.rules.debug_overlay = debug_overlay

    rules = SafetyRuleEngine(camera_id=cfg.camera_id, rules=cfg.rules)
    pipeline = SafetyPipeline(
        detector=detector,
        rules=rules,
        store=store,
        alerter=alerter,
        debug_overlay=debug_overlay,
    )

    resolved_video = cfg.resolve_path(video_path_str)
    capture = LatestFrameCapture(
        source=source,
        webcam_index=int(webcam_index),
        video_path=resolved_video,
        loop_video=True,
    )
    capture.start()

    last_seq = 0
    fps = 0.0
    t_prev = time.monotonic()
    frames_count = 0
    last_badge = st.session_state.get("live_status", "clear")

    try:
        while st.session_state.get("running", False):
            if capture.error_message:
                status_placeholder.error(
                    f"{capture.error_message}\n\n"
                    "On macOS, open **System Settings > Privacy & Security > Camera** "
                    "and enable access for Terminal / VS Code / Python."
                )
                if source == "webcam":
                    with fallback_placeholder.container():
                        if st.button(
                            "Switch to Video File Mode",
                            type="primary",
                            use_container_width=True,
                        ):
                            st.session_state["_switch_to_video"] = True
                            st.rerun()
                time.sleep(0.25)
                continue

            seq, frame = capture.get_latest_frame(last_seq)
            if frame is None:
                time.sleep(0.005)
                continue
            last_seq = seq
            status_placeholder.empty()
            fallback_placeholder.empty()

            t_now = time.monotonic()
            dt = max(1e-4, t_now - t_prev)
            fps = 0.8 * fps + 0.2 * (1.0 / dt) if frames_count > 0 else (1.0 / dt)
            t_prev = t_now

            out = pipeline.process_frame(frame, fps=fps)
            frames_count += 1

            # Update live status badge
            if out.eval_result.fire_detections:
                new_badge = "fire"
            elif any(not w.is_compliant for w in out.eval_result.workers):
                new_badge = "ppe"
            else:
                new_badge = "clear"

            if new_badge != last_badge:
                last_badge = new_badge
                st.session_state["live_status"] = new_badge
                _render_status_badge(badge_placeholder, new_badge)

            rgb = cv2.cvtColor(out.annotated_frame, cv2.COLOR_BGR2RGB)
            frame_placeholder.image(rgb, channels="RGB", use_container_width=True)

            if out.saved_events or frames_count % 10 == 0:
                draw_stats_and_incidents(
                    total_workers=out.eval_result.total_workers_seen,
                    compliance_pct=out.eval_result.compliance_pct,
                )
    finally:
        capture.stop()


if __name__ == "__main__":
    render_dashboard()

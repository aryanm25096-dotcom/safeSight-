import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import factoryFloor from './assets/factory-floor.png'
import {
  api,
  getApiBase,
  resolveApiUrl,
  setApiBase,
  type AnalyticsSummary,
  type Incident,
  type SettingsData,
  type SystemState,
} from './api'

type Screen =
  | 'live'
  | 'incidents'
  | 'detail'
  | 'analytics'
  | 'cameras'
  | 'zones'
  | 'alerts'
  | 'settings'
  | 'system'
  | 'mobile'
type AlertState = 'clear' | 'ppe' | 'fire'

const CLASS_ORDER = [
  'Person',
  'Hardhat',
  'NO-Hardhat',
  'Safety Vest',
  'NO-Safety Vest',
  'fire',
  'smoke',
]

const nav = [
  ['live', 'Live Monitor', 'monitor'],
  ['incidents', 'Incidents', 'alert'],
  ['analytics', 'Analytics', 'chart'],
  ['cameras', 'Cameras', 'camera'],
  ['zones', 'Zones & Rules', 'zones'],
  ['alerts', 'Alerts', 'bell'],
  ['settings', 'Settings', 'settings'],
] as const

function relativeTime(ts: string): string {
  const parsed = new Date(ts.replace(' ', 'T'))
  if (Number.isNaN(parsed.getTime())) return ts
  const sec = Math.max(0, Math.floor((Date.now() - parsed.getTime()) / 1000))
  if (sec < 10) return 'just now'
  if (sec < 60) return `${sec}s ago`
  if (sec < 3600) return `${Math.floor(sec / 60)}m ago`
  if (sec < 86400) return `${Math.floor(sec / 3600)}h ago`
  return `${Math.floor(sec / 86400)}d ago`
}

function incidentTone(type: string): 'critical' | 'warning' {
  return type === 'FIRE' || type === 'SMOKE' ? 'critical' : 'warning'
}

function incidentLabel(type: string): string {
  const map: Record<string, string> = {
    NO_HELMET: 'PPE not detected: helmet',
    NO_VEST: 'PPE not detected: vest',
    FIRE: 'Fire detected',
    SMOKE: 'Smoke detected',
  }
  return map[type] ?? type
}

function Icon({ name, size = 18 }: { name: string; size?: number }) {
  const p: Record<string, ReactNode> = {
    monitor: (
      <>
        <rect x="3" y="4" width="18" height="13" rx="2" />
        <path d="M8 21h8M12 17v4" />
      </>
    ),
    alert: (
      <>
        <path d="M12 3 2.8 19a1.4 1.4 0 0 0 1.2 2h16a1.4 1.4 0 0 0 1.2-2L12 3Z" />
        <path d="M12 9v4M12 17h.01" />
      </>
    ),
    chart: <path d="M4 20V10M10 20V4M16 20v-7M22 20H2" />,
    camera: (
      <>
        <rect x="3" y="6" width="15" height="12" rx="2" />
        <path d="m18 10 4-2v8l-4-2z" />
      </>
    ),
    zones: <path d="M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM17 14v6M14 17h6" />,
    bell: <path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4" />,
    settings: (
      <>
        <circle cx="12" cy="12" r="3" />
        <path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9 7 7M17 17l2.1 2.1M19.1 4.9 17 7M7 17l-2.1 2.1" />
      </>
    ),
    check: <path d="m5 12 4 4L19 6" />,
    flame: (
      <path d="M12 22c4.4 0 8-3.1 8-7.5 0-2.8-1.4-5.3-4.2-7.5.2 2.5-1 4-2.2 4.7.2-4-2.1-7.3-5.4-9.7.2 3.8-4.2 6.5-4.2 12.5C4 18.9 7.6 22 12 22Z" />
    ),
    helmet: <path d="M4 15a8 8 0 0 1 16 0M2 15h20v3H2zM12 7v8" />,
    clock: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M12 7v5l3 2" />
      </>
    ),
    users: (
      <>
        <circle cx="9" cy="7" r="4" />
        <path d="M2 21a7 7 0 0 1 14 0M17 4a4 4 0 0 1 0 7M19 15a6 6 0 0 1 3 6" />
      </>
    ),
    search: (
      <>
        <circle cx="10.5" cy="10.5" r="6.5" />
        <path d="m16 16 5 5" />
      </>
    ),
    download: <path d="M12 3v12M7 10l5 5 5-5M4 21h16" />,
    plus: <path d="M12 5v14M5 12h14" />,
    phone: (
      <path d="M22 17v3a2 2 0 0 1-2 2A19 19 0 0 1 2 4a2 2 0 0 1 2-2h3a2 2 0 0 1 2 2l1 3-2 3a16 16 0 0 0 6 6l3-2 3 1a2 2 0 0 1 2 2Z" />
    ),
  }
  return (
    <svg
      className="icon"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {p[name]}
    </svg>
  )
}

function Button({
  children,
  variant = 'primary',
  icon,
  onClick,
}: {
  children: ReactNode
  variant?: string
  icon?: string
  onClick?: () => void
}) {
  return (
    <button className={`button ${variant}`} onClick={onClick}>
      {icon && <Icon name={icon} size={15} />}
      <span>{children}</span>
    </button>
  )
}

function Badge({
  children,
  tone = 'neutral',
  icon,
}: {
  children: ReactNode
  tone?: string
  icon?: string
}) {
  return (
    <span className={`badge ${tone}`}>
      {icon && <Icon name={icon} size={12} />}
      <span>{children}</span>
    </span>
  )
}

function Card({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <section className={`card ${className}`}>{children}</section>
}

function Header({
  title,
  eyebrow,
  actions,
}: {
  title: string
  eyebrow?: string
  actions?: ReactNode
}) {
  return (
    <div className="page-header">
      <div>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <div className="page-title">{title}</div>
      </div>
      <div className="header-actions">{actions}</div>
    </div>
  )
}

function Toggle({
  label,
  on,
  set,
}: {
  label: string
  on: boolean
  set: (x: boolean) => void
}) {
  return (
    <div className="toggle-row">
      <span>{label}</span>
      <button className={`toggle ${on ? 'on' : ''}`} onClick={() => set(!on)}>
        <i />
      </button>
    </div>
  )
}

function Sidebar({
  screen,
  setScreen,
  openCount,
  device,
}: {
  screen: Screen
  setScreen: (s: Screen) => void
  openCount: number
  device: string
}) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-mark">
          <i />
          <i />
          <i />
        </div>
        <div>
          <strong>SafeSight</strong>
          <small>AI SAFETY SYSTEM</small>
        </div>
      </div>
      <nav>
        {nav.map((n) => (
          <button
            key={n[0]}
            className={`nav ${screen === n[0] || (screen === 'detail' && n[0] === 'incidents') ? 'active' : ''}`}
            onClick={() => setScreen(n[0])}
          >
            <Icon name={n[2]} />
            <span>{n[1]}</span>
            {n[0] === 'incidents' && openCount > 0 && <b>{openCount}</b>}
          </button>
        ))}
      </nav>
      <div className="side-bottom">
        <button className="nav">
          <i className="online" />
          System healthy ({device.toUpperCase()})
        </button>
        <button onClick={() => setScreen('system')}>Design system</button>
        <button onClick={() => setScreen('mobile')}>Mobile alert view</button>
        <small>FG Edge · YOLOv8n</small>
      </div>
    </aside>
  )
}

function Topbar({
  alert,
  siteName,
  cycle,
}: {
  alert: AlertState
  siteName: string
  cycle: () => void
}) {
  const vals = {
    clear: ['All clear', 'success', 'check'],
    ppe: ['PPE alert', 'warning', 'helmet'],
    fire: ['Fire / smoke alert', 'critical', 'flame'],
  }[alert]
  const nowStr = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })

  return (
    <header className="topbar">
      <div className="site">
        <span>Site</span>
        <strong>{siteName}</strong>
      </div>
      <button className={`global ${vals[1]}`} onClick={cycle}>
        <Icon name={vals[2]} />
        {vals[0]} <small>↻</small>
      </button>
      <div className="account">
        <Icon name="clock" size={15} />
        <span>
          {nowStr} <small>LOCAL</small>
        </span>
        <i>FG</i>
        <span>
          <strong>Safety Officer</strong>
          <small>Live Console</small>
        </span>
      </div>
    </header>
  )
}

function Kpi({
  label,
  value,
  note,
  icon,
  tone = '',
}: {
  label: string
  value: string
  note: string
  icon: string
  tone?: string
}) {
  return (
    <Card className="kpi">
      <span className={tone}>
        <Icon name={icon} />
      </span>
      <div>
        <small>{label}</small>
        <strong>{value}</strong>
        <em className={tone}>{note}</em>
      </div>
    </Card>
  )
}

function CameraView({
  state,
  onStart,
  onSwitchVideo,
  onStateUpdate,
}: {
  state: SystemState | null
  onStart: () => void
  onSwitchVideo: () => void
  onStateUpdate: (st: SystemState) => void
}) {
  const running = Boolean(state?.running)
  const backendConnected = Boolean(state?.backend_connected)
  const useRemoteFramePush =
    backendConnected &&
    (Boolean(getApiBase()) || Boolean(state?.in_docker)) &&
    (state?.source ?? 'webcam') === 'webcam'
  const useBrowserCam = !backendConnected || useRemoteFramePush
  const remotePushRef = useRef(useRemoteFramePush)
  remotePushRef.current = useRemoteFramePush
  const onStateUpdateRef = useRef(onStateUpdate)
  onStateUpdateRef.current = onStateUpdate

  const camErr = state?.camera_error
  const deviceLabel = state?.device ? state.device.toUpperCase() : 'BROWSER'
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const overlayRef = useRef<HTMLCanvasElement | null>(null)
  const [browserCamErr, setBrowserCamErr] = useState<string | null>(null)

  useEffect(() => {
    if (!running || !useBrowserCam) {
      setBrowserCamErr(null)
      return
    }
    let stream: MediaStream | null = null
    let cancelled = false
    let loopTimer: number | null = null
    const offscreen = document.createElement('canvas')
    let lastT = performance.now()
    let smoothFps = 0

    const pushLoop = async () => {
      if (cancelled) return
      if (!remotePushRef.current) {
        loopTimer = window.setTimeout(pushLoop, 150)
        return
      }
      const vid = videoRef.current
      const overlay = overlayRef.current
      if (vid && overlay && vid.readyState >= 2 && vid.videoWidth > 0) {
        const targetW = 640
        const targetH = Math.max(1, Math.round((vid.videoHeight / vid.videoWidth) * targetW))
        if (offscreen.width !== targetW || offscreen.height !== targetH) {
          offscreen.width = targetW
          offscreen.height = targetH
        }
        const octx = offscreen.getContext('2d')
        if (octx) {
          octx.save()
          octx.translate(targetW, 0)
          octx.scale(-1, 1)
          octx.drawImage(vid, 0, 0, targetW, targetH)
          octx.restore()
          const blob = await new Promise<Blob | null>((resolve) =>
            offscreen.toBlob(resolve, 'image/jpeg', 0.78)
          )
          if (blob && !cancelled) {
            try {
              const nowT = performance.now()
              const dt = Math.max(0.01, (nowT - lastT) / 1000)
              lastT = nowT
              smoothFps = smoothFps > 0 ? smoothFps * 0.75 + (1 / dt) * 0.25 : 1 / dt
              const res = await api.detectFrame(blob, smoothFps)
              if (!cancelled) {
                onStateUpdateRef.current(res.state)
                if (overlay.width !== targetW || overlay.height !== targetH) {
                  overlay.width = targetW
                  overlay.height = targetH
                }
                const ctx = overlay.getContext('2d')
                if (ctx) {
                  ctx.clearRect(0, 0, targetW, targetH)
                  ctx.font = 'bold 13px Inter, sans-serif'
                  for (const d of res.raw_detections || []) {
                    const [x1, y1, x2, y2] = d.bbox
                    ctx.strokeStyle = d.model_source === 'fire' ? '#ff00ff' : '#00ffff'
                    ctx.lineWidth = 1.5
                    ctx.strokeRect(x1, y1, x2 - x1, y2 - y1)
                    ctx.fillStyle = ctx.strokeStyle
                    ctx.fillText(
                      `[${d.model_source.toUpperCase()}] ${d.raw_label} ${d.confidence.toFixed(2)}`,
                      x1,
                      Math.min(targetH - 4, y2 + 14)
                    )
                  }
                  for (const w of res.workers) {
                    const [x1, y1, x2, y2] = w.bbox
                    const color = w.is_compliant ? '#22c55e' : '#ef4444'
                    const missing = [
                      w.missing_helmet ? 'NO HELMET' : '',
                      w.missing_vest ? 'NO VEST' : '',
                    ]
                      .filter(Boolean)
                      .join(' + ')
                    const label = `ID ${w.track_id >= 0 ? w.track_id : '?'} | ${
                      w.is_compliant ? 'COMPLIANT' : missing
                    }`
                    ctx.strokeStyle = color
                    ctx.lineWidth = 2.5
                    ctx.strokeRect(x1, y1, x2 - x1, y2 - y1)
                    const tw = ctx.measureText(label).width + 10
                    ctx.fillStyle = color
                    ctx.fillRect(x1, Math.max(0, y1 - 22), tw, 22)
                    ctx.fillStyle = '#ffffff'
                    ctx.fillText(label, x1 + 5, Math.max(15, y1 - 6))
                  }
                  for (const f of res.fire_detections) {
                    const [x1, y1, x2, y2] = f.bbox
                    ctx.strokeStyle = '#ef4444'
                    ctx.lineWidth = 3
                    ctx.strokeRect(x1, y1, x2 - x1, y2 - y1)
                    ctx.fillStyle = '#ef4444'
                    ctx.fillText(
                      `${f.label.toUpperCase()} ${f.confidence.toFixed(2)}`,
                      x1,
                      Math.max(16, y1 - 6)
                    )
                  }
                }
              }
            } catch {
              // ignore transient frame errors
            }
          }
        }
      }
      if (!cancelled) {
        loopTimer = window.setTimeout(pushLoop, 30)
      }
    }

    navigator.mediaDevices
      ?.getUserMedia({ video: { width: { ideal: 960 } }, audio: false })
      .then((s) => {
        if (cancelled) {
          s.getTracks().forEach((t) => t.stop())
          return
        }
        stream = s
        if (videoRef.current) videoRef.current.srcObject = s
        setBrowserCamErr(null)
        pushLoop()
      })
      .catch((err) => {
        if (!cancelled) {
          setBrowserCamErr(err?.message || 'Browser camera permission denied or unavailable')
        }
      })
    return () => {
      cancelled = true
      if (loopTimer !== null) clearTimeout(loopTimer)
      if (stream) stream.getTracks().forEach((t) => t.stop())
    }
  }, [running, useBrowserCam])

  const effectiveErr = useBrowserCam ? browserCamErr : camErr

  return (
    <div className="camera-view">
      {running && !effectiveErr ? (
        !useBrowserCam ? (
          <img src={resolveApiUrl('/api/stream')} alt="Live safety stream" />
        ) : (
          <>
            <video
              ref={videoRef}
              autoPlay
              playsInline
              muted
              style={{ width: '100%', height: '100%', objectFit: 'cover', transform: 'scaleX(-1)' }}
            />
            {useRemoteFramePush && (
              <canvas
                ref={overlayRef}
                style={{
                  position: 'absolute',
                  inset: 0,
                  width: '100%',
                  height: '100%',
                  objectFit: 'cover',
                  pointerEvents: 'none',
                }}
              />
            )}
          </>
        )
      ) : (
        <img src={factoryFloor} alt="Factory preview" />
      )}
      <div className="shade" />
      <div className="cam-title">
        <i /> {running ? 'LIVE' : 'STANDBY'}{' '}
        <span>
          {backendConnected
            ? state?.source === 'video'
              ? 'VIDEO FILE'
              : `CAM ${state?.webcam_index ?? 0}`
            : 'BROWSER WEBCAM'}{' '}
          · {state?.zone_name ?? 'Assembly Floor'}
        </span>
      </div>
      <div className="device">
        <i className={running && !effectiveErr ? 'online' : 'offline'} />
        {backendConnected
          ? `${state?.fps ? state.fps.toFixed(1) : '0.0'} FPS · ${deviceLabel}${running && state ? ` · PPE ${state.ppe_ms.toFixed(0)}ms` : ''}`
          : 'Browser Cam Only (No AI Backend)'}
      </div>

      {!running && (
        <div
          style={{
            position: 'absolute',
            inset: 0,
            background: 'rgba(5, 8, 11, 0.72)',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            gap: 12,
          }}
        >
          <strong style={{ fontSize: 16 }}>Live Detection Standby</strong>
          <small style={{ color: '#9aa6b8', fontSize: 12 }}>
            {backendConnected
              ? 'Start webcam or video file inference to stream real-time PPE & fire/smoke detections.'
              : 'No local Edge AI server connected — clicking Start opens your browser webcam in standalone mode.'}
          </small>
          <Button icon="monitor" onClick={onStart}>
            Start Live Feed
          </Button>
        </div>
      )}

      {running && effectiveErr && (
        <div
          style={{
            position: 'absolute',
            inset: 0,
            background: 'rgba(11, 14, 20, 0.88)',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            gap: 10,
            padding: 24,
            textAlign: 'center',
          }}
        >
          <Badge tone="critical" icon="alert">
            Camera Unavailable
          </Badge>
          <strong style={{ fontSize: 14, maxWidth: 480 }}>{effectiveErr}</strong>
          <small style={{ color: '#9aa6b8', fontSize: 11, maxWidth: 460 }}>
            Allow camera access in your browser/macOS settings, or switch to video file mode when
            running the local Edge server.
          </small>
          {backendConnected && (
            <Button icon="camera" onClick={onSwitchVideo}>
              Switch to Video File Mode
            </Button>
          )}
        </div>
      )}
    </div>
  )
}

function Latest({
  incident,
  onSelect,
}: {
  incident: Incident | undefined
  onSelect: (inc: Incident) => void
}) {
  if (!incident) {
    return (
      <Card className="latest">
        <div className="card-head">
          <div>
            <strong>Latest incident</strong>
            <small>No incidents logged yet</small>
          </div>
          <Badge tone="success" icon="check">
            All clear
          </Badge>
        </div>
        <div className="empty">
          <Icon name="check" />
          <b>Monitoring cleanly</b>
          <small>Press Test alert to simulate an incident snapshot.</small>
        </div>
      </Card>
    )
  }

  const tone = incidentTone(incident.type)
  return (
    <Card className="latest">
      <div className="card-head">
        <div>
          <strong>Latest incident</strong>
          <small>Detected {relativeTime(incident.timestamp)}</small>
        </div>
        <Badge tone={tone} icon={tone === 'critical' ? 'flame' : 'helmet'}>
          {incident.type}
        </Badge>
      </div>
      <button className="snapshot" onClick={() => onSelect(incident)}>
        <img src={incident.snapshot_url || factoryFloor} alt="Latest incident snapshot" />
        <span>View incident</span>
      </button>
      <div className="incident-name">{incidentLabel(incident.type)}</div>
      <div className="meta">
        <span>
          Camera<strong>{incident.camera_id}</strong>
        </span>
        <span>
          Confidence<strong>{Math.round(incident.confidence * 100)}%</strong>
        </span>
        <span>
          Zone<strong>{incident.zone}</strong>
        </span>
        <span>
          Status<strong>{incident.status}</strong>
        </span>
      </div>
      <Button variant="secondary" onClick={() => onSelect(incident)}>
        Review incident
      </Button>
    </Card>
  )
}

function Feed({
  incidents,
  onViewAll,
  onSelect,
}: {
  incidents: Incident[]
  onViewAll: () => void
  onSelect: (inc: Incident) => void
}) {
  return (
    <Card className="feed">
      <div className="card-head">
        <strong>Live incident feed</strong>
        <button onClick={onViewAll}>View all</button>
      </div>
      {incidents.length === 0 ? (
        <div style={{ padding: '16px 0', color: '#8d9aa7', fontSize: 11 }}>
          No incidents recorded yet.
        </div>
      ) : (
        incidents.slice(0, 4).map((x) => {
          const tone = incidentTone(x.type)
          return (
            <button className="feed-row" key={x.id} onClick={() => onSelect(x)}>
              <i className={tone} />
              <span className="feed-icon">
                <Icon name={tone === 'critical' ? 'flame' : 'helmet'} size={15} />
              </span>
              <span>
                <strong>
                  #{x.id} {x.type} ({Math.round(x.confidence * 100)}%)
                </strong>
                <small>
                  {x.camera_id} · {x.zone}
                </small>
              </span>
              <time>{relativeTime(x.timestamp)}</time>
              <b>›</b>
            </button>
          )
        })
      )}
    </Card>
  )
}

function Drawer({
  settings,
  onUpdate,
  onReset,
}: {
  settings: SettingsData | null
  onUpdate: (patch: Partial<SettingsData>) => void
  onReset: () => void
}) {
  const [open, setOpen] = useState(false)
  if (!settings) return null

  return (
    <aside className={`drawer ${open ? 'open' : ''}`} style={{ overflowY: 'auto' }}>
      <button className="drawer-tab" onClick={() => setOpen(!open)}>
        <Icon name="settings" size={15} />
        <span>Detection settings</span>
        <b>{open ? '×' : '‹'}</b>
      </button>
      {open && (
        <div className="drawer-body">
          <strong>Detection settings</strong>
          <small>
            {settings.zone_name} · Live thresholds (apply immediately)
          </small>

          {CLASS_ORDER.map((cls) => {
            const val = Math.round((settings.class_thresholds[cls] ?? 0.4) * 100)
            return (
              <label className="range" key={cls}>
                <span>
                  <b>{cls}</b>
                  <em>{val}%</em>
                </span>
                <input
                  type="range"
                  min={10}
                  max={90}
                  step={5}
                  value={val}
                  onChange={(e) =>
                    onUpdate({
                      class_thresholds: {
                        ...settings.class_thresholds,
                        [cls]: Number(e.target.value) / 100,
                      },
                    })
                  }
                />
              </label>
            )
          })}

          <label className="range">
            <span>
              <b>Persistence window</b>
              <em>{settings.persistence_seconds.toFixed(1)}s</em>
            </span>
            <input
              type="range"
              min={5}
              max={30}
              step={1}
              value={Math.round(settings.persistence_seconds * 10)}
              disabled={settings.demo_mode}
              onChange={(e) => onUpdate({ persistence_seconds: Number(e.target.value) / 10 })}
            />
          </label>

          <label className="range">
            <span>
              <b>Fire/Smoke interval</b>
              <em>1 / {settings.fire_every_n_frames} frames</em>
            </span>
            <input
              type="range"
              min={1}
              max={10}
              step={1}
              value={settings.fire_every_n_frames}
              onChange={(e) => onUpdate({ fire_every_n_frames: Number(e.target.value) })}
            />
          </label>

          <div className="toggle-row">
            <span>Image size ({settings.imgsz}px)</span>
            <button
              className="button secondary"
              style={{ height: 26, fontSize: 10, padding: '0 10px' }}
              onClick={() => onUpdate({ imgsz: settings.imgsz === 640 ? 480 : 640 })}
            >
              {settings.imgsz === 640 ? 'Switch 480' : 'Switch 640'}
            </button>
          </div>

          <Toggle
            label="Demo mode (~1s)"
            on={settings.demo_mode}
            set={(v) => onUpdate({ demo_mode: v })}
          />
          <Toggle
            label="Debug overlay"
            on={settings.debug_overlay}
            set={(v) => onUpdate({ debug_overlay: v })}
          />
          <Button variant="secondary" onClick={onReset}>
            Reset to defaults
          </Button>
        </div>
      )}
    </aside>
  )
}

function Live({
  state,
  settings,
  incidents,
  alert,
  onStart,
  onStop,
  onSwitchSource,
  onStateUpdate,
  onTestAlert,
  onResetIncidents,
  onUpdateSettings,
  onResetSettings,
  onSelectIncident,
  setScreen,
}: {
  state: SystemState | null
  settings: SettingsData | null
  incidents: Incident[]
  alert: AlertState
  onStart: () => void
  onStop: () => void
  onSwitchSource: (src: 'webcam' | 'video') => void
  onStateUpdate: (st: SystemState) => void
  onTestAlert: () => void
  onResetIncidents: () => void
  onUpdateSettings: (patch: Partial<SettingsData>) => void
  onResetSettings: () => void
  onSelectIncident: (inc: Incident) => void
  setScreen: (s: Screen) => void
}) {
  const running = Boolean(state?.running)
  const latestInc = incidents[0]

  return (
    <div className="page">
      {alert === 'fire' && (
        <div className="fire-banner">
          <span>
            <Icon name="flame" />
          </span>
          <div>
            <strong>Fire / Smoke detected · {state?.zone_name ?? 'Factory Floor'}</strong>
            <small>Visual confirmation active · Check live feed immediately</small>
          </div>
          {latestInc && (
            <Button variant="danger" onClick={() => onSelectIncident(latestInc)}>
              Inspect incident
            </Button>
          )}
        </div>
      )}
      {alert === 'ppe' && (
        <div className="ppe-banner">
          <Icon name="helmet" />
          <div>
            <strong>PPE attention needed</strong>
            <small>Worker without required helmet or vest detected</small>
          </div>
          {latestInc && (
            <Button variant="secondary" onClick={() => onSelectIncident(latestInc)}>
              Review
            </Button>
          )}
        </div>
      )}

      <Header
        title="Live Monitor"
        eyebrow="REAL-TIME OPERATIONS"
        actions={
          <>
            <div className="state-picker">
              <span>Source</span>
              {(['webcam', 'video'] as const).map((s) => (
                <button
                  key={s}
                  className={(state?.source ?? 'webcam') === s ? 'active' : ''}
                  onClick={() => onSwitchSource(s)}
                >
                  {s}
                </button>
              ))}
            </div>
            {running ? (
              <Button variant="danger" onClick={onStop}>
                Stop Feed
              </Button>
            ) : (
              <Button icon="monitor" onClick={onStart}>
                Start Feed
              </Button>
            )}
            <Button variant="secondary" onClick={onTestAlert}>
              Test alert
            </Button>
            <Button variant="ghost" onClick={onResetIncidents}>
              Reset
            </Button>
          </>
        }
      />

      <div className="kpis">
        <Kpi
          label="Workers in view"
          value={String(state?.workers_in_view ?? 0)}
          note={`${state?.total_workers_seen ?? 0} unique tracked`}
          icon="users"
        />
        <Kpi
          label="PPE compliance"
          value={`${Math.round(state?.compliance_pct ?? 100)}%`}
          note={settings?.demo_mode ? 'Demo mode (1s)' : `Standard (${settings?.persistence_seconds ?? 2}s)`}
          icon="helmet"
          tone="success"
        />
        <Kpi
          label="Open incidents"
          value={String(state?.open_incidents ?? 0)}
          note={(state?.open_incidents ?? 0) > 0 ? 'Needs review' : 'All resolved'}
          icon="alert"
          tone={(state?.open_incidents ?? 0) > 0 ? 'warning' : 'success'}
        />
        <Kpi
          label="Incidents today"
          value={String(state?.incidents_today ?? 0)}
          note={
            Object.entries(state?.by_type ?? {})
              .map(([k, v]) => `${k}: ${v}`)
              .join(' · ') || 'No alerts logged'
          }
          icon="chart"
        />
      </div>

      <div className="live-grid">
        <div>
          <CameraView
            state={state}
            onStart={onStart}
            onSwitchVideo={() => onSwitchSource('video')}
            onStateUpdate={onStateUpdate}
          />
          <div className="cam-strip">
            <button
              className={(state?.source ?? 'webcam') === 'webcam' ? 'active' : ''}
              onClick={() => onSwitchSource('webcam')}
            >
              <img src={factoryFloor} alt="Webcam source" />
              <span>
                <i className={running && state?.source === 'webcam' ? 'online' : 'offline'} />
                Webcam (Index {state?.webcam_index ?? 0})
              </span>
            </button>
            <button
              className={state?.source === 'video' ? 'active' : ''}
              onClick={() => onSwitchSource('video')}
            >
              <img src={factoryFloor} alt="Video source" />
              <span>
                <i className={running && state?.source === 'video' ? 'online' : 'offline'} />
                Video Fallback
              </span>
            </button>
          </div>
        </div>

        <div className="right">
          <Latest incident={latestInc} onSelect={onSelectIncident} />
          <Feed
            incidents={incidents}
            onViewAll={() => setScreen('incidents')}
            onSelect={onSelectIncident}
          />
        </div>
      </div>

      <Drawer settings={settings} onUpdate={onUpdateSettings} onReset={onResetSettings} />
    </div>
  )
}

function Incidents({
  incidents,
  countsByStatus,
  onSelect,
  onTestAlert,
  onReset,
}: {
  incidents: Incident[]
  countsByStatus: Record<string, number>
  onSelect: (inc: Incident) => void
  onTestAlert: () => void
  onReset: () => void
}) {
  const [statusTab, setStatusTab] = useState<string>('All')
  const [typeFilter, setTypeFilter] = useState<string>('All')
  const [search, setSearch] = useState<string>('')

  const filtered = incidents.filter((x) => {
    if (statusTab !== 'All' && x.status !== statusTab) return false
    if (typeFilter !== 'All' && x.type !== typeFilter) return false
    if (search.trim()) {
      const q = search.toLowerCase()
      const hay = `${x.id} ${x.type} ${x.camera_id} ${x.zone}`.toLowerCase()
      if (!hay.includes(q)) return false
    }
    return true
  })

  return (
    <div className="page">
      <Header
        title="Incidents"
        eyebrow="SAFETY RECORD"
        actions={
          <>
            <Button variant="secondary" icon="download" onClick={() => api.downloadCsv()}>
              Export CSV
            </Button>
            <Button icon="plus" onClick={onTestAlert}>
              Test alert
            </Button>
            <Button variant="ghost" onClick={onReset}>
              Reset incidents
            </Button>
          </>
        }
      />
      <div className="tabs">
        {['All', 'Open', 'Acknowledged', 'Resolved'].map((tab) => (
          <button
            key={tab}
            className={statusTab === tab ? 'active' : ''}
            onClick={() => setStatusTab(tab)}
          >
            {tab} {tab === 'All' ? incidents.length : countsByStatus[tab] ?? 0}
          </button>
        ))}
      </div>
      <div className="filters">
        <div>
          <Icon name="search" size={15} />
          <input
            placeholder="Search ID, type, camera or zone"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        {['All', 'NO_HELMET', 'NO_VEST', 'FIRE', 'SMOKE'].map((t) => (
          <button
            key={t}
            className={`select ${typeFilter === t ? 'active' : ''}`}
            style={{
              borderColor: typeFilter === t ? 'var(--orange)' : undefined,
              color: typeFilter === t ? '#ff9955' : undefined,
            }}
            onClick={() => setTypeFilter(t)}
          >
            <strong>{t === 'All' ? 'All types' : t}</strong>
          </button>
        ))}
      </div>
      <Card className="table">
        <div className="tr th">
          <span>Incident</span>
          <span>Type</span>
          <span>Camera / zone</span>
          <span>Confidence</span>
          <span>Timestamp</span>
          <span>Status</span>
        </div>
        {filtered.length === 0 ? (
          <div className="empty">
            <Icon name="check" />
            <b>No matching incidents</b>
            <small>Adjust filters or run live detection to log incidents.</small>
          </div>
        ) : (
          filtered.map((x) => {
            const tone = incidentTone(x.type)
            return (
              <button className="tr" key={x.id} onClick={() => onSelect(x)}>
                <span className="thumb">
                  <img src={x.snapshot_url || factoryFloor} alt={`Incident ${x.id}`} />
                  <small>#{x.id}</small>
                </span>
                <span className="type">
                  <i className={tone} />
                  <span>
                    <strong>{incidentLabel(x.type)}</strong>
                    <small>{x.type}</small>
                  </span>
                </span>
                <span>
                  <strong>{x.camera_id}</strong>
                  <small>{x.zone}</small>
                </span>
                <strong>{Math.round(x.confidence * 100)}%</strong>
                <span>
                  <strong>{relativeTime(x.timestamp)}</strong>
                  <small>{x.timestamp}</small>
                </span>
                <Badge tone={x.status === 'Resolved' ? 'success' : tone}>{x.status}</Badge>
              </button>
            )
          })
        )}
        <footer>
          Showing {filtered.length} of {incidents.length} incidents
        </footer>
      </Card>
    </div>
  )
}

function Detail({
  incident,
  related,
  onBack,
  onAck,
  onResolve,
  onFalseAlarm,
  onSaveNote,
  onSelect,
}: {
  incident: Incident
  related: Incident[]
  onBack: () => void
  onAck: (id: number) => void
  onResolve: (id: number) => void
  onFalseAlarm: (id: number) => void
  onSaveNote: (id: number, assignedTo: string, notes: string) => void
  onSelect: (inc: Incident) => void
}) {
  const [assignee, setAssignee] = useState(incident.assigned_to || 'Safety Officer')
  const [notes, setNotes] = useState(incident.notes || '')

  useEffect(() => {
    setAssignee(incident.assigned_to || 'Safety Officer')
    setNotes(incident.notes || '')
  }, [incident])

  const tone = incidentTone(incident.type)
  const isAck = incident.status === 'Acknowledged' || incident.status === 'Resolved'
  const isResolved = incident.status === 'Resolved' || incident.status === 'False Alarm'

  return (
    <div className="page">
      <button className="back" onClick={onBack}>
        ← Back to incidents
      </button>
      <Header
        title={incidentLabel(incident.type)}
        eyebrow={`INCIDENT #${incident.id}`}
        actions={
          <>
            <Badge tone={isResolved ? 'success' : isAck ? 'info' : tone}>{incident.status}</Badge>
            <Button variant="secondary" onClick={() => onAck(incident.id)}>
              {isAck ? 'Acknowledged' : 'Acknowledge'}
            </Button>
            <Button onClick={() => onResolve(incident.id)}>
              {isResolved ? 'Resolved' : 'Resolve incident'}
            </Button>
          </>
        }
      />
      <div className="detail-grid">
        <div>
          <Card className="large-shot">
            <header>
              CAPTURED {incident.timestamp} <span>{incident.camera_id} · {incident.zone}</span>
            </header>
            <div>
              <img src={incident.snapshot_url || factoryFloor} alt="Incident snapshot" />
            </div>
            <footer>
              <span>■ AI annotated snapshot</span>
              {incident.snapshot_url && (
                <a
                  href={incident.snapshot_url}
                  download={`incident_${incident.id}.jpg`}
                  style={{ color: '#ff9550', textDecoration: 'none' }}
                >
                  Download image
                </a>
              )}
            </footer>
          </Card>
          <Card className="timeline">
            <strong>Incident timeline</strong>
            <div>
              {[
                ['Detected', incident.timestamp, 'warning'],
                ['Logged to SQLite', incident.timestamp, 'success'],
                [
                  isAck ? `Acknowledged (${assignee})` : 'Awaiting acknowledgement',
                  incident.acknowledged_at || 'Pending',
                  isAck ? 'success' : '',
                ],
                [
                  incident.status === 'False Alarm' ? 'Marked false alarm' : 'Resolved',
                  incident.resolved_at || 'Pending',
                  isResolved ? 'success' : '',
                ],
              ].map((x, i) => (
                <span className={x[2]} key={i}>
                  <i>
                    <Icon name={x[2] === 'success' ? 'check' : 'clock'} size={12} />
                  </i>
                  <b>{x[0]}</b>
                  <small>{x[1]}</small>
                </span>
              ))}
            </div>
          </Card>
        </div>
        <div className="detail-side">
          <Card>
            <strong>Incident details</strong>
            <div className="detail-list">
              {[
                ['Detection', incident.type],
                ['Confidence', `${Math.round(incident.confidence * 100)}%`],
                ['Camera', incident.camera_id],
                ['Zone', incident.zone],
                ['Detected at', incident.timestamp],
                ['Duration', `${incident.duration_seconds.toFixed(1)}s`],
                ['Status', incident.status],
              ].map((x) => (
                <div key={x[0]}>
                  <span>{x[0]}</span>
                  <b>{x[1]}</b>
                </div>
              ))}
            </div>
          </Card>
          <Card>
            <strong>Response</strong>
            <label>
              Assign to
              <input value={assignee} onChange={(e) => setAssignee(e.target.value)} />
            </label>
            <label>
              Add note
              <textarea
                placeholder="Add context for your safety team…"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
              />
            </label>
            <Button onClick={() => onSaveNote(incident.id, assignee, notes)}>Save note</Button>
            <button className="false" onClick={() => onFalseAlarm(incident.id)}>
              Mark as false alarm
              <small>Updates status &amp; audit log</small>
            </button>
          </Card>
          <Card>
            <div className="card-head">
              <strong>Recent incidents</strong>
              <small>Latest logged</small>
            </div>
            {related.slice(0, 3).map((x) => (
              <button className="related" key={x.id} onClick={() => onSelect(x)}>
                <span>
                  <b>
                    #{x.id} {x.type}
                  </b>
                  <small>
                    {x.camera_id} · {relativeTime(x.timestamp)}
                  </small>
                </span>
                ›
              </button>
            ))}
          </Card>
        </div>
      </div>
    </div>
  )
}

function Analytics({
  analytics,
  state,
}: {
  analytics: AnalyticsSummary | null
  state: SystemState | null
}) {
  const total = analytics?.total ?? 0
  const byType = analytics?.by_type ?? {}
  const maxType = Math.max(1, ...Object.values(byType))
  const byHour = analytics?.by_hour ?? {}
  const maxHour = Math.max(1, ...Object.values(byHour))
  const byZone = analytics?.by_zone ?? {}

  return (
    <div className="page">
      <Header
        title="Analytics"
        eyebrow="COMPLIANCE INTELLIGENCE"
        actions={
          <Button icon="download" onClick={() => api.downloadCsv()}>
            Export CSV report
          </Button>
        }
      />
      <div className="kpis">
        <Kpi
          label="Live compliance"
          value={`${Math.round(state?.compliance_pct ?? 100)}%`}
          note={`${state?.workers_in_view ?? 0} workers in view`}
          icon="check"
          tone="success"
        />
        <Kpi
          label="Total incidents"
          value={String(total)}
          note={`${analytics?.by_status?.Open ?? 0} open`}
          icon="alert"
        />
        <Kpi
          label="Resolved / Ack"
          value={String(
            (analytics?.by_status?.Resolved ?? 0) + (analytics?.by_status?.Acknowledged ?? 0)
          )}
          note="Tracked in SQLite"
          icon="clock"
          tone="success"
        />
        <Kpi
          label="Compute device"
          value={(state?.device ?? 'MPS').toUpperCase()}
          note={`${state?.fps?.toFixed(1) ?? '0.0'} FPS`}
          icon="zones"
        />
      </div>
      <div className="analytics">
        <Card className="line-card">
          <div className="card-head">
            <div>
              <strong>Incidents by hour (24h)</strong>
              <small>Aggregated from local SQLite incident log</small>
            </div>
            <Badge tone="info">Live DB</Badge>
          </div>
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(12, 1fr)',
              gap: 8,
              alignItems: 'end',
              height: 200,
              marginTop: 20,
            }}
          >
            {Object.entries(byHour).map(([hr, cnt]) => {
              const pct = Math.max(6, Math.round((cnt / maxHour) * 100))
              return (
                <div
                  key={hr}
                  title={`${hr}:00 — ${cnt} incident(s)`}
                  style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4 }}
                >
                  <div
                    style={{
                      width: '100%',
                      height: `${pct * 1.4}px`,
                      background: cnt > 0 ? 'var(--orange)' : '#1d2832',
                      borderRadius: 4,
                    }}
                  />
                  <small style={{ fontSize: 8, color: 'var(--muted)' }}>{hr}</small>
                </div>
              )
            })}
          </div>
        </Card>
        <Card className="bars">
          <strong>Incidents by type</strong>
          {['NO_HELMET', 'NO_VEST', 'SMOKE', 'FIRE'].map((t) => {
            const cnt = byType[t] ?? 0
            return (
              <div key={t}>
                <span>{t}</span>
                <i>
                  <b style={{ width: `${Math.round((cnt / maxType) * 100)}%` }} />
                </i>
                <strong>{cnt}</strong>
              </div>
            )
          })}
        </Card>
      </div>
      <div className="analytics-bottom">
        <Card>
          <strong>Hourly activity heatmap</strong>
          <div className="heatmap">
            {Object.entries(byHour).map(([hr, cnt]) => {
              const lvl = cnt === 0 ? 0 : cnt === 1 ? 1 : cnt <= 3 ? 2 : cnt <= 5 ? 3 : 4
              return <i key={hr} className={`h${lvl}`} title={`${hr}:00 (${cnt})`} />
            })}
          </div>
        </Card>
        <Card>
          <strong>Incidents by zone</strong>
          {Object.keys(byZone).length === 0 ? (
            <div style={{ marginTop: 14, color: '#8d9aa7', fontSize: 10 }}>No zone data yet.</div>
          ) : (
            Object.entries(byZone).map(([z, cnt], i) => (
              <div className="rank" key={z}>
                <span>{i + 1}</span>
                <b>{z}</b>
                <span>{cnt}</span>
              </div>
            ))
          )}
        </Card>
      </div>
    </div>
  )
}

function Cameras({
  state,
  onStart,
  onStop,
  onSwitchSource,
}: {
  state: SystemState | null
  onStart: () => void
  onStop: () => void
  onSwitchSource: (src: 'webcam' | 'video') => void
}) {
  const running = Boolean(state?.running)
  const camLive = running && state?.source === 'webcam' && !state?.camera_error
  const vidLive = running && state?.source === 'video' && !state?.camera_error

  return (
    <div className="page">
      <Header
        title="Cameras & Sources"
        eyebrow="VIDEO SOURCES"
        actions={
          running ? (
            <Button variant="danger" onClick={onStop}>
              Stop Stream
            </Button>
          ) : (
            <Button icon="monitor" onClick={onStart}>
              Start Stream
            </Button>
          )
        }
      />
      <p className="summary">
        <i className={running && !state?.camera_error ? 'online' : 'offline'} /> Active source:{' '}
        <b>{state?.source?.toUpperCase() ?? 'WEBCAM'}</b> · Device:{' '}
        <b>{state?.device?.toUpperCase() ?? 'MPS'}</b>
      </p>
      <div className="camera-grid">
        <Card className="camera-card">
          <div className="camera-image">
            <img src={camLive ? '/api/stream' : factoryFloor} alt="Primary webcam" />
            {camLive ? (
              <Badge tone="success">● Live</Badge>
            ) : (
              <div>
                <Icon name="camera" />
                <strong>{state?.camera_error ? 'Permission denied / unavailable' : 'Standby'}</strong>
                <small>Webcam index {state?.webcam_index ?? 0}</small>
              </div>
            )}
          </div>
          <header>
            <span>
              <strong>Primary Webcam (Index {state?.webcam_index ?? 0})</strong>
              <small>{state?.zone_name ?? 'Assembly Floor'}</small>
            </span>
            <Button variant="secondary" onClick={() => onSwitchSource('webcam')}>
              Use Webcam
            </Button>
          </header>
          <footer>
            <span>
              FPS<b>{camLive ? state?.fps.toFixed(1) : '—'}</b>
            </span>
            <span>
              Health<b>{camLive ? 'Good' : state?.camera_error ? 'Error' : 'Idle'}</b>
            </span>
            <span>
              Device<b>{state?.device?.toUpperCase() ?? 'MPS'}</b>
            </span>
          </footer>
        </Card>

        <Card className="camera-card">
          <div className="camera-image">
            <img src={vidLive ? '/api/stream' : factoryFloor} alt="Video file fallback" />
            {vidLive ? (
              <Badge tone="success">● Looping</Badge>
            ) : (
              <div>
                <Icon name="camera" />
                <strong>Fallback Video Source</strong>
                <small>{state?.video_path ?? 'data/sample_factory.mp4'}</small>
              </div>
            )}
          </div>
          <header>
            <span>
              <strong>Video File Fallback</strong>
              <small>{state?.video_path ?? 'data/sample_factory.mp4'}</small>
            </span>
            <Button variant="secondary" onClick={() => onSwitchSource('video')}>
              Use Video
            </Button>
          </header>
          <footer>
            <span>
              FPS<b>{vidLive ? state?.fps.toFixed(1) : '—'}</b>
            </span>
            <span>
              Health<b>{vidLive ? 'Looping' : 'Ready'}</b>
            </span>
            <span>
              Device<b>{state?.device?.toUpperCase() ?? 'MPS'}</b>
            </span>
          </footer>
        </Card>
      </div>
    </div>
  )
}

function Zones({
  settings,
  onUpdate,
}: {
  settings: SettingsData | null
  onUpdate: (patch: Partial<SettingsData>) => void
}) {
  const [zoneName, setZoneName] = useState(settings?.zone_name ?? 'Assembly Floor')
  useEffect(() => {
    if (settings?.zone_name) setZoneName(settings.zone_name)
  }, [settings?.zone_name])

  return (
    <div className="page">
      <Header
        title="Zones & Rules"
        eyebrow="DETECTION POLICY"
        actions={
          <Button onClick={() => onUpdate({ zone_name: zoneName })}>Save zone name</Button>
        }
      />
      <div className="zone-grid">
        <Card className="zone-canvas">
          <header>
            <Badge tone="info">Active Rule Policy</Badge>
          </header>
          <div>
            <img src={factoryFloor} alt="Zone preview" />
            <svg viewBox="0 0 1000 560">
              <polygon points="95,360 380,235 670,280 890,480 215,520" />
            </svg>
            <span>{zoneName.toUpperCase()}</span>
          </div>
          <footer>PPE spatial association checks head (helmet) and torso (vest) regions per worker.</footer>
        </Card>
        <div className="zone-side">
          <Card>
            <strong>Zone details</strong>
            <label>
              Zone name
              <input value={zoneName} onChange={(e) => setZoneName(e.target.value)} />
            </label>
            <small>Required PPE</small>
            <Toggle
              label="Safety helmet"
              on={settings?.require_helmet ?? true}
              set={(v) => onUpdate({ require_helmet: v })}
            />
            <Toggle
              label="Safety vest"
              on={settings?.require_vest ?? true}
              set={(v) => onUpdate({ require_vest: v })}
            />
          </Card>
          <Card>
            <strong>Detection rules</strong>
            <Toggle
              label="Fire & smoke monitoring"
              on={settings?.fire_monitoring ?? true}
              set={(v) => onUpdate({ fire_monitoring: v })}
            />
            <p className="rule">
              Persistence window: {settings?.active_persistence_seconds?.toFixed(1) ?? '2.0'}s before
              logging an incident.
            </p>
          </Card>
        </div>
      </div>
    </div>
  )
}

function Alerts({
  settings,
  onUpdate,
  onTestAlert,
}: {
  settings: SettingsData | null
  onUpdate: (patch: Partial<SettingsData>) => void
  onTestAlert: () => void
}) {
  const tgConfigured = Boolean(settings?.telegram_configured)
  const tgEnabled = Boolean(settings?.telegram_enabled)

  return (
    <div className="page">
      <Header title="Alert settings" eyebrow="NOTIFICATION ROUTING" />
      <div className="settings-grid">
        <div>
          <Card>
            <strong>Alert channels</strong>
            <small>Configured via .env (TELEGRAM_BOT_TOKEN &amp; TELEGRAM_CHAT_ID).</small>
            <div className="channel">
              <i>T</i>
              <span>
                <b>Telegram Bot</b>
                <small>
                  {tgConfigured
                    ? 'Credentials detected in .env'
                    : 'Not configured — add tokens to .env'}
                </small>
              </span>
              <Badge tone={tgEnabled ? 'success' : 'neutral'}>
                {tgEnabled ? 'Active' : tgConfigured ? 'Disabled' : 'Unconfigured'}
              </Badge>
              <Button
                variant="ghost"
                onClick={() => onUpdate({ telegram_enabled: !tgEnabled })}
              >
                {tgEnabled ? 'Disable' : 'Enable'}
              </Button>
            </div>
            {settings?.telegram_last_error && (
              <p className="rule" style={{ marginTop: 10 }}>
                {settings.telegram_last_error}
              </p>
            )}
          </Card>
        </div>
        <div>
          <Card>
            <strong>Test your setup</strong>
            <small>Creates a test incident snapshot and triggers Telegram if enabled.</small>
            <div style={{ marginTop: 14 }}>
              <Button variant="primary" onClick={onTestAlert}>
                Send test alert
              </Button>
            </div>
          </Card>
        </div>
      </div>
    </div>
  )
}

function Settings({
  settings,
  state,
  onUpdate,
  onReconnect,
}: {
  settings: SettingsData | null
  state: SystemState | null
  onUpdate: (patch: Partial<SettingsData>) => void
  onReconnect: () => void
}) {
  const [siteName, setSiteName] = useState(settings?.site_name ?? 'Plant 1 — Main Floor')
  const [edgeUrl, setEdgeUrl] = useState(getApiBase())
  useEffect(() => {
    if (settings?.site_name) setSiteName(settings.site_name)
  }, [settings?.site_name])

  return (
    <div className="page">
      <Header title="Settings" eyebrow="WORKSPACE" />
      <div className="settings-grid">
        <Card>
          <strong>Plant &amp; Edge Server</strong>
          <label>
            Site name
            <input value={siteName} onChange={(e) => setSiteName(e.target.value)} />
          </label>
          <div style={{ marginTop: 12, marginBottom: 16 }}>
            <Button onClick={() => onUpdate({ site_name: siteName })}>Save site name</Button>
          </div>
          <label>
            Edge AI Backend URL (optional — e.g. http://localhost:8000 or tunnel URL)
            <input
              placeholder="Leave blank for same-origin or standalone browser demo"
              value={edgeUrl}
              onChange={(e) => setEdgeUrl(e.target.value)}
            />
          </label>
          <div style={{ marginTop: 12, display: 'flex', gap: 8 }}>
            <Button
              variant="secondary"
              onClick={() => {
                setApiBase(edgeUrl)
                onReconnect()
              }}
            >
              Connect Edge Server
            </Button>
            <Button
              variant="ghost"
              onClick={() => {
                setEdgeUrl('')
                setApiBase('')
                onReconnect()
              }}
            >
              Use Standalone
            </Button>
          </div>
        </Card>
        <Card>
          <strong>Edge AI device</strong>
          <div className="edge">
            <i className={state?.backend_connected ? 'online' : 'offline'} />
            <span>
              <b>SafeSight Local Runtime</b>
              <small>
                {state?.backend_connected
                  ? `Connected · Device: ${state?.device?.toUpperCase() ?? 'MPS'}`
                  : 'Standalone Browser Demo (Edge server not connected)'}
              </small>
            </span>
            <Badge tone={state?.backend_connected ? 'success' : 'warning'}>
              {state?.backend_connected ? 'Connected' : 'Browser Mode'}
            </Badge>
          </div>
          <div className="detail-list">
            <div>
              <span>PPE Model</span>
              <b>Hansung-Cho/yolov8-ppe-detection</b>
            </div>
            <div>
              <span>Fire/Smoke Model</span>
              <b>rabahdev/fire-smoke-yolov8n</b>
            </div>
            <div>
              <span>Uptime</span>
              <b>{state?.uptime_seconds ?? 0}s</b>
            </div>
          </div>
        </Card>
      </div>
    </div>
  )
}

function System() {
  const [a, setA] = useState(true)
  const [b, setB] = useState(false)
  return (
    <div className="page system">
      <Header title="Design system" eyebrow="SAFESIGHT UI" actions={<Badge tone="info">v1.0</Badge>} />
      <p>
        Built for high-attention industrial environments: calm by default, unmistakable in an
        emergency, and readable from across a control room.
      </p>
      <Card>
        <strong>Colour tokens</strong>
        <div className="swatches">
          {[
            ['Safety orange', 'Primary', '#F97316'],
            ['All clear', 'Success', '#22C55E'],
            ['PPE warning', 'Warning', '#F5B942'],
            ['Critical', 'Danger', '#EF4444'],
            ['Control room', 'Canvas', '#080D12'],
            ['Panel', 'Surface', '#111820'],
          ].map((x) => (
            <div key={x[0]}>
              <i style={{ background: x[2] }} />
              <b>{x[0]}</b>
              <small>{x[1]}</small>
              <code>{x[2]}</code>
            </div>
          ))}
        </div>
      </Card>
      <div className="system-grid">
        <Card>
          <strong>Buttons &amp; badges</strong>
          <div className="components">
            <Button>Primary action</Button>
            <Button variant="secondary">Secondary</Button>
            <Button variant="danger">Critical</Button>
          </div>
          <div className="components">
            <Badge tone="success" icon="check">
              All clear
            </Badge>
            <Badge tone="warning" icon="helmet">
              PPE warning
            </Badge>
            <Badge tone="critical" icon="flame">
              Critical
            </Badge>
          </div>
        </Card>
        <Card>
          <strong>Controls</strong>
          <Toggle label="Fire monitoring" on={a} set={setA} />
          <Toggle label="Debug overlay" on={b} set={setB} />
        </Card>
      </div>
    </div>
  )
}

function Mobile({
  incident,
  onAck,
  setScreen,
}: {
  incident: Incident | undefined
  onAck: (id: number) => void
  setScreen: (s: Screen) => void
}) {
  return (
    <div className="mobile-stage">
      <button className="back desktop" onClick={() => setScreen('live')}>
        ← Back to dashboard
      </button>
      <div className="phone">
        <div className="phone-status">
          <b>{new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</b>
          <span>● ● ● 5G</span>
        </div>
        <header>
          <div className="brand-mark">
            <i />
            <i />
            <i />
          </div>
          <strong>SafeSight</strong>
          <i className="online" />
        </header>
        <section>
          <Badge tone={incident && incidentTone(incident.type) === 'critical' ? 'critical' : 'warning'} icon="flame">
            {incident ? incident.type : 'ALL CLEAR'}
          </Badge>
          <div>{incident ? incidentLabel(incident.type) : 'No active alerts'}</div>
          <small>{incident ? relativeTime(incident.timestamp) : 'Monitoring cleanly'}</small>
        </section>
        <div className="mobile-shot">
          <img src={incident?.snapshot_url || factoryFloor} alt="Mobile alert snapshot" />
        </div>
        <div className="mobile-location">
          <span>
            <Icon name="camera" />
            <i>
              <small>CAMERA</small>
              <b>{incident?.camera_id ?? 'cam-01'}</b>
            </i>
          </span>
          <span>
            <Icon name="zones" />
            <i>
              <small>ZONE</small>
              <b>{incident?.zone ?? 'Assembly Floor'}</b>
            </i>
          </span>
        </div>
        <p className="mobile-note">
          <Icon name="alert" />
          {incident
            ? `Confidence ${Math.round(incident.confidence * 100)}% · Status: ${incident.status}`
            : 'All monitored zones are currently compliant.'}
        </p>
        <div className="mobile-actions">
          {incident && (
            <Button variant="danger" icon="check" onClick={() => onAck(incident.id)}>
              Acknowledge alert
            </Button>
          )}
          <Button variant="secondary" icon="monitor" onClick={() => setScreen('live')}>
            Return to Live Monitor
          </Button>
        </div>
      </div>
    </div>
  )
}

export default function App() {
  const [screen, setScreen] = useState<Screen>('live')
  const [state, setState] = useState<SystemState | null>(null)
  const [settings, setSettings] = useState<SettingsData | null>(null)
  const [incidents, setIncidents] = useState<Incident[]>([])
  const [countsByStatus, setCountsByStatus] = useState<Record<string, number>>({})
  const [analytics, setAnalytics] = useState<AnalyticsSummary | null>(null)
  const [selectedIncident, setSelectedIncident] = useState<Incident | null>(null)
  const [previewAlert, setPreviewAlert] = useState<AlertState | null>(null)

  const refreshAll = useCallback(async () => {
    try {
      const [st, incRes] = await Promise.all([api.getState(), api.listIncidents({ limit: 100 })])
      setState(st)
      setIncidents(incRes.incidents)
      setCountsByStatus(incRes.counts_by_status)
    } catch {
      // Backend still booting or unreachable
    }
  }, [])

  const loadSettings = useCallback(async () => {
    try {
      setSettings(await api.getSettings())
    } catch {
      // Ignore
    }
  }, [])

  useEffect(() => {
    refreshAll()
    loadSettings()
    const timer = setInterval(refreshAll, 1500)
    return () => clearInterval(timer)
  }, [refreshAll, loadSettings])

  useEffect(() => {
    if (screen === 'analytics') {
      api.getAnalytics().then(setAnalytics).catch(() => {})
    }
  }, [screen, incidents.length])

  const activeAlert: AlertState = state?.running
    ? state.status
    : previewAlert ?? state?.status ?? 'clear'

  const handleStart = async () => {
    setPreviewAlert(null)
    const st = await api.startStream({
      source: state?.source ?? 'webcam',
      webcam_index: state?.webcam_index ?? 0,
      video_path: state?.video_path,
    })
    setState(st)
  }

  const handleStop = async () => {
    setState(await api.stopStream())
  }

  const handleSwitchSource = async (src: 'webcam' | 'video') => {
    const st = await api.startStream({
      source: src,
      webcam_index: state?.webcam_index ?? 0,
      video_path: state?.video_path,
    })
    setState(st)
  }

  const handleUpdateSettings = async (patch: Partial<SettingsData>) => {
    setSettings(await api.updateSettings(patch))
  }

  const handleResetSettings = async () => {
    setSettings(await api.resetSettings())
  }

  const handleTestAlert = async () => {
    const inc = await api.testIncident()
    await refreshAll()
    setSelectedIncident(inc)
  }

  const handleResetIncidents = async () => {
    await api.resetIncidents()
    setSelectedIncident(null)
    setPreviewAlert(null)
    await refreshAll()
  }

  const handleSelectIncident = (inc: Incident) => {
    setSelectedIncident(inc)
    setScreen('detail')
  }

  const handleAck = async (id: number) => {
    const updated = await api.acknowledgeIncident(id)
    setSelectedIncident(updated)
    await refreshAll()
  }

  const handleResolve = async (id: number) => {
    const updated = await api.resolveIncident(id)
    setSelectedIncident(updated)
    await refreshAll()
  }

  const handleFalseAlarm = async (id: number) => {
    const updated = await api.falseAlarmIncident(id)
    setSelectedIncident(updated)
    await refreshAll()
  }

  const handleSaveNote = async (id: number, assignedTo: string, noteText: string) => {
    const updated = await api.saveIncidentNote(id, { assigned_to: assignedTo, notes: noteText })
    setSelectedIncident(updated)
    await refreshAll()
  }

  if (screen === 'mobile') {
    return (
      <Mobile
        incident={selectedIncident ?? incidents[0]}
        onAck={handleAck}
        setScreen={setScreen}
      />
    )
  }

  const detailInc =
    selectedIncident && incidents.find((i) => i.id === selectedIncident.id)
      ? incidents.find((i) => i.id === selectedIncident.id)!
      : selectedIncident ?? incidents[0]

  const view =
    screen === 'live' ? (
      <Live
        state={state}
        settings={settings}
        incidents={incidents}
        alert={activeAlert}
        onStart={handleStart}
        onStop={handleStop}
        onSwitchSource={handleSwitchSource}
        onStateUpdate={setState}
        onTestAlert={handleTestAlert}
        onResetIncidents={handleResetIncidents}
        onUpdateSettings={handleUpdateSettings}
        onResetSettings={handleResetSettings}
        onSelectIncident={handleSelectIncident}
        setScreen={setScreen}
      />
    ) : screen === 'incidents' ? (
      <Incidents
        incidents={incidents}
        countsByStatus={countsByStatus}
        onSelect={handleSelectIncident}
        onTestAlert={handleTestAlert}
        onReset={handleResetIncidents}
      />
    ) : screen === 'detail' && detailInc ? (
      <Detail
        incident={detailInc}
        related={incidents.filter((i) => i.id !== detailInc.id)}
        onBack={() => setScreen('incidents')}
        onAck={handleAck}
        onResolve={handleResolve}
        onFalseAlarm={handleFalseAlarm}
        onSaveNote={handleSaveNote}
        onSelect={handleSelectIncident}
      />
    ) : screen === 'analytics' ? (
      <Analytics analytics={analytics} state={state} />
    ) : screen === 'cameras' ? (
      <Cameras
        state={state}
        onStart={handleStart}
        onStop={handleStop}
        onSwitchSource={handleSwitchSource}
      />
    ) : screen === 'zones' ? (
      <Zones settings={settings} onUpdate={handleUpdateSettings} />
    ) : screen === 'alerts' ? (
      <Alerts
        settings={settings}
        onUpdate={handleUpdateSettings}
        onTestAlert={handleTestAlert}
      />
    ) : screen === 'system' ? (
      <System />
    ) : (
      <Settings
        settings={settings}
        state={state}
        onUpdate={handleUpdateSettings}
        onReconnect={() => {
          refreshAll()
          loadSettings()
        }}
      />
    )

  return (
    <div className="app">
      <Sidebar
        screen={screen}
        setScreen={setScreen}
        openCount={state?.open_incidents ?? 0}
        device={state?.device ?? 'mps'}
      />
      <div className="workspace">
        <Topbar
          alert={activeAlert}
          siteName={state?.site_name ?? 'Plant 1 — Main Floor'}
          cycle={() => {
            if (!state?.running) {
              setPreviewAlert(
                activeAlert === 'clear' ? 'ppe' : activeAlert === 'ppe' ? 'fire' : 'clear'
              )
            }
          }}
        />
        <main>{view}</main>
      </div>
    </div>
  )
}

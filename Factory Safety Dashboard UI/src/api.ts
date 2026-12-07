export interface SystemState {
  running: boolean;
  source: 'webcam' | 'video';
  webcam_index: number;
  video_path: string;
  device: string;
  status: 'clear' | 'ppe' | 'fire';
  fps: number;
  ppe_ms: number;
  fire_ms: number;
  fire_cached: boolean;
  workers_in_view: number;
  total_workers_seen: number;
  compliance_pct: number;
  camera_error: string | null;
  open_incidents: number;
  incidents_today: number;
  by_type: Record<string, number>;
  by_status: Record<string, number>;
  site_name: string;
  zone_name: string;
  uptime_seconds: number;
  backend_connected?: boolean;
  in_docker?: boolean;
}

export interface SettingsData {
  source: 'webcam' | 'video';
  webcam_index: number;
  video_path: string;
  site_name: string;
  zone_name: string;
  imgsz: number;
  fire_every_n_frames: number;
  class_thresholds: Record<string, number>;
  demo_mode: boolean;
  persistence_seconds: number;
  active_persistence_seconds: number;
  debug_overlay: boolean;
  require_helmet: boolean;
  require_vest: boolean;
  fire_monitoring: boolean;
  telegram_configured: boolean;
  telegram_enabled: boolean;
  telegram_last_error: string | null;
}

export interface Incident {
  id: number;
  timestamp: string;
  camera_id: string;
  type: string;
  confidence: number;
  snapshot_path: string;
  snapshot_url: string | null;
  status: 'Open' | 'Acknowledged' | 'Resolved' | 'False Alarm' | string;
  zone: string;
  assigned_to: string;
  notes: string;
  acknowledged_at: string | null;
  resolved_at: string | null;
  duration_seconds: number;
}

export interface AnalyticsSummary {
  total: number;
  by_type: Record<string, number>;
  by_status: Record<string, number>;
  by_zone: Record<string, number>;
  by_hour: Record<string, number>;
}

export interface DetectFrameResponse {
  frame_size: [number, number];
  workers: Array<{
    track_id: number;
    bbox: [number, number, number, number];
    has_helmet: boolean;
    has_vest: boolean;
    missing_helmet: boolean;
    missing_vest: boolean;
    is_compliant: boolean;
    confidence: number;
  }>;
  fire_detections: Array<{
    bbox: [number, number, number, number];
    label: string;
    confidence: number;
  }>;
  raw_detections: Array<{
    bbox: [number, number, number, number];
    label: string;
    raw_label: string;
    confidence: number;
    model_source: string;
  }>;
  saved_events: Array<{
    id: number;
    type: string;
    confidence: number;
    timestamp: string;
  }>;
  state: SystemState;
}

const API_BASE_KEY = 'safesight_api_base';
const LOCAL_INCIDENTS_KEY = 'safesight_local_incidents';
const LOCAL_SETTINGS_KEY = 'safesight_local_settings';

export function getApiBase(): string {
  try {
    const params = new URLSearchParams(window.location.search);
    const fromQuery = params.get('backend');
    if (fromQuery) {
      const clean = fromQuery.trim().replace(/\/+$/, '');
      localStorage.setItem(API_BASE_KEY, clean);
      return clean;
    }
  } catch {
    // ignore
  }
  return (localStorage.getItem(API_BASE_KEY) || '').replace(/\/+$/, '');
}

export function setApiBase(url: string): void {
  const clean = url.trim().replace(/\/+$/, '');
  if (clean) localStorage.setItem(API_BASE_KEY, clean);
  else localStorage.removeItem(API_BASE_KEY);
}

export function resolveApiUrl(path: string): string {
  const base = getApiBase();
  return base ? `${base}${path}` : path;
}

const DEFAULT_SETTINGS: SettingsData = {
  source: 'webcam',
  webcam_index: 0,
  video_path: 'data/sample_factory.mp4',
  site_name: 'Plant 1 — Main Floor',
  zone_name: 'Assembly Floor',
  imgsz: 640,
  fire_every_n_frames: 4,
  class_thresholds: {
    Person: 0.35,
    Hardhat: 0.35,
    'NO-Hardhat': 0.55,
    'Safety Vest': 0.35,
    'NO-Safety Vest': 0.55,
    fire: 0.5,
    smoke: 0.5,
  },
  demo_mode: false,
  persistence_seconds: 2.0,
  active_persistence_seconds: 2.0,
  debug_overlay: false,
  require_helmet: true,
  require_vest: true,
  fire_monitoring: true,
  telegram_configured: false,
  telegram_enabled: false,
  telegram_last_error: null,
};

function loadLocalSettings(): SettingsData {
  try {
    const raw = localStorage.getItem(LOCAL_SETTINGS_KEY);
    if (raw) return { ...DEFAULT_SETTINGS, ...JSON.parse(raw) };
  } catch {
    // ignore
  }
  return { ...DEFAULT_SETTINGS, class_thresholds: { ...DEFAULT_SETTINGS.class_thresholds } };
}

function saveLocalSettings(s: SettingsData): void {
  localStorage.setItem(LOCAL_SETTINGS_KEY, JSON.stringify(s));
}

function loadLocalIncidents(): Incident[] {
  try {
    const raw = localStorage.getItem(LOCAL_INCIDENTS_KEY);
    if (raw) return JSON.parse(raw) as Incident[];
  } catch {
    // ignore
  }
  return [];
}

function saveLocalIncidents(list: Incident[]): void {
  localStorage.setItem(LOCAL_INCIDENTS_KEY, JSON.stringify(list));
}

function nowTimestamp(): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

function computeLocalCounts(list: Incident[]) {
  const by_type: Record<string, number> = {};
  const by_status: Record<string, number> = {};
  const by_zone: Record<string, number> = {};
  const by_hour: Record<string, number> = {};
  for (let h = 0; h < 24; h++) by_hour[String(h).padStart(2, '0')] = 0;
  for (const r of list) {
    by_type[r.type] = (by_type[r.type] || 0) + 1;
    by_status[r.status] = (by_status[r.status] || 0) + 1;
    by_zone[r.zone] = (by_zone[r.zone] || 0) + 1;
    const hr = r.timestamp.slice(11, 13);
    if (hr in by_hour) by_hour[hr] += 1;
  }
  return { by_type, by_status, by_zone, by_hour };
}

let localRunning = false;
let localSource: 'webcam' | 'video' = 'webcam';

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(resolveApiUrl(path), {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  });
  const ct = res.headers.get('content-type') || '';
  if (!res.ok || !ct.includes('application/json')) {
    throw new Error(`API ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getState: async (): Promise<SystemState> => {
    try {
      const st = await req<SystemState>('/api/state');
      return { ...st, backend_connected: true };
    } catch {
      const list = loadLocalIncidents();
      const { by_type, by_status } = computeLocalCounts(list);
      const s = loadLocalSettings();
      const hasOpenFire = list.some(
        (i) => i.status === 'Open' && (i.type === 'FIRE' || i.type === 'SMOKE')
      );
      const hasOpenPpe = list.some(
        (i) => i.status === 'Open' && i.type !== 'FIRE' && i.type !== 'SMOKE'
      );
      return {
        running: localRunning,
        source: localSource,
        webcam_index: 0,
        video_path: s.video_path,
        device: 'browser',
        status: hasOpenFire ? 'fire' : hasOpenPpe ? 'ppe' : 'clear',
        fps: localRunning ? 30.0 : 0.0,
        ppe_ms: 0,
        fire_ms: 0,
        fire_cached: false,
        workers_in_view: 0,
        total_workers_seen: 0,
        compliance_pct: 100,
        camera_error: null,
        open_incidents: by_status['Open'] || 0,
        incidents_today: list.length,
        by_type,
        by_status,
        site_name: s.site_name,
        zone_name: s.zone_name,
        uptime_seconds: 0,
        backend_connected: false,
      };
    }
  },

  startStream: async (body: { source?: string; webcam_index?: number; video_path?: string }) => {
    try {
      const st = await req<SystemState>('/api/stream/start', {
        method: 'POST',
        body: JSON.stringify(body),
      });
      return { ...st, backend_connected: true };
    } catch {
      localRunning = true;
      if (body.source === 'webcam' || body.source === 'video') localSource = body.source;
      return api.getState();
    }
  },

  stopStream: async () => {
    try {
      const st = await req<SystemState>('/api/stream/stop', { method: 'POST' });
      return { ...st, backend_connected: true };
    } catch {
      localRunning = false;
      return api.getState();
    }
  },

  getSettings: async (): Promise<SettingsData> => {
    try {
      return await req<SettingsData>('/api/settings');
    } catch {
      return loadLocalSettings();
    }
  },

  updateSettings: async (body: Partial<SettingsData>): Promise<SettingsData> => {
    try {
      return await req<SettingsData>('/api/settings', {
        method: 'POST',
        body: JSON.stringify(body),
      });
    } catch {
      const cur = loadLocalSettings();
      const next: SettingsData = {
        ...cur,
        ...body,
        class_thresholds: body.class_thresholds
          ? { ...cur.class_thresholds, ...body.class_thresholds }
          : cur.class_thresholds,
      };
      next.active_persistence_seconds = next.demo_mode ? 1.0 : next.persistence_seconds;
      saveLocalSettings(next);
      return next;
    }
  },

  resetSettings: async (): Promise<SettingsData> => {
    try {
      return await req<SettingsData>('/api/settings/reset', { method: 'POST' });
    } catch {
      const fresh = {
        ...DEFAULT_SETTINGS,
        class_thresholds: { ...DEFAULT_SETTINGS.class_thresholds },
      };
      saveLocalSettings(fresh);
      return fresh;
    }
  },

  listIncidents: async (params?: {
    status?: string;
    type?: string;
    search?: string;
    limit?: number;
  }) => {
    try {
      const q = new URLSearchParams();
      if (params?.status) q.set('status', params.status);
      if (params?.type) q.set('type', params.type);
      if (params?.search) q.set('search', params.search);
      if (params?.limit) q.set('limit', String(params.limit));
      const qs = q.toString();
      const res = await req<{
        incidents: Incident[];
        counts_by_status: Record<string, number>;
        counts_by_type: Record<string, number>;
      }>(`/api/incidents${qs ? `?${qs}` : ''}`);
      res.incidents = res.incidents.map((inc) => ({
        ...inc,
        snapshot_url: inc.snapshot_url ? resolveApiUrl(inc.snapshot_url) : null,
      }));
      return res;
    } catch {
      const list = loadLocalIncidents();
      const { by_status, by_type } = computeLocalCounts(list);
      return { incidents: list, counts_by_status: by_status, counts_by_type: by_type };
    }
  },

  acknowledgeIncident: async (id: number): Promise<Incident> => {
    try {
      const inc = await req<Incident>(`/api/incidents/${id}/acknowledge`, { method: 'POST' });
      return { ...inc, snapshot_url: inc.snapshot_url ? resolveApiUrl(inc.snapshot_url) : null };
    } catch {
      const list = loadLocalIncidents();
      const idx = list.findIndex((i) => i.id === id);
      if (idx >= 0) {
        list[idx] = {
          ...list[idx],
          status: 'Acknowledged',
          acknowledged_at: list[idx].acknowledged_at || nowTimestamp(),
        };
        saveLocalIncidents(list);
        return list[idx];
      }
      throw new Error('Not found');
    }
  },

  resolveIncident: async (id: number): Promise<Incident> => {
    try {
      const inc = await req<Incident>(`/api/incidents/${id}/resolve`, { method: 'POST' });
      return { ...inc, snapshot_url: inc.snapshot_url ? resolveApiUrl(inc.snapshot_url) : null };
    } catch {
      const list = loadLocalIncidents();
      const idx = list.findIndex((i) => i.id === id);
      if (idx >= 0) {
        const ts = nowTimestamp();
        list[idx] = {
          ...list[idx],
          status: 'Resolved',
          acknowledged_at: list[idx].acknowledged_at || ts,
          resolved_at: ts,
        };
        saveLocalIncidents(list);
        return list[idx];
      }
      throw new Error('Not found');
    }
  },

  falseAlarmIncident: async (id: number): Promise<Incident> => {
    try {
      const inc = await req<Incident>(`/api/incidents/${id}/false-alarm`, { method: 'POST' });
      return { ...inc, snapshot_url: inc.snapshot_url ? resolveApiUrl(inc.snapshot_url) : null };
    } catch {
      const list = loadLocalIncidents();
      const idx = list.findIndex((i) => i.id === id);
      if (idx >= 0) {
        const ts = nowTimestamp();
        list[idx] = {
          ...list[idx],
          status: 'False Alarm',
          acknowledged_at: list[idx].acknowledged_at || ts,
          resolved_at: ts,
        };
        saveLocalIncidents(list);
        return list[idx];
      }
      throw new Error('Not found');
    }
  },

  saveIncidentNote: async (
    id: number,
    body: { assigned_to?: string; notes?: string }
  ): Promise<Incident> => {
    try {
      const inc = await req<Incident>(`/api/incidents/${id}/note`, {
        method: 'POST',
        body: JSON.stringify(body),
      });
      return { ...inc, snapshot_url: inc.snapshot_url ? resolveApiUrl(inc.snapshot_url) : null };
    } catch {
      const list = loadLocalIncidents();
      const idx = list.findIndex((i) => i.id === id);
      if (idx >= 0) {
        list[idx] = {
          ...list[idx],
          assigned_to: body.assigned_to ?? list[idx].assigned_to,
          notes: body.notes ?? list[idx].notes,
        };
        saveLocalIncidents(list);
        return list[idx];
      }
      throw new Error('Not found');
    }
  },

  testIncident: async (): Promise<Incident> => {
    try {
      const inc = await req<Incident>('/api/incidents/test', { method: 'POST' });
      return { ...inc, snapshot_url: inc.snapshot_url ? resolveApiUrl(inc.snapshot_url) : null };
    } catch {
      const list = loadLocalIncidents();
      const s = loadLocalSettings();
      const nextId = (list[0]?.id ?? 0) + 1;
      const item: Incident = {
        id: nextId,
        timestamp: nowTimestamp(),
        camera_id: 'cam-01',
        type: 'NO_HELMET',
        confidence: 0.92,
        snapshot_path: '',
        snapshot_url: null,
        status: 'Open',
        zone: s.zone_name,
        assigned_to: 'Safety Officer',
        notes: 'Simulated test alert',
        acknowledged_at: null,
        resolved_at: null,
        duration_seconds: 1.2,
      };
      saveLocalIncidents([item, ...list]);
      return item;
    }
  },

  resetIncidents: async () => {
    try {
      return await req<{ ok: boolean }>('/api/incidents/reset', { method: 'POST' });
    } catch {
      saveLocalIncidents([]);
      return { ok: true };
    }
  },

  getAnalytics: async (): Promise<AnalyticsSummary> => {
    try {
      return await req<AnalyticsSummary>('/api/analytics');
    } catch {
      const list = loadLocalIncidents();
      const { by_type, by_status, by_zone, by_hour } = computeLocalCounts(list);
      return { total: list.length, by_type, by_status, by_zone, by_hour };
    }
  },

  detectFrame: async (blob: Blob, fps: number): Promise<DetectFrameResponse> => {
    const fd = new FormData();
    fd.append('file', blob, 'frame.jpg');
    fd.append('fps', String(fps));
    const res = await fetch(resolveApiUrl('/api/detect-frame'), {
      method: 'POST',
      body: fd,
    });
    if (!res.ok) {
      throw new Error(`API ${res.status}`);
    }
    return res.json() as Promise<DetectFrameResponse>;
  },

  downloadCsv: async (): Promise<void> => {
    const base = getApiBase();
    try {
      const res = await fetch(`${base}/api/incidents/export`);
      if (res.ok && (res.headers.get('content-type') || '').includes('text/csv')) {
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = 'safesight_incidents.csv';
        a.click();
        URL.revokeObjectURL(url);
        return;
      }
    } catch {
      // fall through to local CSV export
    }
    const list = loadLocalIncidents();
    const header = 'id,timestamp,camera_id,zone,type,confidence,status,assigned_to,notes\n';
    const rows = list
      .map(
        (r) =>
          `${r.id},"${r.timestamp}","${r.camera_id}","${r.zone}","${r.type}",${r.confidence},"${r.status}","${r.assigned_to}","${(r.notes || '').replace(/"/g, '""')}"`
      )
      .join('\n');
    const blob = new Blob([header + rows], { type: 'text/csv' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'safesight_incidents.csv';
    a.click();
    URL.revokeObjectURL(url);
  },
};

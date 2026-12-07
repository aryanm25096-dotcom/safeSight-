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

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  });
  if (!res.ok) {
    throw new Error(`API ${res.status}: ${await res.text()}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getState: () => req<SystemState>('/api/state'),
  startStream: (body: { source?: string; webcam_index?: number; video_path?: string }) =>
    req<SystemState>('/api/stream/start', { method: 'POST', body: JSON.stringify(body) }),
  stopStream: () => req<SystemState>('/api/stream/stop', { method: 'POST' }),
  getSettings: () => req<SettingsData>('/api/settings'),
  updateSettings: (body: Partial<SettingsData>) =>
    req<SettingsData>('/api/settings', { method: 'POST', body: JSON.stringify(body) }),
  resetSettings: () => req<SettingsData>('/api/settings/reset', { method: 'POST' }),
  listIncidents: (params?: { status?: string; type?: string; search?: string; limit?: number }) => {
    const q = new URLSearchParams();
    if (params?.status) q.set('status', params.status);
    if (params?.type) q.set('type', params.type);
    if (params?.search) q.set('search', params.search);
    if (params?.limit) q.set('limit', String(params.limit));
    const qs = q.toString();
    return req<{
      incidents: Incident[];
      counts_by_status: Record<string, number>;
      counts_by_type: Record<string, number>;
    }>(`/api/incidents${qs ? `?${qs}` : ''}`);
  },
  acknowledgeIncident: (id: number) =>
    req<Incident>(`/api/incidents/${id}/acknowledge`, { method: 'POST' }),
  resolveIncident: (id: number) =>
    req<Incident>(`/api/incidents/${id}/resolve`, { method: 'POST' }),
  falseAlarmIncident: (id: number) =>
    req<Incident>(`/api/incidents/${id}/false-alarm`, { method: 'POST' }),
  saveIncidentNote: (id: number, body: { assigned_to?: string; notes?: string }) =>
    req<Incident>(`/api/incidents/${id}/note`, { method: 'POST', body: JSON.stringify(body) }),
  testIncident: () => req<Incident>('/api/incidents/test', { method: 'POST' }),
  resetIncidents: () => req<{ ok: boolean }>('/api/incidents/reset', { method: 'POST' }),
  getAnalytics: () => req<AnalyticsSummary>('/api/analytics'),
};

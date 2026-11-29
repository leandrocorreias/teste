import { demoApi, demoImage } from "./demo";

/** Build de demonstração (VITE_DEMO=1): API no navegador com detecções reais gravadas. */
export const DEMO = import.meta.env.VITE_DEMO === "1";

export const API_BASE: string = (import.meta.env.VITE_API_URL as string | undefined) ?? "";

export type ModelId = "person" | "head";
export type Preset = "max" | "balanced";

export interface ModelInfo { id: ModelId; label: string; weights: string; available: boolean; loaded: boolean }

export interface Survey {
  id: number; name: string; location: string; notes: string; created_at: string; updated_at: string;
}
export interface SurveyListItem extends Survey { total: number; complete: boolean; photos: number; sectors: number }

export interface Mark {
  id: number; photo_id: number; x: number; y: number;
  x1: number | null; y1: number | null; x2: number | null; y2: number | null;
  score: number | null; source: "auto" | "manual"; removed: boolean; in_roi: boolean; number: number | null;
}

export interface DetectionMeta {
  params: { model: ModelId; preset: Preset; confidence: number; slice_size: number; overlap: number };
  slices: number; elapsed_ms: number; raw_count: number; weights: string; device: string;
}

export interface Photo {
  id: number; survey_id: number; sector_id: number | null; original_name: string;
  width: number; height: number; taken_at: string | null; counted: boolean;
  roi: [number, number][] | null; reference_count: number | null;
  status: "pending" | "processing" | "done" | "error"; error: string | null;
  detection_meta: DetectionMeta | null; auto_count: number | null; created_at: string;
  count: number; auto_in_roi: number; removed_auto: number; manual_added: number; outside_roi: number;
  marks?: Mark[];
}

export interface Sector {
  id: number; survey_id: number; name: string; position: number;
  status: "ok" | "empty" | "needs_choice"; count: number | null;
  reference_photo_id: number | null; photo_ids: number[];
}

export interface Metrics {
  n: number; mae: number; rmse: number; bias: number; mape: number | null; exact: number;
  total_pred: number; total_ref: number; total_accuracy: number | null;
}
export interface Accuracy {
  rows: { photo_id: number; name: string; auto: number; final: number; reference: number | null;
    removed_auto: number; manual_added: number; precision: number | null; recall: number | null }[];
  auto_vs_reference: Metrics | null;
  final_vs_reference: Metrics | null;
  corrections: { auto_total: number; removed_auto: number; manual_added: number; precision: number | null; recall: number | null };
}

export interface Consolidated {
  survey: Survey; sectors: Sector[]; photos: Photo[]; total: number; complete: boolean;
  warnings: string[]; accuracy: Accuracy;
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(API_BASE + path, { credentials: "include", ...init });
  if (res.status === 401 && path !== "/api/login") window.dispatchEvent(new Event("auth-required"));
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body?.detail) msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch { /* ignore */ }
    throw new Error(msg);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

const json = (method: string, body: unknown): RequestInit => ({
  method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});

const realApi = {
  auth: () => req<{ required: boolean; ok: boolean }>("/api/auth"),
  login: (code: string) => req<{ ok: boolean }>("/api/login", json("POST", { code })),
  models: () => req<ModelInfo[]>("/api/models"),
  surveys: () => req<SurveyListItem[]>("/api/surveys"),
  createSurvey: (body: { name: string; location: string; sectors: string[] }) =>
    req<Consolidated>("/api/surveys", json("POST", body)),
  survey: (id: number) => req<Consolidated>(`/api/surveys/${id}`),
  patchSurvey: (id: number, body: Partial<Pick<Survey, "name" | "location" | "notes">>) =>
    req<Consolidated>(`/api/surveys/${id}`, json("PATCH", body)),
  deleteSurvey: (id: number) => req<void>(`/api/surveys/${id}`, { method: "DELETE" }),
  addSector: (surveyId: number, name: string) =>
    req<Consolidated>(`/api/surveys/${surveyId}/sectors`, json("POST", { name })),
  renameSector: (id: number, name: string) => req<Consolidated>(`/api/sectors/${id}`, json("PATCH", { name })),
  deleteSector: (id: number) => req<Consolidated>(`/api/sectors/${id}`, { method: "DELETE" }),
  upload: (surveyId: number, file: File, sectorId: number | null) => {
    const fd = new FormData();
    // Arquivo original, sem recompressão ou redimensionamento.
    fd.append("file", file, file.name || "foto.jpg");
    if (sectorId != null) fd.append("sector_id", String(sectorId));
    return req<Photo>(`/api/surveys/${surveyId}/photos`, { method: "POST", body: fd });
  },
  /** Inicia a detecção (em segundo plano no servidor) e aguarda o resultado. */
  detect: async (photoId: number, model: ModelId, preset: Preset): Promise<Photo> => {
    let p = await req<Photo>(`/api/photos/${photoId}/detect`, json("POST", { model, preset }));
    let failures = 0;
    while (p.status === "processing") {
      await new Promise((r) => setTimeout(r, 2000));
      try {
        p = await req<Photo>(`/api/photos/${photoId}`);
        failures = 0;
      } catch (e) {
        if (++failures > 10) throw e; // tolera quedas curtas de rede
      }
    }
    if (p.status === "error") throw new Error(p.error || "Falha na detecção");
    return p;
  },
  photo: (id: number) => req<Photo>(`/api/photos/${id}`),
  patchPhoto: (id: number, body: Record<string, unknown>) => req<Photo>(`/api/photos/${id}`, json("PATCH", body)),
  deletePhoto: (id: number) => req<void>(`/api/photos/${id}`, { method: "DELETE" }),
  addMark: (photoId: number, x: number, y: number) => req<Photo>(`/api/photos/${photoId}/marks`, json("POST", { x, y })),
  deleteMark: (id: number) => req<Photo>(`/api/marks/${id}`, { method: "DELETE" }),
  restoreMark: (id: number) => req<Photo>(`/api/marks/${id}/restore`, { method: "POST" }),
};

export const api: typeof realApi = DEMO ? demoApi : realApi;

export const url = {
  image: (id: number) => (DEMO ? demoImage(id) : `${API_BASE}/api/photos/${id}/image`),
  thumb: (id: number) => (DEMO ? demoImage(id) : `${API_BASE}/api/photos/${id}/thumb`),
  original: (id: number) => `${API_BASE}/api/photos/${id}/original`,
  annotated: (id: number) => `${API_BASE}/api/photos/${id}/annotated.jpg`,
  csv: (id: number) => `${API_BASE}/api/surveys/${id}/report.csv`,
  html: (id: number) => `${API_BASE}/api/surveys/${id}/report.html`,
  htmlDownload: (id: number) => `${API_BASE}/api/surveys/${id}/report.html?download=true`,
  json: (id: number) => `${API_BASE}/api/surveys/${id}/report.json`,
};

export function fmtPct(v: number | null | undefined) {
  return v == null ? "—" : `${(v * 100).toFixed(1)}%`;
}
export function fmtNum(v: number | null | undefined, digits = 2) {
  return v == null ? "—" : v.toFixed(digits);
}

const SETTINGS_KEY = "contagem.detection";
export function loadDetectionSettings(): { model: ModelId; preset: Preset } {
  try {
    const v = JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}");
    return { model: v.model === "head" ? "head" : "person", preset: v.preset === "balanced" ? "balanced" : "max" };
  } catch {
    return { model: "person", preset: "max" };
  }
}
export function saveDetectionSettings(s: { model: ModelId; preset: Preset }) {
  try { localStorage.setItem(SETTINGS_KEY, JSON.stringify(s)); } catch { /* ignore */ }
}

/** Pergunta um texto. Onde o navegador não mostra diálogos (demonstração), usa o valor sugerido. */
export function ask(message: string, suggested: string): string | null {
  const v = window.prompt(message, suggested);
  return v === null && DEMO ? suggested : v;
}
/** Confirmação. Na demonstração (sem diálogos do navegador) a ação é confirmada. */
export function sure(message: string): boolean {
  return window.confirm(message) || DEMO;
}

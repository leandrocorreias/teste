/**
 * Modo demonstração (build com VITE_DEMO=1): a mesma interface do app, mas a API
 * roda no navegador sobre dados GRAVADOS de execuções reais do YOLO + SAHI nas
 * fotos de exemplo (gerados por backend/scripts/gerar_demo.py). Nenhuma detecção é
 * simulada: fotos novas enviadas na demonstração ficam sem detecção e mostram
 * que é preciso o servidor.
 */
import type {
  Accuracy, Consolidated, Mark, Metrics, ModelId, ModelInfo, Photo, Preset, Sector, Survey, SurveyListItem,
} from "./api";

interface RawMark { id: number; x: number; y: number; x1: number | null; y1: number | null; x2: number | null; y2: number | null;
  score: number | null; source: "auto" | "manual"; removed: boolean; created_at: string }
interface RawPhoto extends Omit<Photo, "marks" | "count" | "auto_in_roi" | "removed_auto" | "manual_added" | "outside_roi" | "survey_id"> {
  survey_id: number; file: string; marks: RawMark[]; recorded?: RawMark[] }
interface RawSector { id: number; survey_id: number; name: string; position: number; created_at: string }
interface Store { surveys: Survey[]; sectors: RawSector[]; photos: RawPhoto[]; nextId: number }

let store: Store | null = null;
const now = () => new Date().toISOString().slice(0, 19) + "+00:00";

async function db(): Promise<Store> {
  if (store) return store;
  const seed = await (await fetch("./seed.json")).json();
  const sid = seed.survey.id;
  store = {
    surveys: [seed.survey],
    sectors: seed.sectors.map((s: RawSector) => ({ ...s, survey_id: sid })),
    photos: seed.photos.map((p: RawPhoto) => ({ ...p, survey_id: sid, recorded: p.marks.filter((m) => m.source === "auto") })),
    nextId: 100000,
  };
  return store;
}
const nid = () => store!.nextId++;
const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v));
const fail = (msg: string): never => { throw new Error(msg); };

function pointInPolygon(x: number, y: number, poly: [number, number][]) {
  if (poly.length < 3) return true;
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i], [xj, yj] = poly[j];
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / ((yj - yi) || 1e-12) + xi) inside = !inside;
  }
  return inside;
}

function summary(p: RawPhoto, withMarks = true): Photo {
  const marks: Mark[] = p.marks.map((m) => ({ ...m, photo_id: p.id, in_roi: p.roi ? pointInPolygon(m.x, m.y, p.roi) : true, number: null }));
  const countable = marks.filter((m) => !m.removed && m.in_roi)
    .sort((a, b) => Math.floor(a.y / 0.04) - Math.floor(b.y / 0.04) || a.x - b.x || a.id - b.id);
  countable.forEach((m, i) => { m.number = i + 1; });
  const inRoi = marks.filter((m) => m.in_roi);
  const autoIn = inRoi.filter((m) => m.source === "auto");
  const { file: _f, recorded: _r, marks: _m, ...rest } = p;
  return {
    ...clone(rest),
    count: inRoi.filter((m) => !m.removed).length,
    auto_in_roi: autoIn.length,
    removed_auto: autoIn.filter((m) => m.removed).length,
    manual_added: inRoi.filter((m) => m.source === "manual" && !m.removed).length,
    outside_roi: marks.filter((m) => !m.in_roi && !m.removed).length,
    marks: withMarks ? marks : undefined,
  };
}

function metrics(pairs: [number, number][]): Metrics | null {
  if (!pairs.length) return null;
  const errs = pairs.map(([a, r]) => a - r);
  const ape = pairs.filter(([, r]) => r > 0).map(([a, r]) => Math.abs(a - r) / r);
  const sp = pairs.reduce((s, [a]) => s + a, 0), sr = pairs.reduce((s, [, r]) => s + r, 0);
  return {
    n: pairs.length,
    mae: errs.reduce((s, e) => s + Math.abs(e), 0) / errs.length,
    rmse: Math.sqrt(errs.reduce((s, e) => s + e * e, 0) / errs.length),
    bias: errs.reduce((s, e) => s + e, 0) / errs.length,
    mape: ape.length ? ape.reduce((s, v) => s + v, 0) / ape.length : null,
    exact: errs.filter((e) => e === 0).length / errs.length,
    total_pred: sp, total_ref: sr, total_accuracy: sr ? 1 - Math.abs(sp - sr) / sr : null,
  };
}

function accuracy(photos: Photo[]): Accuracy {
  const rows = photos.filter((p) => p.status === "done").map((p) => {
    const tp = p.auto_in_roi - p.removed_auto;
    return { photo_id: p.id, name: p.original_name, auto: p.auto_in_roi, final: p.count, reference: p.reference_count,
      removed_auto: p.removed_auto, manual_added: p.manual_added,
      precision: p.auto_in_roi ? tp / p.auto_in_roi : null, recall: p.count ? tp / p.count : null };
  });
  const withRef = rows.filter((r) => r.reference != null);
  const autoTotal = rows.reduce((s, r) => s + r.auto, 0);
  const tp = rows.reduce((s, r) => s + r.auto - r.removed_auto, 0);
  const added = rows.reduce((s, r) => s + r.manual_added, 0);
  return {
    rows,
    auto_vs_reference: metrics(withRef.map((r) => [r.auto, r.reference!])),
    final_vs_reference: metrics(withRef.map((r) => [r.final, r.reference!])),
    corrections: { auto_total: autoTotal, removed_auto: rows.reduce((s, r) => s + r.removed_auto, 0), manual_added: added,
      precision: autoTotal ? tp / autoTotal : null, recall: tp + added ? tp / (tp + added) : null },
  };
}

function consolidate(surveyId: number): Consolidated {
  const s = store!;
  const survey = s.surveys.find((x) => x.id === surveyId) ?? fail("Contagem não encontrada");
  const sectors = s.sectors.filter((x) => x.survey_id === surveyId).sort((a, b) => a.position - b.position || a.id - b.id);
  const photos = s.photos.filter((p) => p.survey_id === surveyId).map((p) => summary(p, false));
  const warnings: string[] = [];
  let total = 0;
  let complete = sectors.length > 0;
  const out: Sector[] = sectors.map((sec) => {
    const sp = photos.filter((p) => p.sector_id === sec.id);
    const done = sp.filter((p) => p.status === "done");
    let chosen = done.find((p) => p.counted) ?? (done.length === 1 ? done[0] : undefined);
    let status: Sector["status"] = "ok";
    if (!chosen) {
      complete = false;
      if (!done.length) { status = "empty"; warnings.push(`Setor '${sec.name}' sem foto processada.`); }
      else {
        status = "needs_choice";
        warnings.push(`Setor '${sec.name}' tem ${done.length} fotos: escolha a foto de referência (fotos do mesmo setor não são somadas para evitar dupla contagem).`);
      }
      chosen = undefined;
    }
    if (chosen) total += chosen.count;
    return { ...sec, status, count: chosen ? chosen.count : null, reference_photo_id: chosen ? chosen.id : null, photo_ids: sp.map((p) => p.id) };
  });
  const unassigned = photos.filter((p) => p.sector_id == null).length;
  if (unassigned) warnings.push(`${unassigned} foto(s) sem setor não entram na contagem.`);
  if (!sectors.length) warnings.push("Crie ao menos um setor.");
  const failed = photos.filter((p) => p.status === "error").length;
  if (failed) warnings.push(`${failed} foto(s) com erro de processamento.`);
  return { survey: clone(survey), sectors: out, photos, total, complete, warnings, accuracy: accuracy(photos) };
}

const photoById = (id: number) => store!.photos.find((p) => p.id === id) ?? fail("Foto não encontrada");
const touch = (surveyId: number) => { const s = store!.surveys.find((x) => x.id === surveyId); if (s) s.updated_at = now(); };

function imageSize(file: File): Promise<{ w: number; h: number; url: string }> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => resolve({ w: img.naturalWidth, h: img.naturalHeight, url });
    img.onerror = () => reject(new Error("Arquivo de imagem inválido ou formato não suportado"));
    img.src = url;
  });
}

const NO_SERVER =
  "Na demonstração não há servidor de detecção, então fotos novas não são analisadas. Use as fotos de exemplo " +
  "(detecções reais gravadas) ou instale o app no servidor para contar as suas fotos.";

export const demoApi = {
  auth: async () => ({ required: false, ok: true }),
  login: async (_code: string) => ({ ok: true }),
  models: async (): Promise<ModelInfo[]> => [
    { id: "person", label: "Pessoas (corpo inteiro)", weights: "yolo11x.pt", available: true, loaded: true },
    { id: "head", label: "Cabeças (especializado)", weights: "head.pt", available: false, loaded: false },
  ],
  surveys: async (): Promise<SurveyListItem[]> => {
    const s = await db();
    return [...s.surveys].sort((a, b) => b.updated_at.localeCompare(a.updated_at)).map((x) => {
      const c = consolidate(x.id);
      return { ...clone(x), total: c.total, complete: c.complete, photos: c.photos.length, sectors: c.sectors.length };
    });
  },
  createSurvey: async (body: { name: string; location: string; sectors: string[] }) => {
    const s = await db();
    const id = nid(); const ts = now();
    s.surveys.push({ id, name: body.name, location: body.location, notes: "", created_at: ts, updated_at: ts });
    body.sectors.forEach((name, i) => s.sectors.push({ id: nid(), survey_id: id, name, position: i, created_at: ts }));
    return consolidate(id);
  },
  survey: async (id: number) => { await db(); return consolidate(id); },
  patchSurvey: async (id: number, body: Partial<Pick<Survey, "name" | "location" | "notes">>) => {
    await db(); const sv = store!.surveys.find((x) => x.id === id) ?? fail("Contagem não encontrada");
    Object.assign(sv, Object.fromEntries(Object.entries(body).filter(([, v]) => v != null))); touch(id);
    return consolidate(id);
  },
  deleteSurvey: async (id: number) => {
    const s = await db();
    s.surveys = s.surveys.filter((x) => x.id !== id);
    s.sectors = s.sectors.filter((x) => x.survey_id !== id);
    s.photos = s.photos.filter((x) => x.survey_id !== id);
  },
  addSector: async (surveyId: number, name: string) => {
    const s = await db();
    const pos = Math.max(-1, ...s.sectors.filter((x) => x.survey_id === surveyId).map((x) => x.position)) + 1;
    s.sectors.push({ id: nid(), survey_id: surveyId, name, position: pos, created_at: now() }); touch(surveyId);
    return consolidate(surveyId);
  },
  renameSector: async (id: number, name: string) => {
    await db(); const sec = store!.sectors.find((x) => x.id === id) ?? fail("Setor não encontrado");
    sec.name = name; return consolidate(sec.survey_id);
  },
  deleteSector: async (id: number) => {
    const s = await db(); const sec = s.sectors.find((x) => x.id === id) ?? fail("Setor não encontrado");
    s.photos.forEach((p) => { if (p.sector_id === id) { p.sector_id = null; p.counted = false; } });
    s.sectors = s.sectors.filter((x) => x.id !== id);
    return consolidate(sec.survey_id);
  },
  upload: async (surveyId: number, file: File, sectorId: number | null): Promise<Photo> => {
    const s = await db();
    const { w, h, url } = await imageSize(file);
    const p: RawPhoto = { id: nid(), survey_id: surveyId, sector_id: sectorId, original_name: file.name, file: url, width: w, height: h,
      taken_at: null, counted: false, roi: null, reference_count: null, status: "pending", error: null, detection_meta: null,
      auto_count: null, created_at: now(), marks: [] };
    s.photos.push(p); touch(surveyId);
    return summary(p);
  },
  detect: async (photoId: number, model: ModelId, preset: Preset): Promise<Photo> => {
    await db(); const p = photoById(photoId);
    const recorded = p.detection_meta?.params;
    if (!p.recorded || !recorded || recorded.model !== model || recorded.preset !== preset) {
      p.status = "error";
      p.error = p.recorded ? `Na demonstração só há o resultado gravado com ${recorded?.model} / ${recorded?.preset}. ${NO_SERVER}` : NO_SERVER;
      throw new Error(p.error);
    }
    // Reaplica o resultado REAL gravado desta foto, mantendo as marcações manuais.
    p.marks = [...p.recorded.map((m) => ({ ...m, removed: false })), ...p.marks.filter((m) => m.source === "manual")];
    p.status = "done"; p.error = null;
    return summary(p);
  },
  photo: async (id: number) => { await db(); return summary(photoById(id)); },
  patchPhoto: async (id: number, body: Record<string, unknown>) => {
    await db(); const p = photoById(id);
    if (body.clear_sector) { p.sector_id = null; p.counted = false; }
    else if (typeof body.sector_id === "number" && body.sector_id !== p.sector_id) { p.sector_id = body.sector_id; p.counted = false; }
    if (typeof body.counted === "boolean") {
      if (body.counted) {
        if (p.sector_id == null) fail("Atribua a foto a um setor antes");
        store!.photos.forEach((o) => { if (o.sector_id === p.sector_id) o.counted = false; });
      }
      p.counted = body.counted;
    }
    if (body.clear_roi) p.roi = null; else if (Array.isArray(body.roi)) p.roi = body.roi as [number, number][];
    if (body.clear_reference) p.reference_count = null;
    else if (typeof body.reference_count === "number") p.reference_count = body.reference_count;
    touch(p.survey_id);
    return summary(p);
  },
  deletePhoto: async (id: number) => { const s = await db(); s.photos = s.photos.filter((p) => p.id !== id); },
  addMark: async (photoId: number, x: number, y: number) => {
    await db(); const p = photoById(photoId);
    p.marks.push({ id: nid(), x, y, x1: null, y1: null, x2: null, y2: null, score: null, source: "manual", removed: false, created_at: now() });
    return summary(p);
  },
  deleteMark: async (id: number) => {
    await db(); const p = store!.photos.find((ph) => ph.marks.some((m) => m.id === id)) ?? fail("Marcação não encontrada");
    const m = p.marks.find((mm) => mm.id === id)!;
    if (m.source === "auto") m.removed = true; else p.marks = p.marks.filter((mm) => mm.id !== id);
    return summary(p);
  },
  restoreMark: async (id: number) => {
    await db(); const p = store!.photos.find((ph) => ph.marks.some((m) => m.id === id)) ?? fail("Marcação não encontrada");
    p.marks.find((mm) => mm.id === id)!.removed = false;
    return summary(p);
  },
};

export function demoImage(id: number): string {
  const p = store?.photos.find((ph) => ph.id === id);
  if (!p) return "";
  return p.file.startsWith("blob:") ? p.file : `./${p.file}`;
}

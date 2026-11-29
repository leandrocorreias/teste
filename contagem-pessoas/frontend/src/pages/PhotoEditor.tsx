import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import ZoomCanvas from "../components/ZoomCanvas";
import { ErrorBox, Spinner, TopBar } from "../components/ui";
import {
  api, Consolidated, DEMO, sure, loadDetectionSettings, Mark, ModelId, ModelInfo, Photo, Preset, url,
} from "../lib/api";

type Mode = "view" | "edit" | "roi";
type Undo = { type: "add" | "remove" | "restore"; markId: number };

const HIT_RADIUS_PX = 22;

export default function PhotoEditor() {
  const photoId = Number(useParams().photoId);
  const nav = useNavigate();
  const [photo, setPhoto] = useState<Photo | null>(null);
  const [survey, setSurvey] = useState<Consolidated | null>(null);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>("edit");
  const [busy, setBusy] = useState<string | null>(null);
  const [undo, setUndo] = useState<Undo[]>([]);
  const [draft, setDraft] = useState<[number, number][]>([]);
  const [showBoxes, setShowBoxes] = useState(false);
  const [showRemoved, setShowRemoved] = useState(false);
  const [sheet, setSheet] = useState(false);
  const [detectCfg, setDetectCfg] = useState(loadDetectionSettings);
  const [refInput, setRefInput] = useState("");

  const load = useCallback(async () => {
    try {
      const p = await api.photo(photoId);
      setPhoto(p);
      setRefInput(p.reference_count == null ? "" : String(p.reference_count));
      setSurvey(await api.survey(p.survey_id));
    } catch (e) {
      setError(String((e as Error).message));
    }
  }, [photoId]);

  useEffect(() => {
    load();
    api.models().then(setModels).catch(() => undefined);
  }, [load]);

  async function run<T>(label: string, fn: () => Promise<T>): Promise<T | undefined> {
    setError(null);
    setBusy(label);
    try {
      return await fn();
    } catch (e) {
      setError(String((e as Error).message));
      return undefined;
    } finally {
      setBusy(null);
    }
  }

  async function onTap(x: number, y: number, scale: number) {
    if (!photo || busy) return;
    const W = photo.width, H = photo.height;
    if (mode === "roi") {
      setDraft((d) => [...d, [x / W, y / H]]);
      return;
    }
    if (mode !== "edit") return;
    const visible = (photo.marks ?? []).filter((m) => !m.removed || showRemoved);
    let best: Mark | null = null;
    let bestD = Infinity;
    for (const m of visible) {
      const d = Math.hypot(m.x * W - x, m.y * H - y) * scale;
      if (d < bestD) { bestD = d; best = m; }
    }
    if (best && bestD <= HIT_RADIUS_PX) {
      const m = best;
      if (m.removed) {
        const p = await run("Restaurando…", () => api.restoreMark(m.id));
        if (p) { setPhoto(p); setUndo((u) => [...u, { type: "restore", markId: m.id }]); }
      } else {
        const p = await run("Removendo…", () => api.deleteMark(m.id));
        if (p) { setPhoto(p); if (m.source === "auto") setUndo((u) => [...u, { type: "remove", markId: m.id }]); }
      }
      return;
    }
    const p = await run("Adicionando…", () => api.addMark(photo.id, x / W, y / H));
    if (p) {
      const added = (p.marks ?? []).filter((m) => m.source === "manual").reduce((a, m) => Math.max(a, m.id), 0);
      setPhoto(p);
      setUndo((u) => [...u, { type: "add", markId: added }]);
    }
  }

  async function undoLast() {
    const last = undo[undo.length - 1];
    if (!last) return;
    const p = await run("Desfazendo…", () =>
      last.type === "remove" ? api.restoreMark(last.markId) : api.deleteMark(last.markId),
    );
    if (p) { setPhoto(p); setUndo((u) => u.slice(0, -1)); }
  }

  async function patch(body: Record<string, unknown>) {
    const p = await run("Salvando…", () => api.patchPhoto(photoId, body));
    if (p) { setPhoto(p); setSurvey(await api.survey(p.survey_id)); }
  }

  async function redetect(model: ModelId, preset: Preset) {
    setSheet(false);
    const p = await run("Detectando… (pode levar alguns minutos)", () => api.detect(photoId, model, preset));
    if (p) { setPhoto(p); setUndo([]); }
  }

  if (!photo) {
    return (
      <div><TopBar title="Foto" back="/" />
        <div className="p-4"><ErrorBox error={error} />{!error && <p className="text-slate-400">Carregando…</p>}</div>
      </div>
    );
  }

  const sector = survey?.sectors.find((s) => s.id === photo.sector_id);
  const isReference = sector?.reference_photo_id === photo.id;
  const meta = photo.detection_meta;
  const backTo = `/contagem/${photo.survey_id}`;

  const overlay = (s: number) => {
    const r = 13 / s;
    const sw = 2 / s;
    const fs = 12 / s;
    const W = photo.width, H = photo.height;
    const roi = mode === "roi" ? draft : photo.roi;
    return (
      <>
        {roi && roi.length > 0 && (
          <polygon
            points={roi.map(([x, y]) => `${x * W},${y * H}`).join(" ")}
            fill={mode === "roi" ? "rgba(250,204,21,0.12)" : "none"}
            stroke="#facc15" strokeWidth={3 / s} strokeDasharray={mode === "roi" ? `${8 / s} ${6 / s}` : undefined}
          />
        )}
        {mode === "roi" && draft.map(([x, y], i) => (
          <circle key={i} cx={x * W} cy={y * H} r={6 / s} fill="#facc15" />
        ))}
        {(photo.marks ?? []).map((m) => {
          if (m.removed && !showRemoved) return null;
          const cx = m.x * W, cy = m.y * H;
          if (m.removed) {
            return (
              <g key={m.id} stroke="#ef4444" strokeWidth={sw}>
                <circle cx={cx} cy={cy} r={r} fill="rgba(239,68,68,0.15)" />
                <line x1={cx - r * 0.6} y1={cy - r * 0.6} x2={cx + r * 0.6} y2={cy + r * 0.6} />
                <line x1={cx + r * 0.6} y1={cy - r * 0.6} x2={cx - r * 0.6} y2={cy + r * 0.6} />
              </g>
            );
          }
          const color = !m.in_roi ? "#64748b" : m.source === "manual" ? "#3b82f6" : "#10b981";
          return (
            <g key={m.id}>
              {showBoxes && m.x1 != null && (
                <rect x={m.x1 * W} y={m.y1! * H} width={(m.x2! - m.x1) * W} height={(m.y2! - m.y1!) * H}
                  fill="none" stroke={color} strokeWidth={1.5 / s} opacity={0.9} />
              )}
              <circle cx={cx} cy={cy} r={r} fill={color} fillOpacity={0.88} stroke="white" strokeWidth={sw} />
              {m.number != null && (
                <text x={cx} y={cy} fill="white" fontSize={fs} fontWeight={700} textAnchor="middle" dominantBaseline="central">
                  {m.number}
                </text>
              )}
            </g>
          );
        })}
      </>
    );
  };

  return (
    <div className="flex h-[100dvh] flex-col">
      <TopBar
        title={<span>Foto #{photo.id} {sector && <span className="text-sm font-normal text-slate-400">· {sector.name}</span>}</span>}
        back={backTo}
        right={
          <div className="flex items-center gap-2">
            <div className="text-right leading-tight">
              <div className="text-2xl font-extrabold tabular-nums">{photo.count}</div>
              <div className="text-[10px] text-slate-400">pessoas</div>
            </div>
            <button className="btn-secondary px-3 py-2" onClick={() => setSheet(true)}>Detalhes</button>
          </div>
        }
      />
      {error && <div className="p-2"><ErrorBox error={error} /></div>}
      {photo.status === "error" && photo.error && <div className="p-2"><ErrorBox error={photo.error} /></div>}

      <div className="relative min-h-0 flex-1">
        <ZoomCanvas src={url.image(photo.id)} width={photo.width} height={photo.height} overlay={overlay} onTap={onTap} />
        {busy && (
          <div className="absolute inset-x-0 bottom-3 mx-auto flex w-max items-center gap-2 rounded-full bg-slate-900/90 px-4 py-2 text-sm">
            <Spinner className="text-emerald-400" /> {busy}
          </div>
        )}
      </div>

      <div className="safe-bottom space-y-2 border-t border-slate-800 bg-slate-950 px-3 pt-2">
        {mode === "edit" && (
          <p className="text-center text-xs text-slate-400">
            Toque numa marcação para remover · toque num espaço vazio para adicionar · pinça para zoom
          </p>
        )}
        {mode === "view" && <p className="text-center text-xs text-slate-400">Modo navegação: toques não alteram marcações</p>}
        {mode === "roi" ? (
          <div className="space-y-2">
            <p className="text-center text-xs text-slate-400">
              Toque nos cantos da área do setor nesta foto ({draft.length} ponto(s)). Só as marcações dentro dela contam.
            </p>
            <div className="grid grid-cols-4 gap-2">
              <button className="btn-secondary px-2" onClick={() => setMode("edit")}>Cancelar</button>
              <button className="btn-secondary px-2" disabled={!draft.length} onClick={() => setDraft((d) => d.slice(0, -1))}>Desfazer</button>
              <button className="btn-secondary px-2" disabled={!photo.roi} onClick={() => { patch({ clear_roi: true }); setMode("edit"); }}>Remover</button>
              <button className="btn-primary px-2" disabled={draft.length < 3} onClick={() => { patch({ roi: draft }); setMode("edit"); }}>Salvar</button>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-4 gap-2">
            <button className={mode === "edit" ? "btn-primary px-2" : "btn-secondary px-2"} onClick={() => setMode("edit")}>Corrigir</button>
            <button className={mode === "view" ? "btn-primary px-2" : "btn-secondary px-2"} onClick={() => setMode("view")}>Navegar</button>
            <button className="btn-secondary px-2" onClick={() => { setDraft(photo.roi ?? []); setMode("roi"); }}>Região</button>
            <button className="btn-secondary px-2" disabled={!undo.length || !!busy} onClick={undoLast}>Desfazer</button>
          </div>
        )}
        <div className="flex justify-center gap-4 pb-1 text-xs text-slate-400">
          <label className="flex items-center gap-1"><input type="checkbox" checked={showBoxes} onChange={(e) => setShowBoxes(e.target.checked)} /> caixas</label>
          <label className="flex items-center gap-1"><input type="checkbox" checked={showRemoved} onChange={(e) => setShowRemoved(e.target.checked)} /> removidas ({photo.removed_auto})</label>
          <span><span className="text-emerald-400">●</span> auto <span className="text-blue-400">●</span> manual <span className="text-slate-500">●</span> fora</span>
        </div>
      </div>

      {sheet && (
        <div className="fixed inset-0 z-30 flex items-end bg-black/60" onClick={() => setSheet(false)}>
          <div className="safe-bottom max-h-[85dvh] w-full space-y-4 overflow-y-auto rounded-t-3xl bg-slate-900 p-4" onClick={(e) => e.stopPropagation()}>
            <div className="mx-auto h-1 w-10 rounded-full bg-slate-700" />

            <section className="space-y-2">
              <h3 className="text-sm font-semibold">Setor</h3>
              <select className="input" value={photo.sector_id ?? ""}
                onChange={(e) => patch(e.target.value ? { sector_id: Number(e.target.value) } : { clear_sector: true })}>
                <option value="">Sem setor (não contabilizada)</option>
                {survey?.sectors.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
              {photo.sector_id != null && (
                <button className={isReference ? "btn-primary w-full" : "btn-secondary w-full"}
                  onClick={() => patch({ counted: !photo.counted })}>
                  {isReference ? "✓ Foto de referência do setor" : "Usar como foto de referência do setor"}
                </button>
              )}
              <p className="text-xs text-slate-400">
                Apenas uma foto por setor entra no total. Fotos do mesmo setor nunca são somadas.
              </p>
            </section>

            <section className="space-y-2">
              <h3 className="text-sm font-semibold">Contagem manual de referência (teste de precisão)</h3>
              <div className="flex gap-2">
                <input className="input" inputMode="numeric" pattern="[0-9]*" placeholder="Nº contado manualmente"
                  value={refInput} onChange={(e) => setRefInput(e.target.value.replace(/\D/g, ""))} />
                <button className="btn-secondary" onClick={() => patch(refInput === "" ? { clear_reference: true } : { reference_count: Number(refInput) })}>
                  Salvar
                </button>
              </div>
              <p className="text-xs text-slate-400">
                Conte as pessoas manualmente, sem olhar as marcações, dentro da região do setor. Usado para medir o erro
                da contagem automática.
              </p>
            </section>

            <section className="space-y-2">
              <h3 className="text-sm font-semibold">Detectar novamente</h3>
              <div className="grid grid-cols-2 gap-2">
                <select className="input" value={detectCfg.model} onChange={(e) => setDetectCfg({ ...detectCfg, model: e.target.value as ModelId })}>
                  {models.map((m) => <option key={m.id} value={m.id} disabled={!m.available}>{m.label}{m.available ? "" : " (indisponível)"}</option>)}
                  {models.length === 0 && <option value="person">Pessoas</option>}
                </select>
                <select className="input" value={detectCfg.preset} onChange={(e) => setDetectCfg({ ...detectCfg, preset: e.target.value as Preset })}>
                  <option value="max">Precisão máxima</option>
                  <option value="balanced">Equilibrado</option>
                </select>
              </div>
              <button className="btn-primary w-full" onClick={() => redetect(detectCfg.model, detectCfg.preset)}>
                Detectar (mantém marcações manuais)
              </button>
            </section>

            <section className="space-y-1 text-xs text-slate-400">
              <h3 className="text-sm font-semibold text-slate-100">Dados</h3>
              <div>Arquivo: {photo.original_name || "—"} · {photo.width}×{photo.height}px ({((photo.width * photo.height) / 1e6).toFixed(1)} MP)</div>
              {photo.taken_at && <div>Capturada em: {photo.taken_at}</div>}
              <div>Automáticas na região: {photo.auto_in_roi} · removidas: {photo.removed_auto} · adicionadas: {photo.manual_added} · fora da região: {photo.outside_roi}</div>
              {meta && (
                <div>
                  Modelo {meta.params.model} ({meta.weights}) · confiança ≥ {meta.params.confidence} · fragmentos {meta.params.slice_size}px,
                  sobreposição {Math.round(meta.params.overlap * 100)}% · {meta.slices} fragmentos · {meta.raw_count} candidatos →{" "}
                  {photo.auto_count} após supressão de duplicatas · {(meta.elapsed_ms / 1000).toFixed(1)}s em {meta.device}
                </div>
              )}
            </section>

            {!DEMO && <div className="grid grid-cols-2 gap-2">
              <a className="btn-secondary" href={url.annotated(photo.id)} download={`foto-${photo.id}-anotada.jpg`}>Baixar anotada</a>
              <a className="btn-secondary" href={url.original(photo.id)} download>Baixar original</a>
            </div>}
            <button className="btn-danger w-full"
              onClick={async () => {
                if (sure("Excluir esta foto?")) { await api.deletePhoto(photo.id); nav(backTo); }
              }}>
              Excluir foto
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  api, ask, Consolidated, DEMO, sure, loadDetectionSettings, ModelId, ModelInfo, Photo, Preset, saveDetectionSettings, Sector, url,
} from "../lib/api";
import { ErrorBox, Spinner, TopBar } from "../components/ui";

type JobState = "queued" | "uploading" | "detecting" | "done" | "error";
interface Job { key: string; name: string; sectorId: number | null; state: JobState; error?: string }

const STATUS_LABEL: Record<Sector["status"], string> = {
  ok: "OK",
  empty: "sem foto",
  needs_choice: "escolha a foto de referência",
};

export default function SurveyPage() {
  const surveyId = Number(useParams().surveyId);
  const nav = useNavigate();
  const [data, setData] = useState<Consolidated | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [settings, setSettings] = useState(loadDetectionSettings);
  const [jobs, setJobs] = useState<Job[]>([]);
  const queue = useRef<Promise<void>>(Promise.resolve());
  const settingsRef = useRef(settings);
  settingsRef.current = settings;

  const refresh = useCallback(async () => {
    try {
      setData(await api.survey(surveyId));
    } catch (e) {
      setError(String((e as Error).message));
    }
  }, [surveyId]);

  useEffect(() => {
    refresh();
    api.models().then(setModels).catch(() => undefined);
  }, [refresh]);

  const busy = jobs.some((j) => j.state !== "done" && j.state !== "error");
  useEffect(() => {
    if (!busy) return;
    const h = (e: BeforeUnloadEvent) => { e.preventDefault(); };
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, [busy]);

  function updateJob(key: string, patch: Partial<Job>) {
    setJobs((js) => js.map((j) => (j.key === key ? { ...j, ...patch } : j)));
  }

  function enqueue(files: FileList | null, sectorId: number | null) {
    if (!files || files.length === 0) return;
    const newJobs: Job[] = Array.from(files).map((f, i) => ({
      key: `${Date.now()}-${i}-${f.name}`, name: f.name || "foto", sectorId, state: "queued",
    }));
    setJobs((js) => [...js.filter((j) => j.state !== "done"), ...newJobs]);
    Array.from(files).forEach((file, i) => {
      const job = newJobs[i];
      queue.current = queue.current.then(async () => {
        let photo: Photo | null = null;
        try {
          updateJob(job.key, { state: "uploading" });
          photo = await api.upload(surveyId, file, sectorId);
          await refresh();
          updateJob(job.key, { state: "detecting" });
          const { model, preset } = settingsRef.current;
          await api.detect(photo.id, model, preset);
          updateJob(job.key, { state: "done" });
        } catch (e) {
          updateJob(job.key, { state: "error", error: String((e as Error).message) });
        }
        await refresh();
      });
    });
  }

  function setModel(model: ModelId) {
    const s = { ...settings, model }; setSettings(s); saveDetectionSettings(s);
  }
  function setPreset(preset: Preset) {
    const s = { ...settings, preset }; setSettings(s); saveDetectionSettings(s);
  }

  async function act(fn: () => Promise<Consolidated | void>) {
    setError(null);
    try {
      const r = await fn();
      if (r) setData(r); else await refresh();
    } catch (e) {
      setError(String((e as Error).message));
    }
  }

  if (!data) {
    return (
      <div>
        <TopBar title="Contagem" back="/" />
        <div className="p-4"><ErrorBox error={error} />{!error && <p className="text-slate-400">Carregando…</p>}</div>
      </div>
    );
  }

  const photosById = new Map(data.photos.map((p) => [p.id, p]));
  const unassigned = data.photos.filter((p) => p.sector_id == null);
  const headModel = models.find((m) => m.id === "head");

  return (
    <div className="mx-auto min-h-full max-w-2xl pb-28">
      <TopBar
        title={data.survey.name}
        back="/"
        right={
          <button
            className="rounded-lg px-2 py-1 text-sm text-slate-400"
            onClick={() => {
              const n = ask("Nome da contagem", data.survey.name);
              if (n && n.trim()) act(() => api.patchSurvey(surveyId, { name: n.trim() }));
            }}
          >
            Editar
          </button>
        }
      />
      <main className="space-y-4 p-4">
        <ErrorBox error={error} />

        <section className="card text-center">
          <div className="text-xs uppercase tracking-wide text-slate-400">Total consolidado</div>
          <div className="text-6xl font-extrabold tabular-nums">{data.total}</div>
          <div className={`mt-1 text-sm ${data.complete ? "text-emerald-400" : "text-amber-400"}`}>
            {data.complete ? "Contagem completa" : "Contagem incompleta"}
          </div>
          {data.survey.location && <div className="mt-1 text-xs text-slate-400">{data.survey.location}</div>}
          {data.warnings.length > 0 && (
            <ul className="mt-3 space-y-1 rounded-xl bg-amber-500/10 p-3 text-left text-xs text-amber-200">
              {data.warnings.map((w) => <li key={w}>• {w}</li>)}
            </ul>
          )}
        </section>

        <section className="card space-y-3">
          <h2 className="text-sm font-semibold">Detecção</h2>
          <div className="grid grid-cols-2 gap-2">
            <button className={settings.model === "person" ? "btn-primary" : "btn-secondary"} onClick={() => setModel("person")}>
              Pessoas
            </button>
            <button
              className={settings.model === "head" ? "btn-primary" : "btn-secondary"}
              disabled={headModel ? !headModel.available : true}
              onClick={() => setModel("head")}
            >
              Cabeças
            </button>
            <button className={settings.preset === "max" ? "btn-primary" : "btn-secondary"} onClick={() => setPreset("max")}>
              Precisão máxima
            </button>
            <button className={settings.preset === "balanced" ? "btn-primary" : "btn-secondary"} onClick={() => setPreset("balanced")}>
              Equilibrado
            </button>
          </div>
          {headModel && !headModel.available && (
            <p className="text-xs text-slate-400">
              Modelo de cabeças não instalado no servidor ({headModel.weights}). Veja scripts/train_head_model.py.
            </p>
          )}
          <p className="text-xs text-slate-400">
            Inferência por fragmentos sobre a foto em resolução original. “Precisão máxima” usa fragmentos menores e mais
            sobreposição (mais lento). Revise sempre as marcações.
          </p>
        </section>

        {jobs.length > 0 && (
          <section className="card space-y-2">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold">Processamento</h2>
              {!busy && <button className="text-xs text-slate-400" onClick={() => setJobs([])}>limpar</button>}
            </div>
            <ul className="space-y-1 text-sm">
              {jobs.map((j) => (
                <li key={j.key} className="flex items-center gap-2">
                  {(j.state === "uploading" || j.state === "detecting") && <Spinner className="text-emerald-400" />}
                  <span className="min-w-0 flex-1 truncate">{j.name}</span>
                  <span className={j.state === "error" ? "text-red-300" : "text-slate-400"}>
                    {{ queued: "na fila", uploading: "enviando…", detecting: "detectando…", done: "pronto", error: "erro" }[j.state]}
                  </span>
                </li>
              ))}
            </ul>
            {jobs.filter((j) => j.error).map((j) => (
              <p key={j.key} className="text-xs text-red-300">{j.name}: {j.error}</p>
            ))}
          </section>
        )}

        <div className="flex items-center justify-between pt-2">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-400">Setores</h2>
          <button
            className="text-sm font-semibold text-emerald-400"
            onClick={() => {
              const n = ask("Nome do setor", `Setor ${String.fromCharCode(65 + data.sectors.length)}`);
              if (n && n.trim()) act(() => api.addSector(surveyId, n.trim()));
            }}
          >
            + Setor
          </button>
        </div>

        {data.sectors.map((s) => (
          <SectorCard
            key={s.id}
            sector={s}
            photos={s.photo_ids.map((id) => photosById.get(id)!).filter(Boolean)}
            onFiles={(files) => enqueue(files, s.id)}
            onRename={() => {
              const n = ask("Nome do setor", s.name);
              if (n && n.trim()) act(() => api.renameSector(s.id, n.trim()));
            }}
            onDelete={() => {
              if (sure(`Excluir o setor "${s.name}"? As fotos ficarão sem setor.`)) act(() => api.deleteSector(s.id));
            }}
            onChoose={(photoId) => act(() => api.patchPhoto(photoId, { counted: true }).then(() => undefined))}
          />
        ))}

        {unassigned.length > 0 && (
          <section className="card space-y-3">
            <h3 className="font-semibold">Sem setor (não contabilizadas)</h3>
            <PhotoGrid photos={unassigned} referenceId={null} />
          </section>
        )}

        <section className="card space-y-3">
          <h2 className="text-sm font-semibold">Relatório e precisão</h2>
          {DEMO ? (
            <p className="rounded-xl bg-slate-800 p-3 text-xs text-slate-300">
              Relatórios HTML (para imprimir ou salvar em PDF), CSV e JSON são gerados pelo servidor e ficam disponíveis no
              app instalado.
            </p>
          ) : (
            <div className="grid grid-cols-2 gap-2">
              <a className="btn-secondary" href={url.html(surveyId)} target="_blank" rel="noreferrer">Ver relatório</a>
              <a className="btn-secondary" href={url.htmlDownload(surveyId)} download>Baixar HTML</a>
              <a className="btn-secondary" href={url.csv(surveyId)} download>Baixar CSV</a>
              <a className="btn-secondary" href={url.json(surveyId)} download={`contagem-${surveyId}.json`}>Baixar JSON</a>
            </div>
          )}
          <Link className="btn-secondary w-full" to={`/contagem/${surveyId}/precisao`}>Teste de precisão</Link>
          {!DEMO && <p className="text-xs text-slate-400">No relatório, use “Imprimir → Salvar como PDF” para gerar PDF.</p>}
        </section>

        <button
          className="btn-danger w-full"
          onClick={() => {
            if (sure("Excluir esta contagem e todas as fotos?")) api.deleteSurvey(surveyId).then(() => nav("/"));
          }}
        >
          Excluir contagem
        </button>
      </main>
    </div>
  );
}

function SectorCard(props: {
  sector: Sector; photos: Photo[];
  onFiles: (f: FileList | null) => void; onRename: () => void; onDelete: () => void; onChoose: (photoId: number) => void;
}) {
  const { sector: s, photos } = props;
  const cam = useRef<HTMLInputElement>(null);
  const imp = useRef<HTMLInputElement>(null);
  const statusColor = s.status === "ok" ? "bg-emerald-500/15 text-emerald-300" : "bg-amber-500/15 text-amber-300";
  const done = photos.filter((p) => p.status === "done");
  return (
    <section className="card space-y-3">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <button className="truncate text-left text-base font-semibold" onClick={props.onRename}>{s.name}</button>
          <div className="mt-1"><span className={`chip ${statusColor}`}>{STATUS_LABEL[s.status]}</span></div>
        </div>
        <div className="text-right">
          <div className="text-3xl font-extrabold tabular-nums">{s.count ?? "—"}</div>
          <div className="text-[10px] text-slate-400">pessoas</div>
        </div>
      </div>

      {photos.length > 0 && <PhotoGrid photos={photos} referenceId={s.reference_photo_id} />}

      {s.status === "needs_choice" && (
        <div className="space-y-2 rounded-xl bg-amber-500/10 p-3 text-xs text-amber-100">
          <p>
            Este setor tem {done.length} fotos. Fotos do mesmo setor podem se sobrepor e por isso <b>não são somadas</b>.
            Escolha a foto que cobre o setor inteiro — ou divida o setor em novos setores e delimite a região de cada foto.
          </p>
          <div className="flex flex-wrap gap-2">
            {done.map((p) => (
              <button key={p.id} className="btn-secondary px-3 py-2" onClick={() => props.onChoose(p.id)}>
                Usar foto #{p.id} ({p.count})
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="grid grid-cols-2 gap-2">
        <button className="btn-primary" onClick={() => cam.current?.click()}>📷 Fotografar</button>
        <button className="btn-secondary" onClick={() => imp.current?.click()}>🖼️ Importar</button>
      </div>
      {/* capture="environment" abre a câmera nativa em resolução máxima (iOS/Android). */}
      <input ref={cam} type="file" accept="image/*" capture="environment" hidden
        onChange={(e) => { props.onFiles(e.target.files); e.target.value = ""; }} />
      <input ref={imp} type="file" accept="image/*,.heic,.heif" multiple hidden
        onChange={(e) => { props.onFiles(e.target.files); e.target.value = ""; }} />
      <button className="text-xs text-slate-500" onClick={props.onDelete}>Excluir setor</button>
    </section>
  );
}

function PhotoGrid({ photos, referenceId }: { photos: Photo[]; referenceId: number | null }) {
  return (
    <div className="grid grid-cols-3 gap-2">
      {photos.map((p) => (
        <Link key={p.id} to={`/foto/${p.id}`} className="relative aspect-square overflow-hidden rounded-xl bg-slate-800">
          <img src={url.thumb(p.id)} alt={`Foto ${p.id}`} className="h-full w-full object-cover" loading="lazy" />
          <div className="absolute inset-x-0 bottom-0 flex items-center justify-between bg-gradient-to-t from-black/80 to-transparent px-2 pb-1 pt-4 text-xs">
            <span className="font-bold">
              {p.status === "done" ? p.count : p.status === "error" ? "erro" : <Spinner />}
            </span>
            {referenceId === p.id && <span className="chip bg-emerald-500 px-1.5 py-0.5 text-[10px] text-slate-950">ref.</span>}
          </div>
          {p.reference_count != null && (
            <span className="absolute right-1 top-1 chip bg-sky-500/80 px-1.5 py-0.5 text-[10px]">manual {p.reference_count}</span>
          )}
        </Link>
      ))}
    </div>
  );
}

import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, DEMO, SurveyListItem } from "../lib/api";
import { ErrorBox, TopBar } from "../components/ui";

export default function Home() {
  const [items, setItems] = useState<SurveyListItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [location, setLocation] = useState("");
  const [sectors, setSectors] = useState(2);
  const nav = useNavigate();

  useEffect(() => {
    api.surveys().then(setItems).catch((e) => setError(String(e.message ?? e)));
  }, []);

  async function create(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const now = new Date();
      const c = await api.createSurvey({
        name: name.trim() || `Contagem ${now.toLocaleDateString("pt-BR")} ${now.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}`,
        location: location.trim(),
        sectors: Array.from({ length: sectors }, (_, i) => `Setor ${String.fromCharCode(65 + i)}`),
      });
      nav(`/contagem/${c.survey.id}`);
    } catch (err) {
      setError(String((err as Error).message));
    }
  }

  return (
    <div className="mx-auto min-h-full max-w-2xl pb-10">
      <TopBar title="Contagem de Pessoas" />
      <main className="space-y-4 p-4">
        <ErrorBox error={error} />
        {DEMO && (
          <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/10 p-4 text-sm text-emerald-100">
            <b>Demonstração.</b> As marcações das fotos de exemplo são detecções reais do YOLO + SAHI, gravadas antes.
            Aqui você pode navegar, dar zoom, corrigir por toque, delimitar regiões e ver a contagem por setor. Fotos novas
            só são analisadas no app instalado no servidor. Nada do que você mudar aqui é salvo.
          </div>
        )}
        {!creating ? (
          <button className="btn-primary w-full py-4 text-base" onClick={() => setCreating(true)}>
            + Nova contagem
          </button>
        ) : (
          <form onSubmit={create} className="card space-y-3">
            <h2 className="font-semibold">Nova contagem</h2>
            <input className="input" placeholder="Nome (ex.: Praça Piso 2 — sábado 13h)" value={name} onChange={(e) => setName(e.target.value)} />
            <input className="input" placeholder="Local" value={location} onChange={(e) => setLocation(e.target.value)} />
            <label className="block text-sm text-slate-300">
              Setores não sobrepostos: <b>{sectors}</b>
              <input type="range" min={1} max={12} value={sectors} onChange={(e) => setSectors(+e.target.value)} className="mt-2 w-full accent-emerald-500" />
            </label>
            <p className="text-xs text-slate-400">
              Divida o ambiente em setores que não se sobrepõem (ex.: por colunas, corredores ou fileiras de mesas).
              Cada setor é contado por uma única foto; o total é a soma dos setores.
            </p>
            <div className="flex gap-2">
              <button type="button" className="btn-secondary flex-1" onClick={() => setCreating(false)}>Cancelar</button>
              <button className="btn-primary flex-1">Criar</button>
            </div>
          </form>
        )}

        <h2 className="pt-2 text-sm font-semibold uppercase tracking-wide text-slate-400">Histórico</h2>
        {items === null && !error && <p className="text-slate-400">Carregando…</p>}
        {items?.length === 0 && <p className="text-slate-400">Nenhuma contagem ainda.</p>}
        <ul className="space-y-2">
          {items?.map((s) => (
            <li key={s.id}>
              <Link to={`/contagem/${s.id}`} className="card flex items-center gap-4 active:bg-slate-800">
                <div className="min-w-0 flex-1">
                  <div className="truncate font-semibold">{s.name}</div>
                  <div className="truncate text-xs text-slate-400">
                    {s.location && `${s.location} · `}
                    {new Date(s.created_at).toLocaleString("pt-BR")} · {s.sectors} setor(es) · {s.photos} foto(s)
                  </div>
                </div>
                <div className="text-right">
                  <div className="text-2xl font-extrabold tabular-nums">{s.total}</div>
                  <div className={`text-[10px] ${s.complete ? "text-emerald-400" : "text-amber-400"}`}>
                    {s.complete ? "completa" : "incompleta"}
                  </div>
                </div>
              </Link>
            </li>
          ))}
        </ul>
        <p className="pt-6 text-center text-xs text-slate-500">
          Detecção de pessoas por visão computacional. Sem reconhecimento facial.
        </p>
      </main>
    </div>
  );
}

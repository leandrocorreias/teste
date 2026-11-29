import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, Consolidated, fmtNum, fmtPct, Metrics } from "../lib/api";
import { ErrorBox, TopBar } from "../components/ui";

function MetricsCard({ title, m }: { title: string; m: Metrics | null }) {
  return (
    <div className="card space-y-2">
      <h3 className="text-sm font-semibold">{title}</h3>
      {!m ? (
        <p className="text-xs text-slate-400">Sem fotos com contagem manual de referência.</p>
      ) : (
        <dl className="grid grid-cols-3 gap-3 text-center">
          <div><dt className="text-[10px] uppercase text-slate-400">MAE</dt><dd className="text-xl font-bold">{fmtNum(m.mae)}</dd></div>
          <div><dt className="text-[10px] uppercase text-slate-400">MAPE</dt><dd className="text-xl font-bold">{fmtPct(m.mape)}</dd></div>
          <div><dt className="text-[10px] uppercase text-slate-400">Viés</dt><dd className="text-xl font-bold">{m.bias > 0 ? "+" : ""}{fmtNum(m.bias)}</dd></div>
          <div><dt className="text-[10px] uppercase text-slate-400">RMSE</dt><dd className="font-bold">{fmtNum(m.rmse)}</dd></div>
          <div><dt className="text-[10px] uppercase text-slate-400">Exatas</dt><dd className="font-bold">{fmtPct(m.exact)}</dd></div>
          <div><dt className="text-[10px] uppercase text-slate-400">Total</dt><dd className="font-bold">{m.total_pred}/{m.total_ref}</dd></div>
        </dl>
      )}
    </div>
  );
}

export default function AccuracyPage() {
  const surveyId = Number(useParams().surveyId);
  const [data, setData] = useState<Consolidated | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.survey(surveyId).then(setData).catch((e) => setError(String(e.message))); }, [surveyId]);
  const acc = data?.accuracy;
  return (
    <div className="mx-auto max-w-2xl pb-10">
      <TopBar title="Teste de precisão" back={`/contagem/${surveyId}`} />
      <main className="space-y-4 p-4">
        <ErrorBox error={error} />
        <div className="card text-xs text-slate-300">
          <p>
            Para medir a precisão, abra uma foto, conte as pessoas <b>manualmente</b> (com zoom, sem considerar as marcações)
            e informe o número em “Detalhes → Contagem manual de referência”. O sistema compara essa referência com a contagem
            automática (antes das correções) e com a contagem final (após as correções).
          </p>
        </div>
        {acc && (
          <>
            <MetricsCard title="Automática × referência manual" m={acc.auto_vs_reference} />
            <MetricsCard title="Final (corrigida) × referência manual" m={acc.final_vs_reference} />
            <div className="card space-y-1 text-sm">
              <h3 className="font-semibold">Correções manuais</h3>
              <p>Detecções automáticas: {acc.corrections.auto_total}</p>
              <p>Removidas (falsos positivos): {acc.corrections.removed_auto}</p>
              <p>Adicionadas (falsos negativos): {acc.corrections.manual_added}</p>
              <p>Precisão estimada: <b>{fmtPct(acc.corrections.precision)}</b> · Revocação estimada: <b>{fmtPct(acc.corrections.recall)}</b></p>
            </div>
            <div className="card overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-xs text-slate-400">
                  <tr><th className="py-1">Foto</th><th>Auto</th><th>Final</th><th>Manual</th><th>Erro auto</th></tr>
                </thead>
                <tbody>
                  {acc.rows.map((r) => (
                    <tr key={r.photo_id} className="border-t border-slate-800">
                      <td className="py-2"><Link className="text-emerald-400" to={`/foto/${r.photo_id}`}>#{r.photo_id}</Link></td>
                      <td className="tabular-nums">{r.auto}</td>
                      <td className="tabular-nums">{r.final}</td>
                      <td className="tabular-nums">{r.reference ?? "—"}</td>
                      <td className="tabular-nums">{r.reference == null ? "—" : `${r.auto - r.reference > 0 ? "+" : ""}${r.auto - r.reference}`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </main>
    </div>
  );
}

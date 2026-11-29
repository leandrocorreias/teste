import { ReactNode } from "react";
import { Link } from "react-router-dom";

export function TopBar({ title, back, right }: { title: ReactNode; back?: string; right?: ReactNode }) {
  return (
    <header className="sticky top-0 z-20 flex items-center gap-2 border-b border-slate-800 bg-slate-950/90 px-3 py-3 backdrop-blur">
      {back && (
        <Link to={back} className="rounded-lg px-2 py-1 text-2xl leading-none text-slate-300" aria-label="Voltar">
          ‹
        </Link>
      )}
      <h1 className="min-w-0 flex-1 truncate text-lg font-bold">{title}</h1>
      {right}
    </header>
  );
}

export function ErrorBox({ error }: { error: string | null }) {
  if (!error) return null;
  return <div className="rounded-xl bg-red-500/15 px-4 py-3 text-sm text-red-200">{error}</div>;
}

export function Spinner({ className = "" }: { className?: string }) {
  return (
    <span
      className={`inline-block h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent ${className}`}
      aria-hidden
    />
  );
}

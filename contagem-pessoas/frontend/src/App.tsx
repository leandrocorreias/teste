import { FormEvent, useEffect, useState } from "react";
import { Route, Routes } from "react-router-dom";
import Home from "./pages/Home";
import SurveyPage from "./pages/Survey";
import PhotoEditor from "./pages/PhotoEditor";
import AccuracyPage from "./pages/Accuracy";
import { api } from "./lib/api";
import { ErrorBox } from "./components/ui";

function Login({ onOk }: { onOk: () => void }) {
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api.login(code);
      onOk();
    } catch (err) {
      setError(String((err as Error).message));
    }
  }
  return (
    <div className="mx-auto flex min-h-full max-w-sm flex-col justify-center p-6">
      <form onSubmit={submit} className="card space-y-4">
        <img src="/icon-192.png" alt="" className="mx-auto h-16 w-16 rounded-2xl" />
        <h1 className="text-center text-xl font-bold">Contagem de Pessoas</h1>
        <input className="input text-center tracking-widest" placeholder="Código de acesso" autoFocus
          autoCapitalize="none" autoCorrect="off" value={code} onChange={(e) => setCode(e.target.value)} />
        <ErrorBox error={error} />
        <button className="btn-primary w-full" disabled={!code.trim()}>Entrar</button>
      </form>
    </div>
  );
}

export default function App() {
  const [auth, setAuth] = useState<"checking" | "ok" | "login">("checking");

  useEffect(() => {
    api.auth()
      .then((a) => setAuth(!a.required || a.ok ? "ok" : "login"))
      .catch(() => setAuth("ok")); // sem conexão: deixa as telas mostrarem o erro
    const onRequired = () => setAuth("login");
    window.addEventListener("auth-required", onRequired);
    return () => window.removeEventListener("auth-required", onRequired);
  }, []);

  if (auth === "checking") return null;
  if (auth === "login") return <Login onOk={() => { setAuth("ok"); window.location.reload(); }} />;
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/contagem/:surveyId" element={<SurveyPage />} />
      <Route path="/contagem/:surveyId/precisao" element={<AccuracyPage />} />
      <Route path="/foto/:photoId" element={<PhotoEditor />} />
    </Routes>
  );
}

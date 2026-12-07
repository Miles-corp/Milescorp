import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { motion } from "framer-motion";
import { Loader2, LogIn, Sparkles } from "lucide-react";
import { useAuth } from "../auth";
import { errorMessage } from "../api";

export function LoginPage() {
  const { me, login, loading } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);

  useEffect(() => {
    document.title = "Connexion — Miles Companion";
  }, []);

  if (!loading && me) {
    const from = (location.state as { from?: string } | null)?.from || "/";
    return <Navigate to={from} replace />;
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    // Un double clic ne doit pas ouvrir deux sessions : l'état React n'est
    // pas encore à jour entre deux clics de la même frame.
    if (busyRef.current) return;
    busyRef.current = true;
    setError(null);
    setBusy(true);
    try {
      await login(username.trim(), password);
      const from = (location.state as { from?: string } | null)?.from || "/";
      navigate(from, { replace: true });
    } catch (exc) {
      setError(errorMessage(exc));
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }

  return (
    <main className="relative grid min-h-dvh place-items-center overflow-hidden px-4 py-10">
      <div className="pointer-events-none fixed inset-0 -z-10" aria-hidden="true">
        <span className="blob blob-indigo" />
        <span className="blob blob-cyan" />
        <span className="blob blob-coral" />
      </div>

      <motion.section
        initial={{ opacity: 0, y: 16 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.45, ease: [0.16, 1, 0.3, 1] }}
        className="surface w-full max-w-md p-8"
        aria-labelledby="login-title"
      >
        <div className="flex items-center gap-3">
          <span className="grid h-11 w-11 place-items-center rounded-2xl bg-gradient-to-br from-brand-600 to-lagoon-600 text-white shadow-lift">
            <Sparkles size={20} aria-hidden="true" />
          </span>
          <span className="leading-tight">
            <strong className="block text-[15px] font-bold tracking-tight">Miles Companion</strong>
            <small className="text-[11px] uppercase tracking-[0.14em] text-ink-faint">
              cockpit local
            </small>
          </span>
        </div>

        <h1 id="login-title" className="mt-7 text-3xl font-extrabold tracking-tight">
          Ouvrir la session
        </h1>
        <p className="mt-2 text-sm text-ink-soft dark:text-slate-400">
          Les comptes sont créés par un administrateur sur la box. Aucun compte public, aucun
          envoi d'e-mail, aucune ressource distante.
        </p>

        <form onSubmit={submit} className="mt-6 space-y-4">
          <div className="space-y-1.5">
            <label htmlFor="username" className="block text-xs font-medium text-ink-soft dark:text-slate-300">
              Identifiant
            </label>
            <input
              id="username"
              name="username"
              autoComplete="username"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              required
              minLength={3}
              autoFocus
              className="w-full rounded-2xl border border-slate-900/10 bg-white/80 px-4 py-3 text-sm outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 dark:border-white/10 dark:bg-white/[0.04]"
            />
          </div>

          <div className="space-y-1.5">
            <label htmlFor="password" className="block text-xs font-medium text-ink-soft dark:text-slate-300">
              Mot de passe
            </label>
            <input
              id="password"
              name="password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
              minLength={12}
              className="w-full rounded-2xl border border-slate-900/10 bg-white/80 px-4 py-3 text-sm outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 dark:border-white/10 dark:bg-white/[0.04]"
            />
          </div>

          {error ? (
            <p role="alert" className="rounded-2xl bg-rose-50 px-4 py-2.5 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-300">
              {error}
            </p>
          ) : null}

          <button
            type="submit"
            disabled={busy}
            className="inline-flex w-full items-center justify-center gap-2 rounded-pill bg-gradient-to-r from-brand-600 to-lagoon-600 px-5 py-3 text-sm font-semibold text-white shadow-lift transition hover:-translate-y-0.5 disabled:opacity-70"
          >
            {busy ? (
              <Loader2 size={16} className="animate-spin" aria-hidden="true" />
            ) : (
              <LogIn size={16} aria-hidden="true" />
            )}
            {busy ? "Connexion…" : "Se connecter"}
          </button>
        </form>

        <p className="mt-5 text-center text-xs">
          <Link to="/presentation" className="text-brand-700 underline-offset-2 hover:underline dark:text-brand-300">
            Découvrir Miles Companion
          </Link>
        </p>

        <p className="mt-4 rounded-2xl bg-white/60 px-4 py-3 text-[11px] leading-relaxed text-ink-faint dark:bg-white/[0.03]">
          Première installation :{" "}
          <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10.5px] dark:bg-white/10">
            python -m app.interface.companion.auth add &lt;identifiant&gt; --role admin
          </code>
        </p>
      </motion.section>

      <p className="mt-6 text-center text-[11px] text-ink-faint">
        Écoute locale uniquement · <code className="font-mono">127.0.0.1</code> · aucune requête
        sortante
      </p>
    </main>
  );
}

import { useState } from "react";
import type { FormEvent } from "react";
import { motion } from "framer-motion";
import { KeyRound, Loader2, Sparkles } from "lucide-react";
import { errorMessage } from "../api";
import { useAuth } from "../auth";

export function GatePage() {
  const { submitGate } = useAuth();
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await submitGate(code.trim());
    } catch (exc) {
      setError(errorMessage(exc));
    } finally {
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

        <h1 className="mt-7 text-3xl font-extrabold tracking-tight">Code de la box</h1>
        <p className="mt-2 text-sm text-ink-soft dark:text-slate-400">
          Saisissez le code fourni avec la box (fichier d'identifiants ou QR code). Il est lié à
          cette box et ne change pas.
        </p>

        <form onSubmit={submit} className="mt-6 space-y-4">
          <div className="space-y-1.5">
            <label htmlFor="gate-code" className="block text-xs font-medium text-ink-soft dark:text-slate-300">
              Code
            </label>
            <input
              id="gate-code"
              value={code}
              onChange={(event) => setCode(event.target.value.toUpperCase())}
              autoFocus
              autoComplete="off"
              spellCheck={false}
              inputMode="text"
              maxLength={16}
              className="w-full rounded-2xl border border-slate-900/10 bg-white/80 px-4 py-3 font-mono text-lg tracking-[0.2em] outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 dark:border-white/10 dark:bg-white/[0.04]"
            />
          </div>

          {error ? (
            <p role="alert" className="rounded-2xl bg-rose-50 px-4 py-2.5 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-300">
              {error}
            </p>
          ) : null}

          <button
            type="submit"
            disabled={busy || code.trim().length < 4}
            className="inline-flex w-full items-center justify-center gap-2 rounded-pill bg-gradient-to-r from-brand-600 to-lagoon-600 px-5 py-3 text-sm font-semibold text-white shadow-lift transition hover:-translate-y-0.5 disabled:opacity-60"
          >
            {busy ? (
              <Loader2 size={16} className="animate-spin" aria-hidden="true" />
            ) : (
              <KeyRound size={16} aria-hidden="true" />
            )}
            {busy ? "Vérification…" : "Entrer"}
          </button>
        </form>

        <p className="mt-5 text-[11px] leading-relaxed text-ink-faint">
          Le code se trouve dans <code className="font-mono">releases/miles-box-credentials.txt</code>{" "}
          (ligne <code className="font-mono">pair_code</code>) et dans le QR fourni avec l'ISO.
        </p>
      </motion.section>
    </main>
  );
}

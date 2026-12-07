import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import { CheckCircle2, Link2, Loader2, QrCode, Sparkles } from "lucide-react";
import { api, errorMessage } from "../api";

type Status = { state: "idle" | "busy" | "done" | "error"; message?: string; box?: string };

function hashToken(): string {
  return new URLSearchParams(window.location.hash.replace(/^#/, "")).get("t") || "";
}

export function PairPage() {
  const [token] = useState(hashToken);
  const [label, setLabel] = useState("");
  const [status, setStatus] = useState<Status>({ state: "idle" });

  useEffect(() => {
    document.title = "Appairer un appareil — Miles Companion";
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setStatus({ state: "busy" });
    try {
      const result = await api.pair(token, label.trim());
      setStatus({ state: "done", box: result.box.name, message: result.device.label });
    } catch (exc) {
      setStatus({ state: "error", message: errorMessage(exc) });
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
              appairage
            </small>
          </span>
        </div>

        <h1 className="mt-7 text-3xl font-extrabold tracking-tight">
          {status.state === "done" ? "Appareil associé" : "Associer cet appareil"}
        </h1>

        {!token ? (
          <>
            <p className="mt-2 text-sm text-ink-soft dark:text-slate-400">
              Ce lien ne contient aucun code d'appairage. Scannez le QR code fourni avec le boîtier
              avec l'appareil photo du téléphone.
            </p>
            <Link
              to="/"
              className="mt-6 inline-flex items-center gap-2 rounded-pill bg-gradient-to-r from-brand-600 to-lagoon-600 px-5 py-3 text-sm font-semibold text-white shadow-lift"
            >
              <QrCode size={16} aria-hidden="true" />
              Revenir à l'accueil
            </Link>
          </>
        ) : status.state === "done" ? (
          <>
            <p className="mt-2 flex items-start gap-2 text-sm text-ink-soft dark:text-slate-400">
              <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-emerald-600" aria-hidden="true" />
              Cet appareil est désormais associé à <strong>{status.box}</strong>
              {status.message ? ` (${status.message})` : ""}.
            </p>
            <p className="mt-3 text-xs text-ink-faint">
              L'association ne donne aucun accès : la connexion à l'interface reste protégée par
              votre identifiant et votre mot de passe.
            </p>
            <Link
              to="/connexion"
              className="mt-6 inline-flex items-center gap-2 rounded-pill bg-gradient-to-r from-brand-600 to-lagoon-600 px-5 py-3 text-sm font-semibold text-white shadow-lift"
            >
              Se connecter
            </Link>
          </>
        ) : (
          <form onSubmit={submit} className="mt-4 space-y-4">
            <p className="text-sm text-ink-soft dark:text-slate-400">
              Le QR code prouve que vous avez le boîtier en main. Donnez un nom à cet appareil pour
              le reconnaître dans la liste des appareils associés.
            </p>
            <div className="space-y-1.5">
              <label htmlFor="device-label" className="block text-xs font-medium text-ink-soft dark:text-slate-300">
                Nom de l'appareil (facultatif)
              </label>
              <input
                id="device-label"
                name="label"
                value={label}
                onChange={(event) => setLabel(event.target.value)}
                placeholder="Ex. : Téléphone du salon"
                maxLength={40}
                autoComplete="off"
                className="w-full rounded-2xl border border-slate-900/10 bg-white/80 px-4 py-3 text-sm outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 dark:border-white/10 dark:bg-white/[0.04]"
              />
            </div>
            {status.state === "error" ? (
              <p role="alert" className="rounded-2xl bg-rose-50 px-4 py-2.5 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-300">
                {status.message}
              </p>
            ) : null}
            <button
              type="submit"
              disabled={status.state === "busy"}
              className="inline-flex w-full items-center justify-center gap-2 rounded-pill bg-gradient-to-r from-brand-600 to-lagoon-600 px-5 py-3 text-sm font-semibold text-white shadow-lift transition hover:-translate-y-0.5 disabled:opacity-70"
            >
              {status.state === "busy" ? (
                <Loader2 size={16} className="animate-spin" aria-hidden="true" />
              ) : (
                <Link2 size={16} aria-hidden="true" />
              )}
              {status.state === "busy" ? "Association…" : "Associer cet appareil"}
            </button>
          </form>
        )}

        <p className="mt-5 text-[11px] leading-relaxed text-ink-faint">
          Jeton lu dans le lien, jamais envoyé dans l'URL au serveur. Un appareil associé peut être
          retiré à tout moment depuis la page Connecter la box.
        </p>
      </motion.section>
    </main>
  );
}

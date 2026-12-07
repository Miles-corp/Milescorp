import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import { Loader2, RefreshCw, ShieldCheck, Terminal } from "lucide-react";
import { api, errorMessage } from "../api";
import type { AccessEntry, AuditEvent } from "../types";
import { formatDate } from "../format";
import { useAuth } from "../auth";

export function JournalPage() {
  const { me } = useAuth();
  const dev = Boolean(me?.preferences.dev_mode);
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [access, setAccess] = useState<AccessEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<"audit" | "access">("audit");

  const load = useCallback(async () => {
    if (!dev) return;
    setLoading(true);
    setError(null);
    try {
      const [auditResult, accessResult] = await Promise.all([api.journal(), api.accessLog()]);
      setEvents(auditResult.events);
      setAccess(accessResult.entries);
    } catch (exc) {
      setError(errorMessage(exc));
    } finally {
      setLoading(false);
    }
  }, [dev]);

  useEffect(() => {
    document.title = "Journal — Miles Companion";
    void load();
  }, [load]);

  if (!dev) {
    return (
      <>
        <h1 className="text-3xl font-extrabold tracking-tight">Mode développeur requis</h1>
        <p className="mt-3 rounded-2xl bg-amber-50 px-4 py-3 text-sm text-amber-800 dark:bg-amber-500/10 dark:text-amber-300">
          Le journal d'audit et le journal d'accès ne sont visibles qu'en mode développeur.{" "}
          <Link to="/reglages" className="underline">
            Activer le mode développeur
          </Link>
          .
        </p>
      </>
    );
  }

  return (
    <>
      <motion.header
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.4, ease: [0.16, 1, 0.3, 1] }}
        className="mb-8 flex flex-wrap items-end justify-between gap-4"
      >
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-brand-600 dark:text-brand-300">
            Journal
          </p>
          <h1 className="mt-1 text-3xl font-extrabold tracking-tight">Ce que le site a réellement fait</h1>
          <p className="mt-2 max-w-3xl text-sm text-ink-soft dark:text-slate-400">
            Événements expurgés : aucune clé, aucun jeton, aucun cookie, aucun corps de requête. Les
            comptes non administrateurs ne voient que leurs propres événements d'audit.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-pill border border-slate-900/10 bg-white/80 px-4 py-2 text-sm font-medium transition hover:-translate-y-0.5 disabled:opacity-60 dark:border-white/10 dark:bg-white/5"
        >
          {loading ? (
            <Loader2 size={15} className="animate-spin" aria-hidden="true" />
          ) : (
            <RefreshCw size={15} aria-hidden="true" />
          )}
          Rafraîchir
        </button>
      </motion.header>

      {error ? (
        <p role="alert" className="mb-5 rounded-2xl bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-300">
          {error}
        </p>
      ) : null}

      <div className="mb-4 inline-flex rounded-pill border border-slate-900/10 bg-white/70 p-1 dark:border-white/10 dark:bg-white/5">
        {[
          ["audit", `Audit (${events.length})`],
          ["access", `Accès HTTP (${access.length})`],
        ].map(([value, label]) => (
          <button
            key={value}
            type="button"
            onClick={() => setTab(value as "audit" | "access")}
            aria-pressed={tab === value}
            className={`rounded-pill px-4 py-1.5 text-xs font-medium transition ${
              tab === value
                ? "bg-brand-600 text-white shadow-soft"
                : "text-ink-soft hover:text-ink dark:text-slate-300"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "audit" ? (
        <section className="surface overflow-hidden">
          <header className="flex items-center gap-2 border-b border-slate-900/5 px-5 py-4 dark:border-white/5">
            <ShieldCheck size={16} className="text-brand-600 dark:text-brand-300" aria-hidden="true" />
            <h2 className="text-sm font-bold">Événements d'audit</h2>
            <span className="text-xs text-ink-faint">du plus récent au plus ancien</span>
          </header>
          {events.length === 0 && !loading ? (
            <p className="px-5 py-8 text-sm text-ink-faint">Aucun événement enregistré.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-white/60 text-[11px] uppercase tracking-[0.1em] text-ink-faint dark:bg-white/[0.03]">
                  <tr>
                    <th className="px-5 py-2.5 font-medium">Date</th>
                    <th className="px-3 py-2.5 font-medium">Compte</th>
                    <th className="px-3 py-2.5 font-medium">Événement</th>
                    <th className="px-3 py-2.5 font-medium">Cible</th>
                    <th className="px-5 py-2.5 font-medium">Résultat</th>
                  </tr>
                </thead>
                <tbody>
                  {events.map((event) => (
                    <tr key={event.id} className="border-t border-slate-900/5 dark:border-white/5">
                      <td className="tabular px-5 py-2.5 text-xs text-ink-faint">{formatDate(event.at)}</td>
                      <td className="px-3 py-2.5">{event.account || "—"}</td>
                      <td className="px-3 py-2.5">
                        <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] dark:bg-white/10">
                          {event.event}
                        </code>
                      </td>
                      <td className="px-3 py-2.5 text-xs">{event.target || "—"}</td>
                      <td className="px-5 py-2.5">
                        <span
                          className={`rounded-pill px-2.5 py-0.5 text-[11px] font-medium ${
                            event.outcome === "ok"
                              ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-300"
                              : event.outcome === "refus"
                                ? "bg-rose-50 text-rose-700 dark:bg-rose-500/10 dark:text-rose-300"
                                : "bg-slate-100 text-slate-600 dark:bg-white/5 dark:text-slate-300"
                          }`}
                        >
                          {event.outcome}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      ) : (
        <section className="surface overflow-hidden">
          <header className="flex items-center gap-2 border-b border-slate-900/5 px-5 py-4 dark:border-white/5">
            <Terminal size={16} className="text-brand-600 dark:text-brand-300" aria-hidden="true" />
            <h2 className="text-sm font-bold">Journal d'accès</h2>
            <span className="text-xs text-ink-faint">anneau mémoire de 500 requêtes, sans secret</span>
          </header>
          {access.length === 0 && !loading ? (
            <p className="px-5 py-8 text-sm text-ink-faint">
              Aucune requête enregistrée depuis le démarrage.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-white/60 text-[11px] uppercase tracking-[0.1em] text-ink-faint dark:bg-white/[0.03]">
                  <tr>
                    <th className="px-5 py-2.5 font-medium">Heure</th>
                    <th className="px-3 py-2.5 font-medium">Méthode</th>
                    <th className="px-3 py-2.5 font-medium">Chemin</th>
                    <th className="px-3 py-2.5 font-medium">Statut</th>
                    <th className="px-3 py-2.5 font-medium">Compte</th>
                    <th className="px-5 py-2.5 font-medium">Durée</th>
                  </tr>
                </thead>
                <tbody>
                  {access.map((entry, index) => (
                    <tr key={`${entry.at}-${index}`} className="border-t border-slate-900/5 dark:border-white/5">
                      <td className="tabular px-5 py-2.5 text-xs text-ink-faint">{formatDate(entry.at)}</td>
                      <td className="px-3 py-2.5">{entry.method}</td>
                      <td className="px-3 py-2.5 font-mono text-xs">{entry.path}</td>
                      <td className="px-3 py-2.5">{entry.status}</td>
                      <td className="px-3 py-2.5">{entry.account || "—"}</td>
                      <td className="tabular px-5 py-2.5 text-xs">{entry.duration_ms} ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </>
  );
}

import { useCallback, useEffect, useMemo, useState } from "react";
import { motion } from "framer-motion";
import { CheckCheck, HelpCircle, Loader2, RefreshCw, Sparkles } from "lucide-react";
import { api, errorMessage } from "../api";
import type { MemoryItem } from "../types";
import { formatDate, memoryKind } from "../format";

const FILTERS: [string, string][] = [
  ["all", "Tout"],
  ["fait", "Faits"],
  ["hypothese", "Hypothèses"],
  ["inconnu", "Non qualifiés"],
];

export function MemoryPage() {
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [available, setAvailable] = useState(true);
  const [message, setMessage] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [kind, setKind] = useState("all");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await api.memory();
      setAvailable(result.available);
      setItems(result.memories || []);
      setMessage(result.error || null);
    } catch (exc) {
      setError(errorMessage(exc));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    document.title = "Mémoire — Miles Companion";
    void load();
  }, [load]);

  const counts = useMemo(() => {
    const result: Record<string, number> = {};
    for (const item of items) {
      const key = item.kind || "inconnu";
      result[key] = (result[key] || 0) + 1;
    }
    return result;
  }, [items]);

  const visible = items.filter((item) => kind === "all" || (item.kind || "inconnu") === kind);

  const kpis = [
    { label: "Faits", value: counts["fait"] || 0, hint: "validés par un humain", icon: CheckCheck },
    { label: "Hypothèses", value: counts["hypothese"] || 0, hint: "à confirmer ou infirmer", icon: HelpCircle },
    { label: "Non qualifiés", value: counts["inconnu"] || 0, hint: "aucune qualification automatique", icon: Sparkles },
  ];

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
            Mémoire
          </p>
          <h1 className="mt-1 text-3xl font-extrabold tracking-tight">Souvenirs explicites</h1>
          <p className="mt-2 max-w-3xl text-sm text-ink-soft dark:text-slate-400">
            Cette vue lit la mémoire locale de MILES : nature du souvenir, catégorie, importance et
            date. Les liens de contradiction et leur confirmation restent en CLI.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-pill border border-slate-900/10 bg-white/80 px-4 py-2 text-sm font-medium transition hover:-translate-y-0.5 hover:shadow-soft disabled:opacity-60 dark:border-white/10 dark:bg-white/5"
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
        <div role="alert" className="mb-5 flex items-center gap-3 rounded-2xl bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-300">
          {error}
          <button
            type="button"
            onClick={() => void load()}
            className="ml-auto rounded-pill border border-current/30 px-3 py-1 text-xs"
          >
            Réessayer
          </button>
        </div>
      ) : null}

      {!available && message ? (
        <p role="status" className="mb-5 rounded-2xl bg-amber-50 px-4 py-3 text-sm text-amber-800 dark:bg-amber-500/10 dark:text-amber-300">
          {message}
        </p>
      ) : null}

      <div className="mb-6 grid gap-4 sm:grid-cols-3">
        {kpis.map((kpi, index) => (
          <motion.div
            key={kpi.label}
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35, delay: 0.05 * index, ease: [0.16, 1, 0.3, 1] }}
            className="surface p-5"
          >
            <p className="flex items-center gap-2 text-xs font-medium uppercase tracking-[0.12em] text-ink-faint">
              <kpi.icon size={14} aria-hidden="true" />
              {kpi.label}
            </p>
            <p className="tabular mt-2 text-3xl font-extrabold leading-none">{kpi.value}</p>
            <p className="mt-1 text-xs text-ink-faint">{kpi.hint}</p>
          </motion.div>
        ))}
      </div>

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-bold tracking-tight">Historique</h2>
        <div className="flex flex-wrap gap-1 rounded-pill border border-slate-900/10 bg-white/70 p-1 dark:border-white/10 dark:bg-white/5">
          {FILTERS.map(([value, label]) => (
            <button
              key={value}
              type="button"
              onClick={() => setKind(value)}
              aria-pressed={kind === value}
              className={`rounded-pill px-3.5 py-1.5 text-xs font-medium transition ${
                kind === value
                  ? "bg-brand-600 text-white shadow-soft"
                  : "text-ink-soft hover:text-ink dark:text-slate-300"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {visible.length === 0 && !loading ? (
        <p className="rounded-2xl border border-dashed border-slate-900/10 px-5 py-8 text-center text-sm text-ink-faint dark:border-white/10">
          Aucun souvenir dans cette vue. La mémoire ne contient que ce qui a été explicitement
          mémorisé.
        </p>
      ) : (
        <ol className="space-y-3">
          {visible.map((item, index) => {
            const isFact = item.kind === "fait";
            return (
              <motion.li
                key={String(item.id)}
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.3, delay: Math.min(index, 5) * 0.04 }}
                className="surface flex gap-4 p-5"
              >
                <span
                  className={`grid h-10 w-10 shrink-0 place-items-center rounded-2xl ${
                    isFact
                      ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300"
                      : "bg-amber-50 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300"
                  }`}
                  aria-hidden="true"
                >
                  {isFact ? <CheckCheck size={18} /> : <HelpCircle size={18} />}
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`rounded-pill px-2.5 py-0.5 text-[11px] font-medium ${
                        isFact
                          ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-300"
                          : item.kind === "hypothese"
                            ? "bg-amber-50 text-amber-800 dark:bg-amber-500/10 dark:text-amber-300"
                            : "bg-slate-100 text-slate-600 dark:bg-white/5 dark:text-slate-300"
                      }`}
                    >
                      {memoryKind(item.kind)}
                    </span>
                    <span className="text-[11px] text-ink-faint">
                      {formatDate(item.created_at as string | number | undefined)} ·{" "}
                      {String(item.category || "sans catégorie")} · importance{" "}
                      {String(item.importance ?? "?")}
                    </span>
                  </div>
                  <p className="mt-2 text-sm leading-relaxed">{String(item.content || "")}</p>
                </div>
              </motion.li>
            );
          })}
        </ol>
      )}

      <p className="mt-5 text-[11px] leading-relaxed text-ink-faint">
        Les liens <code className="font-mono">duplique</code> / <code className="font-mono">contradit</code>{" "}
        et leur confirmation humaine sont disponibles en CLI (<code className="font-mono">/contradictions</code>,{" "}
        <code className="font-mono">/confirmer</code>). Aucune route web ne les expose aujourd'hui :
        cette page ne les invente pas.
      </p>
    </>
  );
}

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "framer-motion";
import type { LucideIcon } from "lucide-react";
import {
  CalendarClock,
  Check,
  CheckCircle2,
  ChevronRight,
  CircleAlert,
  Clock3,
  ListChecks,
  ListOrdered,
  Loader2,
  MessageCircleQuestion,
  MinusCircle,
  Play,
  PlugZap,
  RefreshCw,
  Rocket,
  SearchX,
  ShieldAlert,
  Wrench,
  X,
} from "lucide-react";
import { api, errorMessage } from "../api";
import type { Mission } from "../types";
import { formatDate, missionLabel, missionTone, summarizeResult } from "../format";
import { useAuth } from "../auth";
import { useToast } from "../toast";

type Tone = "ok" | "warn" | "error" | "muted" | "accent";

const TONE_CLASSES: Record<Tone, string> = {
  ok: "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-600/15 dark:bg-emerald-500/10 dark:text-emerald-300 dark:ring-emerald-400/20",
  warn: "bg-amber-50 text-amber-800 ring-1 ring-amber-600/20 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-400/20",
  error:
    "bg-rose-50 text-rose-700 ring-1 ring-rose-600/15 dark:bg-rose-500/10 dark:text-rose-300 dark:ring-rose-400/20",
  muted:
    "bg-slate-100 text-slate-600 ring-1 ring-slate-900/10 dark:bg-white/5 dark:text-slate-300 dark:ring-white/10",
  accent:
    "bg-brand-50 text-brand-700 ring-1 ring-brand-600/15 dark:bg-brand-600/15 dark:text-brand-100 dark:ring-brand-500/20",
};

const STATE_ICONS: Record<Tone, LucideIcon> = {
  ok: CheckCircle2,
  warn: Clock3,
  error: CircleAlert,
  muted: MinusCircle,
  accent: Play,
};

function StatePill({ state }: { state: string }) {
  const tone = missionTone(state);
  const Icon = STATE_ICONS[tone];
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-pill px-2.5 py-1 text-[11px] font-semibold ${TONE_CLASSES[tone]}`}
    >
      <Icon size={12} aria-hidden="true" />
      {missionLabel(state)}
    </span>
  );
}

type ConfirmVariant = "primary" | "danger" | "ghost";

const CONFIRM_VARIANTS: Record<ConfirmVariant, string> = {
  primary: "bg-brand-600 text-white shadow-soft hover:bg-brand-700",
  danger: "bg-coral-600 text-white shadow-soft hover:bg-coral-500",
  ghost:
    "border border-slate-900/10 bg-white/70 text-ink hover:bg-white dark:border-white/10 dark:bg-white/5 dark:text-slate-100 dark:hover:bg-white/10",
};

function Portal({ children }: { children: React.ReactNode }) {
  return createPortal(children, document.body);
}

function ConfirmButton({
  action,
  payload,
  label,
  icon: Icon = Play,
  variant = "primary",
  disabled = false,
  block = false,
  onDone,
}: {
  action: string;
  payload: Record<string, unknown>;
  label: string;
  icon?: LucideIcon;
  variant?: ConfirmVariant;
  disabled?: boolean;
  block?: boolean;
  onDone?: () => void;
}) {
  const toast = useToast();
  const titleId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const initialFocusRef = useRef<HTMLButtonElement>(null);
  const [pending, setPending] = useState<{ token: string; confirmation: string } | null>(null);
  const [preparing, setPreparing] = useState(false);
  const [executing, setExecuting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Même flux que ConfirmAction : préparation du jeton, puis exécution confirmée.
  async function prepare() {
    setPreparing(true);
    setError(null);
    try {
      const result = await api.prepare(action, payload);
      setPending({ token: result.token, confirmation: result.confirmation });
    } catch (exc) {
      setError(errorMessage(exc));
      toast.show(errorMessage(exc), "error");
    } finally {
      setPreparing(false);
    }
  }

  async function execute() {
    if (!pending) return;
    setExecuting(true);
    try {
      const result = await api.execute(pending.token, payload);
      toast.show(summarizeResult(result.result), "ok");
      setPending(null);
      onDone?.();
    } catch (exc) {
      setError(errorMessage(exc));
      toast.show(errorMessage(exc), "error");
    } finally {
      setExecuting(false);
    }
  }

  useEffect(() => {
    if (!pending) return;
    const previous = document.activeElement as HTMLElement | null;
    const frame = window.requestAnimationFrame(() => initialFocusRef.current?.focus());
    return () => {
      window.cancelAnimationFrame(frame);
      previous?.focus();
    };
  }, [pending]);

  useEffect(() => {
    if (!pending) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        if (!executing) {
          event.preventDefault();
          setPending(null);
        }
        return;
      }
      if (event.key !== "Tab" || !dialogRef.current) return;
      const nodes = Array.from(
        dialogRef.current.querySelectorAll<HTMLElement>("button:not([disabled])"),
      );
      if (nodes.length === 0) return;
      const first = nodes[0];
      const last = nodes[nodes.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [pending, executing]);

  return (
    <>
      <button
        type="button"
        onClick={() => void prepare()}
        disabled={disabled || preparing}
        title={label}
        className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-pill px-5 text-sm font-semibold transition disabled:cursor-not-allowed disabled:opacity-50 ${CONFIRM_VARIANTS[variant]} ${block ? "w-full" : ""}`}
      >
        {preparing ? (
          <Loader2 size={16} className="motion-safe:animate-spin" aria-hidden="true" />
        ) : (
          <Icon size={16} aria-hidden="true" />
        )}
        {preparing ? "Préparation…" : label}
      </button>

      {pending ? (
        <Portal>
          <div
            role="presentation"
            className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4 backdrop-blur-sm"
            onMouseDown={() => {
              if (!executing) setPending(null);
            }}
          >
            <div
              ref={dialogRef}
              role="dialog"
              aria-modal="true"
              aria-labelledby={titleId}
              onMouseDown={(event) => event.stopPropagation()}
              className="max-h-[calc(100dvh_-_2rem)] w-full max-w-md overflow-y-auto rounded-card border border-slate-900/10 bg-white p-6 shadow-lift dark:border-white/10 dark:bg-[#0d1017]"
            >
              <div className="flex items-start gap-3">
                <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-amber-100 text-amber-700 dark:bg-amber-500/15 dark:text-amber-300">
                  <ShieldAlert size={18} aria-hidden="true" />
                </span>
                <div className="min-w-0 flex-1">
                  <h2 id={titleId} className="text-base font-bold tracking-tight">
                    Confirmation
                  </h2>
                  <p className="mt-0.5 text-xs text-ink-faint">
                    Une vérification avant l&apos;action réelle.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setPending(null)}
                  disabled={executing}
                  aria-label="Fermer la confirmation"
                  className="grid h-11 w-11 shrink-0 place-items-center rounded-full text-ink-faint transition hover:bg-slate-100 disabled:opacity-50 dark:hover:bg-white/10"
                >
                  <X size={18} aria-hidden="true" />
                </button>
              </div>

              <p className="mt-4 break-words rounded-2xl border border-slate-900/5 bg-slate-50 px-4 py-3 text-sm leading-relaxed dark:border-white/5 dark:bg-white/[0.04] dark:text-slate-200">
                {pending.confirmation}
              </p>
              <p className="mt-2 text-xs leading-relaxed text-ink-faint">
                L&apos;action est réellement exécutée après confirmation ; le jeton est à usage
                unique et expire en 60 secondes.
              </p>
              {error ? (
                <p
                  role="alert"
                  className="mt-3 rounded-xl bg-rose-50 px-3 py-2 text-xs text-rose-700 dark:bg-rose-500/10 dark:text-rose-300"
                >
                  {error}
                </p>
              ) : null}

              <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
                <button
                  ref={initialFocusRef}
                  type="button"
                  onClick={() => setPending(null)}
                  disabled={executing}
                  className="inline-flex min-h-11 items-center justify-center rounded-pill border border-slate-900/10 px-5 text-sm font-medium transition hover:bg-slate-50 disabled:opacity-50 dark:border-white/10 dark:hover:bg-white/5"
                >
                  Annuler
                </button>
                <button
                  type="button"
                  onClick={() => void execute()}
                  disabled={executing}
                  className="inline-flex min-h-11 items-center justify-center gap-2 rounded-pill bg-brand-600 px-5 text-sm font-semibold text-white transition hover:bg-brand-700 disabled:opacity-60"
                >
                  {executing ? (
                    <Loader2 size={16} className="motion-safe:animate-spin" aria-hidden="true" />
                  ) : (
                    <Check size={16} aria-hidden="true" />
                  )}
                  {executing ? "Exécution…" : "Confirmer"}
                </button>
              </div>
            </div>
          </div>
        </Portal>
      ) : null}
    </>
  );
}

export function MissionsPage() {
  const { me } = useAuth();
  const reduce = useReducedMotion();
  const [missions, setMissions] = useState<Mission[]>([]);
  const [available, setAvailable] = useState(true);
  const [message, setMessage] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [objective, setObjective] = useState("");
  const [filter, setFilter] = useState("all");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await api.missions();
      setAvailable(result.available);
      setMissions(result.missions || []);
      setMessage(result.error || null);
    } catch (exc) {
      setError(errorMessage(exc));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    document.title = "Missions — Miles Companion";
    void load();
  }, [load]);

  const visible = missions.filter((mission) => {
    if (filter === "active") return !["completed", "failed", "cancelled"].includes(mission.state);
    if (filter === "done") return ["completed", "failed", "cancelled"].includes(mission.state);
    return true;
  });

  const activeCount = missions.filter(
    (mission) => !["completed", "failed", "cancelled"].includes(mission.state),
  ).length;
  const pendingCount = missions.filter((mission) => mission.pending).length;
  const summary = pendingCount
    ? `${pendingCount} mission${pendingCount > 1 ? "s" : ""} attend${
        pendingCount > 1 ? "ent" : ""
      } votre réponse · ${activeCount} en cours · ${missions.length} au total.`
    : `${activeCount} mission${activeCount > 1 ? "s" : ""} en cours · ${missions.length} au total.`;

  return (
    <>
      <motion.header
        initial={reduce ? false : { opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: reduce ? 0 : 0.4, ease: [0.16, 1, 0.3, 1] }}
        className="mb-8 flex flex-wrap items-end justify-between gap-4"
      >
        <div className="min-w-0">
          <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-brand-600 dark:text-brand-100">
            Missions
          </p>
          <h1 className="mt-1 text-3xl font-extrabold tracking-tight text-balance sm:text-4xl">
            Missions et routines
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-ink-soft dark:text-slate-400">
            Chaque mission affiche son état réel, ses étapes et les notes écrites. Les actions
            passent par une confirmation explicite.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          className="inline-flex min-h-11 items-center gap-2 rounded-pill border border-slate-900/10 bg-white/80 px-4 text-sm font-medium transition motion-safe:hover:-translate-y-0.5 hover:shadow-soft disabled:opacity-60 dark:border-white/10 dark:bg-white/5"
        >
          <RefreshCw
            size={15}
            aria-hidden="true"
            className={loading ? "motion-safe:animate-spin" : ""}
          />
          {loading ? "Lecture…" : "Rafraîchir"}
        </button>
      </motion.header>

      {error ? (
        <div
          role="alert"
          className="mb-5 flex flex-wrap items-center gap-3 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800 dark:border-rose-500/20 dark:bg-rose-500/10 dark:text-rose-200"
        >
          <CircleAlert size={18} aria-hidden="true" className="shrink-0" />
          <span className="min-w-0 flex-1">{error}</span>
          <button
            type="button"
            onClick={() => void load()}
            className="inline-flex min-h-11 items-center gap-2 rounded-pill border border-rose-300/70 px-4 text-xs font-semibold transition hover:bg-rose-100 dark:border-rose-400/30 dark:hover:bg-rose-500/10"
          >
            <RefreshCw size={14} aria-hidden="true" />
            Réessayer
          </button>
        </div>
      ) : null}

      {!available && message ? (
        <p
          role="status"
          className="mb-5 flex items-start gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900 dark:border-amber-500/20 dark:bg-amber-500/10 dark:text-amber-200"
        >
          <PlugZap size={18} aria-hidden="true" className="mt-0.5 shrink-0" />
          <span className="min-w-0">{message}</span>
        </p>
      ) : null}

      {!loading ? (
        <p
          role="status"
          className={`mb-5 flex items-start gap-3 rounded-2xl border px-4 py-3 text-sm ${
            pendingCount
              ? "border-amber-200 bg-amber-50 text-amber-900 dark:border-amber-500/20 dark:bg-amber-500/10 dark:text-amber-200"
              : "border-slate-900/5 bg-white/60 text-ink-soft dark:border-white/5 dark:bg-white/[0.03] dark:text-slate-400"
          }`}
        >
          {pendingCount ? (
            <MessageCircleQuestion
              size={18}
              aria-hidden="true"
              className="mt-0.5 shrink-0 text-amber-600 dark:text-amber-300"
            />
          ) : (
            <ListChecks
              size={18}
              aria-hidden="true"
              className="mt-0.5 shrink-0 text-brand-600 dark:text-brand-100"
            />
          )}
          <span className="min-w-0">{summary}</span>
        </p>
      ) : null}

      <motion.section
        initial={reduce ? false : { opacity: 0, y: 16 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: reduce ? 0 : 0.4, delay: reduce ? 0 : 0.05 }}
        className="surface mb-8 p-6"
      >
        <div>
          <h2 className="text-lg font-bold tracking-tight">Nouvelle mission</h2>
          <p className="mt-1 text-xs text-ink-faint">
            l&apos;objectif est transmis tel quel à MILES
          </p>
        </div>

        <form onSubmit={(event) => event.preventDefault()} className="mt-4">
          <label
            htmlFor="objective"
            className="block text-xs font-medium text-ink-soft dark:text-slate-300"
          >
            Objectif de la mission
          </label>
          <div className="mt-2 flex flex-col gap-3 sm:flex-row sm:items-end">
            <textarea
              id="objective"
              rows={2}
              value={objective}
              onChange={(event) => setObjective(event.target.value)}
              placeholder="Décrivez le résultat attendu…"
              aria-describedby="objective-hint"
              required
              className="min-h-24 w-full flex-1 rounded-2xl border border-slate-900/10 bg-white/80 px-4 py-3 text-sm outline-none transition placeholder:text-ink-faint focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 dark:border-white/10 dark:bg-white/[0.04]"
            />
            <ConfirmButton
              action="mission.create"
              payload={{ objective }}
              label="Lancer"
              icon={Play}
              disabled={!objective.trim() || !me?.miles_configured}
              onDone={() => {
                setObjective("");
                void load();
              }}
            />
          </div>
          <p id="objective-hint" className="mt-2 text-xs leading-relaxed text-ink-faint">
            Une intention vérifiable, par exemple « analyser les tests en échec sans modifier de
            fichier ». L&apos;objectif est transmis tel quel à MILES.
          </p>
          {!me?.miles_configured ? (
            <p className="mt-2 flex items-start gap-2 text-xs leading-relaxed text-amber-700 dark:text-amber-300">
              <PlugZap size={14} aria-hidden="true" className="mt-0.5 shrink-0" />
              MILES non connecté : aucune mission ne peut être lancée. Le jeton reste côté
              serveur.
            </p>
          ) : null}
        </form>
      </motion.section>

      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold tracking-tight">Historique</h2>
          <p className="mt-1 text-xs text-ink-faint">
            l&apos;état vient du serveur, jamais d&apos;une estimation
          </p>
        </div>
        <div
          role="group"
          aria-label="Filtrer les missions"
          className="flex flex-wrap gap-1 rounded-pill border border-slate-900/10 bg-white/60 p-1 dark:border-white/10 dark:bg-white/5"
        >
          {[
            ["all", `Toutes (${missions.length})`],
            ["active", `En cours (${activeCount})`],
            ["done", `Terminées (${missions.length - activeCount})`],
          ].map(([value, label]) => (
            <button
              key={value}
              type="button"
              onClick={() => setFilter(value)}
              aria-pressed={filter === value}
              className={`inline-flex min-h-11 items-center rounded-pill px-3.5 text-xs font-semibold transition ${
                filter === value
                  ? "bg-white text-brand-700 shadow-soft dark:bg-white/10 dark:text-white"
                  : "text-ink-soft hover:text-ink dark:text-slate-400 dark:hover:text-white"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {loading && missions.length === 0 ? (
        <div
          role="status"
          className="surface flex items-center gap-3 p-6 text-sm text-ink-soft dark:text-slate-400"
        >
          <Loader2
            size={18}
            aria-hidden="true"
            className="text-brand-600 motion-safe:animate-spin dark:text-brand-100"
          />
          Lecture des missions…
        </div>
      ) : null}

      {visible.length === 0 && !loading ? (
        <motion.section
          initial={reduce ? false : { opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: reduce ? 0 : 0.35 }}
          className="surface p-6"
        >
          <div className="flex items-start gap-3">
            <span className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-brand-50 text-brand-700 dark:bg-brand-600/15 dark:text-brand-100">
              {missions.length === 0 && filter === "all" ? (
                <Rocket size={20} aria-hidden="true" />
              ) : (
                <SearchX size={20} aria-hidden="true" />
              )}
            </span>
            <div className="min-w-0">
              <h2 className="text-base font-bold tracking-tight">
                {missions.length === 0 && filter === "all"
                  ? "Première mission"
                  : "Aucune mission dans cette vue"}
              </h2>
              <p className="mt-0.5 text-xs text-ink-faint">
                {missions.length === 0 && filter === "all"
                  ? "l'ordre des étapes avant d'écrire un objectif"
                  : "change de filtre ou lance une nouvelle mission"}
              </p>
            </div>
          </div>

          {missions.length === 0 && filter === "all" ? (
            <ol className="mt-5 space-y-2.5">
              {[
                {
                  title: "Connecter MILES",
                  detail:
                    "Le jeton est défini sur la box (MILES_WEB_AUTH_TOKEN), jamais dans le navigateur.",
                  done: Boolean(me?.miles_configured),
                  action: (
                    <Link
                      to="/miles"
                      className="inline-flex min-h-11 items-center rounded-pill border border-slate-900/10 px-4 text-xs font-medium transition hover:bg-white dark:border-white/10 dark:hover:bg-white/10"
                    >
                      État
                    </Link>
                  ),
                },
                {
                  title: "Écrire un objectif vérifiable",
                  detail:
                    "Une intention mesurable, par exemple « analyser les tests en échec sans modifier de fichier ».",
                },
                {
                  title: "Confirmer l'exécution",
                  detail:
                    "Chaque action passe par une confirmation explicite : rien n'est lancé sans un clic.",
                },
              ].map((step, index) => (
                <li
                  key={step.title}
                  className="flex flex-wrap items-center gap-3 rounded-2xl border border-slate-900/5 bg-white/60 px-4 py-3 dark:border-white/5 dark:bg-white/[0.03]"
                >
                  <span
                    className={`grid h-8 w-8 shrink-0 place-items-center rounded-full text-xs font-bold ${
                      step.done
                        ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300"
                        : "bg-brand-50 text-brand-700 dark:bg-brand-600/20 dark:text-brand-100"
                    }`}
                    aria-hidden="true"
                  >
                    {step.done ? <Check size={16} /> : String(index + 1).padStart(2, "0")}
                  </span>
                  <span className="min-w-0 flex-1">
                    <strong className="block text-sm font-semibold">{step.title}</strong>
                    <span className="mt-0.5 block text-xs leading-relaxed text-ink-faint">
                      {step.detail}
                    </span>
                  </span>
                  {step.action ?? null}
                </li>
              ))}
            </ol>
          ) : (
            <p className="mt-4 text-sm text-ink-soft dark:text-slate-400">
              {missions.length === 0
                ? `Aucune mission ${filter === "done" ? "terminée" : "en cours"} pour l'instant.`
                : "Aucun résultat pour ce filtre."}{" "}
              <button
                type="button"
                onClick={() => setFilter("all")}
                className="inline-flex min-h-11 items-center font-medium text-brand-700 underline underline-offset-4 transition hover:text-brand-600 dark:text-brand-100"
              >
                Afficher toutes les missions
              </button>
            </p>
          )}
        </motion.section>
      ) : visible.length ? (
        <ul className="space-y-2.5">
          {visible.map((mission, index) => (
            <motion.li
              key={mission.mission_id}
              initial={reduce ? false : { opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{
                duration: reduce ? 0 : 0.3,
                delay: reduce ? 0 : Math.min(index, 4) * 0.04,
                ease: [0.16, 1, 0.3, 1],
              }}
              whileHover={reduce ? undefined : { y: -4 }}
            >
              <Link
                to={`/missions/${mission.mission_id}`}
                className="surface group flex flex-col gap-3 p-4 transition hover:shadow-lift sm:flex-row sm:items-start sm:gap-4 sm:p-5"
              >
                <span className="mt-0.5 hidden h-10 w-10 shrink-0 place-items-center rounded-2xl bg-brand-50 text-brand-700 sm:grid dark:bg-brand-600/15 dark:text-brand-100">
                  <ListOrdered size={18} aria-hidden="true" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-semibold leading-snug text-balance">
                    {mission.objective}
                  </span>
                  <span className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-faint">
                    <span className="inline-flex items-center gap-1.5">
                      <CalendarClock size={13} aria-hidden="true" />
                      {formatDate(mission.created_at)}
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <ListOrdered size={13} aria-hidden="true" />
                      {mission.steps.length} étape(s)
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <Wrench size={13} aria-hidden="true" />
                      {mission.budget.tool_calls} appel(s) d&apos;outil
                    </span>
                  </span>
                </span>
                <span className="flex shrink-0 flex-wrap items-center gap-1.5 sm:flex-col sm:items-end">
                  <StatePill state={mission.state} />
                  {mission.pending ? (
                    <span className="inline-flex items-center gap-1.5 rounded-pill bg-amber-100 px-2.5 py-1 text-[11px] font-semibold text-amber-900 dark:bg-amber-500/15 dark:text-amber-300">
                      <MessageCircleQuestion size={12} aria-hidden="true" />
                      demande en attente
                    </span>
                  ) : null}
                  <ChevronRight
                    size={16}
                    aria-hidden="true"
                    className="text-ink-faint transition motion-safe:group-hover:translate-x-0.5 group-hover:text-brand-600 dark:group-hover:text-brand-100"
                  />
                </span>
              </Link>
            </motion.li>
          ))}
        </ul>
      ) : null}
    </>
  );
}

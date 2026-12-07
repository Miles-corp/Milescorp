import { useCallback, useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Link, useParams } from "react-router-dom";
import { motion, useReducedMotion } from "framer-motion";
import type { LucideIcon } from "lucide-react";
import {
  Activity,
  ArrowLeft,
  Check,
  CheckCircle2,
  ChevronDown,
  CircleAlert,
  Clock3,
  FileText,
  FolderOpen,
  Loader2,
  MessageCircleQuestion,
  MinusCircle,
  OctagonX,
  Play,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  ShieldX,
  SlidersHorizontal,
  Wrench,
  X,
} from "lucide-react";
import { api, errorMessage } from "../api";
import type { Mission } from "../types";
import { formatDate, formatDuration, missionLabel, missionTone, summarizeResult } from "../format";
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

function StepPill({ status }: { status: string }) {
  const tone: Tone = status === "done" ? "ok" : status === "failed" ? "error" : "muted";
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1.5 rounded-pill px-2 py-0.5 text-[11px] font-semibold ${TONE_CLASSES[tone]}`}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />
      {status}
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

              <p className="mt-4 rounded-2xl border border-slate-900/5 bg-slate-50 px-4 py-3 text-sm leading-relaxed dark:border-white/5 dark:bg-white/[0.04] dark:text-slate-200">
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

function Panel({
  title,
  subtitle,
  children,
  attention = false,
  lift = false,
  delay = 0,
  className = "",
}: {
  title?: string;
  subtitle?: string;
  children: React.ReactNode;
  attention?: boolean;
  lift?: boolean;
  delay?: number;
  className?: string;
}) {
  const reduce = useReducedMotion();
  return (
    <motion.section
      initial={reduce ? false : { opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: reduce ? 0 : 0.4, delay: reduce ? 0 : delay, ease: [0.16, 1, 0.3, 1] }}
      whileHover={lift && !reduce ? { y: -4 } : undefined}
      className={`surface p-6 ${
        attention
          ? "border-amber-300/70 ring-1 ring-amber-400/30 dark:border-amber-400/25 dark:ring-amber-400/20"
          : ""
      } ${className}`}
    >
      {title || subtitle || attention ? (
        <header className="mb-4 flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            {title ? <h2 className="text-base font-bold tracking-tight">{title}</h2> : null}
            {subtitle ? <p className="mt-0.5 text-xs text-ink-faint">{subtitle}</p> : null}
          </div>
          {attention ? (
            <span className="inline-flex items-center gap-1.5 rounded-pill bg-amber-100 px-2.5 py-1 text-[11px] font-semibold text-amber-900 dark:bg-amber-500/15 dark:text-amber-300">
              <span
                className="h-1.5 w-1.5 rounded-full bg-amber-600 motion-safe:animate-pulse dark:bg-amber-300"
                aria-hidden="true"
              />
              action attendue
            </span>
          ) : null}
        </header>
      ) : null}
      {children}
    </motion.section>
  );
}

export function MissionDetailPage() {
  const { me } = useAuth();
  const { id = "" } = useParams();
  const reduce = useReducedMotion();
  const [mission, setMission] = useState<Mission | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [answer, setAnswer] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await api.mission(id);
      if (!result.available || !result.mission) {
        setError(result.error || "Mission indisponible.");
        setMission(null);
      } else {
        setMission(result.mission);
      }
    } catch (exc) {
      setError(errorMessage(exc));
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    document.title = "Mission — Miles Companion";
    void load();
  }, [load]);

  if (loading) {
    return (
      <div
        role="status"
        className="surface flex items-center gap-3 p-6 text-sm text-ink-soft dark:text-slate-400"
      >
        <Loader2
          size={18}
          aria-hidden="true"
          className="text-brand-600 motion-safe:animate-spin dark:text-brand-100"
        />
        Lecture de la mission…
      </div>
    );
  }

  if (error) {
    return (
      <>
        <header className="mb-6">
          <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-brand-600 dark:text-brand-100">
            Missions
          </p>
          <h1 className="mt-1 text-3xl font-extrabold tracking-tight text-balance">
            Mission indisponible
          </h1>
        </header>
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
        <Link
          to="/missions"
          className="inline-flex min-h-11 items-center gap-2 rounded-pill border border-slate-900/10 bg-white/70 px-4 text-sm font-medium transition hover:bg-white dark:border-white/10 dark:bg-white/5 dark:hover:bg-white/10"
        >
          <ArrowLeft size={15} aria-hidden="true" />
          Retour aux missions
        </Link>
      </>
    );
  }

  if (!mission) return null;

  // Couche 1 : une phrase qui dit ce qu'on attend de l'utilisateur, avant le détail.
  const statusSentence = mission.pending
    ? mission.pending.kind === "authorization"
      ? "Cette mission attend votre autorisation pour continuer."
      : "Cette mission attend votre réponse pour continuer."
    : ["completed", "failed", "cancelled"].includes(mission.state)
      ? "Mission terminée : aucune action n'est attendue de votre part."
      : "Mission en cours : aucune action n'est attendue de votre part.";

  const notes = mission.steps
    .map((step) => ({ ...step, text: [step.note, step.error].filter(Boolean).join("\n") }))
    .filter((step) => step.text);

  const ended = ["completed", "failed", "cancelled"].includes(mission.state);
  const statusTone: Tone = mission.pending
    ? "warn"
    : mission.state === "completed"
      ? "ok"
      : mission.state === "failed"
        ? "error"
        : mission.state === "cancelled"
          ? "muted"
          : "accent";
  const StatusIcon =
    statusTone === "warn"
      ? MessageCircleQuestion
      : statusTone === "ok"
        ? CheckCircle2
        : statusTone === "error"
          ? CircleAlert
          : statusTone === "muted"
            ? MinusCircle
            : Activity;
  const statusClasses: Record<Tone, string> = {
    ok: "border-emerald-200 bg-emerald-50 text-emerald-900 dark:border-emerald-500/20 dark:bg-emerald-500/10 dark:text-emerald-200",
    warn: "border-amber-200 bg-amber-50 text-amber-900 dark:border-amber-500/20 dark:bg-amber-500/10 dark:text-amber-200",
    error:
      "border-rose-200 bg-rose-50 text-rose-900 dark:border-rose-500/20 dark:bg-rose-500/10 dark:text-rose-200",
    muted:
      "border-slate-900/10 bg-white/60 text-ink-soft dark:border-white/10 dark:bg-white/[0.03] dark:text-slate-300",
    accent:
      "border-brand-100 bg-brand-50/70 text-brand-700 dark:border-brand-500/20 dark:bg-brand-600/10 dark:text-brand-100",
  };
  const statusIconClasses: Record<Tone, string> = {
    ok: "text-emerald-600 dark:text-emerald-300",
    warn: "text-amber-600 dark:text-amber-300",
    error: "text-rose-600 dark:text-rose-300",
    muted: "text-ink-faint",
    accent: "text-brand-600 dark:text-brand-100",
  };

  const budgetRows: Array<[string, string | number]> = [
    ["Durée", formatDuration(mission.budget.executed_seconds)],
    ["Étapes", mission.budget.steps_executed],
    ["Appels d'outils", mission.budget.tool_calls],
    ["Interactions", mission.budget.interactions],
    ["Arrêt", mission.budget.stop_reason || "—"],
  ];

  return (
    <>
      <motion.header
        initial={reduce ? false : { opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: reduce ? 0 : 0.4, ease: [0.16, 1, 0.3, 1] }}
        className="mb-6 flex flex-wrap items-end justify-between gap-4"
      >
        <div className="min-w-0">
          <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-brand-600 dark:text-brand-100">
            Mission
          </p>
          <h1 className="mt-1 text-2xl font-extrabold tracking-tight text-balance break-words sm:text-3xl">
            {mission.objective}
          </h1>
          <p className="mt-2 max-w-2xl text-xs leading-relaxed text-ink-soft dark:text-slate-400">
            Créée {formatDate(mission.created_at)} · mise à jour {formatDate(mission.updated_at)} ·
            planificateur {mission.planner || "inconnu"}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <StatePill state={mission.state} />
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
            Rafraîchir
          </button>
          <Link
            to="/missions"
            className="inline-flex min-h-11 items-center gap-2 rounded-pill border border-slate-900/10 bg-white/80 px-4 text-sm font-medium transition motion-safe:hover:-translate-y-0.5 hover:shadow-soft dark:border-white/10 dark:bg-white/5"
          >
            <ArrowLeft size={15} aria-hidden="true" />
            Retour
          </Link>
        </div>
      </motion.header>

      <motion.p
        role="status"
        initial={reduce ? false : { opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: reduce ? 0 : 0.35, delay: reduce ? 0 : 0.05 }}
        className={`mb-5 flex items-start gap-3 rounded-2xl border px-4 py-3 text-sm ${statusClasses[statusTone]}`}
      >
        <StatusIcon
          size={18}
          aria-hidden="true"
          className={`mt-0.5 shrink-0 ${statusIconClasses[statusTone]}`}
        />
        <span className="min-w-0">{statusSentence}</span>
      </motion.p>

      {mission.pending ? (
        <Panel
          title={
            mission.pending.kind === "authorization" ? "Autorisation demandée" : "Réponse attendue"
          }
          subtitle={
            mission.pending.expires_at
              ? `expire ${formatDate(mission.pending.expires_at)}`
              : undefined
          }
          attention
          delay={0.1}
          className="mb-5"
        >
          <p className="text-base font-medium leading-relaxed text-balance">
            {mission.pending.question || "Aucune question fournie."}
          </p>

          {mission.pending.tool_ids.length ? (
            <p className="mt-3 flex flex-wrap items-center gap-2 text-xs text-ink-soft dark:text-slate-400">
              <Wrench size={13} aria-hidden="true" className="shrink-0 text-ink-faint" />
              <span>Outils concernés pour cette étape :</span>
              {mission.pending.tool_ids.map((tool) => (
                <code
                  key={tool}
                  className="break-all rounded-md bg-slate-900/5 px-1.5 py-0.5 font-mono text-[11px] text-ink dark:bg-white/10 dark:text-slate-200"
                >
                  {tool}
                </code>
              ))}
            </p>
          ) : null}

          {mission.pending.allowed_roots.length ? (
            <p className="mt-2 flex flex-wrap items-center gap-2 text-xs text-ink-soft dark:text-slate-400">
              <FolderOpen size={13} aria-hidden="true" className="shrink-0 text-ink-faint" />
              <span>Dossiers accessibles pendant cette étape :</span>
              {mission.pending.allowed_roots.map((root) => (
                <code
                  key={root}
                  className="break-all rounded-md bg-slate-900/5 px-1.5 py-0.5 font-mono text-[11px] text-ink dark:bg-white/10 dark:text-slate-200"
                >
                  {root}
                </code>
              ))}
            </p>
          ) : null}

          {mission.pending.kind === "authorization" ? (
            <>
              <p className="mt-4 text-xs leading-relaxed text-ink-faint">
                Autoriser couvre uniquement cette étape et les outils listés ; vous pourrez
                refuser la suivante.
              </p>
              <div className="mt-4 flex flex-col gap-2 sm:flex-row sm:flex-wrap">
                <ConfirmButton
                  action="mission.authorize"
                  payload={{
                    mission_id: mission.mission_id,
                    approval_token: mission.pending.approval_token,
                    approved: true,
                  }}
                  label="Autoriser cette étape"
                  icon={ShieldCheck}
                  onDone={() => void load()}
                />
                <ConfirmButton
                  action="mission.authorize"
                  payload={{
                    mission_id: mission.mission_id,
                    approval_token: mission.pending.approval_token,
                    approved: false,
                  }}
                  label="Refuser cette étape"
                  icon={ShieldX}
                  variant="danger"
                  onDone={() => void load()}
                />
              </div>
            </>
          ) : (
            <div className="mt-4">
              <label
                htmlFor="answer"
                className="block text-xs font-medium text-ink-soft dark:text-slate-300"
              >
                Votre réponse
              </label>
              <textarea
                id="answer"
                rows={3}
                value={answer}
                onChange={(event) => setAnswer(event.target.value)}
                placeholder="Ex. : oui, limitez-vous au dossier du projet."
                aria-describedby="answer-hint"
                className="mt-2 w-full rounded-2xl border border-slate-900/10 bg-white/80 px-4 py-3 text-sm outline-none transition placeholder:text-ink-faint focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 dark:border-white/10 dark:bg-white/[0.04]"
              />
              <p id="answer-hint" className="mt-2 text-xs leading-relaxed text-ink-faint">
                Une phrase suffit : dites ce que la mission doit faire, ou pourquoi elle doit
                s&apos;arrêter.
              </p>
              <div className="mt-3">
                <ConfirmButton
                  action="mission.answer"
                  payload={{ mission_id: mission.mission_id, answer }}
                  label="Envoyer la réponse"
                  icon={Send}
                  disabled={!answer.trim()}
                  onDone={() => {
                    setAnswer("");
                    void load();
                  }}
                />
              </div>
            </div>
          )}
        </Panel>
      ) : null}

      <details className="group surface mb-5 overflow-hidden p-0">
        <summary className="flex min-h-11 cursor-pointer list-none flex-wrap items-center gap-3 px-5 py-4 text-sm font-semibold [&::-webkit-details-marker]:hidden">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-2xl bg-brand-50 text-brand-700 dark:bg-brand-600/15 dark:text-brand-100">
            <SlidersHorizontal size={16} aria-hidden="true" />
          </span>
          <span className="min-w-0 flex-1">Détail d&apos;exécution : budget, plan, annulation</span>
          <ChevronDown
            size={16}
            aria-hidden="true"
            className="shrink-0 text-ink-faint transition group-open:rotate-180"
          />
        </summary>
        <div className="grid gap-4 border-t border-slate-900/10 p-5 xl:grid-cols-3 dark:border-white/10">
          <section className="rounded-2xl border border-slate-900/5 bg-white/60 p-4 dark:border-white/5 dark:bg-white/[0.03]">
            <h3 className="text-sm font-bold tracking-tight">Budget exécuté</h3>
            <p className="mt-0.5 text-xs text-ink-faint">bornes globales de la mission</p>
            <dl className="mt-3 space-y-2 text-sm">
              {budgetRows.map(([label, value]) => (
                <div
                  key={label}
                  className="flex items-baseline justify-between gap-3 border-b border-dashed border-slate-900/5 pb-1.5 last:border-0 last:pb-0 dark:border-white/5"
                >
                  <dt className="text-xs text-ink-faint">{label}</dt>
                  <dd className="tabular text-right font-medium">{value}</dd>
                </div>
              ))}
            </dl>
          </section>

          <section className="rounded-2xl border border-slate-900/5 bg-white/60 p-4 dark:border-white/5 dark:bg-white/[0.03]">
            <h3 className="text-sm font-bold tracking-tight">Plan</h3>
            <p className="mt-0.5 text-xs text-ink-faint">
              {mission.planner_note || "aucune note du planificateur"}
            </p>
            <ol className="mt-3 space-y-2.5">
              {mission.steps.length ? (
                mission.steps.map((step, index) => (
                  <li
                    key={step.step_id}
                    className="rounded-xl border border-slate-900/5 px-3 py-2.5 dark:border-white/5"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <p className="min-w-0 text-sm font-medium leading-snug">
                        <span className="tabular mr-2 text-xs text-ink-faint">
                          {String(index + 1).padStart(2, "0")}
                        </span>
                        {step.objective}
                      </p>
                      <StepPill status={step.status} />
                    </div>
                    <p className="mt-1 text-xs text-ink-faint">
                      {step.tool || "aucun outil"} · {step.attempts} tentative(s)
                    </p>
                  </li>
                ))
              ) : (
                <li className="text-sm text-ink-faint">Aucune étape planifiée.</li>
              )}
            </ol>
          </section>

          <section className="rounded-2xl border border-slate-900/5 bg-white/60 p-4 dark:border-white/5 dark:bg-white/[0.03]">
            <h3 className="text-sm font-bold tracking-tight">Actions</h3>
            <p className="mt-0.5 text-xs text-ink-faint">toute action exige une confirmation</p>
            <div className="mt-3">
              <ConfirmButton
                action="mission.cancel"
                payload={{ mission_id: mission.mission_id }}
                label="Annuler la mission"
                icon={OctagonX}
                variant="danger"
                disabled={ended}
                block
                onDone={() => void load()}
              />
              <p className="mt-2 text-xs leading-relaxed text-ink-faint">
                L&apos;annulation est une demande ; l&apos;état réel est relu après l&apos;action.
              </p>
            </div>
          </section>
        </div>
      </details>

      <Panel
        title="Éléments écrits par la mission"
        subtitle="notes et erreurs réellement enregistrées"
        lift
        delay={0.15}
        className="mb-5"
      >
        {notes.length ? (
          <div className="space-y-2.5">
            {notes.map((step) => (
              <details
                key={step.step_id}
                open
                className="group rounded-2xl border border-slate-900/5 bg-white/60 dark:border-white/5 dark:bg-white/[0.03]"
              >
                <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 px-4 py-3 text-sm font-medium [&::-webkit-details-marker]:hidden">
                  <FileText
                    size={15}
                    aria-hidden="true"
                    className="shrink-0 text-brand-600 dark:text-brand-100"
                  />
                  <span className="min-w-0 flex-1 truncate">{step.objective}</span>
                  <span className="shrink-0 text-xs font-normal text-ink-faint">
                    ({step.status})
                  </span>
                  <ChevronDown
                    size={15}
                    aria-hidden="true"
                    className="shrink-0 text-ink-faint transition group-open:rotate-180"
                  />
                </summary>
                <pre
                  tabIndex={0}
                  aria-label={`Note de l'étape ${step.objective}`}
                  className="mx-4 mb-4 max-h-80 overflow-auto rounded-xl bg-slate-950 p-3 font-mono text-xs leading-relaxed text-slate-100"
                >
                  {step.text}
                </pre>
              </details>
            ))}
          </div>
        ) : (
          <p className="text-sm text-ink-faint">Aucun code ou note enregistré pour cette mission.</p>
        )}
      </Panel>

      {mission.report ? (
        <Panel title="Compte rendu" subtitle="produit par MILES" lift delay={0.2} className="mb-5">
          <pre
            tabIndex={0}
            aria-label="Compte rendu de la mission"
            className="max-h-[32rem] overflow-auto rounded-2xl bg-slate-950 p-4 font-mono text-xs leading-relaxed text-slate-100"
          >
            {mission.report}
          </pre>
        </Panel>
      ) : null}

      {mission.errors.length || mission.unfinished.length ? (
        <div className="mb-5 grid gap-4 md:grid-cols-2">
          <Panel title="Erreurs" delay={0.15}>
            <ul className="space-y-2 text-sm">
              {mission.errors.map((item, index) => (
                <li key={index} className="flex items-start gap-2">
                  <CircleAlert
                    size={14}
                    aria-hidden="true"
                    className="mt-0.5 shrink-0 text-rose-600 dark:text-rose-300"
                  />
                  <span className="min-w-0">{item}</span>
                </li>
              ))}
              {mission.errors.length === 0 ? (
                <li className="text-ink-faint">aucune</li>
              ) : null}
            </ul>
          </Panel>
          <Panel title="Points non terminés" delay={0.2}>
            <ul className="space-y-2 text-sm">
              {mission.unfinished.map((item, index) => (
                <li key={index} className="flex items-start gap-2">
                  <Clock3
                    size={14}
                    aria-hidden="true"
                    className="mt-0.5 shrink-0 text-amber-600 dark:text-amber-300"
                  />
                  <span className="min-w-0">{item}</span>
                </li>
              ))}
              {mission.unfinished.length === 0 ? (
                <li className="text-ink-faint">aucun</li>
              ) : null}
            </ul>
          </Panel>
        </div>
      ) : null}

      {!me?.miles_configured ? (
        <p className="flex items-start gap-2 text-xs leading-relaxed text-amber-700 dark:text-amber-300">
          <ShieldAlert size={14} aria-hidden="true" className="mt-0.5 shrink-0" />
          Les actions nécessitent une session MILES côté serveur ; le jeton n&apos;est jamais
          transmis au navigateur.
        </p>
      ) : null}
    </>
  );
}

import { useCallback, useEffect, useId, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { createPortal } from "react-dom";
import { motion, useReducedMotion } from "framer-motion";
import type { LucideIcon } from "lucide-react";
import {
  CalendarClock,
  Check,
  CircleAlert,
  Loader2,
  Play,
  Plus,
  RefreshCw,
  Repeat2,
  ShieldAlert,
  Trash2,
  X,
} from "lucide-react";
import { api, errorMessage } from "../api";
import type { Routine } from "../types";
import { formatDate, summarizeResult } from "../format";
import { useToast } from "../toast";

type Tone = "ok" | "warn" | "muted";

const TONE_CLASSES: Record<Tone, string> = {
  ok: "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-600/15 dark:bg-emerald-500/10 dark:text-emerald-300 dark:ring-emerald-400/20",
  warn: "bg-amber-50 text-amber-800 ring-1 ring-amber-600/20 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-400/20",
  muted:
    "bg-slate-100 text-slate-600 ring-1 ring-slate-900/10 dark:bg-white/5 dark:text-slate-300 dark:ring-white/10",
};

const INPUT =
  "min-h-11 w-full rounded-2xl border border-slate-900/10 bg-white/80 px-4 py-2.5 text-sm text-ink outline-none transition placeholder:text-ink-soft focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 dark:border-white/10 dark:bg-white/[0.04] dark:text-slate-100 dark:placeholder:text-slate-400";

const LABEL = "block text-xs font-medium text-ink-soft dark:text-slate-300";

const BTN_PRIMARY =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-pill bg-brand-600 px-5 py-2 text-sm font-semibold text-white shadow-soft transition enabled:hover:bg-brand-700 motion-safe:enabled:hover:-translate-y-0.5 disabled:cursor-not-allowed disabled:opacity-60";

const BTN_GHOST =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-pill border border-slate-900/10 bg-white/70 px-4 py-2 text-sm font-medium text-ink transition enabled:hover:bg-white disabled:cursor-not-allowed disabled:opacity-60 dark:border-white/10 dark:bg-white/5 dark:text-slate-100 dark:enabled:hover:bg-white/10";

const BTN_SMALL =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-pill border border-slate-900/10 bg-white/70 px-3.5 py-2 text-xs font-semibold text-ink transition enabled:hover:bg-white disabled:cursor-not-allowed disabled:opacity-60 dark:border-white/10 dark:bg-white/5 dark:text-slate-100 dark:enabled:hover:bg-white/10";

const BTN_DANGER =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-pill bg-coral-600 px-5 py-2 text-sm font-semibold text-white shadow-soft transition enabled:hover:bg-rose-700 motion-safe:enabled:hover:-translate-y-0.5 disabled:cursor-not-allowed disabled:opacity-60";

const BTN_DANGER_GHOST =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-pill border border-rose-200 bg-white/70 px-3.5 py-2 text-xs font-semibold text-rose-700 transition enabled:hover:bg-rose-50 disabled:cursor-not-allowed disabled:opacity-60 dark:border-rose-500/30 dark:bg-white/5 dark:text-rose-300 dark:enabled:hover:bg-rose-500/10";

function Pill({
  tone = "muted",
  icon: Icon,
  children,
}: {
  tone?: Tone;
  icon?: LucideIcon;
  children: ReactNode;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-pill px-2.5 py-1 text-[11px] font-semibold ${TONE_CLASSES[tone]}`}
    >
      {Icon ? <Icon size={12} aria-hidden="true" /> : null}
      {children}
    </span>
  );
}

function ConfirmButton({
  action,
  payload,
  label,
  ariaLabel,
  icon: Icon,
  onDone,
}: {
  action: string;
  payload: Record<string, unknown>;
  label: string;
  ariaLabel?: string;
  icon: LucideIcon;
  onDone?: () => void;
}) {
  const toast = useToast();
  const reduce = useReducedMotion();
  const titleId = useId();
  const messageId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const initialFocusRef = useRef<HTMLButtonElement>(null);
  const [pending, setPending] = useState<{ token: string; confirmation: string } | null>(null);
  const [preparing, setPreparing] = useState(false);
  const [executing, setExecuting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Même flux que ConfirmAction : jeton préparé, puis exécution confirmée.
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
        if (executing) return;
        event.preventDefault();
        setPending(null);
        return;
      }
      if (event.key !== "Tab" || !dialogRef.current) return;
      const nodes = Array.from(
        dialogRef.current.querySelectorAll<HTMLElement>("button:not([disabled])"),
      );
      if (nodes.length === 0) {
        event.preventDefault();
        dialogRef.current?.focus();
        return;
      }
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
        disabled={preparing}
        aria-haspopup="dialog"
        aria-label={ariaLabel || label}
        className={BTN_PRIMARY}
      >
        {preparing ? (
          <Loader2 size={16} className="motion-safe:animate-spin" aria-hidden="true" />
        ) : (
          <Icon size={16} aria-hidden="true" />
        )}
        {preparing ? "Préparation…" : label}
      </button>

      {pending
        ? createPortal(
            <div
              role="presentation"
              className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4 backdrop-blur-sm"
              onMouseDown={() => {
                if (!executing) setPending(null);
              }}
            >
              <motion.div
                ref={dialogRef}
                role="dialog"
                aria-modal="true"
                aria-labelledby={titleId}
                aria-describedby={messageId}
                tabIndex={-1}
                initial={reduce ? false : { opacity: 0, y: 10, scale: 0.98 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                transition={{ duration: reduce ? 0 : 0.2, ease: [0.16, 1, 0.3, 1] }}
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
                    <p className="mt-0.5 text-xs text-ink-soft dark:text-slate-400">
                      un lancement crée une mission réelle
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setPending(null)}
                    disabled={executing}
                    aria-label="Fermer la confirmation"
                    className="grid h-11 w-11 shrink-0 place-items-center rounded-full text-ink-soft transition hover:bg-slate-100 disabled:opacity-50 dark:text-slate-300 dark:hover:bg-white/10"
                  >
                    <X size={18} aria-hidden="true" />
                  </button>
                </div>

                <p
                  id={messageId}
                  className="mt-4 break-words rounded-2xl border border-slate-900/5 bg-slate-50 px-4 py-3 text-sm leading-relaxed text-ink dark:border-white/5 dark:bg-white/[0.04] dark:text-slate-200"
                >
                  {pending.confirmation}
                </p>
                <p className="mt-2 text-xs leading-relaxed text-ink-soft dark:text-slate-400">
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
                    className={BTN_GHOST}
                  >
                    Annuler
                  </button>
                  <button
                    type="button"
                    onClick={() => void execute()}
                    disabled={executing}
                    className={BTN_PRIMARY}
                  >
                    {executing ? (
                      <Loader2 size={16} className="motion-safe:animate-spin" aria-hidden="true" />
                    ) : (
                      <Check size={16} aria-hidden="true" />
                    )}
                    {executing ? "Exécution…" : "Confirmer"}
                  </button>
                </div>
              </motion.div>
            </div>,
            document.body,
          )
        : null}
    </>
  );
}

function DeleteDialog({
  routine,
  reduce,
  onCancel,
  onConfirm,
}: {
  routine: Routine;
  reduce: boolean | null;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  const titleId = useId();
  const messageId = useId();
  const panelRef = useRef<HTMLDivElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const frame = window.requestAnimationFrame(() => cancelRef.current?.focus());
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onCancel();
        return;
      }
      if (event.key !== "Tab" || !panelRef.current) return;
      const nodes = Array.from(
        panelRef.current.querySelectorAll<HTMLElement>("button:not([disabled])"),
      );
      if (nodes.length === 0) {
        event.preventDefault();
        panelRef.current?.focus();
        return;
      }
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
    return () => {
      window.cancelAnimationFrame(frame);
      document.removeEventListener("keydown", onKey);
      previous?.focus();
    };
  }, [onCancel]);

  return createPortal(
    <div
      role="presentation"
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4 backdrop-blur-sm"
      onMouseDown={onCancel}
    >
      <motion.div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={messageId}
        tabIndex={-1}
        initial={reduce ? false : { opacity: 0, y: 10, scale: 0.98 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ duration: reduce ? 0 : 0.2, ease: [0.16, 1, 0.3, 1] }}
        onMouseDown={(event) => event.stopPropagation()}
        className="w-full max-w-md rounded-card border border-slate-900/10 bg-white p-6 shadow-lift dark:border-white/10 dark:bg-[#0d1017]"
      >
        <div className="flex items-start gap-3">
          <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-rose-100 text-rose-700 dark:bg-rose-500/15 dark:text-rose-300">
            <Trash2 size={18} aria-hidden="true" />
          </span>
          <div className="min-w-0 flex-1">
            <h2 id={titleId} className="text-base font-bold tracking-tight">
              Supprimer la routine
            </h2>
            <p className="mt-0.5 text-xs text-ink-soft dark:text-slate-400">
              le modèle disparaît, pas les missions déjà lancées
            </p>
          </div>
          <button
            type="button"
            onClick={onCancel}
            aria-label="Fermer la confirmation"
            className="grid h-11 w-11 shrink-0 place-items-center rounded-full text-ink-soft transition hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-white/10"
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        <p
          id={messageId}
          className="mt-4 break-words rounded-2xl border border-slate-900/5 bg-slate-50 px-4 py-3 text-sm leading-relaxed text-ink dark:border-white/5 dark:bg-white/[0.04] dark:text-slate-200"
        >
          Supprimer « {routine.name} » ? Les missions déjà lancées ne sont pas modifiées.
        </p>

        <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <button ref={cancelRef} type="button" onClick={onCancel} className={BTN_GHOST}>
            Annuler
          </button>
          <button type="button" onClick={onConfirm} className={BTN_DANGER}>
            <Trash2 size={16} aria-hidden="true" />
            Supprimer
          </button>
        </div>
      </motion.div>
    </div>,
    document.body,
  );
}

export function RoutinesPage() {
  const toast = useToast();
  const reduce = useReducedMotion();
  const [routines, setRoutines] = useState<Routine[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [objective, setObjective] = useState("");
  const [creating, setCreating] = useState(false);
  const creatingRef = useRef(false);
  const [toDelete, setToDelete] = useState<Routine | null>(null);
  const nameRef = useRef<HTMLInputElement>(null);

  const closeDelete = useCallback(() => setToDelete(null), []);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await api.routines();
      setRoutines(result.routines);
    } catch (exc) {
      setError(errorMessage(exc));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    document.title = "Routines — Miles Companion";
    void load();
  }, [load]);

  async function create(event: FormEvent) {
    event.preventDefault();
    // Un double clic ne doit pas créer deux routines identiques : l'état
    // React n'est pas encore à jour entre deux clics de la même frame.
    if (creatingRef.current) return;
    creatingRef.current = true;
    setCreating(true);
    try {
      await api.createRoutine(name.trim(), objective.trim());
      toast.show("Routine enregistrée.", "ok");
      setName("");
      setObjective("");
      await load();
    } catch (exc) {
      toast.show(errorMessage(exc), "error");
    } finally {
      creatingRef.current = false;
      setCreating(false);
    }
  }

  async function remove() {
    if (!toDelete) return;
    try {
      await api.deleteRoutine(toDelete.id);
      toast.show("Routine supprimée.", "ok");
      setToDelete(null);
      await load();
    } catch (exc) {
      toast.show(errorMessage(exc), "error");
    }
  }

  const count = routines.length;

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
            Routines
          </p>
          <h1 className="mt-1 text-3xl font-extrabold tracking-tight text-balance sm:text-4xl">
            Actions récurrentes
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-ink-soft dark:text-slate-400">
            Une routine est un modèle de mission : elle ne s'exécute jamais toute seule. Chaque
            lancement crée une mission réelle, avec confirmation.
          </p>
        </div>
        <button type="button" onClick={() => void load()} disabled={loading} className={BTN_GHOST}>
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

      {loading && count === 0 ? (
        <div
          role="status"
          className="surface mb-5 flex items-center gap-3 p-5 text-sm text-ink-soft dark:text-slate-400"
        >
          <Loader2
            size={18}
            aria-hidden="true"
            className="text-brand-600 motion-safe:animate-spin dark:text-brand-100"
          />
          Lecture des routines…
        </div>
      ) : null}

      {!loading && !error ? (
        <p
          role="status"
          className="mb-5 flex items-start gap-3 rounded-2xl border border-slate-900/5 bg-white/60 px-4 py-3 text-sm text-ink-soft dark:border-white/5 dark:bg-white/[0.03] dark:text-slate-400"
        >
          <Repeat2
            size={18}
            aria-hidden="true"
            className="mt-0.5 shrink-0 text-brand-600 dark:text-brand-100"
          />
          <span className="min-w-0">
            {count === 0
              ? "Aucune routine enregistrée pour l'instant : la liste est vide."
              : `${count} routine${count > 1 ? "s" : ""} enregistrée${
                  count > 1 ? "s" : ""
                } · aucune ne s'exécute toute seule.`}
          </span>
        </p>
      ) : null}

      <motion.section
        initial={reduce ? false : { opacity: 0, y: 16 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{
          duration: reduce ? 0 : 0.4,
          delay: reduce ? 0 : 0.04,
          ease: [0.16, 1, 0.3, 1],
        }}
        className="surface mb-6 p-5 sm:p-6"
      >
        <header className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div className="flex min-w-0 items-start gap-3">
            <span className="grid h-10 w-10 shrink-0 place-items-center rounded-2xl bg-brand-50 text-brand-700 dark:bg-brand-600/15 dark:text-brand-100">
              <Plus size={18} aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <h2 className="text-lg font-bold tracking-tight">Nouvelle routine</h2>
              <p className="mt-0.5 text-xs text-ink-soft dark:text-slate-400">
                nom lisible + objectif transmis à MILES
              </p>
            </div>
          </div>
        </header>

        <form onSubmit={create} className="space-y-4">
          <div className="space-y-1.5">
            <label htmlFor="routine-name" className={LABEL}>
              Nom
            </label>
            <input
              ref={nameRef}
              id="routine-name"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="Ex. : revue quotidienne des tests"
              aria-describedby="routine-hint"
              required
              className={INPUT}
            />
          </div>
          <div className="space-y-1.5">
            <label htmlFor="routine-objective" className={LABEL}>
              Objectif
            </label>
            <textarea
              id="routine-objective"
              rows={3}
              value={objective}
              onChange={(event) => setObjective(event.target.value)}
              placeholder="Ex. : exécuter la suite de tests et lister les échecs sans modifier de fichier"
              aria-describedby="routine-hint"
              required
              className={`${INPUT} min-h-24 resize-y py-3`}
            />
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <button type="submit" className={BTN_PRIMARY} disabled={creating}>
              {creating ? (
                <Loader2 size={16} className="motion-safe:animate-spin" aria-hidden="true" />
              ) : (
                <Plus size={16} aria-hidden="true" />
              )}
              {creating ? "Enregistrement…" : "Enregistrer la routine"}
            </button>
            <p
              id="routine-hint"
              className="min-w-0 flex-1 text-xs leading-relaxed text-ink-soft dark:text-slate-400"
            >
              L&apos;objectif est transmis tel quel. La routine ne se lance que sur action
              explicite.
            </p>
          </div>
        </form>
      </motion.section>

      {!loading && !error && count === 0 ? (
        <motion.section
          initial={reduce ? false : { opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: reduce ? 0 : 0.35 }}
          className="surface p-6"
        >
          <div className="flex items-start gap-3">
            <span className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-brand-50 text-brand-700 dark:bg-brand-600/15 dark:text-brand-100">
              <Repeat2 size={20} aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <h2 className="text-base font-bold tracking-tight">Aucune routine</h2>
              <p className="mt-1 max-w-2xl text-sm leading-relaxed text-ink-soft dark:text-slate-400">
                La liste est vide : aucun modèle n&apos;a encore été enregistré. Créez-en un
                ci-dessus ; il ne sera lancé que sur action explicite.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => nameRef.current?.focus()}
            className={`${BTN_SMALL} mt-4`}
          >
            <Plus size={14} aria-hidden="true" />
            Écrire la première routine
          </button>
        </motion.section>
      ) : null}

      {count > 0 ? (
        <>
          <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 className="text-lg font-bold tracking-tight">Routines enregistrées</h2>
              <p className="mt-1 text-xs text-ink-soft dark:text-slate-400">
                l&apos;état vient du serveur, jamais d&apos;une estimation
              </p>
            </div>
            <Pill tone="muted">
              {loading ? "lecture…" : `${count} routine${count > 1 ? "s" : ""}`}
            </Pill>
          </div>

          <ul
            className="space-y-2.5"
            aria-label="Routines enregistrées"
            aria-busy={loading}
            aria-live="polite"
          >
            {routines.map((routine, index) => (
              <motion.li
                key={routine.id}
                initial={reduce ? false : { opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{
                  duration: reduce ? 0 : 0.3,
                  delay: reduce ? 0 : Math.min(index, 4) * 0.04,
                  ease: [0.16, 1, 0.3, 1],
                }}
                whileHover={reduce ? undefined : { y: -4 }}
              >
                <article className="surface flex flex-col gap-4 p-5 transition hover:shadow-lift sm:flex-row sm:items-start">
                  <span className="hidden h-10 w-10 shrink-0 place-items-center rounded-2xl bg-brand-50 text-brand-700 sm:grid dark:bg-brand-600/15 dark:text-brand-100">
                    <Repeat2 size={18} aria-hidden="true" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="min-w-0 break-words text-base font-bold tracking-tight">
                        {routine.name}
                      </h3>
                      <Pill
                        tone={routine.enabled ? "ok" : "muted"}
                        icon={routine.enabled ? Check : undefined}
                      >
                        {routine.enabled ? "active" : "désactivée"}
                      </Pill>
                    </div>
                    <p className="mt-2 break-words text-sm leading-relaxed text-ink-soft dark:text-slate-300">
                      {routine.objective}
                    </p>
                    <p className="mt-2 flex items-center gap-1.5 text-xs text-ink-soft dark:text-slate-400">
                      <CalendarClock size={13} aria-hidden="true" className="shrink-0" />
                      Dernier lancement :{" "}
                      {routine.last_run_at ? formatDate(routine.last_run_at) : "jamais"}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 sm:shrink-0">
                    <ConfirmButton
                      action="routine.run"
                      payload={{ routine_id: routine.id }}
                      label="Lancer"
                      ariaLabel={`Lancer la routine ${routine.name}`}
                      icon={Play}
                      onDone={() => void load()}
                    />
                    <button
                      type="button"
                      onClick={() => setToDelete(routine)}
                      aria-haspopup="dialog"
                      aria-label={`Supprimer la routine ${routine.name}`}
                      className={BTN_DANGER_GHOST}
                    >
                      <Trash2 size={15} aria-hidden="true" />
                      Supprimer
                    </button>
                  </div>
                </article>
              </motion.li>
            ))}
          </ul>
        </>
      ) : null}

      {toDelete ? (
        <DeleteDialog
          routine={toDelete}
          reduce={reduce}
          onCancel={closeDelete}
          onConfirm={() => void remove()}
        />
      ) : null}
    </>
  );
}

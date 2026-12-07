import { useCallback, useEffect, useId, useRef, useState } from "react";
import type { ReactNode } from "react";
import { createPortal } from "react-dom";
import { motion, useReducedMotion } from "framer-motion";
import {
  Activity,
  Bot,
  Check,
  CheckCircle2,
  CircleAlert,
  Cpu,
  Feather,
  Info,
  KeyRound,
  Loader2,
  Monitor,
  Power,
  RadioTower,
  RefreshCw,
  ServerOff,
  ShieldCheck,
  Sparkles,
  X,
  Zap,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { api, errorMessage } from "../api";
import type { ProviderInfo, ProviderStatus } from "../types";
import { providerLabel, summarizeResult } from "../format";
import { useToast } from "../toast";

type Tone = "ok" | "warn" | "muted" | "accent";

const TONE_CLASSES: Record<Tone, string> = {
  ok: "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-600/15 dark:bg-emerald-500/10 dark:text-emerald-300 dark:ring-emerald-400/20",
  warn: "bg-amber-50 text-amber-800 ring-1 ring-amber-600/20 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-400/20",
  muted:
    "bg-slate-100 text-slate-600 ring-1 ring-slate-900/10 dark:bg-white/5 dark:text-slate-300 dark:ring-white/10",
  accent:
    "bg-brand-50 text-brand-700 ring-1 ring-brand-600/15 dark:bg-brand-600/15 dark:text-brand-100 dark:ring-brand-500/20",
};

const PROVIDER_ICONS: Record<string, LucideIcon> = {
  groq: Zap,
  openai: Bot,
  anthropic: Feather,
  gemini: Sparkles,
  ollama: Monitor,
};

const BTN_PRIMARY =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-pill bg-brand-600 px-4 py-2 text-sm font-semibold text-white shadow-soft transition hover:bg-brand-700 motion-safe:hover:-translate-y-0.5 disabled:cursor-not-allowed disabled:opacity-60";

const BTN_GHOST =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-pill border border-slate-900/10 bg-white/70 px-4 py-2 text-sm font-medium text-ink transition hover:bg-white disabled:cursor-not-allowed disabled:opacity-60 dark:border-white/10 dark:bg-white/5 dark:text-slate-100 dark:hover:bg-white/10";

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

function Code({ children }: { children: ReactNode }) {
  return (
    <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[0.95em] text-ink dark:bg-white/10 dark:text-slate-200">
      {children}
    </code>
  );
}

function Panel({
  icon: Icon,
  title,
  subtitle,
  actions,
  index,
  reduce,
  className = "",
  children,
}: {
  icon: LucideIcon;
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  index: number;
  reduce: boolean | null;
  className?: string;
  children: ReactNode;
}) {
  return (
    <motion.section
      initial={reduce ? false : { opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{
        duration: reduce ? 0 : 0.4,
        delay: reduce ? 0 : Math.min(index, 4) * 0.04,
        ease: [0.16, 1, 0.3, 1],
      }}
      whileHover={reduce ? undefined : { y: -4 }}
      className={`surface p-5 sm:p-6 ${className}`}
    >
      <header className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <span className="grid h-10 w-10 shrink-0 place-items-center rounded-2xl bg-brand-50 text-brand-700 dark:bg-brand-600/15 dark:text-brand-100">
            <Icon size={18} aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <h2 className="text-lg font-bold tracking-tight">{title}</h2>
            {subtitle ? (
              <p className="mt-0.5 text-xs text-ink-soft dark:text-slate-400">{subtitle}</p>
            ) : null}
          </div>
        </div>
        {actions ? <div className="shrink-0">{actions}</div> : null}
      </header>
      {children}
    </motion.section>
  );
}

function ConfirmButton({
  action,
  payload,
  label,
  icon: Icon,
  variant = "primary",
  onDone,
}: {
  action: string;
  payload: Record<string, unknown>;
  label: string;
  icon: LucideIcon;
  variant?: "primary" | "ghost";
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
        className={variant === "ghost" ? BTN_GHOST : BTN_PRIMARY}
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
                  <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-brand-50 text-brand-700 dark:bg-brand-600/15 dark:text-brand-100">
                    <ShieldCheck size={18} aria-hidden="true" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <h2 id={titleId} className="text-base font-bold tracking-tight">
                      Confirmation
                    </h2>
                    <p className="mt-0.5 text-xs text-ink-soft dark:text-slate-400">
                      une vérification avant l'action réelle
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
                  L'action est réellement exécutée après confirmation ; le jeton est à usage unique
                  et expire en 60 secondes.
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

function onBox(): boolean {
  return ["127.0.0.1", "localhost", "::1"].includes(window.location.hostname);
}

export function ProvidersPage() {
  const reduce = useReducedMotion();
  const [items, setItems] = useState<ProviderInfo[]>([]);
  const [status, setStatus] = useState<ProviderStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const onTheBox = onBox();
  // Couche 1 : l'état de l'accès en une phrase, avant la grille des choix.
  const summary = status?.configured
    ? `Accès actif : ${providerLabel(status.provider)} (${status.model || "modèle par défaut"}).`
    : "Aucun accès autorisé : la box ne peut encore appeler aucun modèle.";

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await api.providers();
      setItems(result.providers);
      setStatus(result.status);
    } catch (exc) {
      setError(errorMessage(exc));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    document.title = "Fournisseurs IA — Miles Companion";
    void load();
  }, [load]);

  function authorize(id: string) {
    window.open(`/setup?provider=${encodeURIComponent(id)}`, "_blank", "noopener");
  }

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
            Intelligence artificielle
          </p>
          <h1 className="mt-1 text-3xl font-extrabold tracking-tight text-balance sm:text-4xl">
            Accès aux fournisseurs
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-ink-soft dark:text-slate-400">
            Un accès s'autorise, il ne se saisit pas : aucun champ de clé n'existe dans le site.
            L'autorisation est enregistrée sur la box, le navigateur ne reçoit qu'un état.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          className={BTN_GHOST}
        >
          <RefreshCw
            size={15}
            aria-hidden="true"
            className={loading ? "motion-safe:animate-spin" : ""}
          />
          {loading ? "Lecture…" : "Rafraîchir"}
        </button>
      </motion.header>

      {!loading && status ? (
        <p
          role="status"
          className={`mb-5 flex items-start gap-3 rounded-2xl border px-4 py-3 text-sm ${
            status.configured
              ? "border-emerald-200 bg-emerald-50 text-emerald-900 dark:border-emerald-500/20 dark:bg-emerald-500/10 dark:text-emerald-200"
              : "border-amber-200 bg-amber-50 text-amber-900 dark:border-amber-500/20 dark:bg-amber-500/10 dark:text-amber-200"
          }`}
        >
          {status.configured ? (
            <CheckCircle2
              size={18}
              aria-hidden="true"
              className="mt-0.5 shrink-0 text-emerald-600 dark:text-emerald-300"
            />
          ) : (
            <KeyRound
              size={18}
              aria-hidden="true"
              className="mt-0.5 shrink-0 text-amber-600 dark:text-amber-300"
            />
          )}
          <span className="min-w-0">
            <strong className="font-semibold">{summary}</strong>{" "}
            {status.configured
              ? "Le navigateur ne reçoit qu'un état, jamais la clé."
              : "Autorisez un fournisseur depuis la box pour débloquer l'assistant."}
          </span>
        </p>
      ) : null}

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

      {loading && items.length === 0 ? (
        <div
          role="status"
          className="surface mb-5 flex items-center gap-3 p-5 text-sm text-ink-soft dark:text-slate-400"
        >
          <Loader2
            size={18}
            aria-hidden="true"
            className="text-brand-600 motion-safe:animate-spin dark:text-brand-100"
          />
          Lecture des accès…
        </div>
      ) : null}

      {!loading && !error && items.length === 0 ? (
        <div className="surface mb-5 p-6">
          <div className="flex items-start gap-3">
            <span className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-brand-50 text-brand-700 dark:bg-brand-600/15 dark:text-brand-100">
              <ServerOff size={20} aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <h2 className="text-base font-bold tracking-tight">Aucun fournisseur détecté</h2>
              <p className="mt-1 max-w-2xl text-sm leading-relaxed text-ink-soft dark:text-slate-400">
                La box n'a renvoyé aucun accès : le catalogue est vide ou la lecture a été
                interrompue. Relancez la lecture, puis vérifiez la configuration de la box.
              </p>
            </div>
          </div>
          <button type="button" onClick={() => void load()} className={`${BTN_GHOST} mt-4`}>
            <RefreshCw size={15} aria-hidden="true" />
            Rafraîchir le catalogue
          </button>
        </div>
      ) : null}

      {status ? (
        <Panel
          icon={Activity}
          title="Accès actif"
          subtitle="état lu sur la box, jamais déduit"
          index={0}
          reduce={reduce}
        >
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="min-w-0">
              <p className="break-words text-2xl font-extrabold tracking-tight">
                {providerLabel(status.provider)}
              </p>
              <p className="mt-1 break-words text-sm text-ink-soft dark:text-slate-300">
                {status.model || "modèle par défaut"} · mode {status.mode || "inconnu"}
              </p>
            </div>
            <Pill
              tone={status.configured ? "ok" : "warn"}
              icon={status.configured ? CheckCircle2 : KeyRound}
            >
              {status.configured ? "accès autorisé" : "aucun accès"}
            </Pill>
          </div>
          <p className="mt-4 flex items-start gap-2 rounded-2xl bg-slate-50 px-4 py-3 text-xs leading-relaxed text-ink-soft dark:bg-white/[0.03] dark:text-slate-400">
            <Info size={14} aria-hidden="true" className="mt-0.5 shrink-0" />
            <span>
              {status.restart_required
                ? "Redémarrage de miles.py requis pour que le nouvel accès prenne effet."
                : "Un changement d'accès prend effet au prochain démarrage de miles.py."}
            </span>
          </p>
        </Panel>
      ) : null}

      <div className="mt-5 grid items-stretch gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {items.map((provider, index) => {
          const local = provider.mode === "local";
          const ready = provider.configured || local;
          const Icon = PROVIDER_ICONS[provider.id] ?? Bot;
          return (
            <motion.article
              key={provider.id}
              initial={reduce ? false : { opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{
                duration: reduce ? 0 : 0.4,
                delay: reduce ? 0 : Math.min(index + 1, 4) * 0.04,
                ease: [0.16, 1, 0.3, 1],
              }}
              whileHover={reduce ? undefined : { y: -4 }}
              className="surface flex h-full flex-col p-5"
            >
              <div className="flex items-start gap-3">
                <span className="grid h-10 w-10 shrink-0 place-items-center rounded-2xl bg-brand-50 text-brand-700 dark:bg-brand-600/15 dark:text-brand-100">
                  <Icon size={18} aria-hidden="true" />
                </span>
                <div className="min-w-0 flex-1">
                  <h2 className="break-words text-base font-bold tracking-tight">{provider.label}</h2>
                  <p className="mt-0.5 text-xs text-ink-soft dark:text-slate-400">
                    {local ? "moteur local · aucun appel sortant" : "service distant"}
                  </p>
                </div>
                <span className="shrink-0">
                  {provider.active ? (
                    <Pill tone="ok">actif</Pill>
                  ) : ready ? (
                    <Pill tone="muted">autorisé</Pill>
                  ) : (
                    <Pill tone="warn">non autorisé</Pill>
                  )}
                </span>
              </div>

              <p className="mt-4 inline-flex w-fit max-w-full items-center gap-2 rounded-pill bg-slate-100 px-3 py-1 font-mono text-[11px] text-ink-soft dark:bg-white/5 dark:text-slate-300">
                <Cpu size={12} aria-hidden="true" className="shrink-0" />
                <span className="min-w-0 truncate">{provider.model || "modèle par défaut"}</span>
              </p>

              <ul className="mt-4 space-y-2 text-xs leading-relaxed">
                <li className="flex items-start gap-2">
                  <Check
                    size={14}
                    aria-hidden="true"
                    className="mt-0.5 shrink-0 text-emerald-600 dark:text-emerald-300"
                  />
                  <span className="min-w-0 text-ink-soft dark:text-slate-300">
                    {local
                      ? "Ce que vous y gagnez : aucun appel sortant, aucune autorisation."
                      : "Ce que vous y gagnez : un modèle hébergé, sans charge sur la box."}
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <Info
                    size={14}
                    aria-hidden="true"
                    className="mt-0.5 shrink-0 text-brand-600 dark:text-brand-100"
                  />
                  <span className="min-w-0 text-ink-soft dark:text-slate-300">
                    {local
                      ? "Ce qu'il implique : la qualité dépend de la machine locale."
                      : "Ce qu'il implique : une autorisation sur la box et des appels sortants."}
                  </span>
                </li>
              </ul>

              <div className="mt-auto flex flex-wrap items-center gap-2 pt-5">
                {!local && !ready ? (
                  <button
                    type="button"
                    className={BTN_PRIMARY}
                    onClick={() => authorize(provider.id)}
                    disabled={!onTheBox}
                    title={
                      onTheBox
                        ? "Ouvre la page d'autorisation de la box"
                        : "L'autorisation se donne sur la box elle-même (127.0.0.1)"
                    }
                    aria-describedby={!onTheBox ? `box-only-${provider.id}` : undefined}
                  >
                    <ShieldCheck size={16} aria-hidden="true" />
                    Autoriser
                  </button>
                ) : null}

                {ready && !provider.active ? (
                  <ConfirmButton
                    action="provider.activate"
                    payload={{ provider: provider.id }}
                    label="Activer"
                    icon={Power}
                    onDone={() => void load()}
                  />
                ) : null}

                {ready ? (
                  <ConfirmButton
                    action="provider.test"
                    payload={{ provider: provider.id }}
                    label="Tester"
                    icon={RadioTower}
                    variant="ghost"
                    onDone={() => void load()}
                  />
                ) : null}
              </div>

              {!local && !ready && !onTheBox ? (
                <p
                  id={`box-only-${provider.id}`}
                  className="mt-3 text-xs leading-relaxed text-ink-soft dark:text-slate-400"
                >
                  À ouvrir depuis la box : <Code>http://127.0.0.1:8787/setup</Code>. Le site distant
                  ne collecte jamais d'accès.
                </p>
              ) : null}
            </motion.article>
          );
        })}
      </div>

      <Panel
        icon={ShieldCheck}
        title="Ce que le site ne fait jamais"
        subtitle="règles non négociables"
        index={items.length + 1}
        reduce={reduce}
        className="mt-5"
      >
        <ul className="space-y-2.5 text-sm">
          {[
            "Demander une clé, sa longueur ou un extrait dans l'interface du site.",
            "Journaliser un accès ou un jeton de session.",
            "Stocker un accès dans la base SQLite du site ou dans le navigateur.",
            "Servir une page d'autorisation hors de la boucle locale.",
          ].map((rule) => (
            <li key={rule} className="flex items-start gap-2.5">
              <ShieldCheck
                size={15}
                aria-hidden="true"
                className="mt-0.5 shrink-0 text-brand-600 dark:text-brand-100"
              />
              <span className="min-w-0 leading-relaxed text-ink-soft dark:text-slate-300">
                {rule}
              </span>
            </li>
          ))}
        </ul>
      </Panel>
    </>
  );
}

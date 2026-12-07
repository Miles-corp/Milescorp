import { useCallback, useEffect, useId, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { createPortal } from "react-dom";
import { useNavigate } from "react-router-dom";
import { motion, useReducedMotion } from "framer-motion";
import {
  ChevronDown,
  CircleAlert,
  CloudOff,
  Database,
  Download,
  KeyRound,
  Loader2,
  Lock,
  LogOut,
  RefreshCw,
  Server,
  ShieldCheck,
  Terminal,
  Trash2,
  UserPlus,
  UserRound,
  Users,
  X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { api, errorMessage } from "../api";
import type { Account } from "../types";
import { formatDate } from "../format";
import { useAuth } from "../auth";
import { useToast } from "../toast";
import { promptInstall, useInstallState } from "../pwa";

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

const INPUT =
  "min-h-11 w-full rounded-2xl border border-slate-900/10 bg-white/80 px-4 py-2.5 text-sm text-ink outline-none transition placeholder:text-ink-soft focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 dark:border-white/10 dark:bg-white/[0.04] dark:text-slate-100 dark:placeholder:text-slate-400";

const LABEL = "block text-xs font-medium text-ink-soft dark:text-slate-300";

const BTN_PRIMARY =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-pill bg-brand-600 px-5 py-2 text-sm font-semibold text-white shadow-soft transition enabled:hover:bg-brand-700 motion-safe:enabled:hover:-translate-y-0.5 disabled:cursor-not-allowed disabled:opacity-60";

const BTN_GHOST =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-pill border border-slate-900/10 bg-white/70 px-4 py-2 text-sm font-medium text-ink transition enabled:hover:bg-white motion-safe:enabled:hover:-translate-y-0.5 disabled:cursor-not-allowed disabled:opacity-60 dark:border-white/10 dark:bg-white/5 dark:text-slate-100 dark:enabled:hover:bg-white/10";

const BTN_DANGER =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-pill bg-coral-600 px-5 py-2 text-sm font-semibold text-white shadow-soft transition enabled:hover:bg-rose-700 motion-safe:enabled:hover:-translate-y-0.5 disabled:cursor-not-allowed disabled:opacity-60";

const BTN_SMALL =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-pill border border-slate-900/10 bg-white/70 px-3.5 py-2 text-xs font-medium text-ink transition enabled:hover:bg-white disabled:cursor-not-allowed disabled:opacity-60 dark:border-white/10 dark:bg-white/5 dark:text-slate-100 dark:enabled:hover:bg-white/10";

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

function InstallCard({ index, reduce }: { index: number; reduce: boolean | null }) {
  const toast = useToast();
  const { installed, canInstall, ios } = useInstallState();
  const [busy, setBusy] = useState(false);

  async function install() {
    setBusy(true);
    try {
      const outcome = await promptInstall();
      if (outcome === "accepted") {
        toast.show("Installation lancée : l'application s'ouvre dans sa propre fenêtre.", "ok");
      } else if (outcome === "dismissed") {
        toast.show("Installation annulée. Vous pourrez la relancer depuis les Réglages.", "info");
      } else {
        toast.show("Le navigateur ne propose pas l'installation pour l'instant.", "info");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel
      icon={Download}
      title="Application"
      subtitle="installer le cockpit sur cet appareil, sans magasin d'applications"
      index={index}
      reduce={reduce}
      actions={
        installed ? (
          <Pill tone="ok">installée</Pill>
        ) : canInstall ? (
          <Pill tone="accent">disponible</Pill>
        ) : undefined
      }
    >
      {installed ? (
        <p className="text-sm leading-relaxed text-ink-soft dark:text-slate-300">
          Le cockpit s'ouvre comme une application : fenêtre dédiée, icône sur le bureau ou l'écran
          d'accueil. Les pages déjà visitées restent lisibles hors ligne ; les mesures et les
          missions demandent toujours la box.
        </p>
      ) : canInstall ? (
        <>
          <p className="text-sm leading-relaxed text-ink-soft dark:text-slate-300">
            Le navigateur installe le site tel qu'il est servi par la box : aucun paquet à
            télécharger, aucune boutique. Le service worker garde la coque et les ressources locales
            pour un démarrage hors ligne.
          </p>
          <button type="button" className={`${BTN_PRIMARY} mt-4`} onClick={() => void install()} disabled={busy}>
            {busy ? (
              <Loader2 size={16} className="motion-safe:animate-spin" aria-hidden="true" />
            ) : (
              <Download size={16} aria-hidden="true" />
            )}
            {busy ? "Installation…" : "Installer l'application"}
          </button>
        </>
      ) : ios ? (
        <>
          <p className="text-sm leading-relaxed text-ink-soft dark:text-slate-300">
            Sur iPhone et iPad, l'installation passe par Safari — c'est le seul navigateur autorisé à
            ajouter une application à l'écran d'accueil.
          </p>
          <ol className="mt-3 list-decimal space-y-1.5 pl-5 text-sm leading-relaxed text-ink-soft dark:text-slate-300">
            <li>
              Touchez <strong className="font-semibold text-ink dark:text-slate-100">Partager</strong>{" "}
              dans la barre de Safari.
            </li>
            <li>
              Choisissez{" "}
              <strong className="font-semibold text-ink dark:text-slate-100">
                Sur l'écran d'accueil
              </strong>
              , puis <strong className="font-semibold text-ink dark:text-slate-100">Ajouter</strong>.
            </li>
            <li>Ouvrez l'icône « Miles » : le cockpit s'affiche en plein écran.</li>
          </ol>
        </>
      ) : (
        <>
          <p className="text-sm leading-relaxed text-ink-soft dark:text-slate-300">
            Ce navigateur ne propose pas l'installation directe. Sur ordinateur, ouvrez le site dans{" "}
            <strong className="font-semibold text-ink dark:text-slate-100">Chrome</strong> ou{" "}
            <strong className="font-semibold text-ink dark:text-slate-100">Edge</strong> puis utilisez
            le menu <strong className="font-semibold text-ink dark:text-slate-100">⋮ → Installer Miles Companion</strong>.
            Sur Android, même chemin depuis Chrome.
          </p>
          <p className="mt-2 text-sm leading-relaxed text-ink-soft dark:text-slate-300">
            L'installation n'est possible qu'en <Code>localhost</Code> ou en HTTPS : sur une adresse{" "}
            <Code>http://192.168…</Code> le navigateur la refuse tant que le certificat local n'est
            pas en place.
          </p>
        </>
      )}
    </Panel>
  );
}

function DeleteDialog({
  account,
  busy,
  reduce,
  onCancel,
  onConfirm,
}: {
  account: Account;
  busy: boolean;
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
        if (busy) return;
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
  }, [busy, onCancel]);

  return createPortal(
    <div
      role="presentation"
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4 backdrop-blur-sm"
      onMouseDown={() => {
        if (!busy) onCancel();
      }}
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
              Supprimer le compte
            </h2>
            <p className="mt-0.5 text-xs text-ink-soft dark:text-slate-400">
              cette action retire le compte et ses préférences
            </p>
          </div>
          <button
            type="button"
            onClick={onCancel}
            disabled={busy}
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
          Supprimer « {account.username} » ? Ses sessions et préférences seront supprimées. Le
          journal d'audit conserve les événements expurgés.
        </p>

        <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <button
            ref={cancelRef}
            type="button"
            onClick={onCancel}
            disabled={busy}
            className={BTN_GHOST}
          >
            Annuler
          </button>
          <button type="button" onClick={onConfirm} disabled={busy} className={BTN_DANGER}>
            {busy ? (
              <Loader2 size={16} className="motion-safe:animate-spin" aria-hidden="true" />
            ) : (
              <Trash2 size={16} aria-hidden="true" />
            )}
            {busy ? "Suppression…" : "Supprimer"}
          </button>
        </div>
      </motion.div>
    </div>,
    document.body,
  );
}

export function SettingsPage() {
  const { me, setDevMode, logout } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  const reduce = useReducedMotion();
  const admin = me?.account.role === "admin";

  const [accounts, setAccounts] = useState<Account[]>([]);
  const [loadingAccounts, setLoadingAccounts] = useState(false);
  const [accountsError, setAccountsError] = useState<string | null>(null);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [changing, setChanging] = useState(false);

  const [newUsername, setNewUsername] = useState("");
  const [newName, setNewName] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState("user");
  const [creating, setCreating] = useState(false);
  const [toDelete, setToDelete] = useState<Account | null>(null);
  const [removing, setRemoving] = useState(false);

  const closeDelete = useCallback(() => setToDelete(null), []);

  const loadAccounts = useCallback(async () => {
    if (!admin) return;
    setLoadingAccounts(true);
    setAccountsError(null);
    try {
      const result = await api.accounts();
      setAccounts(result.accounts);
    } catch (exc) {
      setAccountsError(errorMessage(exc));
    } finally {
      setLoadingAccounts(false);
    }
  }, [admin]);

  useEffect(() => {
    document.title = "Réglages — Miles Companion";
    void loadAccounts();
  }, [loadAccounts]);

  async function toggleDev() {
    if (!me) return;
    try {
      await setDevMode(!me.preferences.dev_mode);
      toast.show(
        me.preferences.dev_mode ? "Mode développeur désactivé." : "Mode développeur activé.",
        "ok",
      );
    } catch (exc) {
      toast.show(errorMessage(exc), "error");
    }
  }

  async function changePassword(event: FormEvent) {
    event.preventDefault();
    if (next !== confirm) {
      toast.show("Les deux saisies du nouveau mot de passe diffèrent.", "error");
      return;
    }
    setChanging(true);
    try {
      await api.changePassword(current, next);
      toast.show("Mot de passe changé. Reconnectez-vous.", "ok");
      await logout();
      navigate("/connexion", { replace: true });
    } catch (exc) {
      toast.show(errorMessage(exc), "error");
    } finally {
      setChanging(false);
    }
  }

  async function createAccount(event: FormEvent) {
    event.preventDefault();
    setCreating(true);
    try {
      await api.createAccount({
        username: newUsername.trim(),
        password: newPassword,
        role: newRole,
        display_name: newName.trim(),
      });
      toast.show("Compte créé.", "ok");
      setNewUsername("");
      setNewName("");
      setNewPassword("");
      setNewRole("user");
      await loadAccounts();
    } catch (exc) {
      toast.show(errorMessage(exc), "error");
    } finally {
      setCreating(false);
    }
  }

  async function changeRole(account: Account, role: string) {
    try {
      await api.updateAccount(account.id, { role });
      toast.show(`Rôle de ${account.username} : ${role}.`, "ok");
      await loadAccounts();
    } catch (exc) {
      toast.show(errorMessage(exc), "error");
    }
  }

  async function toggleDisabled(account: Account) {
    try {
      await api.updateAccount(account.id, { disabled: !account.disabled });
      toast.show(account.disabled ? "Compte réactivé." : "Compte désactivé.", "ok");
      await loadAccounts();
    } catch (exc) {
      toast.show(errorMessage(exc), "error");
    }
  }

  async function removeAccount() {
    if (!toDelete) return;
    setRemoving(true);
    try {
      await api.deleteAccount(toDelete.id);
      toast.show("Compte supprimé.", "ok");
      setToDelete(null);
      await loadAccounts();
    } catch (exc) {
      toast.show(errorMessage(exc), "error");
    } finally {
      setRemoving(false);
    }
  }

  const currentRole = me
    ? me.account.role === "admin"
      ? "administrateur"
      : "utilisateur"
    : "inconnu";

  return (
    <>
      <motion.header
        initial={reduce ? false : { opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: reduce ? 0 : 0.4, ease: [0.16, 1, 0.3, 1] }}
        className="mb-8"
      >
        <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-brand-600 dark:text-brand-100">
          Réglages
        </p>
        <h1 className="mt-1 text-3xl font-extrabold tracking-tight text-balance sm:text-4xl">
          Compte et sécurité
        </h1>
        <p className="mt-2 max-w-2xl text-sm leading-relaxed text-ink-soft dark:text-slate-400">
          Comptes locaux, sessions révocables, aucun e-mail sortant. Les deux administrateurs
          maximum sont garantis par une transaction SQLite.
        </p>
      </motion.header>

      {me ? (
        <p
          role="status"
          className="mb-5 flex items-start gap-3 rounded-2xl border border-brand-600/15 bg-brand-50 px-4 py-3 text-sm text-brand-700 dark:border-brand-500/20 dark:bg-brand-600/10 dark:text-brand-100"
        >
          <ShieldCheck size={18} aria-hidden="true" className="mt-0.5 shrink-0" />
          <span className="min-w-0">
            Session ouverte en tant que{" "}
            <strong className="font-semibold">{me.account.display_name}</strong> · {currentRole}.
            Tout reste sur la box : comptes locaux, aucune ressource distante.
          </span>
        </p>
      ) : null}

      <div className="grid items-start gap-5 lg:grid-cols-2">
        <Panel
          icon={UserRound}
          title="Votre compte"
          subtitle="session en cours"
          index={0}
          reduce={reduce}
        >
          <dl className="divide-y divide-slate-900/5 text-sm dark:divide-white/5">
            <div className="grid grid-cols-[minmax(0,8rem)_1fr] gap-3 py-2 first:pt-0">
              <dt className="text-ink-soft dark:text-slate-400">Identifiant</dt>
              <dd className="min-w-0 break-words font-medium">{me?.account.username ?? "inconnu"}</dd>
            </div>
            <div className="grid grid-cols-[minmax(0,8rem)_1fr] gap-3 py-2">
              <dt className="text-ink-soft dark:text-slate-400">Nom affiché</dt>
              <dd className="min-w-0 break-words font-medium">
                {me?.account.display_name ?? "inconnu"}
              </dd>
            </div>
            <div className="grid grid-cols-[minmax(0,8rem)_1fr] gap-3 py-2">
              <dt className="text-ink-soft dark:text-slate-400">Rôle</dt>
              <dd className="font-medium">{currentRole}</dd>
            </div>
            <div className="grid grid-cols-[minmax(0,8rem)_1fr] gap-3 py-2 last:pb-0">
              <dt className="text-ink-soft dark:text-slate-400">Dernière connexion</dt>
              <dd className="font-medium">{formatDate(me?.account.last_login_at ?? null)}</dd>
            </div>
          </dl>

          <div className="mt-5 flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-900/5 bg-white/50 p-4 dark:border-white/5 dark:bg-white/[0.03]">
            <div className="min-w-0">
              <strong className="block text-sm font-semibold">Mode développeur</strong>
              <p
                id="dev-mode-hint"
                className="mt-1 text-xs leading-relaxed text-ink-soft dark:text-slate-400"
              >
                Affiche les détails techniques, le journal d'audit et le journal d'accès. Chaque
                consultation est journalisée.
              </p>
            </div>
            <button
              type="button"
              className={me?.preferences.dev_mode ? BTN_DANGER : BTN_GHOST}
              onClick={() => void toggleDev()}
              aria-pressed={Boolean(me?.preferences.dev_mode)}
              aria-describedby="dev-mode-hint"
            >
              <Terminal size={16} aria-hidden="true" />
              {me?.preferences.dev_mode ? "Désactiver le mode développeur" : "Activer le mode développeur"}
            </button>
          </div>

          <button
            type="button"
            className={`${BTN_GHOST} mt-4`}
            onClick={async () => {
              await logout();
              navigate("/connexion", { replace: true });
            }}
          >
            <LogOut size={16} aria-hidden="true" />
            Fermer la session
          </button>
        </Panel>

        <Panel
          icon={KeyRound}
          title="Changer le mot de passe"
          subtitle="12 caractères minimum"
          index={1}
          reduce={reduce}
        >
          <form onSubmit={changePassword} className="space-y-4">
            <div className="space-y-1.5">
              <label htmlFor="current-password" className={LABEL}>
                Mot de passe actuel
              </label>
              <input
                id="current-password"
                type="password"
                autoComplete="current-password"
                value={current}
                onChange={(event) => setCurrent(event.target.value)}
                required
                className={INPUT}
              />
            </div>
            <div className="space-y-1.5">
              <label htmlFor="new-password" className={LABEL}>
                Nouveau mot de passe
              </label>
              <input
                id="new-password"
                type="password"
                autoComplete="new-password"
                value={next}
                onChange={(event) => setNext(event.target.value)}
                aria-describedby="password-hint"
                minLength={12}
                required
                className={INPUT}
              />
            </div>
            <div className="space-y-1.5">
              <label htmlFor="confirm-password" className={LABEL}>
                Confirmer
              </label>
              <input
                id="confirm-password"
                type="password"
                autoComplete="new-password"
                value={confirm}
                onChange={(event) => setConfirm(event.target.value)}
                aria-describedby="password-hint"
                minLength={12}
                required
                className={INPUT}
              />
            </div>
            <p
              id="password-hint"
              className="rounded-2xl border border-slate-900/5 bg-white/50 px-4 py-3 text-xs leading-relaxed text-ink-soft dark:border-white/5 dark:bg-white/[0.03] dark:text-slate-400"
            >
              Le changement révoque toutes les sessions, y compris celle-ci : vous devrez vous
              reconnecter. Les deux saisies doivent être identiques.
            </p>
            <button type="submit" className={BTN_PRIMARY} disabled={changing}>
              {changing ? (
                <Loader2 size={16} className="motion-safe:animate-spin" aria-hidden="true" />
              ) : (
                <KeyRound size={16} aria-hidden="true" />
              )}
              {changing ? "Changement…" : "Changer le mot de passe"}
            </button>
          </form>
        </Panel>
      </div>

      <div className="mt-5 grid items-start gap-5 lg:grid-cols-2">
        <InstallCard index={2} reduce={reduce} />

        <Panel
          icon={ShieldCheck}
          title="Sécurité et données"
          subtitle="ce que le site stocke réellement"
          index={3}
          reduce={reduce}
        >
          <ul className="space-y-3 text-sm">
            {[
              {
                key: "base",
                icon: Database,
                node: (
                  <>
                    Base locale : <Code>data/companion.db</Code> (comptes, sessions hachées,
                    préférences, audit, routines).
                  </>
                ),
              },
              {
                key: "cles",
                icon: KeyRound,
                node: (
                  <>
                    Aucune clé de fournisseur dans cette base : elles vivent dans le{" "}
                    <Code>.env</Code> de la box.
                  </>
                ),
              },
              {
                key: "reseau",
                icon: CloudOff,
                node: <>Aucune ressource distante, aucun analytics, aucun cookie tiers.</>,
              },
              {
                key: "session",
                icon: Lock,
                node: (
                  <>
                    Le jeton de session est <Code>HttpOnly</Code> ; seul son hachage est stocké.
                  </>
                ),
              },
              {
                key: "miles",
                icon: Server,
                node: (
                  <>Le jeton MILES reste côté serveur et n'atteint jamais le navigateur.</>
                ),
              },
            ].map((point) => (
              <li key={point.key} className="flex items-start gap-2.5">
                <point.icon
                  size={15}
                  aria-hidden="true"
                  className="mt-0.5 shrink-0 text-brand-600 dark:text-brand-100"
                />
                <span className="min-w-0 leading-relaxed text-ink-soft dark:text-slate-300">
                  {point.node}
                </span>
              </li>
            ))}
          </ul>
        </Panel>
      </div>

      {admin ? (
        <motion.section
          initial={reduce ? false : { opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{
            duration: reduce ? 0 : 0.4,
            delay: reduce ? 0 : 0.16,
            ease: [0.16, 1, 0.3, 1],
          }}
          whileHover={reduce ? undefined : { y: -4 }}
          className="surface mt-5 p-5 sm:p-6"
        >
          <details className="group">
            <summary className="flex min-h-11 cursor-pointer list-none items-center gap-3 [&::-webkit-details-marker]:hidden">
              <span className="grid h-10 w-10 shrink-0 place-items-center rounded-2xl bg-brand-50 text-brand-700 dark:bg-brand-600/15 dark:text-brand-100">
                <Users size={18} aria-hidden="true" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-lg font-bold tracking-tight">
                  Gérer les comptes locaux
                </span>
                <span className="mt-0.5 block text-xs text-ink-soft dark:text-slate-400">
                  deux administrateurs maximum · sessions révocables immédiatement
                </span>
              </span>
              <span className="shrink-0">
                <Pill tone="muted">
                  {loadingAccounts
                    ? "lecture…"
                    : `${accounts.length} compte${accounts.length > 1 ? "s" : ""}`}
                </Pill>
              </span>
              <ChevronDown
                size={18}
                aria-hidden="true"
                className="shrink-0 text-ink-soft transition group-open:rotate-180 dark:text-slate-400"
              />
            </summary>

            <div className="mt-5 border-t border-slate-900/10 pt-5 dark:border-white/10">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="text-sm font-semibold">Comptes</h3>
                  <p className="mt-0.5 text-xs text-ink-soft dark:text-slate-400">
                    les comptes désactivés perdent immédiatement leurs sessions
                  </p>
                </div>
                <button
                  type="button"
                  className={BTN_SMALL}
                  onClick={() => void loadAccounts()}
                  disabled={loadingAccounts}
                >
                  <RefreshCw
                    size={14}
                    aria-hidden="true"
                    className={loadingAccounts ? "motion-safe:animate-spin" : ""}
                  />
                  Rafraîchir
                </button>
              </div>

              {accountsError ? (
                <div
                  role="alert"
                  className="mt-4 flex flex-wrap items-center gap-3 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800 dark:border-rose-500/20 dark:bg-rose-500/10 dark:text-rose-200"
                >
                  <CircleAlert size={18} aria-hidden="true" className="shrink-0" />
                  <span className="min-w-0 flex-1">{accountsError}</span>
                  <button
                    type="button"
                    onClick={() => void loadAccounts()}
                    className="inline-flex min-h-11 items-center gap-2 rounded-pill border border-rose-300/70 px-4 text-xs font-semibold transition hover:bg-rose-100 dark:border-rose-400/30 dark:hover:bg-rose-500/10"
                  >
                    <RefreshCw size={14} aria-hidden="true" />
                    Réessayer
                  </button>
                </div>
              ) : null}

              {loadingAccounts && accounts.length === 0 ? (
                <p
                  role="status"
                  className="mt-4 flex items-center gap-2 text-sm text-ink-soft dark:text-slate-400"
                >
                  <Loader2
                    size={16}
                    aria-hidden="true"
                    className="motion-safe:animate-spin text-brand-600 dark:text-brand-100"
                  />
                  Lecture des comptes…
                </p>
              ) : null}

              {!loadingAccounts && !accountsError && accounts.length === 0 ? (
                <div className="mt-4 rounded-2xl border border-dashed border-slate-900/10 px-5 py-6 text-center dark:border-white/10">
                  <Users size={22} aria-hidden="true" className="mx-auto text-ink-soft dark:text-slate-400" />
                  <p className="mt-2 text-sm font-semibold">Aucun compte listé</p>
                  <p className="mx-auto mt-1 max-w-md text-xs leading-relaxed text-ink-soft dark:text-slate-400">
                    La box n'a renvoyé aucun compte : la base est vide ou la lecture a été
                    interrompue. Créez un compte ci-dessous ou relancez la lecture.
                  </p>
                  <button
                    type="button"
                    className={`${BTN_SMALL} mt-3`}
                    onClick={() => void loadAccounts()}
                  >
                    <RefreshCw size={14} aria-hidden="true" />
                    Relire la liste
                  </button>
                </div>
              ) : null}

              {accounts.length > 0 ? (
                <div className="mt-4 overflow-x-auto rounded-2xl border border-slate-900/10 dark:border-white/10">
                  <table className="w-full min-w-[680px] border-collapse text-left text-sm">
                    <caption className="sr-only">
                      Comptes locaux, rôle et état, avec actions d'administration
                    </caption>
                    <thead className="bg-slate-50 text-[10.5px] uppercase tracking-[0.12em] text-ink-soft dark:bg-white/5 dark:text-slate-400">
                      <tr>
                        <th scope="col" className="px-4 py-2.5 font-semibold">
                          Identifiant
                        </th>
                        <th scope="col" className="px-4 py-2.5 font-semibold">
                          Nom
                        </th>
                        <th scope="col" className="px-4 py-2.5 font-semibold">
                          Rôle
                        </th>
                        <th scope="col" className="px-4 py-2.5 font-semibold">
                          État
                        </th>
                        <th scope="col" className="px-4 py-2.5 font-semibold">
                          Actions
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {accounts.map((account) => {
                        const isSelf = account.id === me?.account.id;
                        return (
                          <tr
                            key={account.id}
                            className="border-t border-slate-900/5 align-middle transition hover:bg-slate-50/70 dark:border-white/5 dark:hover:bg-white/[0.03]"
                          >
                            <td className="px-4 py-3">
                              <strong className="font-semibold">{account.username}</strong>
                              {isSelf ? (
                                <span className="text-ink-soft dark:text-slate-400"> (vous)</span>
                              ) : null}
                            </td>
                            <td className="px-4 py-3 text-ink-soft dark:text-slate-300">
                              {account.display_name}
                            </td>
                            <td className="px-4 py-3">
                              <select
                                value={account.role}
                                onChange={(event) => void changeRole(account, event.target.value)}
                                aria-label={`Rôle de ${account.username}`}
                                className={`${INPUT} min-w-[8.5rem] px-3`}
                              >
                                <option value="user">utilisateur</option>
                                <option value="admin">administrateur</option>
                              </select>
                            </td>
                            <td className="px-4 py-3">
                              <Pill tone={account.disabled ? "muted" : "ok"}>
                                {account.disabled ? "désactivé" : "actif"}
                              </Pill>
                            </td>
                            <td className="px-4 py-3">
                              <div className="flex flex-wrap gap-2">
                                <button
                                  type="button"
                                  className={BTN_SMALL}
                                  onClick={() => void toggleDisabled(account)}
                                  disabled={isSelf}
                                  title={
                                    isSelf
                                      ? "Vous ne pouvez pas désactiver le compte de votre session."
                                      : undefined
                                  }
                                  aria-label={`${account.disabled ? "Réactiver" : "Désactiver"} ${account.username}`}
                                >
                                  {account.disabled ? "Réactiver" : "Désactiver"}
                                </button>
                                <button
                                  type="button"
                                  className={BTN_SMALL}
                                  onClick={() => setToDelete(account)}
                                  disabled={isSelf}
                                  aria-haspopup="dialog"
                                  title={
                                    isSelf
                                      ? "Vous ne pouvez pas supprimer le compte de votre session."
                                      : undefined
                                  }
                                  aria-label={`Supprimer ${account.username}`}
                                >
                                  Supprimer
                                </button>
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              ) : null}

              <h3 className="mt-6 text-sm font-semibold">Créer un compte</h3>
              <form onSubmit={createAccount} className="mt-3 grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <label htmlFor="new-username" className={LABEL}>
                    Identifiant
                  </label>
                  <input
                    id="new-username"
                    value={newUsername}
                    onChange={(event) => setNewUsername(event.target.value)}
                    pattern="[a-z0-9][a-z0-9_.\-]{2,31}"
                    title="3 à 32 caractères : minuscules, chiffres, point, tiret, souligné"
                    required
                    className={INPUT}
                  />
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="new-name" className={LABEL}>
                    Nom affiché
                  </label>
                  <input
                    id="new-name"
                    value={newName}
                    onChange={(event) => setNewName(event.target.value)}
                    placeholder="facultatif"
                    className={INPUT}
                  />
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="new-account-password" className={LABEL}>
                    Mot de passe
                  </label>
                  <input
                    id="new-account-password"
                    type="password"
                    autoComplete="new-password"
                    value={newPassword}
                    onChange={(event) => setNewPassword(event.target.value)}
                    aria-describedby="create-hint"
                    minLength={12}
                    required
                    className={INPUT}
                  />
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="new-role" className={LABEL}>
                    Rôle
                  </label>
                  <select
                    id="new-role"
                    value={newRole}
                    onChange={(event) => setNewRole(event.target.value)}
                    className={INPUT}
                  >
                    <option value="user">utilisateur</option>
                    <option value="admin">administrateur</option>
                  </select>
                </div>
                <div className="sm:col-span-2">
                  <button type="submit" className={BTN_PRIMARY} disabled={creating}>
                    {creating ? (
                      <Loader2 size={16} className="motion-safe:animate-spin" aria-hidden="true" />
                    ) : (
                      <UserPlus size={16} aria-hidden="true" />
                    )}
                    {creating ? "Création…" : "Créer le compte"}
                  </button>
                </div>
              </form>
              <p
                id="create-hint"
                className="mt-3 rounded-2xl border border-slate-900/5 bg-white/50 px-4 py-3 text-xs leading-relaxed text-ink-soft dark:border-white/5 dark:bg-white/[0.03] dark:text-slate-400"
              >
                Aucun e-mail n'est envoyé : le mot de passe initial est communiqué par
                l'administrateur. Les comptes désactivés perdent immédiatement leurs sessions.
              </p>
            </div>
          </details>
        </motion.section>
      ) : null}

      {toDelete ? (
        <DeleteDialog
          account={toDelete}
          busy={removing}
          reduce={reduce}
          onCancel={closeDelete}
          onConfirm={() => void removeAccount()}
        />
      ) : null}
    </>
  );
}

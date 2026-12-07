import { useEffect, useMemo, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import {
  Brain,
  ChevronRight,
  HardDrive,
  Home,
  Link2,
  LogOut,
  Menu,
  MessageSquare,
  Moon,
  Presentation,
  QrCode,
  Repeat,
  Route,
  Settings,
  Sparkles,
  Sun,
  Terminal,
  Wifi,
  Wrench,
  X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { api } from "../api";
import { useAuth } from "../auth";
import { promptInstall, useInstallState } from "../pwa";
import { useToast } from "../toast";

type NavItem = { to: string; label: string; icon: LucideIcon; end?: boolean };

type Alert = {
  tone: "warn" | "error";
  text: string;
  hint: string;
  to: string;
  since: string;
};

export function Layout() {
  const { me, logout, setTheme } = useAuth();
  const { canInstall } = useInstallState();
  const toast = useToast();
  const navigate = useNavigate();
  const location = useLocation();
  const [sheetOpen, setSheetOpen] = useState(false);
  const [alert, setAlert] = useState<Alert | null>(null);
  const dev = Boolean(me?.preferences.dev_mode);
  const admin = me?.account.role === "admin";
  const dark = me?.preferences.theme === "dark";

  const groups = useMemo(() => {
    const base: { title: string; items: NavItem[] }[] = [
      {
        title: "Pilotage",
        items: [
          { to: "/", label: "Accueil", icon: Home, end: true },
          { to: "/missions", label: "Missions", icon: Route },
          { to: "/miles", label: "Conversation", icon: MessageSquare },
        ],
      },
      {
        title: "Mémoire",
        items: [
          { to: "/memoire", label: "Mémoire", icon: Brain },
          { to: "/routines", label: "Routines", icon: Repeat },
        ],
      },
      {
        title: "Système",
        items: [
          { to: "/boitier", label: "Boîtier", icon: HardDrive },
          { to: "/ia", label: "Fournisseurs IA", icon: Sparkles },
          { to: "/reglages", label: "Réglages", icon: Settings },
          ...(admin ? [{ to: "/reseau", label: "Réseau", icon: Wifi }] : []),
        ],
      },
    ];
    return base;
  }, [admin]);

  const all = useMemo(() => {
    const items = groups.flatMap((group) => group.items);
    items.push({ to: "/decouvrir", label: "Connecter la box", icon: QrCode });
    if (dev) {
      items.push({ to: "/journal", label: "Journal", icon: Terminal });
      items.push({ to: "/developpeur", label: "Outils développeur", icon: Wrench });
    }
    return items;
  }, [groups, dev]);

  const current =
    all
      .slice()
      .sort((a, b) => b.to.length - a.to.length)
      .find((item) =>
        item.end ? location.pathname === item.to : location.pathname.startsWith(item.to),
      )?.label ?? "Présentation";

  useEffect(() => {
    setSheetOpen(false);
  }, [location.pathname]);

  // Alerte persistante : un service muet se voit sur toutes les pages.
  useEffect(() => {
    if (!me) return;
    let alive = true;
    const check = async () => {
      try {
        const status = await api.status();
        if (!alive) return;
        const milesError = (status.miles as { error?: string } | null)?.error;
        let next: Omit<Alert, "since"> | null = null;
        if (!me.miles_configured) {
          next = {
            tone: "warn",
            text: "MILES n'est pas connecté",
            hint: "jeton absent du fichier .env de la box",
            to: "/reglages",
          };
        } else if (milesError) {
          next = { tone: "error", text: "MILES ne répond plus", hint: milesError, to: "/miles" };
        } else if (!status.provider?.configured) {
          next = {
            tone: "warn",
            text: "Aucun fournisseur IA autorisé",
            hint: "l'assistant ne peut pas répondre",
            to: "/ia",
          };
        } else if (!status.box?.available) {
          next = {
            tone: "warn",
            text: "Boîtier injoignable",
            hint: status.box?.reason || "backend muet",
            to: "/boitier",
          };
        }
        if (!next) {
          setAlert(null);
          return;
        }
        const payload = next;
        setAlert((previous) => ({
          ...payload,
          since:
            previous?.text === payload.text
              ? previous.since
              : new Date().toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }),
        }));
      } catch {
        if (alive) {
          setAlert({
            tone: "error",
            text: "Site local injoignable",
            hint: "vérifiez la box et le réseau",
            to: "/",
            since: new Date().toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }),
          });
        }
      }
    };
    void check();
    const id = window.setInterval(() => void check(), 60000);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, [me]);

  async function handleLogout() {
    await logout();
    navigate("/connexion", { replace: true });
  }

  async function copyAddress() {
    try {
      await navigator.clipboard.writeText(window.location.origin);
      toast.show("Adresse du site copiée.", "ok");
    } catch {
      toast.show("Copie impossible : sélectionnez l'adresse manuellement.", "error");
    }
  }

  async function handleInstall() {
    const outcome = await promptInstall();
    if (outcome === "accepted") toast.show("Installation lancée.", "ok");
  }

  return (
    <div className="relative min-h-dvh lg:grid lg:grid-cols-[264px_minmax(0,1fr)]">
      {/* Fond vivant */}
      <div className="pointer-events-none fixed inset-0 -z-10 overflow-hidden" aria-hidden="true">
        <span className="blob blob-indigo" />
        <span className="blob blob-cyan" />
        <span className="blob blob-coral" />
      </div>

      <a
        href="#contenu"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-pill focus:bg-brand-600 focus:px-5 focus:py-2 focus:text-white"
      >
        Aller au contenu
      </a>

      {/* Barre latérale */}
      <aside className="sticky top-0 hidden h-dvh flex-col gap-6 overflow-y-auto border-r border-slate-900/10 bg-white/60 px-4 py-6 backdrop-blur-xl lg:flex dark:border-white/10 dark:bg-white/[0.04]">
        <Link to="/" className="flex items-center gap-3 px-2" aria-label="Miles Companion, accueil">
          <span className="grid h-10 w-10 place-items-center rounded-2xl bg-gradient-to-br from-brand-600 to-lagoon-600 text-white shadow-lift">
            <Sparkles size={20} aria-hidden="true" />
          </span>
          <span className="leading-tight">
            <strong className="block text-[15px] font-bold tracking-tight">Miles Companion</strong>
            <small className="text-[11px] uppercase tracking-[0.14em] text-ink-faint">
              cockpit local
            </small>
          </span>
        </Link>

        <NavLink
          to="/decouvrir"
          className={({ isActive }) =>
            [
              "group flex items-center gap-3 rounded-2xl px-3 py-2.5 text-sm transition",
              isActive
                ? "bg-white text-brand-700 shadow-soft dark:bg-white/10 dark:text-white"
                : "text-ink-soft hover:bg-white/70 hover:text-ink dark:text-slate-300 dark:hover:bg-white/5",
              me?.device ? "" : "ring-1 ring-brand-500/40",
            ].join(" ")
          }
        >
          <QrCode size={18} aria-hidden="true" />
          <span className="flex-1">Connecter la box</span>
          {me?.device ? null : (
            <span className="h-2 w-2 animate-pulse rounded-full bg-brand-500" aria-hidden="true" />
          )}
        </NavLink>

        <nav className="flex flex-1 flex-col gap-6" aria-label="Navigation principale">
          {groups.map((group) => (
            <div key={group.title} className="space-y-1">
              <p className="px-3 pb-1 text-[10.5px] font-semibold uppercase tracking-[0.16em] text-ink-faint">
                {group.title}
              </p>
              {group.items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    [
                      "flex items-center gap-3 rounded-2xl px-3 py-2.5 text-sm transition",
                      isActive
                        ? "bg-white text-brand-700 shadow-soft dark:bg-white/10 dark:text-white"
                        : "text-ink-soft hover:bg-white/70 hover:text-ink dark:text-slate-300 dark:hover:bg-white/5",
                    ].join(" ")
                  }
                >
                  <item.icon size={18} aria-hidden="true" />
                  {item.label}
                  <ChevronRight size={14} className="ml-auto opacity-0 transition group-hover:opacity-40" aria-hidden="true" />
                </NavLink>
              ))}
            </div>
          ))}
        </nav>

        <div className="space-y-2 border-t border-slate-900/10 pt-4 dark:border-white/10">
          <NavLink
            to="/presentation"
            className="flex items-center gap-3 rounded-2xl px-3 py-2 text-sm text-ink-soft transition hover:bg-white/70 hover:text-ink dark:text-slate-300 dark:hover:bg-white/5"
          >
            <Presentation size={17} aria-hidden="true" />
            Présentation
          </NavLink>
          {dev ? (
            <>
              <NavLink
                to="/journal"
                className="flex items-center gap-3 rounded-2xl px-3 py-2 text-sm text-ink-soft transition hover:bg-white/70 hover:text-ink dark:text-slate-300 dark:hover:bg-white/5"
              >
                <Terminal size={17} aria-hidden="true" />
                Journal
              </NavLink>
              <NavLink
                to="/developpeur"
                className="flex items-center gap-3 rounded-2xl px-3 py-2 text-sm text-ink-soft transition hover:bg-white/70 hover:text-ink dark:text-slate-300 dark:hover:bg-white/5"
              >
                <Wrench size={17} aria-hidden="true" />
                Outils développeur
              </NavLink>
            </>
          ) : null}

          <div className="mt-3 flex items-center gap-2.5 rounded-2xl bg-white/70 px-3 py-2.5 shadow-soft dark:bg-white/5">
            <span
              className={`h-2.5 w-2.5 shrink-0 rounded-full ${
                me?.miles_configured ? "bg-emerald-500" : "bg-amber-500"
              }`}
              aria-hidden="true"
            />
            <div className="text-xs leading-tight">
              <strong className="block font-semibold">
                {me?.miles_configured ? "MILES connecté" : "MILES non connecté"}
              </strong>
              <span className="text-ink-faint">
                {me?.miles_configured ? "jeton côté serveur" : "voir Réglages"}
              </span>
            </div>
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-col">
        {/* Barre supérieure */}
        <header className="sticky top-0 z-20 border-b border-slate-900/10 bg-white/60 backdrop-blur-xl dark:border-white/10 dark:bg-[#0b0e14]/70">
          <div className="mx-auto flex w-full max-w-[1240px] items-center gap-3 px-4 py-3 lg:px-8">
            <div className="lg:hidden">
              <button
                type="button"
                className="grid h-10 w-10 place-items-center rounded-full border border-slate-900/10 bg-white/70 dark:border-white/10 dark:bg-white/5"
                onClick={() => setSheetOpen(true)}
                aria-label="Ouvrir le menu"
                aria-expanded={sheetOpen}
              >
                <Menu size={18} aria-hidden="true" />
              </button>
            </div>

            <p className="truncate text-sm font-medium">{current}</p>

            <div className="ml-auto flex items-center gap-2">
              {dev ? (
                <span className="hidden rounded-pill bg-amber-100 px-3 py-1 text-[11px] font-semibold text-amber-800 sm:inline dark:bg-amber-500/15 dark:text-amber-300">
                  mode développeur
                </span>
              ) : null}
              <button
                type="button"
                onClick={() => void copyAddress()}
                className="hidden items-center gap-1.5 rounded-pill border border-slate-900/10 bg-white/70 px-3 py-1.5 font-mono text-[11px] text-ink-soft transition hover:bg-white sm:flex dark:border-white/10 dark:bg-white/5 dark:text-slate-300"
                title="Copier l'adresse du site"
              >
                <Link2 size={13} aria-hidden="true" />
                {window.location.host}
              </button>
              <button
                type="button"
                onClick={() => void setTheme(dark ? "light" : "dark")}
                className="grid h-9 w-9 place-items-center rounded-full border border-slate-900/10 bg-white/70 transition hover:bg-white dark:border-white/10 dark:bg-white/5"
                title={dark ? "Passer au thème clair" : "Passer au thème sombre"}
                aria-label={dark ? "Passer au thème clair" : "Passer au thème sombre"}
              >
                {dark ? <Sun size={16} aria-hidden="true" /> : <Moon size={16} aria-hidden="true" />}
              </button>
              <span className="hidden items-center gap-2 rounded-pill border border-slate-900/10 bg-white/70 px-3 py-1.5 text-xs sm:flex dark:border-white/10 dark:bg-white/5">
                <strong className="font-semibold">{me?.account.display_name}</strong>
                <span className="text-ink-faint">{admin ? "admin" : "utilisateur"}</span>
              </span>
              <button
                type="button"
                onClick={() => void handleLogout()}
                className="grid h-9 w-9 place-items-center rounded-full border border-slate-900/10 bg-white/70 transition hover:bg-white dark:border-white/10 dark:bg-white/5"
                title="Quitter la session"
                aria-label="Quitter la session"
              >
                <LogOut size={16} aria-hidden="true" />
              </button>
            </div>
          </div>
        </header>

        <AnimatePresence initial={false}>
          {alert ? (
            <motion.div
              key={alert.text}
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: "auto", opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              transition={{ duration: 0.25, ease: [0.2, 0, 0, 1] }}
              className="overflow-hidden"
            >
              <p
                role="alert"
                className={`flex items-center gap-3 px-4 py-2.5 text-[13px] lg:px-8 ${
                  alert.tone === "error"
                    ? "bg-rose-50 text-rose-700 dark:bg-rose-500/10 dark:text-rose-300"
                    : "bg-amber-50 text-amber-800 dark:bg-amber-500/10 dark:text-amber-300"
                }`}
              >
                <span className="h-2 w-2 animate-pulse rounded-full bg-current" aria-hidden="true" />
                <strong className="font-semibold">{alert.text}</strong>
                <span className="hidden text-ink-soft sm:inline dark:text-slate-400">
                  {alert.hint} · depuis {alert.since}
                </span>
                <Link
                  to={alert.to}
                  className="ml-auto rounded-pill border border-current/30 px-3 py-1 text-xs font-medium"
                >
                  Corriger
                </Link>
              </p>
            </motion.div>
          ) : null}
        </AnimatePresence>

        <main id="contenu" className="mx-auto w-full max-w-[1240px] flex-1 px-4 py-8 pb-24 lg:px-8 lg:pb-10">
          <Outlet />
        </main>
      </div>

      {/* Navigation mobile */}
      <nav className="fixed inset-x-0 bottom-0 z-30 border-t border-slate-900/10 bg-white/80 px-2 pb-[env(safe-area-inset-bottom)] backdrop-blur-xl lg:hidden dark:border-white/10 dark:bg-[#0b0e14]/85">
        <ul className="grid grid-cols-4">
          {[
            { to: "/", label: "Accueil", icon: Home, end: true },
            { to: "/missions", label: "Missions", icon: Route },
            { to: "/miles", label: "MILES", icon: MessageSquare },
            { to: "/boitier", label: "Boîtier", icon: HardDrive },
          ].map((item) => (
            <li key={item.to}>
              <NavLink
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `flex flex-col items-center gap-1 py-2 text-[11px] ${
                    isActive ? "text-brand-700 dark:text-white" : "text-ink-faint"
                  }`
                }
              >
                <item.icon size={20} aria-hidden="true" />
                {item.label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>

      <AnimatePresence>
        {sheetOpen ? (
          <>
            <motion.div
              className="fixed inset-0 z-40 bg-slate-900/40 backdrop-blur-sm lg:hidden"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setSheetOpen(false)}
              aria-hidden="true"
            />
            <motion.div
              role="dialog"
              aria-modal="true"
              aria-label="Toutes les pages"
              className="fixed inset-y-0 left-0 z-50 flex w-[86%] max-w-sm flex-col gap-4 overflow-y-auto bg-white px-5 py-6 shadow-2xl lg:hidden dark:bg-[#0d1017]"
              initial={{ x: "-100%" }}
              animate={{ x: 0 }}
              exit={{ x: "-100%" }}
              transition={{ type: "spring", stiffness: 320, damping: 34 }}
            >
              <div className="flex items-center justify-between">
                <strong className="text-sm font-bold">Miles Companion</strong>
                <button
                  type="button"
                  onClick={() => setSheetOpen(false)}
                  className="grid h-9 w-9 place-items-center rounded-full border border-slate-900/10 dark:border-white/10"
                  aria-label="Fermer le menu"
                >
                  <X size={16} aria-hidden="true" />
                </button>
              </div>
              <NavLink
                to="/decouvrir"
                className="flex items-center gap-3 rounded-2xl bg-brand-50 px-3 py-2.5 text-sm font-medium text-brand-700 dark:bg-brand-600/15 dark:text-brand-100"
              >
                <QrCode size={18} aria-hidden="true" />
                Connecter la box
              </NavLink>
              <div className="space-y-1">
                {[...all, { to: "/presentation", label: "Présentation", icon: Presentation }].map(
                  (item) => (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      className="flex items-center gap-3 rounded-2xl px-3 py-2.5 text-sm text-ink-soft dark:text-slate-300"
                    >
                      <item.icon size={18} aria-hidden="true" />
                      {item.label}
                    </NavLink>
                  ),
                )}
              </div>
              <div className="mt-auto space-y-2">
                {canInstall ? (
                  <button
                    type="button"
                    onClick={() => void handleInstall()}
                    className="w-full rounded-pill border border-slate-900/10 px-4 py-2.5 text-sm dark:border-white/10"
                  >
                    Installer l'application
                  </button>
                ) : null}
                <button
                  type="button"
                  onClick={() => void handleLogout()}
                  className="w-full rounded-pill bg-ink px-4 py-2.5 text-sm text-white dark:bg-white dark:text-ink"
                >
                  Quitter la session
                </button>
              </div>
            </motion.div>
          </>
        ) : null}
      </AnimatePresence>
    </div>
  );
}

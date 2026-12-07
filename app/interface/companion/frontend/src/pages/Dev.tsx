import { useCallback, useEffect, useRef, useState } from "react";
import type { KeyboardEvent as ReactKeyboardEvent, ReactNode } from "react";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "framer-motion";
import {
  ArrowRight,
  CircleAlert,
  CircleCheck,
  CircleX,
  Cpu,
  Database,
  FileWarning,
  FolderSearch,
  Loader2,
  Network as NetworkIcon,
  Play,
  RefreshCw,
  ScrollText,
  ShieldAlert,
  ShieldCheck,
  Terminal,
  Wifi,
  WifiOff,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { api, errorMessage } from "../api";
import { useAuth } from "../auth";
import { useToast } from "../toast";

type Tab = "systeme" | "commandes" | "reseau" | "donnees";

type Logs = {
  available: boolean;
  source?: string | null;
  reason?: string;
  content: string;
};

type Network = Awaited<ReturnType<typeof api.devNetwork>>;
type Data = Awaited<ReturnType<typeof api.devData>>;

const TABS: { id: Tab; label: string; icon: LucideIcon }[] = [
  { id: "systeme", label: "Système", icon: Cpu },
  { id: "commandes", label: "Commandes", icon: Terminal },
  { id: "reseau", label: "Réseau", icon: NetworkIcon },
  { id: "donnees", label: "Données", icon: Database },
];

const LOADING_LABELS: Record<Tab, string> = {
  systeme: "Lecture des journaux des services…",
  commandes: "Lecture des commandes autorisées…",
  reseau: "Lecture de l'état réseau…",
  donnees: "Lecture des données locales…",
};

type Tone = "ok" | "warn" | "error" | "muted";

const TONE_CLASSES: Record<Tone, string> = {
  ok: "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-600/15 dark:bg-emerald-500/10 dark:text-emerald-300 dark:ring-emerald-400/20",
  warn: "bg-amber-50 text-amber-800 ring-1 ring-amber-600/20 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-400/20",
  error:
    "bg-rose-50 text-rose-700 ring-1 ring-rose-600/15 dark:bg-rose-500/10 dark:text-rose-300 dark:ring-rose-400/20",
  muted:
    "bg-slate-100 text-slate-600 ring-1 ring-slate-900/10 dark:bg-white/5 dark:text-slate-300 dark:ring-white/10",
};

function humanBytes(value: number): string {
  if (value < 1024) return `${value} o`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} Ko`;
  if (value < 1024 * 1024 * 1024) return `${(value / 1024 / 1024).toFixed(1)} Mo`;
  return `${(value / 1024 / 1024 / 1024).toFixed(2)} Go`;
}

function Chip({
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

function Panel({
  icon: Icon,
  title,
  subtitle,
  index = 0,
  reduce,
  animated = true,
  children,
}: {
  icon: LucideIcon;
  title: string;
  subtitle?: string;
  index?: number;
  reduce: boolean | null;
  animated?: boolean;
  children: ReactNode;
}) {
  const inactive = !animated || reduce;
  return (
    <motion.section
      initial={inactive ? false : { opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{
        duration: inactive ? 0 : 0.35,
        delay: inactive ? 0 : Math.min(index, 3) * 0.05,
        ease: [0.16, 1, 0.3, 1],
      }}
      className="surface p-5 sm:p-6"
    >
      <header className="mb-4 flex items-start gap-3">
        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-2xl bg-brand-50 text-brand-700 dark:bg-brand-600/15 dark:text-brand-100">
          <Icon size={18} aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <h2 className="text-lg font-bold tracking-tight">{title}</h2>
          {subtitle ? (
            <p className="mt-0.5 text-xs leading-relaxed text-ink-soft dark:text-slate-400">
              {subtitle}
            </p>
          ) : null}
        </div>
      </header>
      {children}
    </motion.section>
  );
}

function EmptyNote({
  icon: Icon,
  title,
  children,
}: {
  icon: LucideIcon;
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="rounded-2xl border border-dashed border-slate-900/10 px-5 py-6 text-center dark:border-white/10">
      <Icon size={22} aria-hidden="true" className="mx-auto text-ink-soft dark:text-slate-400" />
      <p className="mt-2 text-sm font-semibold">{title}</p>
      {children ? (
        <div className="mx-auto mt-1 max-w-lg text-xs leading-relaxed text-ink-soft dark:text-slate-400">
          {children}
        </div>
      ) : null}
    </div>
  );
}

const MONO_BLOCK =
  "max-h-[26rem] overflow-auto whitespace-pre-wrap break-words rounded-2xl border border-slate-900/10 bg-slate-50/80 p-4 font-mono text-[12.5px] leading-relaxed text-ink dark:border-white/10 dark:bg-white/[0.04] dark:text-slate-200";

const TABLE_WRAP =
  "overflow-x-auto rounded-2xl border border-slate-900/10 dark:border-white/10";

const TABLE = "w-full min-w-[420px] border-collapse text-left text-sm";

const THEAD =
  "bg-slate-50 text-[10.5px] uppercase tracking-[0.12em] text-ink-soft dark:bg-white/5 dark:text-slate-400";

const TH = "px-4 py-2.5 font-semibold";

const TR = "border-t border-slate-900/5 dark:border-white/5";

const TD = "px-4 py-2.5";

export function DevPage() {
  const { me } = useAuth();
  const toast = useToast();
  const reduce = useReducedMotion();
  const dev = Boolean(me?.preferences.dev_mode);
  const admin = me?.account.role === "admin";
  const allowed = dev && admin;

  const [tab, setTab] = useState<Tab>("systeme");
  const [logs, setLogs] = useState<Logs | null>(null);
  const [commands, setCommands] = useState<{ id: string; label: string }[]>([]);
  const [network, setNetwork] = useState<Network | null>(null);
  const [data, setData] = useState<Data | null>(null);
  const [output, setOutput] = useState<{ command: string; text: string; ok: boolean } | null>(
    null,
  );
  const [loading, setLoading] = useState(false);
  const [running, setRunning] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const tabRefs = useRef<(HTMLButtonElement | null)[]>([]);

  const load = useCallback(async () => {
    if (!allowed) return;
    setLoading(true);
    setError(null);
    try {
      if (tab === "systeme" || tab === "commandes") {
        const result = await api.devSystem();
        setLogs(result.logs);
        setCommands(result.commands);
      } else if (tab === "reseau") {
        setNetwork(await api.devNetwork());
      } else {
        setData(await api.devData());
      }
    } catch (exc) {
      setError(errorMessage(exc));
    } finally {
      setLoading(false);
    }
  }, [allowed, tab]);

  useEffect(() => {
    document.title = "Développeur — Miles Companion";
    void load();
  }, [load]);

  async function run(command: string) {
    setRunning(command);
    setOutput(null);
    try {
      const result = await api.devCommand(command);
      setOutput({
        command,
        ok: result.ok,
        text: result.output || result.error || "(aucune sortie)",
      });
      toast.show(
        result.ok ? `${command} : exécution réussie.` : `${command} : la commande a échoué.`,
        result.ok ? "ok" : "error",
      );
    } catch (exc) {
      setOutput({ command, ok: false, text: errorMessage(exc) });
      toast.show(errorMessage(exc), "error");
    } finally {
      setRunning(null);
    }
  }

  function onTabKeyDown(event: ReactKeyboardEvent<HTMLButtonElement>, index: number) {
    let nextIndex: number | null = null;
    if (event.key === "ArrowRight") nextIndex = (index + 1) % TABS.length;
    else if (event.key === "ArrowLeft") nextIndex = (index - 1 + TABS.length) % TABS.length;
    else if (event.key === "Home") nextIndex = 0;
    else if (event.key === "End") nextIndex = TABS.length - 1;
    if (nextIndex === null) return;
    event.preventDefault();
    setTab(TABS[nextIndex].id);
    tabRefs.current[nextIndex]?.focus();
  }

  if (!admin || !dev) {
    return (
      <motion.div
        initial={reduce ? false : { opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: reduce ? 0 : 0.4, ease: [0.16, 1, 0.3, 1] }}
        className="mx-auto max-w-2xl"
      >
        <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-brand-600 dark:text-brand-300">
          Développeur
        </p>
        <h1 className="mt-1 text-3xl font-extrabold tracking-tight">Accès réservé</h1>
        <section className="surface mt-5 p-5 sm:p-6">
          <div className="flex items-start gap-3">
            <span className="grid h-10 w-10 shrink-0 place-items-center rounded-2xl bg-amber-50 text-amber-800 dark:bg-amber-500/10 dark:text-amber-300">
              <ShieldAlert size={18} aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <p className="text-sm leading-relaxed">
                Ces outils demandent un compte <strong className="font-semibold">administrateur</strong>{" "}
                et le <strong className="font-semibold">mode développeur</strong> actif.
              </p>
              <Link
                to="/reglages"
                className="mt-4 inline-flex min-h-11 items-center gap-2 rounded-pill border border-slate-900/10 bg-white/70 px-4 py-2 text-sm font-medium text-ink transition hover:bg-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600 dark:border-white/10 dark:bg-white/5 dark:text-slate-100 dark:hover:bg-white/10"
              >
                Ouvrir les réglages
                <ArrowRight size={15} aria-hidden="true" />
              </Link>
            </div>
          </div>
        </section>
      </motion.div>
    );
  }

  const logsSubtitle = logs
    ? logs.available
      ? `source : ${logs.source || "non communiquée"}${logs.reason ? ` — ${logs.reason}` : ""}`
      : logs.reason || "indisponible"
    : loading
      ? "lecture en cours…"
      : error
        ? "lecture interrompue"
        : "indisponible";

  const wifiSubtitle = network
    ? network.wifi.available
      ? `${network.wifi.networks?.length ?? 0} réseaux visibles`
      : network.wifi.reason || "indisponible"
    : loading
      ? "lecture en cours…"
      : error
        ? "lecture interrompue"
        : "indisponible";

  const dataSubtitle = data
    ? data.available
      ? `${humanBytes(data.total_bytes ?? 0)} dans data/`
      : data.reason || "indisponible"
    : loading
      ? "lecture en cours…"
      : error
        ? "lecture interrompue"
        : "indisponible";

  const wifiNetworks = network?.wifi.networks ?? [];

  return (
    <>
      <motion.header
        initial={reduce ? false : { opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: reduce ? 0 : 0.4, ease: [0.16, 1, 0.3, 1] }}
        className="mb-7 flex flex-wrap items-end justify-between gap-4"
      >
        <div className="min-w-0">
          <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-brand-600 dark:text-brand-300">
            Développeur
          </p>
          <h1 className="mt-1 text-3xl font-extrabold tracking-tight text-balance sm:text-4xl">
            Diagnostic de la box
          </h1>
          <p className="mt-2 max-w-3xl text-sm leading-relaxed text-ink-soft dark:text-slate-400">
            Quatre lectures bornées : journaux des services, commandes MILES autorisées, état réseau
            et données locales. Aucun shell libre, chaque appel est journalisé.
          </p>
          <div className="mt-3">
            <Chip tone="ok" icon={ShieldCheck}>
              administrateur · mode développeur actif
            </Chip>
          </div>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          aria-busy={loading}
          className="inline-flex min-h-11 items-center gap-2 rounded-pill border border-slate-900/10 bg-white/80 px-4 py-2 text-sm font-medium transition hover:shadow-soft focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600 motion-safe:hover:-translate-y-0.5 disabled:cursor-not-allowed disabled:opacity-60 dark:border-white/10 dark:bg-white/5 dark:text-slate-100"
        >
          {loading ? (
            <Loader2 size={15} className="motion-safe:animate-spin" aria-hidden="true" />
          ) : (
            <RefreshCw size={15} aria-hidden="true" />
          )}
          {loading ? "Lecture…" : "Rafraîchir"}
        </button>
      </motion.header>

      <div
        role="tablist"
        aria-label="Outil développeur"
        className="mb-5 inline-flex flex-wrap gap-1 rounded-pill border border-slate-900/10 bg-white/70 p-1 dark:border-white/10 dark:bg-white/5"
      >
        {TABS.map((item, index) => {
          const active = tab === item.id;
          return (
            <button
              key={item.id}
              ref={(node) => {
                tabRefs.current[index] = node;
              }}
              type="button"
              role="tab"
              id={`dev-tab-${item.id}`}
              aria-selected={active}
              aria-controls={`dev-panel-${item.id}`}
              tabIndex={active ? 0 : -1}
              onClick={() => setTab(item.id)}
              onKeyDown={(event) => onTabKeyDown(event, index)}
              className={`inline-flex min-h-11 items-center gap-2 rounded-pill px-4 py-2 text-xs font-medium transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600 ${
                active
                  ? "bg-brand-600 text-white shadow-soft"
                  : "text-ink-soft hover:text-ink dark:text-slate-300 dark:hover:text-white"
              }`}
            >
              <item.icon size={14} aria-hidden="true" />
              {item.label}
            </button>
          );
        })}
      </div>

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
            disabled={loading}
            className="inline-flex min-h-11 items-center gap-2 rounded-pill border border-rose-300/70 px-4 text-xs font-semibold transition hover:bg-rose-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600 disabled:opacity-60 dark:border-rose-400/30 dark:hover:bg-rose-500/10"
          >
            <RefreshCw size={14} aria-hidden="true" />
            Réessayer
          </button>
        </div>
      ) : null}

      {loading ? (
        <p
          role="status"
          className="mb-5 flex items-center gap-2 rounded-2xl border border-slate-900/5 bg-white/60 px-4 py-3 text-sm text-ink-soft dark:border-white/5 dark:bg-white/[0.03] dark:text-slate-400"
        >
          <Loader2
            size={16}
            aria-hidden="true"
            className="shrink-0 text-brand-600 motion-safe:animate-spin dark:text-brand-100"
          />
          {LOADING_LABELS[tab]}
        </p>
      ) : null}

      {TABS.map((item) => (
        <div
          key={item.id}
          role="tabpanel"
          id={`dev-panel-${item.id}`}
          aria-labelledby={`dev-tab-${item.id}`}
          aria-busy={tab === item.id ? loading : undefined}
          hidden={tab !== item.id}
          tabIndex={0}
          className="space-y-5 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-brand-600"
        >
          {tab === item.id ? (
            <>
              {tab === "systeme" ? (
                <Panel icon={ScrollText} title="Journaux des services" subtitle={logsSubtitle} reduce={reduce}>
                  {logs?.available ? (
                    <pre
                      role="log"
                      aria-live="polite"
                      aria-label="Journaux des services"
                      tabIndex={0}
                      className={MONO_BLOCK}
                    >
                      {logs.content}
                    </pre>
                  ) : logs ? (
                    <EmptyNote icon={FileWarning} title="Journal indisponible">
                      <p className="font-semibold text-ink dark:text-slate-200">
                        {logs.reason || "L'API n'a pas fourni de raison."}
                      </p>
                      <p className="mt-2">
                        Aucun journal lisible depuis le site. Le compte de service doit appartenir au
                        groupe <code className="font-mono">systemd-journal</code> pour lire{" "}
                        <code className="font-mono">journalctl</code>.
                      </p>
                    </EmptyNote>
                  ) : loading ? null : error ? (
                    <p className="text-sm text-ink-soft dark:text-slate-400">
                      Le journal n'a pas pu être lu. Utilisez « Réessayer » pour relancer la lecture.
                    </p>
                  ) : (
                    <EmptyNote icon={FileWarning} title="Journal indisponible">
                      Aucune lecture n'a encore abouti.
                    </EmptyNote>
                  )}
                </Panel>
              ) : null}

              {tab === "commandes" ? (
                <>
                  <Panel
                    icon={Terminal}
                    title="Commandes MILES autorisées"
                    subtitle="liste fermée, exécutée sur la box, sortie brute"
                    reduce={reduce}
                  >
                    {commands.length > 0 ? (
                      <div className="flex flex-wrap gap-2">
                        {commands.map((command) => (
                          <button
                            key={command.id}
                            type="button"
                            onClick={() => void run(command.id)}
                            disabled={running !== null}
                            aria-busy={running === command.id}
                            className="inline-flex min-h-11 items-center gap-2 rounded-pill border border-slate-900/10 bg-white/70 px-3.5 py-2 text-left text-xs font-medium text-ink transition hover:bg-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600 disabled:cursor-not-allowed disabled:opacity-60 dark:border-white/10 dark:bg-white/5 dark:text-slate-100 dark:hover:bg-white/10"
                          >
                            {running === command.id ? (
                              <Loader2
                                size={15}
                                aria-hidden="true"
                                className="shrink-0 motion-safe:animate-spin"
                              />
                            ) : (
                              <Play size={15} aria-hidden="true" className="shrink-0" />
                            )}
                            <code className="font-mono text-[11px] font-semibold">{command.id}</code>
                            <span className="text-ink-soft dark:text-slate-400">{command.label}</span>
                          </button>
                        ))}
                      </div>
                    ) : loading ? null : error ? (
                      <p className="text-sm text-ink-soft dark:text-slate-400">
                        La liste des commandes n'a pas pu être lue.
                      </p>
                    ) : (
                      <EmptyNote icon={Terminal} title="Aucune commande autorisée">
                        L'API n'a renvoyé aucune commande pour cette box.
                      </EmptyNote>
                    )}

                    {running ? (
                      <p
                        role="status"
                        className="mt-4 flex items-center gap-2 text-xs text-ink-soft dark:text-slate-400"
                      >
                        <Loader2
                          size={14}
                          aria-hidden="true"
                          className="shrink-0 motion-safe:animate-spin"
                        />
                        Exécution de <code className="font-mono">{running}</code>…
                      </p>
                    ) : null}
                  </Panel>

                  {output ? (
                    <Panel
                      icon={output.ok ? CircleCheck : CircleX}
                      title={`Sortie de ${output.command}`}
                      subtitle={`${output.ok ? "exécution réussie" : "échec"} · sortie brute, sans mise en forme`}
                      reduce={reduce}
                      animated={false}
                    >
                      <div className="mb-3">
                        <Chip tone={output.ok ? "ok" : "error"}>
                          {output.ok ? "succès" : "échec"}
                        </Chip>
                      </div>
                      <pre
                        role="log"
                        aria-live="polite"
                        aria-label={`Sortie de la commande ${output.command}`}
                        tabIndex={0}
                        className={MONO_BLOCK}
                      >
                        {output.text}
                      </pre>
                    </Panel>
                  ) : null}
                </>
              ) : null}

              {tab === "reseau" ? (
                <>
                  <Panel
                    icon={NetworkIcon}
                    title="Interfaces et adresses"
                    subtitle="lecture réelle, aucune modification"
                    reduce={reduce}
                  >
                    {network ? (
                      network.interfaces.length > 0 ? (
                        <div className={TABLE_WRAP}>
                          <table className={TABLE}>
                            <caption className="sr-only">
                              Interfaces réseau et adresses IPv4 détectées sur la box
                            </caption>
                            <thead className={THEAD}>
                              <tr>
                                <th scope="col" className={TH}>
                                  Interface
                                </th>
                                <th scope="col" className={TH}>
                                  Adresse IPv4
                                </th>
                              </tr>
                            </thead>
                            <tbody>
                              {network.interfaces.map((item) => (
                                <tr key={item.name} className={TR}>
                                  <td className={`${TD} font-mono text-xs`}>{item.name}</td>
                                  <td className={`${TD} font-mono text-xs`}>{item.address}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      ) : (
                        <EmptyNote icon={NetworkIcon} title="Aucune adresse IPv4 détectée">
                          L'API n'a renvoyé aucune interface avec une adresse IPv4.
                        </EmptyNote>
                      )
                    ) : loading ? null : error ? (
                      <p className="text-sm text-ink-soft dark:text-slate-400">
                        L'état réseau n'a pas pu être lu.
                      </p>
                    ) : null}
                  </Panel>

                  <Panel icon={Wifi} title="WiFi" subtitle={wifiSubtitle} reduce={reduce} index={1}>
                    {network ? (
                      network.wifi.available ? (
                        wifiNetworks.length > 0 ? (
                          <div className={TABLE_WRAP}>
                            <table className={TABLE}>
                              <caption className="sr-only">
                                Réseaux WiFi visibles, signal et sécurité
                              </caption>
                              <thead className={THEAD}>
                                <tr>
                                  <th scope="col" className={TH}>
                                    Réseau
                                  </th>
                                  <th scope="col" className={TH}>
                                    Signal
                                  </th>
                                  <th scope="col" className={TH}>
                                    Sécurité
                                  </th>
                                </tr>
                              </thead>
                              <tbody>
                                {wifiNetworks.map((item) => (
                                  <tr key={`${item.ssid}-${item.signal}`} className={TR}>
                                    <td className={TD}>{item.ssid}</td>
                                    <td className={`${TD} tabular`}>{item.signal}</td>
                                    <td className={TD}>
                                      <Chip tone={item.security ? "muted" : "warn"}>
                                        {item.security || "ouvert"}
                                      </Chip>
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        ) : (
                          <EmptyNote icon={WifiOff} title="Aucun réseau WiFi visible">
                            Le scan n'a renvoyé aucun réseau.
                          </EmptyNote>
                        )
                      ) : (
                        <EmptyNote icon={WifiOff} title="WiFi indisponible">
                          <p className="font-semibold text-ink dark:text-slate-200">
                            {network.wifi.reason || "L'API n'a pas fourni de raison."}
                          </p>
                          <p className="mt-2">
                            Le scan WiFi sera proposé quand NetworkManager sera actif.
                          </p>
                        </EmptyNote>
                      )
                    ) : loading ? null : error ? (
                      <p className="text-sm text-ink-soft dark:text-slate-400">
                        L'état WiFi n'a pas pu être lu.
                      </p>
                    ) : null}
                  </Panel>
                </>
              ) : null}

              {tab === "donnees" ? (
                <Panel icon={Database} title="Données locales" subtitle={dataSubtitle} reduce={reduce}>
                  {data ? (
                    data.available ? (
                      data.files.length > 0 ? (
                        <div className={TABLE_WRAP}>
                          <table className={TABLE}>
                            <caption className="sr-only">
                              Fichiers présents dans le dossier data local et leur taille
                            </caption>
                            <thead className={THEAD}>
                              <tr>
                                <th scope="col" className={TH}>
                                  Fichier
                                </th>
                                <th scope="col" className={TH}>
                                  Taille
                                </th>
                              </tr>
                            </thead>
                            <tbody>
                              {data.files.map((file) => (
                                <tr key={file.name} className={TR}>
                                  <td className={`${TD} font-mono text-xs`}>{file.name}</td>
                                  <td className={`${TD} tabular`}>{humanBytes(file.bytes)}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      ) : (
                        <EmptyNote icon={FolderSearch} title="Aucun fichier local">
                          Aucun fichier local pour le moment.
                        </EmptyNote>
                      )
                    ) : (
                      <EmptyNote icon={FolderSearch} title="Données locales indisponibles">
                        <p className="font-semibold text-ink dark:text-slate-200">
                          {data.reason || "L'API n'a pas fourni de raison."}
                        </p>
                      </EmptyNote>
                    )
                  ) : loading ? null : error ? (
                    <p className="text-sm text-ink-soft dark:text-slate-400">
                      Les données locales n'ont pas pu être lues.
                    </p>
                  ) : null}
                  <p className="mt-4 text-[11px] leading-relaxed text-ink-faint">
                    L'export et l'import seront ajoutés avec la mise à jour en ligne (M5) ; ils passeront
                    par la même confirmation que les autres actions sensibles.
                  </p>
                </Panel>
              ) : null}
            </>
          ) : null}
        </div>
      ))}
    </>
  );
}

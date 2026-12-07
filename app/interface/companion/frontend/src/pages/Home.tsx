import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import {
  Activity,
  ArrowRight,
  CheckCircle2,
  Circle,
  Cpu,
  HardDrive,
  MemoryStick,
  Play,
  RefreshCw,
  Sparkles,
  Thermometer,
  Wifi,
} from "lucide-react";
import { api, errorMessage } from "../api";
import type { Applet, Mission, ProviderStatus, SensorSnapshot } from "../types";
import { missionLabel, missionTone, providerLabel } from "../format";
import { useAuth } from "../auth";
import { ConfirmAction } from "../components/ui";
import { useReveal } from "../useReveal";

const METRIC_ICONS: Record<string, typeof Cpu> = {
  cpu: Cpu,
  ram: MemoryStick,
  disk: HardDrive,
  temperature: Thermometer,
  network: Wifi,
};

function Pill({
  tone = "muted",
  children,
}: {
  tone?: "ok" | "warn" | "error" | "muted";
  children: React.ReactNode;
}) {
  const tones: Record<string, string> = {
    ok: "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-300",
    warn: "bg-amber-50 text-amber-800 dark:bg-amber-500/10 dark:text-amber-300",
    error: "bg-rose-50 text-rose-700 dark:bg-rose-500/10 dark:text-rose-300",
    muted: "bg-slate-100 text-slate-600 dark:bg-white/5 dark:text-slate-300",
  };
  return (
    <span className={`inline-flex items-center rounded-pill px-2.5 py-0.5 text-[11px] font-medium ${tones[tone]}`}>
      {children}
    </span>
  );
}

function Panel({
  className = "",
  children,
  delay = 0,
}: {
  className?: string;
  children: React.ReactNode;
  delay?: number;
}) {
  return (
    <motion.section
      initial={{ opacity: 0, y: 18 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.45, delay, ease: [0.16, 1, 0.3, 1] }}
      whileHover={{ y: -4 }}
      className={`surface p-6 ${className}`}
    >
      {children}
    </motion.section>
  );
}

export function HomePage() {
  const { me } = useAuth();
  useReveal();
  const [status, setStatus] = useState<{
    provider: ProviderStatus;
    miles: Record<string, unknown> | null;
    box: { available: boolean; reason?: string };
  } | null>(null);
  const [sensors, setSensors] = useState<SensorSnapshot | null>(null);
  const [missions, setMissions] = useState<Mission[]>([]);
  const [missionStatus, setMissionStatus] = useState<{
    available: boolean;
    error: string | null;
  } | null>(null);
  const [applets, setApplets] = useState<Applet[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [objective, setObjective] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [statusValue, sensorValue, missionValue, appletValue] = await Promise.all([
        api.status(),
        api.sensors(),
        api.missions().catch(() => ({ available: false, missions: [], error: "Missions illisibles." })),
        api.applets(),
      ]);
      setStatus(statusValue);
      setSensors(sensorValue);
      setMissions(missionValue.missions || []);
      setMissionStatus({ available: missionValue.available, error: missionValue.error ?? null });
      setApplets(appletValue.applets);
    } catch (exc) {
      setError(errorMessage(exc));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    document.title = "Accueil — Miles Companion";
    void load();
  }, [load]);

  const measured = (sensors?.values || []).filter((metric) => metric.available);
  const missing = (sensors?.values || []).filter((metric) => !metric.available);
  const quick = ["cpu", "ram", "disk", "temperature"]
    .map((id) => measured.find((metric) => metric.id === id))
    .filter((metric): metric is NonNullable<typeof metric> => Boolean(metric));

  const miles = status?.miles as
    | { name?: string; mode?: string; model?: string; availability?: string; error?: string }
    | null
    | undefined;
  const providerReady = Boolean(status?.provider?.configured);
  const boxReady = Boolean(status?.box?.available);
  const needsSetup = !me?.miles_configured || !providerReady;
  const missingPieces = [
    !me?.miles_configured ? "MILES" : null,
    !providerReady ? "le fournisseur IA" : null,
    !boxReady ? "le boîtier" : null,
  ].filter((piece): piece is string => Boolean(piece));
  const summary =
    missingPieces.length === 0
      ? "Tout répond : MILES, fournisseur IA et boîtier."
      : `À configurer : ${missingPieces.join(", ")}.`;

  const states = [
    {
      label: "MILES",
      ok: Boolean(me?.miles_configured) && !miles?.error,
      detail: me?.miles_configured
        ? miles?.error
          ? "jeton présent, moteur muet"
          : `${miles?.model || "modèle inconnu"}`
        : "non connecté — jeton absent",
      to: "/miles",
    },
    {
      label: "Fournisseur IA",
      ok: providerReady,
      detail: providerReady
        ? `${providerLabel(status?.provider?.provider)} · ${status?.provider?.model || "modèle par défaut"}`
        : "aucun accès autorisé",
      to: "/ia",
    },
    { label: "Boîtier", ok: boxReady, detail: boxReady ? "backend joignable" : "backend muet", to: "/boitier" },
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
            Cockpit
          </p>
          <h1 className="mt-1 text-3xl font-extrabold tracking-tight text-balance sm:text-4xl">
            Bonjour, {me?.account.display_name || "utilisateur"}
          </h1>
          <p className="mt-2 max-w-2xl text-sm text-ink-soft dark:text-slate-400">
            L'état de la box, ses mesures et ses missions. Tout reste local.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-pill border border-slate-900/10 bg-white/80 px-4 py-2 text-sm font-medium transition hover:-translate-y-0.5 hover:shadow-soft disabled:opacity-60 dark:border-white/10 dark:bg-white/5"
        >
          <RefreshCw size={15} aria-hidden="true" className={loading ? "animate-spin" : ""} />
          {loading ? "Lecture…" : "Rafraîchir"}
        </button>
      </motion.header>

      {error ? (
        <div role="alert" className="mb-6 rounded-2xl bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-300">
          {error}
        </div>
      ) : null}

      {status ? (
        <p
          role="status"
          className="mb-5 flex items-center gap-2 text-sm text-ink-soft dark:text-slate-400"
        >
          <Activity size={15} aria-hidden="true" className="text-brand-600 dark:text-brand-300" />
          {summary}
        </p>
      ) : null}

      {/* Couche 1 : état, trois cartes, aucune donnée inventée */}
      <div className="mb-6 grid gap-4 sm:grid-cols-3">
        {states.map((state, index) => (
          <motion.div
            key={state.label}
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35, delay: 0.05 * index, ease: [0.16, 1, 0.3, 1] }}
          >
            <Link
              to={state.to}
              className="surface group flex items-center gap-3 p-5 transition hover:shadow-lift"
            >
              <span
                className={`h-2.5 w-2.5 shrink-0 rounded-full ${
                  state.ok ? "bg-emerald-500" : "bg-amber-500"
                }`}
                aria-hidden="true"
              />
              <span className="min-w-0">
                <strong className="block text-sm font-semibold">{state.label}</strong>
                <span className="block truncate text-xs text-ink-faint">{state.detail}</span>
              </span>
              <ArrowRight
                size={15}
                className="ml-auto shrink-0 text-ink-faint opacity-0 transition group-hover:opacity-100"
                aria-hidden="true"
              />
            </Link>
          </motion.div>
        ))}
      </div>

      <div className="grid grid-cols-12 items-start gap-5">
        {status && needsSetup ? (
          <Panel className="col-span-12 xl:col-span-7" delay={0.05}>
            <h2 className="text-lg font-bold tracking-tight">Mettre la box en service</h2>
            <p className="mt-1 text-xs text-ink-faint">ce qui manque aujourd'hui, dans l'ordre</p>
            <ol className="mt-5 space-y-3">
              {[
                {
                  title: "Autoriser MILES côté serveur",
                  detail: "Le jeton vit dans le .env de la box. Aucun champ de clé n'existe dans ce site.",
                  done: Boolean(me?.miles_configured),
                  to: "/miles",
                  action: "Voir l'état",
                },
                {
                  title: "Autoriser un fournisseur IA",
                  detail: "Un bouton d'autorisation par fournisseur : la clé ne passe jamais par le navigateur.",
                  done: providerReady,
                  to: "/ia",
                  action: "Choisir",
                },
                {
                  title: "Appairer un appareil (facultatif)",
                  detail: "Le QR fourni avec la box ouvre l'appareil photo et associe le téléphone.",
                  done: false,
                  to: "/appairer",
                  action: "QR code",
                },
              ].map((step, index) => (
                <li
                  key={step.title}
                  className="flex flex-wrap items-center gap-4 rounded-2xl border border-slate-900/5 bg-white/60 px-4 py-3 dark:border-white/5 dark:bg-white/[0.03]"
                >
                  <span
                    className={`grid h-8 w-8 shrink-0 place-items-center rounded-full text-xs font-bold ${
                      step.done
                        ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300"
                        : "bg-brand-50 text-brand-700 dark:bg-brand-600/20 dark:text-brand-200"
                    }`}
                    aria-hidden="true"
                  >
                    {step.done ? <CheckCircle2 size={16} /> : String(index + 1).padStart(2, "0")}
                  </span>
                  <span className="min-w-0 flex-1">
                    <strong className="block text-sm font-semibold">{step.title}</strong>
                    <span className="block text-xs text-ink-faint">{step.detail}</span>
                  </span>
                  {step.done ? (
                    <Pill tone="ok">fait</Pill>
                  ) : (
                    <Link
                      to={step.to}
                      className="rounded-pill border border-slate-900/10 px-3.5 py-1.5 text-xs font-medium transition hover:bg-white dark:border-white/10 dark:hover:bg-white/10"
                    >
                      {step.action}
                    </Link>
                  )}
                </li>
              ))}
            </ol>
          </Panel>
        ) : null}

        <Panel className={`col-span-12 ${needsSetup ? "xl:col-span-5" : "xl:col-span-7"}`} delay={0.1}>
          <div className="flex items-start justify-between gap-4">
            <div>
              <h2 className="text-lg font-bold tracking-tight">Mesures du poste</h2>
              <p className="mt-1 text-xs text-ink-faint">
                {sensors
                  ? `${measured.length} valeurs lues sur ${measured.length + missing.length} · relevé ${new Date(sensors.measured_at).toLocaleTimeString("fr-FR")}`
                  : "en attente de relevé"}
              </p>
            </div>
            <Link
              to="/boitier"
              className="shrink-0 rounded-pill border border-slate-900/10 px-3 py-1.5 text-xs font-medium dark:border-white/10"
            >
              Tout voir
            </Link>
          </div>
          {!sensors ? (
            <p className="mt-6 text-sm text-ink-faint">Lecture des mesures…</p>
          ) : quick.length ? (
            <div className="mt-5 grid grid-cols-2 gap-3">
              {quick.map((metric) => {
                const Icon = METRIC_ICONS[metric.id] ?? Circle;
                return (
                  <div
                    key={metric.id}
                    className="rounded-2xl border border-slate-900/5 bg-white/60 px-4 py-3 dark:border-white/5 dark:bg-white/[0.03]"
                  >
                    <p className="flex items-center gap-1.5 text-[11px] uppercase tracking-[0.12em] text-ink-faint">
                      <Icon size={13} aria-hidden="true" />
                      {metric.label}
                    </p>
                    <p className="tabular mt-1 text-2xl font-bold leading-none">
                      {metric.value}
                      <span className="ml-1 text-sm font-medium text-ink-faint">{metric.unit}</span>
                    </p>
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="mt-6 text-sm text-ink-faint">
              Aucune mesure disponible sur cette plateforme.{" "}
              <Link to="/boitier" className="underline">
                Voir quels capteurs manquent et pourquoi.
              </Link>
            </p>
          )}
          {missing.length ? (
            <p className="mt-4 text-xs text-ink-faint">
              {missing.length} capteur{missing.length > 1 ? "s" : ""} sans lecture — la raison exacte est
              sur la page Boîtier.
            </p>
          ) : null}
        </Panel>

        <Panel className="col-span-12 xl:col-span-7" delay={0.15}>
          <div className="flex items-start justify-between gap-4">
            <div>
              <h2 className="text-lg font-bold tracking-tight">Missions récentes</h2>
              <p className="mt-1 text-xs text-ink-faint">l'état vient du serveur, jamais d'une estimation</p>
            </div>
            <Link
              to="/missions"
              className="shrink-0 rounded-pill border border-slate-900/10 px-3 py-1.5 text-xs font-medium dark:border-white/10"
            >
              Tout voir
            </Link>
          </div>
          {!missionStatus ? (
            <p className="mt-6 text-sm text-ink-faint">Lecture des missions…</p>
          ) : !missionStatus.available ? (
            <p className="mt-6 text-sm text-ink-faint">
              Missions illisibles : {missionStatus.error || "MILES non configuré."}
            </p>
          ) : missions.length === 0 ? (
            <p className="mt-6 text-sm text-ink-faint">
              Aucune mission pour l'instant.{" "}
              <Link to="/missions" className="underline">
                En lancer une depuis la page Missions.
              </Link>
            </p>
          ) : (
            <ul className="mt-5 space-y-2">
              {missions.slice(0, 4).map((mission) => (
                <li key={mission.mission_id}>
                  <Link
                    to={`/missions/${mission.mission_id}`}
                    className="flex items-center gap-3 rounded-2xl border border-slate-900/5 bg-white/60 px-4 py-3 transition hover:bg-white dark:border-white/5 dark:bg-white/[0.03] dark:hover:bg-white/[0.06]"
                  >
                    <span className="min-w-0 flex-1">
                      <strong className="block truncate text-sm font-medium">{mission.objective}</strong>
                      <span className="block text-[11px] text-ink-faint">
                        {new Date(mission.updated_at * 1000).toLocaleString("fr-FR")}
                      </span>
                    </span>
                    <Pill tone={missionTone(mission.state) as never}>{missionLabel(mission.state)}</Pill>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <Panel className="col-span-12 xl:col-span-5" delay={0.2}>
          <h2 className="text-lg font-bold tracking-tight">Lancer une mission</h2>
          <p className="mt-1 text-xs text-ink-faint">action confirmée, exécutée par MILES</p>
          <form onSubmit={(event) => event.preventDefault()} className="mt-5 space-y-3">
            <label htmlFor="objective" className="block text-xs font-medium text-ink-soft dark:text-slate-300">
              Objectif
            </label>
            <textarea
              id="objective"
              name="objective"
              rows={3}
              value={objective}
              onChange={(event) => setObjective(event.target.value)}
              placeholder="Ex. : vérifier l'état des tests et signaler les échecs"
              required
              className="w-full rounded-2xl border border-slate-900/10 bg-white/80 px-4 py-3 text-sm outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 dark:border-white/10 dark:bg-white/[0.04]"
            />
            <ConfirmAction
              action="mission.create"
              payload={{ objective }}
              label="Lancer la mission"
              icon="ri-play-circle-line"
              disabled={!objective.trim() || !me?.miles_configured}
              onDone={() => {
                setObjective("");
                void load();
              }}
            />
            {!me?.miles_configured ? (
              <p className="text-xs text-ink-faint">
                MILES non connecté : le jeton se définit sur la box, jamais ici.
              </p>
            ) : null}
          </form>
        </Panel>

        <motion.details
          data-reveal
          className="col-span-12 rounded-card border border-slate-900/10 bg-white/70 p-5 backdrop-blur-sm dark:border-white/10 dark:bg-white/[0.03]"
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, delay: 0.25 }}
        >
          <summary className="flex cursor-pointer list-none items-center gap-2 text-sm font-semibold">
            <Play size={15} aria-hidden="true" className="text-brand-600 dark:text-brand-300" />
            Comment fonctionne ce cockpit
            <span className="ml-auto text-xs font-normal text-ink-faint">
              {applets.length} briques — primitives système, rendus, actions confirmées
            </span>
          </summary>
          <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {applets.map((applet) => (
              <article
                key={applet.id}
                className="rounded-2xl border border-slate-900/5 bg-white/60 p-4 dark:border-white/5 dark:bg-white/[0.03]"
              >
                <div className="flex items-center justify-between gap-2">
                  <Sparkles size={15} aria-hidden="true" className="text-brand-600 dark:text-brand-300" />
                  <Pill tone={applet.type === "action" ? "warn" : applet.type === "system" ? "ok" : "muted"}>
                    {applet.type}
                  </Pill>
                </div>
                <h3 className="mt-2 text-sm font-semibold">{applet.title}</h3>
                <p className="mt-1 text-xs leading-relaxed text-ink-faint">{applet.description}</p>
              </article>
            ))}
          </div>
        </motion.details>
      </div>
    </>
  );
}

import { useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { motion, useReducedMotion } from "framer-motion";
import type { LucideIcon } from "lucide-react";
import {
  Activity,
  Box,
  CheckCircle2,
  CircleAlert,
  Cpu,
  Gauge,
  HardDrive,
  Loader2,
  MemoryStick,
  RefreshCw,
  ServerOff,
  Terminal,
  Thermometer,
  Wifi,
} from "lucide-react";
import { api, errorMessage } from "../api";
import type { Metric, SensorSnapshot } from "../types";
import { formatBytes, formatDate, formatDuration } from "../format";
import { useAuth } from "../auth";

type Tone = "ok" | "warn" | "error" | "muted";

const TONE_CLASSES: Record<Tone, string> = {
  ok: "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-600/15 dark:bg-emerald-500/10 dark:text-emerald-300 dark:ring-emerald-400/20",
  warn: "bg-amber-50 text-amber-800 ring-1 ring-amber-600/20 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-400/20",
  error:
    "bg-rose-50 text-rose-700 ring-1 ring-rose-600/15 dark:bg-rose-500/10 dark:text-rose-300 dark:ring-rose-400/20",
  muted:
    "bg-slate-100 text-slate-600 ring-1 ring-slate-900/10 dark:bg-white/5 dark:text-slate-300 dark:ring-white/10",
};

const METRIC_ICONS: Record<string, LucideIcon> = {
  cpu: Cpu,
  ram: MemoryStick,
  disk: HardDrive,
  temperature: Thermometer,
  network: Wifi,
};

const BTN_GHOST =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-pill border border-slate-900/10 bg-white/70 px-4 py-2 text-sm font-medium text-ink transition enabled:hover:bg-white motion-safe:enabled:hover:-translate-y-0.5 disabled:cursor-not-allowed disabled:opacity-60 dark:border-white/10 dark:bg-white/5 dark:text-slate-100 dark:enabled:hover:bg-white/10";

const BTN_SMALL =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-pill border border-slate-900/10 bg-white/70 px-3.5 py-2 text-xs font-semibold text-ink transition enabled:hover:bg-white disabled:cursor-not-allowed disabled:opacity-60 dark:border-white/10 dark:bg-white/5 dark:text-slate-100 dark:enabled:hover:bg-white/10";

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

function Panel({
  icon: Icon,
  title,
  subtitle,
  actions,
  index,
  reduce,
  hoverLift = true,
  className = "",
  children,
}: {
  icon: LucideIcon;
  title?: string;
  subtitle?: string;
  actions?: ReactNode;
  index: number;
  reduce: boolean | null;
  hoverLift?: boolean;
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
      whileHover={reduce || !hoverLift ? undefined : { y: -4 }}
      className={`surface p-5 sm:p-6 ${className}`}
    >
      {title ? (
        <header className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div className="flex min-w-0 items-start gap-3">
            <span className="grid h-10 w-10 shrink-0 place-items-center rounded-2xl bg-brand-50 text-brand-700 dark:bg-brand-600/15 dark:text-brand-100">
              <Icon size={18} aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <h2 className="text-lg font-bold tracking-tight">{title}</h2>
              {subtitle ? (
                <p className="mt-0.5 break-words text-xs text-ink-soft dark:text-slate-400">
                  {subtitle}
                </p>
              ) : null}
            </div>
          </div>
          {actions ? <div className="shrink-0">{actions}</div> : null}
        </header>
      ) : null}
      {children}
    </motion.section>
  );
}

function DataRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-1 py-2.5 first:pt-0 last:pb-0 sm:grid-cols-[9.5rem_minmax(0,1fr)] sm:gap-4">
      <dt className="text-[11px] font-semibold uppercase tracking-[0.1em] text-ink-soft dark:text-slate-400">
        {label}
      </dt>
      <dd className="min-w-0 break-words text-sm leading-relaxed">{children}</dd>
    </div>
  );
}

function Chips({ values, empty }: { values: string[]; empty: string }) {
  if (values.length === 0) {
    return <span className="text-sm text-ink-soft dark:text-slate-400">{empty}</span>;
  }
  return (
    <ul className="flex flex-wrap gap-1.5">
      {values.map((value, index) => (
        <li
          key={`${value}-${index}`}
          className="rounded-pill bg-slate-100 px-2.5 py-1 text-xs text-ink dark:bg-white/5 dark:text-slate-200"
        >
          {value}
        </li>
      ))}
    </ul>
  );
}

function MetricCard({
  metric,
  index,
  reduce,
}: {
  metric: Metric;
  index: number;
  reduce: boolean | null;
}) {
  const Icon = METRIC_ICONS[metric.id] ?? Gauge;
  return (
    <motion.article
      initial={reduce ? false : { opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{
        duration: reduce ? 0 : 0.35,
        delay: reduce ? 0 : Math.min(index, 4) * 0.04,
        ease: [0.16, 1, 0.3, 1],
      }}
      whileHover={reduce ? undefined : { y: -4 }}
      className="rounded-2xl border border-slate-900/5 bg-white/60 p-4 transition hover:shadow-soft dark:border-white/5 dark:bg-white/[0.03]"
    >
      <div className="flex items-start justify-between gap-2">
        <p className="flex min-w-0 items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.12em] text-ink-soft dark:text-slate-400">
          <Icon size={14} aria-hidden="true" className="shrink-0" />
          <span className="min-w-0 break-words">{metric.label}</span>
        </p>
        <CheckCircle2
          size={15}
          aria-hidden="true"
          className="shrink-0 text-emerald-600 dark:text-emerald-300"
        />
      </div>
      <p className="tabular mt-2 break-words text-3xl font-extrabold leading-none">
        {metric.value ?? "—"}
        <span className="ml-1 text-sm font-medium text-ink-soft dark:text-slate-400">
          {metric.unit}
        </span>
      </p>
      <p className="mt-2 text-xs leading-relaxed text-ink-soft dark:text-slate-400">
        {metric.source || "source non précisée"}
      </p>
      <span className="sr-only">Lecture disponible.</span>
    </motion.article>
  );
}

function EmptyBlock({
  icon: Icon,
  title,
  children,
  action,
}: {
  icon: LucideIcon;
  title: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="rounded-2xl border border-dashed border-slate-900/10 px-5 py-7 text-center dark:border-white/10">
      <span className="mx-auto grid h-11 w-11 place-items-center rounded-2xl bg-slate-100 text-ink-soft dark:bg-white/5 dark:text-slate-300">
        <Icon size={20} aria-hidden="true" />
      </span>
      <p className="mt-3 text-sm font-semibold">{title}</p>
      <div className="mx-auto mt-1 max-w-md text-xs leading-relaxed text-ink-soft dark:text-slate-400">
        {children}
      </div>
      {action ? <div className="mt-4 flex justify-center">{action}</div> : null}
    </div>
  );
}

export function DevicePage() {
  const { me } = useAuth();
  const reduce = useReducedMotion();
  const dev = Boolean(me?.preferences.dev_mode);
  const [snapshot, setSnapshot] = useState<SensorSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      setSnapshot(await api.sensors());
    } catch (exc) {
      setError(errorMessage(exc));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    document.title = "Boîtier — Miles Companion";
    void load();
    const timer = window.setInterval(() => void load(), 10000);
    return () => window.clearInterval(timer);
  }, [load]);

  const box = snapshot?.box;
  const boxCpu = box?.cpu;
  /* Un capteur du boîtier sans valeur garde sa raison (`etat`) : rien n'est filtré en silence. */
  const temps = (box?.temperatures || []).map((item) => {
    const name = item.libelle || item.capteur || "capteur sans nom";
    return typeof item.celsius === "number"
      ? `${name} : ${item.celsius} °C`
      : `${name} : ${item.etat && item.etat !== "ok" ? item.etat : "valeur non fournie"}`;
  });
  const fans = (box?.ventilos || []).map((item) => {
    const name = item.capteur || "ventilateur sans nom";
    return typeof item.tr_min === "number"
      ? `${name} : ${item.tr_min} tr/min`
      : `${name} : ${item.etat && item.etat !== "ok" ? item.etat : "valeur non fournie"}`;
  });
  /* Le disque a son propre relevé détaillé : une seule source, pas deux. */
  const metrics = (snapshot?.values || []).filter((metric) => metric.id !== "disk");
  const measured = metrics.filter((metric) => metric.available);
  const missing = metrics.filter((metric) => !metric.available);

  const injection = box?.injection_esp32;
  const esp32Text = !injection
    ? "aucun relevé"
    : injection.etat !== "recu"
      ? injection.etat || "aucun relevé"
      : [
          typeof injection.temperature === "number"
            ? `${injection.temperature} °C`
            : "température non fournie",
          typeof injection.humidite === "number"
            ? `${injection.humidite} %`
            : "humidité non fournie",
          typeof injection.age_s === "number" ? `${injection.age_s} s` : "âge inconnu",
        ].join(" · ");

  const storage = snapshot?.storage;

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
            Boîtier
          </p>
          <h1 className="mt-1 text-3xl font-extrabold tracking-tight text-balance sm:text-4xl">
            Capteurs du poste
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-ink-soft dark:text-slate-400">
            Chaque valeur vient d'une lecture locale (/proc, /sys) ou du backend boîtier. Un capteur
            absent affiche sa raison, jamais une estimation.
          </p>
        </div>
        <button type="button" onClick={() => void load()} disabled={loading} className={BTN_GHOST}>
          <RefreshCw
            size={15}
            aria-hidden="true"
            className={loading ? "motion-safe:animate-spin" : ""}
          />
          {loading ? "Lecture…" : "Actualiser"}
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

      {loading && !snapshot ? (
        <div
          role="status"
          className="surface mb-5 flex items-center gap-3 p-5 text-sm text-ink-soft dark:text-slate-400"
        >
          <Loader2
            size={18}
            aria-hidden="true"
            className="text-brand-600 motion-safe:animate-spin dark:text-brand-100"
          />
          Lecture des capteurs…
        </div>
      ) : null}

      {snapshot ? (
        <>
          <p className="sr-only" role="status" aria-live="polite">
            Relevé du {formatDate(snapshot.measured_at)} : {measured.length} valeurs lues,{" "}
            {missing.length} capteurs sans lecture.
          </p>

          <motion.p
            initial={reduce ? false : { opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: reduce ? 0 : 0.35, delay: reduce ? 0 : 0.04 }}
            className="mb-5 flex flex-wrap items-center gap-x-2 gap-y-2 text-sm text-ink-soft dark:text-slate-400"
          >
            <Pill tone={snapshot.mode === "developpeur" ? "warn" : "muted"}>
              {snapshot.mode === "developpeur" ? "mode développeur" : "mode normal"}
            </Pill>
            <span className="inline-flex min-w-0 items-center gap-1.5">
              <Box size={14} aria-hidden="true" className="shrink-0" />
              <span className="min-w-0 break-words">
                {snapshot.host.name} · {snapshot.host.system} {snapshot.host.release}
              </span>
            </span>
            <span aria-hidden="true" className="text-slate-300 dark:text-slate-600">
              ·
            </span>
            <span className="inline-flex items-center gap-1.5">
              <Cpu size={14} aria-hidden="true" />
              {snapshot.host.cpu_count} cœurs logiques
            </span>
            <span aria-hidden="true" className="text-slate-300 dark:text-slate-600">
              ·
            </span>
            <span>relevé {formatDate(snapshot.measured_at)}</span>
            <span aria-hidden="true" className="text-slate-300 dark:text-slate-600">
              ·
            </span>
            <span>processus depuis {formatDuration(snapshot.process_uptime_s)}</span>
          </motion.p>

          <Panel
            icon={Activity}
            title="Mesures du poste"
            subtitle={`${measured.length} lues · ${missing.length} sans lecture`}
            index={1}
            reduce={reduce}
            hoverLift={false}
            className="mb-5"
          >
            <div className={`grid gap-6 ${missing.length ? "lg:grid-cols-2" : ""}`}>
              <section aria-labelledby="measured-title">
                <div className="mb-3 flex items-center justify-between gap-3">
                  <h3 id="measured-title" className="text-sm font-semibold">
                    Valeurs lues
                  </h3>
                  <Pill tone={measured.length ? "ok" : "muted"}>{measured.length}</Pill>
                </div>
                {measured.length ? (
                  <div className="grid gap-3 sm:grid-cols-2">
                    {measured.map((metric, index) => (
                      <MetricCard
                        key={metric.id}
                        metric={metric}
                        index={index}
                        reduce={reduce}
                      />
                    ))}
                  </div>
                ) : (
                  <EmptyBlock
                    icon={Gauge}
                    title="Aucune valeur lisible"
                    action={
                      <button type="button" onClick={() => void load()} className={BTN_SMALL}>
                        <RefreshCw size={14} aria-hidden="true" />
                        Relire les capteurs
                      </button>
                    }
                  >
                    La plateforme n'a exposé aucun capteur exploitable : les fichiers /proc et /sys
                    sont muets ou absents. Aucune valeur n'est estimée à leur place.
                  </EmptyBlock>
                )}
              </section>

              {missing.length ? (
                <section aria-labelledby="missing-title">
                  <div className="mb-3 flex items-center justify-between gap-3">
                    <h3 id="missing-title" className="text-sm font-semibold">
                      Sans lecture <span className="font-normal">· {missing.length} capteurs</span>
                    </h3>
                    <Pill tone="warn">{missing.length}</Pill>
                  </div>
                  <ul className="space-y-2">
                    {missing.map((metric) => (
                      <li
                        key={metric.id}
                        className="flex items-start gap-3 rounded-2xl border border-amber-200/80 bg-amber-50/70 px-4 py-3 dark:border-amber-500/20 dark:bg-amber-500/10"
                      >
                        <CircleAlert
                          size={16}
                          aria-hidden="true"
                          className="mt-0.5 shrink-0 text-amber-700 dark:text-amber-300"
                        />
                        <div className="min-w-0">
                          <p className="text-sm font-semibold text-amber-900 dark:text-amber-200">
                            {metric.label}
                          </p>
                          <p className="mt-0.5 text-xs leading-relaxed text-amber-900/80 dark:text-amber-200/80">
                            {metric.reason || "Raison non communiquée par la plateforme."}
                          </p>
                        </div>
                      </li>
                    ))}
                  </ul>
                  <p className="mt-3 text-xs leading-relaxed text-ink-soft dark:text-slate-400">
                    Chaque ligne reprend la raison exacte fournie par l'API. Aucun chiffre n'est
                    inventé pour combler une mesure absente.
                  </p>
                </section>
              ) : null}
            </div>
          </Panel>

          <div className="mb-5 grid items-start gap-5 lg:grid-cols-2">
            <Panel
              icon={Box}
              title="Backend boîtier"
              subtitle="127.0.0.1:8095/box/telemetry"
              index={2}
              reduce={reduce}
            >
              {box?.available ? (
                <dl className="divide-y divide-slate-900/5 dark:divide-white/5">
                  <DataRow label="Source">{box.source || "boxtelemetry"}</DataRow>
                  <DataRow label="Reçu">{formatDate(box.received_at || box.horodatage)}</DataRow>
                  <DataRow label="Charge">
                    {boxCpu?.charge?.length ? boxCpu.charge.join(" · ") : "non mesurée"}
                  </DataRow>
                  <DataRow label="Uptime boîtier">
                    {typeof boxCpu?.uptime_s === "number"
                      ? formatDuration(boxCpu.uptime_s)
                      : "inconnu"}
                  </DataRow>
                  <DataRow label="Températures">
                    <Chips values={temps} empty="aucune" />
                  </DataRow>
                  <DataRow label="Ventilateurs">
                    <Chips values={fans} empty="aucun" />
                  </DataRow>
                  <DataRow label="ESP32">{esp32Text}</DataRow>
                </dl>
              ) : (
                <div className="rounded-2xl border border-amber-200/80 bg-amber-50/70 p-4 dark:border-amber-500/20 dark:bg-amber-500/10">
                  <div className="flex items-start gap-3">
                    <ServerOff
                      size={18}
                      aria-hidden="true"
                      className="mt-0.5 shrink-0 text-amber-700 dark:text-amber-300"
                    />
                    <div className="min-w-0">
                      <p className="text-sm font-semibold text-amber-900 dark:text-amber-200">
                        Backend injoignable
                      </p>
                      <p className="mt-1 text-xs leading-relaxed text-amber-900/80 dark:text-amber-200/80">
                        {box?.reason || "aucune réponse"}. Aucune valeur n'est affichée à sa place.
                      </p>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => void load()}
                    className={`${BTN_SMALL} mt-3 border-amber-300/70 bg-white/60 text-amber-900 hover:bg-white dark:border-amber-400/30 dark:bg-amber-500/10 dark:text-amber-200 dark:hover:bg-amber-500/20`}
                  >
                    <RefreshCw size={14} aria-hidden="true" />
                    Réessayer
                  </button>
                </div>
              )}
            </Panel>

            <Panel
              icon={HardDrive}
              title="Disque"
              subtitle={storage?.path || "volume du dépôt"}
              index={3}
              reduce={reduce}
            >
              {storage ? (
                <>
                  <div className="flex flex-wrap items-end justify-between gap-3">
                    <p className="tabular text-3xl font-extrabold leading-none">
                      {storage.used_percent}
                      <span className="ml-1 text-sm font-medium text-ink-soft dark:text-slate-400">
                        %
                      </span>
                    </p>
                    <Pill tone="muted">espace utilisé</Pill>
                  </div>
                  <div
                    role="progressbar"
                    aria-valuenow={Math.round(
                      Math.min(100, Math.max(0, storage.used_percent)),
                    )}
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuetext={`${storage.used_percent} % utilisés`}
                    aria-label="Occupation du disque"
                    className="mt-3 h-2.5 w-full overflow-hidden rounded-pill bg-slate-200 dark:bg-white/10"
                  >
                    <div
                      className="h-full rounded-pill bg-brand-600"
                      style={{
                        width: `${Math.min(100, Math.max(0, storage.used_percent))}%`,
                      }}
                    />
                  </div>
                  <dl className="mt-4 divide-y divide-slate-900/5 dark:divide-white/5">
                    <DataRow label="Espace libre">{formatBytes(storage.free_bytes)}</DataRow>
                    <DataRow label="Total">{formatBytes(storage.total_bytes)}</DataRow>
                    <DataRow label="Utilisé">{formatBytes(storage.used_bytes)}</DataRow>
                  </dl>
                </>
              ) : (
                <EmptyBlock
                  icon={HardDrive}
                  title="Volume illisible"
                  action={
                    <button type="button" onClick={() => void load()} className={BTN_SMALL}>
                      <RefreshCw size={14} aria-hidden="true" />
                      Relire le volume
                    </button>
                  }
                >
                  La lecture du volume du dépôt a échoué. Aucune valeur inventée n'est affichée à sa
                  place.
                </EmptyBlock>
              )}
            </Panel>
          </div>

          {dev && snapshot.dev ? (
            <Panel
              icon={Terminal}
              title="Détails techniques"
              subtitle="mode développeur — données brutes locales"
              index={4}
              reduce={reduce}
              hoverLift={false}
            >
              <pre className="max-h-[28rem] overflow-auto rounded-2xl bg-slate-950 p-4 font-mono text-xs leading-relaxed text-slate-100">
                {JSON.stringify(snapshot.dev, null, 2)}
              </pre>
            </Panel>
          ) : null}

          <p className="mt-5 flex items-start gap-2 text-[11px] leading-relaxed text-ink-soft dark:text-slate-400">
            <RefreshCw size={14} aria-hidden="true" className="mt-0.5 shrink-0" />
            <span>
              Actualisation automatique toutes les 10 secondes. Un backend muet n'est jamais
              remplacé par une valeur simulée.
            </span>
          </p>
        </>
      ) : null}
    </>
  );
}

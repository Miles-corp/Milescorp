import { useCallback, useEffect, useState } from "react";
import { motion } from "framer-motion";
import {
  Cable,
  CheckCircle2,
  Loader2,
  RefreshCw,
  Radar,
  Unlink,
  Wifi,
  WifiOff,
} from "lucide-react";
import { api, errorMessage } from "../api";
import { useAuth } from "../auth";

type WifiState = { device: string; state: string; ssid: string; ipv4: string[] } | null;
type EthernetState = { device: string; state: string; ipv4: string[] } | null;
type Status = { wifi: WifiState; ethernet: EthernetState };
type Network = {
  ssid: string;
  signal: number;
  security: string;
  in_use: boolean;
  key_mgmt: string;
};

function signalLabel(value: number): string {
  if (value >= 75) return "excellent";
  if (value >= 50) return "bon";
  if (value >= 25) return "faible";
  return "très faible";
}

export function NetworkPage() {
  const { me } = useAuth();
  const admin = me?.account.role === "admin";

  const [status, setStatus] = useState<Status | null>(null);
  const [networks, setNetworks] = useState<Network[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [target, setTarget] = useState<Network | null>(null);
  const [ssid, setSsid] = useState("");
  const [psk, setPsk] = useState("");
  const [connecting, setConnecting] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!admin) return;
    setLoading(true);
    setError(null);
    try {
      const result = await api.wifiStatus();
      setStatus((result.status as unknown as Status) || null);
    } catch (exc) {
      setError(errorMessage(exc));
    } finally {
      setLoading(false);
    }
  }, [admin]);

  useEffect(() => {
    document.title = "Réseau — Miles Companion";
    void load();
  }, [load]);

  async function scan() {
    setScanning(true);
    setError(null);
    setMessage(null);
    try {
      const result = await api.wifiScan();
      setNetworks((result.networks as unknown as Network[]) || []);
    } catch (exc) {
      setError(errorMessage(exc));
    } finally {
      setScanning(false);
    }
  }

  async function connect() {
    setConnecting(true);
    setError(null);
    setMessage(null);
    try {
      const result = await api.wifiConnect(ssid.trim(), psk, target?.key_mgmt || "wpa-psk");
      const next = (result.status as unknown as Status) || null;
      setStatus(next);
      setMessage(
        next?.wifi?.ipv4?.length
          ? `Connecté à « ${ssid} » — nouvelle adresse : ${next.wifi.ipv4.join(", ")}. Rouvrez le site sur cette adresse.`
          : `Connexion demandée pour « ${ssid} ».`,
      );
      setTarget(null);
    } catch (exc) {
      setError(errorMessage(exc));
    } finally {
      setConnecting(false);
      setPsk("");
    }
  }

  async function disconnect() {
    setError(null);
    setMessage(null);
    try {
      const result = await api.wifiDisconnect();
      setStatus((result.status as unknown as Status) || null);
      setMessage("Wi-Fi déconnecté.");
    } catch (exc) {
      setError(errorMessage(exc));
    }
  }

  if (!admin) {
    return (
      <>
        <h1 className="text-3xl font-extrabold tracking-tight">Accès réservé</h1>
        <p className="mt-3 rounded-2xl bg-amber-50 px-4 py-3 text-sm text-amber-800 dark:bg-amber-500/10 dark:text-amber-300">
          La configuration réseau est réservée aux administrateurs.
        </p>
      </>
    );
  }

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
            Réseau
          </p>
          <h1 className="mt-1 text-3xl font-extrabold tracking-tight">Connexion de la box</h1>
          <p className="mt-2 max-w-3xl text-sm text-ink-soft dark:text-slate-400">
            Ethernet reste le lien de gestion recommandé. Le mot de passe Wi-Fi n'est jamais
            journalisé ni renvoyé au navigateur.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-pill border border-slate-900/10 bg-white/80 px-4 py-2 text-sm font-medium transition hover:-translate-y-0.5 disabled:opacity-60 dark:border-white/10 dark:bg-white/5"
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
        <p role="alert" className="mb-5 rounded-2xl bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-300">
          {error}
        </p>
      ) : null}
      {message ? (
        <p role="status" className="mb-5 flex items-start gap-2 rounded-2xl bg-emerald-50 px-4 py-3 text-sm text-emerald-800 dark:bg-emerald-500/10 dark:text-emerald-300">
          <CheckCircle2 size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
          {message}
        </p>
      ) : null}

      <div className="grid gap-5 lg:grid-cols-2">
        <motion.section
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, delay: 0.05 }}
          className="surface p-6"
        >
          <h2 className="flex items-center gap-2 text-lg font-bold tracking-tight">
            <Wifi size={18} aria-hidden="true" className="text-brand-600 dark:text-brand-300" />
            Wi-Fi
          </h2>
          <p className="mt-1 text-xs text-ink-faint">connexion gérée par NetworkManager</p>

          {status?.wifi ? (
            <>
              <p className="mt-4 text-xs text-ink-faint">
                Interface <code className="font-mono">{status.wifi.device}</code> — état{" "}
                <span
                  className={`rounded-pill px-2 py-0.5 font-medium ${
                    status.wifi.state === "connected"
                      ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-300"
                      : "bg-slate-100 text-slate-600 dark:bg-white/5 dark:text-slate-300"
                  }`}
                >
                  {status.wifi.state}
                </span>
              </p>
              {status.wifi.state === "connected" ? (
                <p className="mt-3">
                  <strong className="text-lg">{status.wifi.ssid || "réseau inconnu"}</strong>
                  <br />
                  <span className="font-mono text-xs text-ink-faint">
                    {status.wifi.ipv4.join(", ") || "sans adresse"}
                  </span>
                </p>
              ) : (
                <p className="mt-3 flex items-center gap-2 text-sm text-ink-faint">
                  <WifiOff size={15} aria-hidden="true" />
                  Aucun réseau Wi-Fi connecté.
                </p>
              )}
              <div className="mt-4 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => void scan()}
                  disabled={scanning}
                  className="inline-flex items-center gap-2 rounded-pill bg-brand-600 px-4 py-2 text-sm font-medium text-white transition hover:-translate-y-0.5 disabled:opacity-60"
                >
                  {scanning ? (
                    <Loader2 size={15} className="animate-spin" aria-hidden="true" />
                  ) : (
                    <Radar size={15} aria-hidden="true" />
                  )}
                  {scanning ? "Scan…" : "Scanner les réseaux"}
                </button>
                {status.wifi.state === "connected" ? (
                  <button
                    type="button"
                    onClick={() => void disconnect()}
                    className="inline-flex items-center gap-2 rounded-pill border border-slate-900/10 px-4 py-2 text-sm font-medium transition hover:bg-white dark:border-white/10 dark:hover:bg-white/10"
                  >
                    <Unlink size={15} aria-hidden="true" />
                    Déconnecter
                  </button>
                ) : null}
              </div>
            </>
          ) : (
            <p className="mt-3 text-sm text-ink-faint">Aucune interface Wi-Fi détectée sur cette box.</p>
          )}
        </motion.section>

        <motion.section
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, delay: 0.1 }}
          className="surface p-6"
        >
          <h2 className="flex items-center gap-2 text-lg font-bold tracking-tight">
            <Cable size={18} aria-hidden="true" className="text-brand-600 dark:text-brand-300" />
            Ethernet
          </h2>
          <p className="mt-1 text-xs text-ink-faint">lien de gestion recommandé</p>
          {status?.ethernet ? (
            <>
              <p className="mt-4 text-xs text-ink-faint">
                Interface <code className="font-mono">{status.ethernet.device}</code> — état{" "}
                <span
                  className={`rounded-pill px-2 py-0.5 font-medium ${
                    status.ethernet.state === "connected"
                      ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-300"
                      : "bg-slate-100 text-slate-600 dark:bg-white/5 dark:text-slate-300"
                  }`}
                >
                  {status.ethernet.state}
                </span>
              </p>
              <p className="mt-3 font-mono text-sm">
                {status.ethernet.ipv4.join(", ") || "sans adresse"}
              </p>
            </>
          ) : (
            <p className="mt-3 text-sm text-ink-faint">Aucune interface Ethernet détectée.</p>
          )}
        </motion.section>
      </div>

      {networks ? (
        <motion.section
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, delay: 0.15 }}
          className="surface mt-5 p-6"
        >
          <h2 className="text-lg font-bold tracking-tight">Réseaux détectés</h2>
          <p className="mt-1 text-xs text-ink-faint">
            {networks.length} réseau(x) — le plus fort en premier
          </p>
          {networks.length === 0 ? (
            <p className="mt-4 text-sm text-ink-faint">
              Aucun réseau visible. Rapprochez la box de la box Wi-Fi.
            </p>
          ) : (
            <ul className="mt-4 space-y-2">
              {networks.map((network) => (
                <li
                  key={network.ssid}
                  className="flex flex-wrap items-center gap-3 rounded-2xl border border-slate-900/5 bg-white/60 px-4 py-3 dark:border-white/5 dark:bg-white/[0.03]"
                >
                  <span className="min-w-0 flex-1">
                    <strong className="block truncate text-sm">
                      {network.ssid}{" "}
                      {network.in_use ? (
                        <span className="ml-1 rounded-pill bg-emerald-50 px-2 py-0.5 text-[10px] font-medium text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-300">
                          connecté
                        </span>
                      ) : null}
                    </strong>
                    <span className="text-[11px] text-ink-faint">
                      {network.signal} % ({signalLabel(network.signal)}) ·{" "}
                      {network.security || "ouvert"}
                    </span>
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setTarget(network);
                      setSsid(network.ssid);
                      setPsk("");
                    }}
                    className="rounded-pill border border-slate-900/10 px-3.5 py-1.5 text-xs font-medium transition hover:bg-white dark:border-white/10 dark:hover:bg-white/10"
                  >
                    Connecter
                  </button>
                </li>
              ))}
            </ul>
          )}
        </motion.section>
      ) : null}

      {target ? (
        <motion.section
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.35 }}
          className="surface mt-5 p-6"
        >
          <h2 className="text-lg font-bold tracking-tight">Connexion à « {target.ssid} »</h2>
          <p className="mt-1 text-xs text-ink-faint">le mot de passe reste sur la box</p>
          <form
            onSubmit={(event) => {
              event.preventDefault();
              void connect();
            }}
            className="mt-4 space-y-3"
          >
            <div className="space-y-1.5">
              <label htmlFor="wifi-ssid" className="block text-xs font-medium text-ink-soft dark:text-slate-300">
                Réseau
              </label>
              <input
                id="wifi-ssid"
                value={ssid}
                onChange={(event) => setSsid(event.target.value)}
                className="w-full rounded-2xl border border-slate-900/10 bg-white/80 px-4 py-3 text-sm outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 dark:border-white/10 dark:bg-white/[0.04]"
              />
            </div>
            <div className="space-y-1.5">
              <label htmlFor="wifi-psk" className="block text-xs font-medium text-ink-soft dark:text-slate-300">
                Mot de passe
              </label>
              <input
                id="wifi-psk"
                type="password"
                autoComplete="new-password"
                value={psk}
                onChange={(event) => setPsk(event.target.value)}
                className="w-full rounded-2xl border border-slate-900/10 bg-white/80 px-4 py-3 text-sm outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 dark:border-white/10 dark:bg-white/[0.04]"
              />
            </div>
            <p className="text-xs text-ink-faint">
              WPA2/WPA3 uniquement. La connexion peut interrompre le site si vous y accédez par le
              Wi-Fi : gardez Ethernet branché pendant la configuration.
            </p>
            <div className="flex flex-wrap gap-2">
              <button
                type="submit"
                disabled={connecting || psk.length < 8}
                className="inline-flex items-center gap-2 rounded-pill bg-gradient-to-r from-brand-600 to-lagoon-600 px-5 py-2.5 text-sm font-semibold text-white shadow-lift transition hover:-translate-y-0.5 disabled:opacity-60"
              >
                {connecting ? (
                  <Loader2 size={15} className="animate-spin" aria-hidden="true" />
                ) : (
                  <Wifi size={15} aria-hidden="true" />
                )}
                {connecting ? "Connexion…" : "Se connecter"}
              </button>
              <button
                type="button"
                onClick={() => {
                  setTarget(null);
                  setPsk("");
                }}
                className="rounded-pill border border-slate-900/10 px-4 py-2.5 text-sm dark:border-white/10"
              >
                Annuler
              </button>
            </div>
          </form>
        </motion.section>
      ) : null}
    </>
  );
}

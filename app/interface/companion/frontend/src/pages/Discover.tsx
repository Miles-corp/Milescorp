import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { motion } from "framer-motion";
import {
  Link2,
  Loader2,
  QrCode,
  RefreshCw,
  Smartphone,
  Trash2,
  WifiOff,
} from "lucide-react";
import { api, errorMessage } from "../api";
import type { Device } from "../types";
import { formatDate } from "../format";
import { useAuth } from "../auth";
import { useToast } from "../toast";
import { pairingToken } from "../pairing";
import { QrScanner } from "../components/QrScanner";

export function DiscoverPage() {
  const { me, refresh } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const admin = me?.account.role === "admin";

  const [devices, setDevices] = useState<Device[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [link, setLink] = useState("");
  const [linkError, setLinkError] = useState<string | null>(null);
  const [scanError, setScanError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!admin) return;
    setLoading(true);
    setError(null);
    try {
      const result = await api.devices();
      setDevices(result.devices);
    } catch (exc) {
      setError(errorMessage(exc));
    } finally {
      setLoading(false);
    }
  }, [admin]);

  useEffect(() => {
    document.title = "Appareils — Miles Companion";
    void refresh();
  }, [refresh]);

  useEffect(() => {
    void load();
  }, [load]);

  function openPairing(token: string) {
    setScanError(null);
    navigate(`/appairer#t=${token}`);
  }

  function handleScan(value: string) {
    const token = pairingToken(value);
    if (!token) {
      setScanError("Ce QR code n'est pas un lien d'appairage Miles Companion.");
      return;
    }
    openPairing(token);
  }

  function submitLink(event: FormEvent) {
    event.preventDefault();
    const token = pairingToken(link);
    if (!token) {
      setLinkError("Lien invalide : il doit commencer par http://…/appairer#t=…");
      return;
    }
    setLinkError(null);
    openPairing(token);
  }

  async function revoke(device: Device) {
    if (!window.confirm(`Retirer l'appareil « ${device.label} » ?`)) return;
    setBusy(device.id);
    try {
      await api.revokeDevice(device.id);
      setDevices((current) => current.filter((item) => item.id !== device.id));
      toast.show(`${device.label} retiré.`, "ok");
      await refresh();
    } catch (exc) {
      toast.show(errorMessage(exc), "error");
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      <motion.header
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.4, ease: [0.16, 1, 0.3, 1] }}
        className="mb-8"
      >
        <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-brand-600 dark:text-brand-300">
          Appairage
        </p>
        <h1 className="mt-1 text-3xl font-extrabold tracking-tight">Connecter une box</h1>
        <p className="mt-2 max-w-2xl text-sm text-ink-soft dark:text-slate-400">
          Scannez le QR code fourni avec le boîtier : l'appareil est associé à la box sans saisir
          d'adresse. Aucune donnée ne quitte le réseau local.
        </p>
      </motion.header>

      <div className="grid gap-5 lg:grid-cols-2">
        <motion.section
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, delay: 0.05 }}
          className="surface p-6"
        >
          <h2 className="flex items-center gap-2 text-lg font-bold tracking-tight">
            <QrCode size={18} aria-hidden="true" className="text-brand-600 dark:text-brand-300" />
            Scanner le QR code
          </h2>
          <p className="mt-1 text-xs text-ink-faint">au dos du boîtier · caméra ou appareil photo du téléphone</p>

          <div className="mt-4">
            <QrScanner onResult={handleScan} />
          </div>
          {scanError ? (
            <p role="alert" className="mt-3 rounded-2xl bg-rose-50 px-4 py-2.5 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-300">
              {scanError}
            </p>
          ) : null}

          <form onSubmit={submitLink} className="mt-5 space-y-2">
            <label htmlFor="pair-link" className="block text-xs font-medium text-ink-soft dark:text-slate-300">
              Ou coller le lien du QR code
            </label>
            <input
              id="pair-link"
              name="link"
              value={link}
              onChange={(event) => setLink(event.target.value)}
              placeholder="http://192.168.1.42:8787/appairer#t=…"
              autoComplete="off"
              spellCheck={false}
              className="w-full rounded-2xl border border-slate-900/10 bg-white/80 px-4 py-3 text-sm outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 dark:border-white/10 dark:bg-white/[0.04]"
            />
            {linkError ? (
              <p role="alert" className="text-sm text-rose-700 dark:text-rose-300">
                {linkError}
              </p>
            ) : null}
            <button
              type="submit"
              disabled={!link.trim()}
              className="inline-flex items-center gap-2 rounded-pill border border-slate-900/10 px-4 py-2 text-sm font-medium transition hover:bg-white disabled:opacity-60 dark:border-white/10 dark:hover:bg-white/10"
            >
              <Link2 size={15} aria-hidden="true" />
              Associer
            </button>
          </form>

          <p className="mt-4 text-[11px] leading-relaxed text-ink-faint">
            Le scanner intégré fonctionne en HTTPS ou sur <code className="font-mono">localhost</code>. Sur
            le réseau local en <code className="font-mono">http</code>, le navigateur interdit la caméra :
            scannez alors avec l'appareil photo du téléphone, qui ouvrira directement le lien
            d'appairage.
          </p>
        </motion.section>

        <motion.section
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, delay: 0.1 }}
          className="surface p-6"
        >
          <h2 className="flex items-center gap-2 text-lg font-bold tracking-tight">
            <Smartphone size={18} aria-hidden="true" className="text-brand-600 dark:text-brand-300" />
            Cet appareil
          </h2>
          <p className="mt-1 text-xs text-ink-faint">association locale, révocable depuis la box</p>

          {me?.device ? (
            <>
              <p className="mt-5 text-2xl font-bold">{me.device.label}</p>
              <p className="mt-1 text-xs text-ink-faint">
                associé le {formatDate(me.device.paired_at)} · dernière activité{" "}
                {formatDate(me.device.last_seen_at)}
              </p>
              <span className="mt-3 inline-flex rounded-pill bg-emerald-50 px-3 py-1 text-[11px] font-medium text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-300">
                appareil associé
              </span>
            </>
          ) : (
            <>
              <p className="mt-5 text-2xl font-bold text-ink-faint">non associé</p>
              <p className="mt-1 text-xs text-ink-faint">
                Ce navigateur n'a pas encore présenté de QR code valide.
              </p>
              <span className="mt-3 inline-flex rounded-pill bg-slate-100 px-3 py-1 text-[11px] font-medium text-slate-600 dark:bg-white/5 dark:text-slate-300">
                aucune association
              </span>
            </>
          )}

          <p className="mt-4 text-[11px] leading-relaxed text-ink-faint">
            L'association identifie l'appareil auprès de <strong>{me?.box_name || "la box"}</strong> ;
            elle ne remplace jamais la connexion au compte.
          </p>
        </motion.section>
      </div>

      {admin ? (
        <motion.section
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, delay: 0.15 }}
          className="surface mt-5 p-6"
        >
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-lg font-bold tracking-tight">Appareils associés</h2>
              <p className="mt-1 text-xs text-ink-faint">un appareil retiré devra rescaner le QR code</p>
            </div>
            <button
              type="button"
              onClick={() => void load()}
              className="inline-flex items-center gap-2 rounded-pill border border-slate-900/10 px-3 py-1.5 text-xs font-medium dark:border-white/10"
            >
              <RefreshCw size={13} aria-hidden="true" />
              Rafraîchir
            </button>
          </div>

          {error ? (
            <p role="alert" className="mt-4 rounded-2xl bg-rose-50 px-4 py-2.5 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-300">
              {error}
            </p>
          ) : null}

          {loading && devices.length === 0 ? (
            <p className="mt-5 flex items-center gap-2 text-sm text-ink-faint">
              <Loader2 size={15} className="animate-spin" aria-hidden="true" />
              Lecture des appareils…
            </p>
          ) : null}

          {devices.length === 0 && !loading ? (
            <div className="mt-5 rounded-2xl border border-dashed border-slate-900/10 px-5 py-8 text-center dark:border-white/10">
              <WifiOff size={22} className="mx-auto text-ink-faint" aria-hidden="true" />
              <p className="mt-2 text-sm font-medium">Aucun appareil associé</p>
              <p className="mt-1 text-xs text-ink-faint">
                Scannez le QR du boîtier depuis un téléphone pour le voir apparaître ici.
              </p>
            </div>
          ) : (
            <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {devices.map((device) => (
                <article
                  key={device.id}
                  className="rounded-2xl border border-slate-900/5 bg-white/60 p-4 dark:border-white/5 dark:bg-white/[0.03]"
                >
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="truncate text-sm font-semibold">{device.label}</h3>
                    <span className="rounded-pill bg-brand-50 px-2.5 py-0.5 text-[10.5px] font-medium text-brand-700 dark:bg-brand-600/20 dark:text-brand-200">
                      associé
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] text-ink-faint">
                    depuis le {formatDate(device.paired_at)} · vu {formatDate(device.last_seen_at)}
                  </p>
                  <button
                    type="button"
                    onClick={() => void revoke(device)}
                    disabled={busy !== null}
                    className="mt-3 inline-flex items-center gap-1.5 rounded-pill border border-rose-200 px-3 py-1.5 text-xs font-medium text-rose-700 transition hover:bg-rose-50 disabled:opacity-60 dark:border-rose-500/30 dark:text-rose-300 dark:hover:bg-rose-500/10"
                  >
                    <Trash2 size={13} aria-hidden="true" />
                    Retirer
                  </button>
                </article>
              ))}
            </div>
          )}
        </motion.section>
      ) : null}
    </>
  );
}

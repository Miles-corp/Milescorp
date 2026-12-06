import { useCallback, useEffect, useState } from "react";
import { api, errorMessage } from "../api";
import { useAuth } from "../auth";
import { Badge, Card, ErrorState, Loading, PageHeader } from "../components/ui";

type Wifi = {
  device: string;
  state: string;
  ssid: string;
  ipv4: string[];
} | null;

type Ethernet = {
  device: string;
  state: string;
  ipv4: string[];
} | null;

type Status = { wifi: Wifi; ethernet: Ethernet };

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
      setStatus((result.status as unknown as Status) || null);
      const wifi = (result.status as unknown as Status)?.wifi;
      setMessage(
        wifi?.ipv4?.length
          ? `Connecté à « ${ssid} » — nouvelle adresse : ${wifi.ipv4.join(", ")}. Rouvrez le site sur cette adresse.`
          : `Connexion demandée pour « ${ssid} ».`,
      );
      setTarget(null);
      setPsk("");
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
        <PageHeader eyebrow="Réseau" title="Accès réservé" />
        <p className="callout callout-warn">
          La configuration réseau est réservée aux administrateurs.
        </p>
      </>
    );
  }

  return (
    <>
      <PageHeader
        eyebrow="Réseau"
        title="Connexion de la box"
        description="Ethernet reste le lien de gestion recommandé. Le mot de passe Wi-Fi n'est jamais journalisé ni renvoyé au navigateur."
        actions={
          <button type="button" className="btn btn-ghost" onClick={() => void load()}>
            <i className="ri-refresh-line" aria-hidden="true" />
            Rafraîchir
          </button>
        }
      />

      {error ? <ErrorState message={error} onRetry={() => void load()} /> : null}
      {message ? <p className="callout">{message}</p> : null}
      {loading && !status ? <Loading label="Lecture du réseau…" /> : null}

      <div className="grid-2">
        <Card title="Wi-Fi" subtitle="connexion gérée par NetworkManager">
          {status?.wifi ? (
            <>
              <p className="muted small">
                Interface <code>{status.wifi.device}</code> — état{" "}
                <Badge tone={status.wifi.state === "connected" ? "ok" : "muted"}>
                  {status.wifi.state}
                </Badge>
              </p>
              {status.wifi.state === "connected" ? (
                <p>
                  <strong>{status.wifi.ssid || "réseau inconnu"}</strong>
                  <br />
                  <span className="mono small">{status.wifi.ipv4.join(", ") || "sans adresse"}</span>
                </p>
              ) : (
                <p className="muted">Aucun réseau Wi-Fi connecté.</p>
              )}
              <div className="chip-row">
                <button type="button" className="btn btn-quiet" onClick={() => void scan()} disabled={scanning}>
                  <i className={scanning ? "ri-loader-3-line spin" : "ri-radar-line"} aria-hidden="true" />
                  {scanning ? "Scan…" : "Scanner les réseaux"}
                </button>
                {status.wifi.state === "connected" ? (
                  <button type="button" className="btn btn-ghost" onClick={() => void disconnect()}>
                    <i className="ri-link-unlink" aria-hidden="true" />
                    Déconnecter
                  </button>
                ) : null}
              </div>
            </>
          ) : (
            <p className="muted">Aucune interface Wi-Fi détectée sur cette box.</p>
          )}
        </Card>

        <Card title="Ethernet" subtitle="lien de gestion recommandé">
          {status?.ethernet ? (
            <>
              <p className="muted small">
                Interface <code>{status.ethernet.device}</code> — état{" "}
                <Badge tone={status.ethernet.state === "connected" ? "ok" : "muted"}>
                  {status.ethernet.state}
                </Badge>
              </p>
              <p className="mono small">
                {status.ethernet.ipv4.join(", ") || "sans adresse"}
              </p>
            </>
          ) : (
            <p className="muted">Aucune interface Ethernet détectée.</p>
          )}
        </Card>
      </div>

      {networks ? (
        <Card title="Réseaux détectés" subtitle={`${networks.length} réseau(x) — le plus fort en premier`}>
          {networks.length === 0 ? (
            <p className="muted">Aucun réseau visible. Rapprochez la box de la box Wi-Fi.</p>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">Réseau</th>
                    <th scope="col">Signal</th>
                    <th scope="col">Sécurité</th>
                    <th scope="col" />
                  </tr>
                </thead>
                <tbody>
                  {networks.map((network) => (
                    <tr key={network.ssid}>
                      <td>
                        {network.ssid} {network.in_use ? <Badge tone="ok">connecté</Badge> : null}
                      </td>
                      <td>
                        {network.signal} % <span className="muted small">({signalLabel(network.signal)})</span>
                      </td>
                      <td>
                        <Badge tone={network.security ? "muted" : "warn"}>
                          {network.security || "ouvert"}
                        </Badge>
                      </td>
                      <td>
                        <button
                          type="button"
                          className="btn btn-quiet btn-small"
                          onClick={() => {
                            setTarget(network);
                            setSsid(network.ssid);
                            setPsk("");
                          }}
                        >
                          Connecter
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      ) : null}

      {target ? (
        <Card title={`Connexion à « ${target.ssid} »`} subtitle="le mot de passe reste sur la box">
          <div className="form">
            <label>
              Réseau
              <input type="text" value={ssid} onChange={(event) => setSsid(event.target.value)} />
            </label>
            <label>
              Mot de passe
              <input
                type="password"
                autoComplete="new-password"
                value={psk}
                onChange={(event) => setPsk(event.target.value)}
              />
            </label>
          </div>
          <p className="muted small">
            WPA2/WPA3 uniquement. La connexion peut interrompre le site si vous y accédez
            par le Wi-Fi : gardez Ethernet branché pendant la configuration.
          </p>
          <div className="chip-row">
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => void connect()}
              disabled={connecting || psk.length < 8}
            >
              <i className={connecting ? "ri-loader-3-line spin" : "ri-wifi-line"} aria-hidden="true" />
              {connecting ? "Connexion…" : "Se connecter"}
            </button>
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => {
                setTarget(null);
                setPsk("");
              }}
            >
              Annuler
            </button>
          </div>
        </Card>
      ) : null}
    </>
  );
}

import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, errorMessage } from "../api";
import { useAuth } from "../auth";
import { Badge, Card, ErrorState, Loading, PageHeader } from "../components/ui";

type Tab = "systeme" | "commandes" | "reseau" | "donnees";

type Logs = {
  available: boolean;
  source?: string | null;
  reason?: string;
  content: string;
};

type Network = Awaited<ReturnType<typeof api.devNetwork>>;
type Data = Awaited<ReturnType<typeof api.devData>>;

function humanBytes(value: number): string {
  if (value < 1024) return `${value} o`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} Ko`;
  if (value < 1024 * 1024 * 1024) return `${(value / 1024 / 1024).toFixed(1)} Mo`;
  return `${(value / 1024 / 1024 / 1024).toFixed(2)} Go`;
}

export function DevPage() {
  const { me } = useAuth();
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
    } catch (exc) {
      setOutput({ command, ok: false, text: errorMessage(exc) });
    } finally {
      setRunning(null);
    }
  }

  if (!admin || !dev) {
    return (
      <>
        <PageHeader eyebrow="Développeur" title="Accès réservé" />
        <p className="callout callout-warn">
          Ces outils demandent un compte <strong>administrateur</strong> et le
          <strong> mode développeur</strong> actif.{" "}
          <Link to="/reglages">Ouvrir les réglages</Link>.
        </p>
      </>
    );
  }

  return (
    <>
      <PageHeader
        eyebrow="Développeur"
        title="Diagnostic de la box"
        description="Quatre lectures bornées : journaux des services, commandes MILES autorisées, état réseau et données locales. Aucun shell libre, chaque appel est journalisé."
        actions={
          <button type="button" className="btn btn-ghost" onClick={() => void load()}>
            <i className="ri-refresh-line" aria-hidden="true" />
            Rafraîchir
          </button>
        }
      />

      <div className="segmented" role="group" aria-label="Outil développeur">
        <button
          type="button"
          className={tab === "systeme" ? "is-active" : ""}
          onClick={() => setTab("systeme")}
          aria-pressed={tab === "systeme"}
        >
          Système
        </button>
        <button
          type="button"
          className={tab === "commandes" ? "is-active" : ""}
          onClick={() => setTab("commandes")}
          aria-pressed={tab === "commandes"}
        >
          Commandes
        </button>
        <button
          type="button"
          className={tab === "reseau" ? "is-active" : ""}
          onClick={() => setTab("reseau")}
          aria-pressed={tab === "reseau"}
        >
          Réseau
        </button>
        <button
          type="button"
          className={tab === "donnees" ? "is-active" : ""}
          onClick={() => setTab("donnees")}
          aria-pressed={tab === "donnees"}
        >
          Données
        </button>
      </div>

      {error ? <ErrorState message={error} onRetry={() => void load()} /> : null}
      {loading ? <Loading label="Lecture…" /> : null}

      {tab === "systeme" ? (
        <Card
          title="Journaux des services"
          subtitle={
            logs?.available
              ? `source : ${logs.source}${logs.reason ? ` — ${logs.reason}` : ""}`
              : logs?.reason || "indisponible"
          }
        >
          {logs?.available ? (
            <pre className="log-view" aria-label="Journaux des services">
              {logs.content}
            </pre>
          ) : (
            <p className="muted">
              Aucun journal lisible depuis le site. Le compte de service doit
              appartenir au groupe <code>systemd-journal</code> pour lire
              <code> journalctl</code>.
            </p>
          )}
        </Card>
      ) : null}

      {tab === "commandes" ? (
        <>
          <Card
            title="Commandes MILES autorisées"
            subtitle="liste fermée, exécutée sur la box, sortie brute"
          >
            <div className="chip-row">
              {commands.map((command) => (
                <button
                  key={command.id}
                  type="button"
                  className="btn btn-quiet"
                  onClick={() => void run(command.id)}
                  disabled={running !== null}
                >
                  <i
                    className={running === command.id ? "ri-loader-3-line spin" : "ri-terminal-line"}
                    aria-hidden="true"
                  />
                  <code>{command.id}</code>
                  <span className="muted small">{command.label}</span>
                </button>
              ))}
            </div>
          </Card>
          {output ? (
            <Card
              title={`Sortie de ${output.command}`}
              subtitle={output.ok ? "exécution réussie" : "échec"}
            >
              <pre className="log-view">{output.text}</pre>
            </Card>
          ) : null}
        </>
      ) : null}

      {tab === "reseau" ? (
        <>
          <Card title="Interfaces et adresses" subtitle="lecture réelle, aucune modification">
            {network && network.interfaces.length > 0 ? (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th scope="col">Interface</th>
                      <th scope="col">Adresse IPv4</th>
                    </tr>
                  </thead>
                  <tbody>
                    {network.interfaces.map((item) => (
                      <tr key={item.name}>
                        <td className="mono">{item.name}</td>
                        <td className="mono">{item.address}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="muted">Aucune adresse IPv4 détectée.</p>
            )}
          </Card>

          <Card
            title="WiFi"
            subtitle={
              network?.wifi.available
                ? `${network.wifi.networks?.length ?? 0} réseaux visibles`
                : network?.wifi.reason || "indisponible"
            }
          >
            {network?.wifi.available && (network.wifi.networks?.length ?? 0) > 0 ? (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th scope="col">Réseau</th>
                      <th scope="col">Signal</th>
                      <th scope="col">Sécurité</th>
                    </tr>
                  </thead>
                  <tbody>
                    {network.wifi.networks?.map((item) => (
                      <tr key={`${item.ssid}-${item.signal}`}>
                        <td>{item.ssid}</td>
                        <td>{item.signal}</td>
                        <td>
                          <Badge tone={item.security ? "muted" : "warn"}>
                            {item.security || "ouvert"}
                          </Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="muted">
                {network?.wifi.reason ||
                  "Le scan WiFi sera proposé quand NetworkManager sera actif."}
              </p>
            )}
          </Card>
        </>
      ) : null}

      {tab === "donnees" ? (
        <Card
          title="Données locales"
          subtitle={
            data?.available
              ? `${humanBytes(data.total_bytes ?? 0)} dans data/`
              : data?.reason || "indisponible"
          }
        >
          {data?.available && data.files.length > 0 ? (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">Fichier</th>
                    <th scope="col">Taille</th>
                  </tr>
                </thead>
                <tbody>
                  {data.files.map((file) => (
                    <tr key={file.name}>
                      <td className="mono">{file.name}</td>
                      <td>{humanBytes(file.bytes)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="muted">Aucun fichier local pour le moment.</p>
          )}
          <p className="muted small">
            L'export et l'import seront ajoutés avec la mise à jour en ligne
            (M5) ; ils passeront par la même confirmation que les autres
            actions sensibles.
          </p>
        </Card>
      ) : null}
    </>
  );
}

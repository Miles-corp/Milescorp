import { useState } from "react";
import type { FormEvent } from "react";
import { errorMessage } from "../api";
import { useAuth } from "../auth";

export function GatePage() {
  const { submitGate } = useAuth();
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await submitGate(code.trim());
    } catch (exc) {
      setError(errorMessage(exc));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login-page">
      <section className="login-card">
        <p className="eyebrow">Miles Box</p>
        <h1>Code de la box</h1>
        <p className="page-lead">
          Saisissez le code d'appairage fourni avec la box (fichier
          d'identifiants ou QR code).
        </p>
        <form className="form" onSubmit={submit}>
          <label>
            Code
            <input
              type="text"
              value={code}
              onChange={(event) => setCode(event.target.value.toUpperCase())}
              autoFocus
              autoComplete="off"
              spellCheck={false}
              inputMode="text"
              maxLength={16}
            />
          </label>
          {error ? (
            <p className="form-error" role="alert">
              {error}
            </p>
          ) : null}
          <button
            type="submit"
            className="btn btn-primary"
            disabled={busy || code.trim().length < 4}
          >
            {busy ? "Vérification…" : "Entrer"}
          </button>
        </form>
        <p className="muted small">
          Le code se trouve dans <code>releases/miles-box-credentials.txt</code>
          (ligne <code>pair_code</code>) et dans le QR fourni avec l'ISO.
        </p>
      </section>
    </main>
  );
}

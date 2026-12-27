#!/usr/bin/env node
/**
 * Serveur MCP minimal (stdio, JSON-RPC 2.0, zéro dépendance) pour Brevo.
 *
 * Outils exposés :
 *  - brevo_status : état du compte Brevo connecté
 *  - brevo_list_senders : liste des expéditeurs et leur statut de validation
 *  - brevo_add_sender : déclenche l'ajout / la validation d'un expéditeur
 *  - brevo_send_email : envoie un e-mail transactionnel
 *  - brevo_send_test_vote_email : envoie un e-mail de test du vote officiel MILES
 *  - brevo_list_events : derniers événements transactionnels (livraison, bounce…)
 *
 * Clé API : lue dans la variable d'environnement BREVO_API_KEY, sinon dans
 *   ~/.config/opencode/brevo-api-key.txt (une seule ligne, jamais dans le dépôt).
 *
 * Mode CLI (sans MCP) :
 *   node server.mjs --call brevo_status '{}'
 */
import { readFile } from "node:fs/promises";
import { homedir } from "node:os";
import { join } from "node:path";
import { createInterface } from "node:readline";
import { pathToFileURL } from "node:url";

const API_BASE = "https://api.brevo.com/v3";
const KEY_FILE = join(homedir(), ".config", "opencode", "brevo-api-key.txt");
const DEFAULT_SENDER = "milescorp.contact@gmail.com";
const DEFAULT_SENDER_NAME = "MILES";
const SERVER_NAME = "brevo-mcp";
const SERVER_VERSION = "1.0.0";

function normalizeApiKey(raw) {
  let value = String(raw || "").trim();
  if (!value) return "";
  // Fichier contenant un JSON { "api_key": "..." } (copié tel quel)
  if (value.startsWith("{")) {
    try {
      const parsed = JSON.parse(value);
      if (parsed && typeof parsed.api_key === "string") return parsed.api_key.trim();
    } catch {
      /* pas du JSON */
    }
  }
  // Jeton MCP Brevo : base64url d'un JSON { "api_key": "xkeysib-..." }
  if (value.startsWith("eyJ")) {
    try {
      const decoded = Buffer.from(value, "base64url").toString("utf8");
      const parsed = JSON.parse(decoded);
      if (parsed && typeof parsed.api_key === "string") return parsed.api_key.trim();
    } catch {
      /* ce n'est pas un jeton encodé */
    }
  }
  if ((value.startsWith('"') && value.endsWith('"')) || (value.startsWith("'") && value.endsWith("'"))) {
    value = value.slice(1, -1).trim();
  }
  return value;
}

async function getApiKey() {
  const fromEnv = normalizeApiKey(process.env.BREVO_API_KEY || "");
  if (fromEnv) return fromEnv;
  try {
    const raw = await readFile(KEY_FILE, "utf8");
    const key = normalizeApiKey(raw);
    if (key) return key;
  } catch {
    /* fichier absent */
  }
  throw new Error(
    `Clé API Brevo introuvable. Définissez BREVO_API_KEY ou enregistrez la clé (une seule ligne, clé API xkeysib-... ou jeton MCP Brevo) dans ${KEY_FILE}.`,
  );
}

async function brevoFetch(path, { method = "GET", body, query } = {}) {
  const key = await getApiKey();
  const url = new URL(`${API_BASE}${path}`);
  if (query) {
    for (const [name, value] of Object.entries(query)) {
      if (value !== undefined && value !== null && value !== "") {
        url.searchParams.set(name, String(value));
      }
    }
  }
  let response;
  try {
    response = await fetch(url, {
      method,
      headers: {
        "api-key": key,
        accept: "application/json",
        ...(body ? { "content-type": "application/json" } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch (error) {
    throw new Error(`Brevo injoignable : ${error instanceof Error ? error.message : String(error)}`);
  }
  const text = await response.text();
  let payload = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = text.slice(0, 500);
    }
  }
  if (!response.ok) {
    const message =
      payload && typeof payload === "object" && "message" in payload
        ? String(payload.message)
        : `HTTP ${response.status}`;
    const code =
      payload && typeof payload === "object" && "code" in payload ? ` (${String(payload.code)})` : "";
    throw new Error(`Brevo a refusé la requête : ${message}${code}`);
  }
  return payload;
}

/** N'affiche jamais la clé API dans les résultats. */
function sanitizeAccount(account) {
  if (!account || typeof account !== "object") return account;
  const { email, firstName, lastName, companyName, plan, planType, relay, createdAt } = account;
  return { email, firstName, lastName, companyName, plan, planType, relay, createdAt };
}

function sanitizeSender(sender) {
  if (!sender || typeof sender !== "object") return sender;
  const { id, name, email, active, ips, createdAt } = sender;
  return { id, name, email, active, ips, createdAt };
}

async function runTool(name, args = {}) {
  switch (name) {
    case "brevo_status": {
      const account = await brevoFetch("/account");
      return sanitizeAccount(account);
    }
    case "brevo_list_senders": {
      const result = await brevoFetch("/senders");
      const senders = Array.isArray(result?.senders) ? result.senders.map(sanitizeSender) : [];
      return { count: senders.length, senders };
    }
    case "brevo_add_sender": {
      const email = String(args.email || "").trim().toLowerCase();
      const senderName = String(args.name || DEFAULT_SENDER_NAME).trim();
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) throw new Error("Adresse e-mail expéditrice invalide.");
      const result = await brevoFetch("/senders", {
        method: "POST",
        body: { email, name: senderName },
      });
      return {
        ...result,
        note: `Brevo envoie normalement un e-mail de validation à ${email}. Cliquez sur le lien/code reçu, puis vérifiez avec brevo_list_senders que active=true.`,
      };
    }
    case "brevo_send_email": {
      const to = String(args.to || "").trim().toLowerCase();
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(to)) throw new Error("Destinataire invalide.");
      const senderEmail = String(
        args.senderEmail || process.env.BREVO_FROM_EMAIL || DEFAULT_SENDER,
      )
        .trim()
        .toLowerCase();
      const senderName = String(args.senderName || process.env.BREVO_FROM_NAME || DEFAULT_SENDER_NAME).trim();
      const subject = String(args.subject || "Test MILES").slice(0, 200);
      const htmlContent = typeof args.htmlContent === "string" ? args.htmlContent : undefined;
      const textContent = typeof args.textContent === "string" ? args.textContent : undefined;
      if (!htmlContent && !textContent) throw new Error("Fournissez htmlContent ou textContent.");
      const result = await brevoFetch("/smtp/email", {
        method: "POST",
        body: {
          sender: { name: senderName, email: senderEmail },
          to: [{ email: to }],
          subject,
          ...(htmlContent ? { htmlContent } : {}),
          ...(textContent ? { textContent } : {}),
        },
      });
      return result;
    }
    case "brevo_send_test_vote_email": {
      const to = String(args.to || "").trim().toLowerCase();
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(to)) throw new Error("Destinataire invalide.");
      const senderEmail = String(
        args.senderEmail || process.env.BREVO_FROM_EMAIL || DEFAULT_SENDER,
      )
        .trim()
        .toLowerCase();
      const senderName = String(args.senderName || process.env.BREVO_FROM_NAME || DEFAULT_SENDER_NAME).trim();
      const link = String(args.link || "https://miles-companion.netlify.app/soutenir");
      const subject = "Confirmez votre vote officiel — MILES (test)";
      const htmlContent = `<!doctype html><html lang="fr"><body style="margin:0;background:#04070f;color:#f4f2ec;font-family:Arial,Helvetica,sans-serif;">
<div style="max-width:560px;margin:0 auto;padding:32px 24px;">
  <p style="margin:0 0 10px;color:#9cc8ff;font-size:12px;letter-spacing:.16em;text-transform:uppercase;">MILES — vote officiel (test)</p>
  <h1 style="margin:0 0 14px;font-family:Georgia,serif;font-size:28px;line-height:1.15;">Confirmez votre vote « J'aime »</h1>
  <p style="margin:0 0 20px;font-size:15px;line-height:1.6;color:#c2ccdd;">Ceci est un e-mail de test envoyé depuis le compte Brevo de Milescorp. Un seul clic sur le bouton ci-dessous suffit pour confirmer un vote officiel.</p>
  <p style="margin:24px 0;"><a href="${link}" style="display:inline-block;padding:14px 26px;border-radius:999px;background:#2f66e8;color:#ffffff;text-decoration:none;font-weight:700;font-size:15px;">Confirmer mon vote</a></p>
  <p style="margin:14px 0 0;font-size:12px;color:#6f7f99;word-break:break-all;">Lien : <a href="${link}" style="color:#9cc8ff;">${link}</a></p>
</div></body></html>`;
      const textContent = `MILES — vote officiel (test)\n\nUn seul clic sur ce lien suffit :\n${link}\n`;
      const result = await brevoFetch("/smtp/email", {
        method: "POST",
        body: {
          sender: { name: senderName, email: senderEmail },
          to: [{ email: to }],
          subject,
          htmlContent,
          textContent,
        },
      });
      return { ...result, note: `E-mail de test envoyé à ${to} depuis ${senderName} <${senderEmail}>. Vérifiez la réception et les spams.` };
    }
    case "brevo_list_events": {
      const limit = Math.min(100, Math.max(1, Number(args.limit) || 10));
      const days = Math.min(90, Math.max(1, Number(args.days) || 7));
      const email = typeof args.email === "string" && args.email.trim() ? args.email.trim().toLowerCase() : undefined;
      const result = await brevoFetch("/smtp/statistics/events", {
        query: { limit, days, email },
      });
      return result;
    }
    default:
      throw new Error(`Outil inconnu : ${name}`);
  }
}

const TOOLS = [
  {
    name: "brevo_status",
    description: "Vérifie la connexion au compte Brevo et retourne ses informations publiques (sans la clé API).",
    inputSchema: { type: "object", properties: {}, additionalProperties: false },
  },
  {
    name: "brevo_list_senders",
    description: "Liste les expéditeurs Brevo du compte et indique s'ils sont validés (active).",
    inputSchema: { type: "object", properties: {}, additionalProperties: false },
  },
  {
    name: "brevo_add_sender",
    description: "Ajoute un expéditeur dans Brevo (déclenche l'e-mail de validation de l'adresse).",
    inputSchema: {
      type: "object",
      properties: {
        email: { type: "string", description: "Adresse e-mail expéditrice" },
        name: { type: "string", description: "Nom affiché de l'expéditeur (défaut MILES)" },
      },
      required: ["email"],
      additionalProperties: false,
    },
  },
  {
    name: "brevo_send_email",
    description: "Envoie un e-mail transactionnel via Brevo depuis un expéditeur vérifié.",
    inputSchema: {
      type: "object",
      properties: {
        to: { type: "string" },
        subject: { type: "string" },
        htmlContent: { type: "string" },
        textContent: { type: "string" },
        senderEmail: { type: "string", description: "Défaut : BREVO_FROM_EMAIL ou milescorp.contact@gmail.com" },
        senderName: { type: "string", description: "Défaut : MILES" },
      },
      required: ["to", "subject"],
      additionalProperties: false,
    },
  },
  {
    name: "brevo_send_test_vote_email",
    description: "Envoie un e-mail de test du vote officiel MILES (bouton « Confirmer mon vote »).",
    inputSchema: {
      type: "object",
      properties: {
        to: { type: "string" },
        link: { type: "string", description: "Lien du bouton (défaut : site MILES /soutenir)" },
        senderEmail: { type: "string" },
        senderName: { type: "string" },
      },
      required: ["to"],
      additionalProperties: false,
    },
  },
  {
    name: "brevo_list_events",
    description: "Liste les derniers événements e-mail transactionnels Brevo (delivered, bounce, etc.).",
    inputSchema: {
      type: "object",
      properties: {
        email: { type: "string" },
        days: { type: "number" },
        limit: { type: "number" },
      },
      additionalProperties: false,
    },
  },
];

function send(message) {
  process.stdout.write(`${JSON.stringify(message)}\n`);
}

async function handleRpc(message) {
  const { id, method, params } = message || {};
  const isNotification = id === undefined || id === null;
  try {
    if (method === "initialize") {
      return {
        jsonrpc: "2.0",
        id,
        result: {
          protocolVersion:
            params && typeof params.protocolVersion === "string" ? params.protocolVersion : "2024-11-05",
          capabilities: { tools: {} },
          serverInfo: { name: SERVER_NAME, version: SERVER_VERSION },
        },
      };
    }
    if (method === "notifications/initialized" || method === "notifications/cancelled") {
      return null;
    }
    if (method === "ping") {
      return { jsonrpc: "2.0", id, result: {} };
    }
    if (method === "tools/list") {
      return { jsonrpc: "2.0", id, result: { tools: TOOLS } };
    }
    if (method === "tools/call") {
      const name = params?.name;
      const args = params?.arguments && typeof params.arguments === "object" ? params.arguments : {};
      try {
        const result = await runTool(String(name), args);
        return {
          jsonrpc: "2.0",
          id,
          result: {
            content: [{ type: "text", text: JSON.stringify(result, null, 2) }],
            isError: false,
          },
        };
      } catch (error) {
        return {
          jsonrpc: "2.0",
          id,
          result: {
            content: [{ type: "text", text: error instanceof Error ? error.message : String(error) }],
            isError: true,
          },
        };
      }
    }
    if (isNotification) return null;
    return {
      jsonrpc: "2.0",
      id,
      error: { code: -32601, message: `Méthode inconnue : ${String(method)}` },
    };
  } catch (error) {
    if (isNotification) return null;
    return {
      jsonrpc: "2.0",
      id,
      error: { code: -32603, message: error instanceof Error ? error.message : String(error) },
    };
  }
}

const cliIndex = process.argv.indexOf("--call");
if (cliIndex !== -1) {
  const toolName = process.argv[cliIndex + 1];
  let toolArgs = {};
  const rawArgs = process.argv[cliIndex + 2];
  if (rawArgs) {
    try {
      toolArgs = JSON.parse(rawArgs);
    } catch {
      console.error("Arguments JSON invalides.");
      process.exit(2);
    }
  }
  if (!toolName) {
    console.error("Usage : node server.mjs --call <outil> '{\"arg\":\"valeur\"}'");
    process.exit(2);
  }
  try {
    const result = await runTool(toolName, toolArgs);
    process.stdout.write(`${JSON.stringify(result, null, 2)}\n`);
  } catch (error) {
    console.error(error instanceof Error ? error.message : String(error));
    process.exit(1);
  }
} else if (import.meta.url === pathToFileURL(process.argv[1] || "").href) {
  const rl = createInterface({ input: process.stdin, crlfDelay: Infinity });
  rl.on("line", (line) => {
    const trimmed = line.trim();
    if (!trimmed) return;
    let message;
    try {
      message = JSON.parse(trimmed);
    } catch {
      send({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "JSON invalide" } });
      return;
    }
    void handleRpc(message).then((response) => {
      if (response) send(response);
    });
  });
}

// Orbite · pont navigateur. Fichier identique pour Chromium et Firefox/Zen.
// Seul l'onglet actif de la fenêtre focalisée est transmis ; aucune URL n'est écrite sur disque.
"use strict";

const api = globalThis.browser ?? globalThis.chrome;
const HOST = "io.orbite.bridge";
const BEAT_MS = 1000;
const BLOCKED_PAGE = api.runtime.getURL("blocked.html");

let port = null;
let pending = null; // dernier contexte suivi { tabId, url, at }
let queue = [];
let beat = null;
let agentName = null;
let instanceId = null;
let focusedWindow = api.windows.WINDOW_ID_NONE;
const strictTabs = new Set();
const lastRedirect = new Map(); // tabId -> horodatage, évite toute boucle

async function agent() {
  if (agentName) return agentName;
  if (api.runtime.getBrowserInfo) {
    const info = await api.runtime.getBrowserInfo();
    agentName = /zen/i.test(info.name) ? "Zen" : "Firefox";
  } else {
    // navigator.brave est absent des service workers MV3 : les marques suffisent.
    const brands = (navigator.userAgentData?.brands ?? [])
      .map((b) => b.brand)
      .join(" ");
    agentName = navigator.brave || /Brave/.test(brands)
      ? "Brave"
      : /Edge/.test(brands)
      ? "Edge"
      : /Vivaldi/.test(navigator.userAgent)
        ? "Vivaldi"
        : /Google Chrome/.test(brands)
          ? "Chrome"
          : "Chromium";
  }
  return agentName;
}

// Identifiant aléatoire propre au profil, sans lien avec l'utilisateur.
async function instance() {
  if (instanceId) return instanceId;
  const { orbiteInstance } = await api.storage.local.get("orbiteInstance");
  instanceId = orbiteInstance || crypto.randomUUID();
  if (!orbiteInstance)
    await api.storage.local.set({ orbiteInstance: instanceId });
  return instanceId;
}

function connect() {
  if (port) return port;
  try {
    port = api.runtime.connectNative(HOST);
  } catch {
    port = null;
    return null;
  }
  port.onMessage.addListener(onReply);
  port.onDisconnect.addListener(() => {
    // Défaillance ouverte : service absent, on ne bloque rien.
    port = null;
    pending = null;
    queue = [];
    void api.runtime.lastError;
    for (const id of strictTabs) setStrict(id, false);
  });
  return port;
}

// L'hôte répond dans l'ordre : chaque envoi empile son contexte (null si non suivi).
async function send(payload, tabId, url) {
  const p = connect();
  if (!p) return;
  if (tabId != null && pending && Date.now() - pending.at < 3000) return;
  const ctx = tabId == null ? null : { tabId, url, at: Date.now() };
  if (ctx) pending = ctx;
  const message = {
    browser: await agent(),
    instance: await instance(),
    ...payload,
  };
  try {
    p.postMessage(message);
    queue.push(ctx);
  } catch {
    if (ctx) pending = null;
  }
}

function onReply(msg) {
  const ctx = queue.shift() ?? null;
  if (ctx && ctx === pending) pending = null;
  if (ctx && Date.now() - ctx.at > 3000) return; // réponse périmée
  if (!ctx || !msg || msg.offline || msg.error) {
    if (ctx) setStrict(ctx.tabId, false);
    return;
  }
  if (msg.blocked) block(ctx.tabId, ctx.url, msg.blocked);
  else setStrict(ctx.tabId, Boolean(msg.strict));
}

// Lien initial gardé en mémoire seulement, par onglet ; jamais dans l'adresse.
const blockedLinks = new Map(); // tabId -> { url, reason }

async function block(tabId, url, reason) {
  const now = Date.now();
  if (now - (lastRedirect.get(tabId) ?? 0) < 1500) return;
  // Revérifie l'onglet : il a pu naviguer ailleurs depuis la demande.
  const tab = await api.tabs.get(tabId).catch(() => null);
  if (!tab || tab.url !== url || !/^https?:/.test(url)) return;
  lastRedirect.set(tabId, now);
  blockedLinks.set(tabId, {
    url,
    reason: typeof reason === "string" ? reason : "",
  });
  api.tabs
    .update(tabId, { url: BLOCKED_PAGE })
    .catch(() => blockedLinks.delete(tabId));
}

function isBlockedPage(sender) {
  return (
    sender.id === api.runtime.id &&
    typeof sender.url === "string" &&
    sender.url.split(/[?#]/)[0] === BLOCKED_PAGE &&
    sender.tab?.id != null
  );
}

function setStrict(tabId, on) {
  if (on) strictTabs.add(tabId);
  else if (!strictTabs.delete(tabId)) return;
  api.tabs.sendMessage(tabId, { orbiteStrict: on }).catch(() => {});
}

async function activeTab() {
  if (focusedWindow === api.windows.WINDOW_ID_NONE) return null;
  const [tab] = await api.tabs.query({ active: true, windowId: focusedWindow });
  return tab ?? null;
}

async function report() {
  const tab = await activeTab().catch(() => null);
  if (!tab) return;
  if (tab.incognito) {
    send({ hidden: true });
    return;
  }
  const url = tab.url ?? "";
  if (url.startsWith(BLOCKED_PAGE)) {
    send({ url: "", focused: true });
    return;
  }
  send({ url: /^https?:/.test(url) ? url : "", focused: true }, tab.id, url);
}

function start() {
  if (!beat) beat = setInterval(report, BEAT_MS);
  report();
}

function stop() {
  if (!beat) return;
  clearInterval(beat);
  beat = null;
  // Dernier signal : le navigateur n'a plus le focus.
  send({ url: "", focused: false });
}

async function syncFocus() {
  const win = await api.windows.getLastFocused().catch(() => null);
  focusedWindow =
    win?.focused && !win.incognito ? win.id : api.windows.WINDOW_ID_NONE;
  if (win?.focused && win.incognito) send({ hidden: true });
  focusedWindow === api.windows.WINDOW_ID_NONE ? stop() : start();
}

api.windows.onFocusChanged.addListener((id) => {
  if (id === api.windows.WINDOW_ID_NONE) {
    focusedWindow = id;
    stop();
    return;
  }
  syncFocus();
});

api.tabs.onActivated.addListener(() => beat && report());
api.tabs.onUpdated.addListener((tabId, info, tab) => {
  // Toute navigation hors de la page bloquée purge le lien mémorisé.
  if (info.url && info.url.split(/[?#]/)[0] !== BLOCKED_PAGE)
    blockedLinks.delete(tabId);
  // Couvre la navigation dynamique (YouTube modifie l'URL sans recharger).
  if (info.url && tab.active && tab.windowId === focusedWindow) {
    pending = null;
    report();
  }
});
api.tabs.onRemoved.addListener((tabId) => {
  strictTabs.delete(tabId);
  lastRedirect.delete(tabId);
  blockedLinks.delete(tabId);
});

api.runtime.onMessage.addListener((msg, sender, respond) => {
  if (msg?.orbiteNavigate && sender.tab?.active) {
    pending = null;
    report();
  }
  if (msg?.orbiteStrictQuery && sender.tab) {
    respond({ strict: strictTabs.has(sender.tab.id) });
  }
  if (msg?.orbiteBlockedDetails) {
    // Réservé à la page blocked.html de l'extension, pour son propre onglet.
    const entry = isBlockedPage(sender)
      ? blockedLinks.get(sender.tab.id)
      : null;
    respond(entry ? { url: entry.url, reason: entry.reason } : null);
  }
  return false;
});

// Réveil périodique si le service worker a été suspendu.
api.alarms.create("orbite-wake", { periodInMinutes: 0.5 });
api.alarms.onAlarm.addListener(syncFocus);
api.runtime.onStartup.addListener(syncFocus);
api.runtime.onInstalled.addListener(syncFocus);
syncFocus();

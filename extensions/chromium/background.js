// Orbite · pont navigateur. Fichier identique pour Chromium et Firefox/Zen.
// Seul l'onglet actif de la fenêtre focalisée est transmis ; aucune URL n'est écrite sur disque.
// Réseaux surveillés : les onglets visibles ou sonores sont signalés (domaine et titre, sans URL).
"use strict";

const api = globalThis.browser ?? globalThis.chrome;
const HOST = "io.orbite.bridge";
const BEAT_MS = 1000;
const REST_MS = 3000; // navigateur visible mais sans le focus
const POLICY_TTL_MS = 90000;
const BLOCKED_PAGE = api.runtime.getURL("blocked.html");

let port = null;
let pending = null; // dernier contexte suivi { tabId, url, at }
let queue = [];
let beat = null;
let rest = null;
let agentName = null;
let instanceId = null;
let focusedWindow = api.windows.WINDOW_ID_NONE;
let policy = null;
let policyAt = 0;
const strictTabs = new Set();
const lastRedirect = new Map(); // tabId -> horodatage, évite toute boucle

function hostnameOf(url) {
  try {
    const u = new URL(url);
    if (u.protocol !== "http:" && u.protocol !== "https:") return "";
    if (u.username || u.password) return "";
    return u.hostname.toLowerCase().replace(/\.$/, "").replace(/^www\./, "");
  } catch {
    return "";
  }
}

function videoId(url) {
  try {
    const u = new URL(url);
    const h = hostnameOf(url);
    if (h === "youtu.be") return u.pathname.replace(/^\/|\/$/g, "");
    if ((h === "youtube.com" || h === "m.youtube.com") && u.pathname === "/watch")
      return u.searchParams.get("v") || "";
  } catch {}
  return "";
}

function allowsRule(rule, url) {
  if (typeof rule !== "string" || !rule) return false;
  const h = hostnameOf(url);
  if (!h) return false;
  if (!rule.includes("://")) {
    const exact = rule.startsWith("=");
    const raw = (exact ? rule.slice(1) : rule)
      .toLowerCase()
      .replace(/\.$/, "")
      .replace(/^www\./, "");
    if (!raw) return false;
    return exact ? h === raw : h === raw || h.endsWith("." + raw);
  }
  try {
    if (rule.endsWith("*")) {
      const a = new URL(rule.slice(0, -1));
      const b = new URL(url);
      return (
        a.protocol === b.protocol &&
        hostnameOf(a.href) === h &&
        a.port === b.port &&
        (b.pathname || "/").startsWith(a.pathname || "/")
      );
    }
    const v = videoId(rule);
    if (v) return v === videoId(url);
    const a = new URL(rule);
    const b = new URL(url);
    return (
      a.protocol === b.protocol &&
      a.hostname === b.hostname &&
      a.port === b.port &&
      (a.pathname || "/") === (b.pathname || "/") &&
      a.search === b.search &&
      a.hash === b.hash
    );
  } catch {
    return false;
  }
}

function localCheck(url) {
  if (!policy || Date.now() - policyAt > POLICY_TTL_MS) return "";
  if (!/^https?:/.test(url || "")) return "";
  for (const item of policy.blocked_sites || []) {
    if (!allowsRule(item.rule, url)) continue;
    if ((item.exclude || []).some((ex) => allowsRule(ex, url))) continue;
    return item.reason || "Bloqué par Orbite";
  }
  if (policy.session && policy.mode === "strict") {
    const allowed = policy.allowed_sites || [];
    if (!allowed.some((r) => allowsRule(r, url))) return "Hors de la tâche";
  }
  return "";
}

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
    policy = null;
    policyAt = 0;
    void api.runtime.lastError;
    for (const id of strictTabs) setStrict(id, false);
  });
  return port;
}

// Onglets surveillés à l'écran ou audibles, pour le quota quotidien par réseau.
async function shownTabs() {
  const watched = policy?.watched;
  if (!Array.isArray(watched) || !watched.length) return [];
  const tabs = await api.tabs.query({}).catch(() => []);
  const shown = [];
  for (const tab of tabs) {
    const audible = Boolean(tab.audible && !tab.mutedInfo?.muted);
    if (tab.incognito || !(tab.active || audible)) continue;
    if (!watched.some((domain) => allowsRule(domain, tab.url))) continue;
    shown.push({
      host: hostnameOf(tab.url),
      // Pas de demi-paire Unicode en fin de titre tronqué.
      title: (tab.title || "").slice(0, 60).replace(/[\uD800-\uDBFF]$/, ""),
      audible,
      focused: Boolean(
        tab.active &&
          focusedWindow !== api.windows.WINDOW_ID_NONE &&
          tab.windowId === focusedWindow,
      ),
    });
    if (shown.length === 40) break;
  }
  return shown;
}

// Nombre de fenêtres ordinaires : une fenêtre de plus à l'écran est privée ou sans module.
async function windowCount() {
  const all = await api.windows.getAll({}).catch(() => []);
  return all.filter((w) => !w.incognito).length;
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
    shown: await shownTabs(),
    windows: await windowCount(),
  };
  // Aucun await entre l'envoi et l'empilement : l'ordre des réponses en dépend.
  try {
    if (port !== p) throw new Error("pont fermé pendant la préparation");
    p.postMessage(message);
    queue.push(ctx);
  } catch {
    if (ctx && pending === ctx) pending = null;
  }
}

function onReply(msg) {
  const ctx = queue.shift() ?? null;
  if (ctx && ctx === pending) pending = null;
  if (msg && msg.policy && typeof msg.policy === "object") {
    policy = msg.policy;
    policyAt = Date.now();
    sweep();
  }
  if (ctx && Date.now() - ctx.at > 3000) return; // réponse périmée
  if (!ctx || !msg || msg.offline || msg.error) {
    if (ctx) setStrict(ctx.tabId, false);
    return;
  }
  if (msg.blocked) block(ctx.tabId, ctx.url, msg.blocked);
  else setStrict(ctx.tabId, Boolean(msg.strict));
}

// Lien initial gardé en mémoire seulement, par onglet ; jamais dans l'adresse.
const blockedLinks = new Map(); // tabId -> { url, reason, task, until, paused }

async function block(tabId, url, reason) {
  const now = Date.now();
  if (now - (lastRedirect.get(tabId) ?? 0) < 1200) return;
  // Revérifie l'onglet : tolère les redirections SPA sur le même hôte (ex. x.com -> x.com/home).
  const tab = await api.tabs.get(tabId).catch(() => null);
  const cur = tab?.url || "";
  if (!tab || !/^https?:/.test(cur)) return;
  if (cur !== url && hostnameOf(cur) !== hostnameOf(url)) return;
  lastRedirect.set(tabId, now);
  blockedLinks.set(tabId, {
    url: cur,
    reason: typeof reason === "string" ? reason : "",
    task: policy?.task || "",
    until: policy?.until || 0,
    paused: Boolean(policy?.paused),
  });
  api.tabs
    .update(tabId, { url: BLOCKED_PAGE })
    .catch(() => blockedLinks.delete(tabId));
}

// Dès qu'une règle démarre : pages affichées dans toutes les fenêtres et onglets qui ont du son.
// Les autres onglets sont bloqués à leur ouverture, sans perdre un brouillon en arrière-plan.
async function sweep() {
  if (!policy?.blocked_sites?.length) return;
  const tabs = await api.tabs.query({}).catch(() => []);
  for (const tab of tabs) {
    if (tab.incognito || !(tab.active || tab.audible)) continue;
    const reason = localCheck(tab.url);
    if (reason) block(tab.id, tab.url, reason);
  }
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
  if (/^https?:/.test(url)) {
    const fast = localCheck(url);
    if (fast) {
      block(tab.id, url, fast);
      send({ url, focused: true });
      return;
    }
  }
  send({ url: /^https?:/.test(url) ? url : "", focused: true }, tab.id, url);
}

function start() {
  clearInterval(rest);
  rest = null;
  if (!beat) beat = setInterval(report, BEAT_MS);
  report();
}

function stop() {
  if (beat) {
    clearInterval(beat);
    beat = null;
  }
  if (!rest) rest = setInterval(() => send({ hello: true }), REST_MS);
  // Dernier signal : le navigateur n'a plus le focus, mais le pont reste déclaré actif.
  send({ url: "", focused: false });
}

async function syncFocus() {
  const win = await api.windows.getLastFocused().catch(() => null);
  focusedWindow =
    win?.focused && !win.incognito ? win.id : api.windows.WINDOW_ID_NONE;
  if (win?.focused && win.incognito) send({ hidden: true });
  if (focusedWindow === api.windows.WINDOW_ID_NONE) {
    stop();
    send({ hello: true });
  } else {
    start();
  }
}

api.windows.onFocusChanged.addListener((id) => {
  if (id === api.windows.WINDOW_ID_NONE) {
    focusedWindow = id;
    stop();
    return;
  }
  syncFocus();
});

api.tabs.onActivated.addListener(async ({ tabId, windowId }) => {
  if (windowId !== focusedWindow) return;
  const tab = await api.tabs.get(tabId).catch(() => null);
  if (tab?.url && /^https?:/.test(tab.url)) {
    const fast = localCheck(tab.url);
    if (fast) block(tabId, tab.url, fast);
  }
  if (beat) {
    pending = null;
    report();
  }
});

api.tabs.onUpdated.addListener((tabId, info, tab) => {
  // Toute navigation hors de la page bloquée purge le lien mémorisé.
  if (info.url && info.url.split(/[?#]/)[0] !== BLOCKED_PAGE)
    blockedLinks.delete(tabId);
  // Blocage instantané avant peinture dès qu'une URL interdite commence à charger.
  if (info.url && /^https?:/.test(info.url) && !tab.incognito) {
    const fast = localCheck(info.url);
    if (fast) {
      block(tabId, info.url, fast);
      if (tab.active && tab.windowId === focusedWindow) {
        send({ url: info.url, focused: true });
      }
      return;
    }
  }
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
    respond(
      entry
        ? {
            url: entry.url,
            reason: entry.reason,
            task: entry.task || policy?.task || "",
            until: entry.until || policy?.until || 0,
            paused: Boolean(entry.paused || policy?.paused),
          }
        : null,
    );
  }
  return false;
});

// Réveil périodique si le service worker a été suspendu (rafraîchit aussi le pont et la politique).
api.alarms.create("orbite-wake", { periodInMinutes: 0.5 });
api.alarms.onAlarm.addListener(syncFocus);
api.runtime.onStartup.addListener(syncFocus);
api.runtime.onInstalled.addListener(syncFocus);
syncFocus();

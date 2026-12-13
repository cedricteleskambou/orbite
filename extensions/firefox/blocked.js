// Orbite · page de blocage. Fichier identique pour Chromium et Firefox/Zen.
// L'adresse de cette page ne contient aucun lien : le fond le garde en mémoire
// et ne le remet qu'à cette page. Seul le nom d'hôte est affiché.
"use strict";
(() => {
  const api = globalThis.browser ?? globalThis.chrome;
  const $ = (id) => document.getElementById(id);
  let link = null; // URL complète, en mémoire uniquement, jamais dans le DOM

  $("retry").hidden = true;
  const say = (text) => {
    $("status").textContent = text;
  };

  function show(details) {
    if (!details || typeof details.url !== "string") return;
    let parsed;
    try {
      parsed = new URL(details.url);
    } catch {
      return;
    }
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return;
    link = parsed.href;
    const host = parsed.hostname.replace(/^www\./, "");
    $("host").textContent = `${host} est bloqué`;
    document.title = `${host} bloqué · Orbite`;
    $("link").textContent = host;
    $("linkbox").hidden = false;
    $("retry").hidden = false;
    if (typeof details.reason === "string" && details.reason) {
      $("reason").textContent = details.reason;
    }
    if (typeof details.task === "string" && details.task) {
      let msg = "Tâche en cours : " + details.task;
      if (details.paused) {
        msg += " (en pause)";
      } else if (details.until > Date.now() / 1000) {
        const mins = Math.max(1, Math.ceil((details.until - Date.now() / 1000) / 60));
        msg += " · " + mins + " min restantes";
      }
      $("task").textContent = msg;
      $("task").hidden = false;
    }
  }

  const ask = { orbiteBlockedDetails: true };
  try {
    if (globalThis.browser) {
      // Firefox/Zen : API à promesses.
      globalThis.browser.runtime.sendMessage(ask).then(show, () => {});
    } else {
      api.runtime.sendMessage(ask, (reply) => {
        void api.runtime.lastError;
        show(reply);
      });
    }
  } catch {}

  $("copy").addEventListener("click", async () => {
    if (!link) return;
    try {
      await navigator.clipboard.writeText(link);
      say("Lien copié.");
    } catch {
      say("Copie impossible.");
    }
  });

  // Recule au-delà de l'entrée bloquée pour ne pas y revenir en boucle.
  $("back").addEventListener("click", () => {
    if (history.length > 2) history.go(-2);
    else location.replace("about:blank");
  });

  // Nouvelle tentative explicite : le service revérifie la limite.
  $("retry").addEventListener("click", () => {
    if (link) location.replace(link);
  });

  $("back").focus();
})();

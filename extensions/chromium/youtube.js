// Orbite · mode « vidéo seule » sur YouTube : masque les recommandations.
"use strict";
(() => {
  const api = globalThis.browser ?? globalThis.chrome;
  const root = document.documentElement;
  const apply = (on) => root.classList.toggle("orbite-strict", Boolean(on));

  api.runtime.onMessage.addListener((msg) => {
    if (msg && "orbiteStrict" in msg) apply(msg.orbiteStrict);
    return false;
  });

  // Firefox/Zen renvoie une Promise et ignore les rappels ; Chromium MV3 accepte aussi
  // la forme Promise. Une seule écriture fonctionne donc partout.
  const send = (msg) => {
    try {
      return Promise.resolve(api.runtime.sendMessage(msg)).catch(() => null);
    } catch {
      return Promise.resolve(null); // extension rechargée : page laissée intacte
    }
  };
  const query = () => send({ orbiteStrictQuery: true }).then((r) => apply(r?.strict));

  // Navigation interne de YouTube : demande une vérification immédiate.
  document.addEventListener("yt-navigate-finish", () => {
    send({ orbiteNavigate: true });
    setTimeout(query, 400);
  });

  query();
})();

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

  const query = () => {
    try {
      api.runtime.sendMessage({ orbiteStrictQuery: true }, (r) => {
        void api.runtime.lastError;
        apply(r?.strict);
      });
    } catch {
      apply(false); // extension rechargée : on laisse la page intacte
    }
  };

  // Navigation interne de YouTube : demande une vérification immédiate.
  document.addEventListener("yt-navigate-finish", () => {
    try {
      api.runtime.sendMessage(
        { orbiteNavigate: true },
        () => void api.runtime.lastError,
      );
    } catch {}
    setTimeout(query, 400);
  });

  query();
})();

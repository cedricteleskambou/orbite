"use strict";
const $ = (q) => document.querySelector(q),
  root = $("#root"),
  D = $("dialog"),
  capture = location.hash === "#capture";
const pending = new Map();
let seq = 0,
  S,
  page = 0,
  selected = "",
  days = 1,
  offset = 0,
  scope = 0,
  sort = 0,
  week = 0,
  statView = 0,
  lastHtml = "",
  stage = 0,
  elapsed = 0,
  minutes = 90,
  total = 0,
  tints = [],
  palette = {},
  lastTheme = "",
  alertTimer,
  stopTimer,
  version = 0,
  draft = "";
function api(action, p = {}) {
  return new Promise((resolve, reject) => {
    pending.set(++seq, { resolve, reject });
    window.webkit.messageHandlers.orbite.postMessage(
      JSON.stringify([seq, action, p]),
    );
  });
}
function receive(id, value, error) {
  const handler = pending.get(id);
  if (!handler) return;
  pending.delete(id);
  if (error) handler.reject(new Error(error));
  else handler.resolve(value);
}
function toast(text) {
  clearTimeout(alertTimer);
  $("#toast").textContent = text;
  alertTimer = setTimeout(() => ($("#toast").textContent = ""), 5200);
}
window.addEventListener("unhandledrejection", (e) => toast(e.reason.message));
const esc = (x) =>
  String(x ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
const ico = (s, n = 18) =>
  '<svg width="' +
  n +
  '" height="' +
  n +
  '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
  icons[s] +
  "</svg>";
const btn = (label, a, id = "", css = "quiet", disabled = false, tip = "") =>
  '<button type="button" class="' +
  css +
  '" data-do="' +
  a +
  '" data-id="' +
  esc(id) +
  '" ' +
  (disabled ? "disabled " : "") +
  (tip ? 'aria-label="' + esc(tip) + '" title="' + esc(tip) + '"' : "") +
  ">" +
  label +
  "</button>";
const iconBtn = (icon, action, id, tip, disabled = false) =>
  btn(ico(icon, 16), action, id, "square", disabled, tip);
const join = (a) => a.join(""),
  now = () => Date.now() / 1000,
  display = (s) =>
    [Math.floor(s / 3600), Math.floor((s % 3600) / 60), Math.floor(s % 60)]
      .map((n) => String(n).padStart(2, "0"))
      .join(":"),
  duration = (s) =>
    s < 60
      ? Math.floor(s) + " s"
      : s < 3600
        ? Math.floor(s / 60) + " min"
        : Math.floor(s / 3600) +
          " h " +
          String(Math.floor((s % 3600) / 60)).padStart(2, "0");
const human = (d) =>
    new Date(d + "T12:00").toLocaleDateString("fr", {
      day: "numeric",
      month: "short",
    }),
  add = (d, n) =>
    new Date(Date.parse(d + "T12:00:00Z") + n * 86400000)
      .toISOString()
      .slice(0, 10);
const remaining = () =>
  stage === 0
    ? minutes * 60
    : stage === 2
      ? S.session.left
      : Math.max(0, Math.ceil(S.session.until - now()));
const titles = [
    "Aujourd’hui",
    "Planification",
    "Focus",
    "Interruptions",
    "Statistiques",
    "Limites",
    "Réglages",
  ],
  symbols = [
    "CalendarDays",
    "CalendarRange",
    "Orbit",
    "Inbox",
    "ChartNoAxesCombined",
    "Hourglass",
    "Settings",
  ],
  labels = { done: "Terminé", partial: "En partie", retry: "À reprendre" };
function colors(t) {
  const light = t.mode ? t.mode === "light" : luminance(t.background || "#121212") > 0.4;
  // En sombre, Orbite porte sa signature commune avec Android ; en clair, le thème du bureau prime.
  if (!light)
    t = { background: "#101420", foreground: "#f4efe3", accent: "#ffbe62", red: "#f28b76", dark_background: "#0b0e18" };
  const bg = t.background || "#121212",
    fallback = light ? "#201f24" : "#f3f3f4",
    // Le texte du thème n'est retenu que s'il reste lisible (AA) sur le fond.
    ink =
      t.foreground && contrast(t.foreground, bg) >= 4.5 ? t.foreground : fallback,
    accent = t.accent || "#e68e0d";
  let hi = light ? darken(accent, 0.31) : accent;
  // Accent trop proche du fond : on le rapproche du texte jusqu'au seuil 3:1.
  for (let k = 0.15; contrast(hi, bg) < 3 && k <= 0.9; k += 0.15)
    hi = mix(accent, ink, k);
  palette = {
    bg,
    ink,
    hi,
    base: t.dark_background || mix(bg, black, 0.23),
    plate: mix(bg, ink, 0.05),
    raised: mix(bg, ink, 0.13),
    rail: mix(bg, ink, 0.12),
    line: mix(bg, ink, 0.118),
    dim: mix(bg, ink, 0.67),
    soft: mix(bg, hi, 0.13),
    on: contrast(hi, black) >= contrast(hi, white) ? black : white,
    warm: t.red || "#d65f5f",
    glow: light ? hi : "#4a66d0",
  };
  // Cinq teintes séparées aussi par la clarté, pour rester distinctes sans la couleur.
  tints = light
    ? [hi, palette.warm, t.green || "#3d7f68", mix(ink, hi, 0.45), palette.dim]
    : [hi, "#8fa8f5", "#f3e6c8", "#4fae9c", "#737a8e"];
  for (let [k, v] of Object.entries(palette))
    document.documentElement.style.setProperty("--" + k, v);
  document.documentElement.style.colorScheme = light ? "light" : "dark";
}
function tabs(list, chosen, action) {
  return (
    '<div class="tabs">' +
    join(list.map((x, i) => btn(esc(x), action, i, i === chosen ? "on" : ""))) +
    "</div>"
  );
}
const empty = (title, text, button = "") =>
  '<section class="empty"><h2>' +
  esc(title) +
  '</h2><p class="bodytext">' +
  esc(text) +
  "</p>" +
  button +
  "</section>";
const pair = (k, v) =>
  '<div class="pair bar"><span class="short">' +
  k +
  "</span><b>" +
  v +
  "</b></div>";
const section = (title, html, cta = "") =>
  '<section class="sheet"><div class="sheethead"><h2>' +
  title +
  "</h2>" +
  cta +
  "</div>" +
  html +
  "</section>";
const primary = () =>
  S.tasks.find((t) => t.id === selected && !t.done) ||
  S.tasks.find((t) => !t.done && t.day === S.today && t.priority) ||
  S.tasks.find((t) => !t.done && t.day === S.today);
const taskLabel = (t) =>
  '<div class="task"><span class="project">' +
  ico("BookOpen", 16) +
  esc(t.project || "Objectif") +
  '</span><h2 class="worktitle">' +
  esc(t.title) +
  "</h2><p>" +
  esc(t.goal) +
  "</p></div>";
const addTask = (d = S.today) =>
  btn(ico("Plus", 16) + "Nouvelle tâche", "newTask", d, "primary");
function taskRow(t, plan = false) {
  return (
    '<div class="entry">' +
    iconBtn(
      t.done ? "CircleCheck" : "CircleDot",
      "toggleTask",
      t.id,
      t.done ? "Rouvrir" : "Terminer",
    ) +
    '<div class="grow"><strong class="' +
    (t.done ? "struck" : "") +
    '">' +
    esc(t.title) +
    "</strong><small>" +
    esc(t.project || "Tâche") +
    " · " +
    duration(t.minutes * 60) +
    (t.priority ? " · Priorité" : "") +
    "</small></div>" +
    iconBtn("Pencil", "edit", t.id, "Modifier") +
    (plan ? iconBtn("Trash2", "removeTask", t.id, "Supprimer") : "") +
    (!t.done
      ? iconBtn(
          "Play",
          "select",
          t.id,
          live() ? "Session en cours" : "Préparer la session",
          live(),
        )
      : "") +
    "</div>"
  );
}
function quickPresets() {
  const list = S.presets || [];
  if (!list.length || stage !== 0) return "";
  return (
    '<div class="presets"><small class="group">Lancement rapide (1 clic)</small><div class="chips">' +
    join(
      list.map((p) =>
        btn(
          ico(p.mode === "blacklist" ? "LockKeyhole" : "Zap", 14) +
            "<span>" +
            esc(p.name) +
            " · " +
            p.minutes +
            " min</span>",
          "quickStart",
          p.id,
          "preset",
          live(),
        ),
      ),
    ) +
    "</div></div>"
  );
}
function today() {
  const tasks = S.tasks.filter((t) => t.day === S.today),
    t = primary(),
    sessions = S.history.filter((x) => localDate(x.ended) === S.today),
    done = tasks.filter((x) => x.done).length;
  let hero = t
    ? taskLabel(t) +
      '<div class="flex">' +
      btn(
        "Préparer la session " + ico("ArrowRight", 16),
        "select",
        t.id,
        "primary",
        live(),
        live() ? "Session en cours" : "",
      ) +
      btn("Modifier", "edit", t.id) +
      "</div>"
    : empty(
        tasks.length
          ? "Journée accomplie"
          : "Quel résultat compte aujourd’hui ?",
        tasks.length
          ? "Tous les objectifs du jour sont terminés."
          : "Choisir une tâche, estimer sa durée et garder seulement les ressources utiles.",
        addTask(),
      );
  return (
    '<section class="home"><div class="flow">' +
    hero +
    quickPresets() +
    '</div><div class="target">' +
    (tasks.length ? orbitArc(done / tasks.length) : "") +
    (tasks.length
      ? "<div><strong>" +
        done +
        " / " +
        tasks.length +
        "</strong><small>Objectifs atteints</small></div>"
      : "<div><strong>Aucun objectif</strong><small>La progression apparaîtra dès la première tâche planifiée.</small></div>") +
    '</div></section><div class="split">' +
    section(
      "Programme du jour",
      join(tasks.map((t) => taskRow(t))) ||
        '<p class="hint">Aucune tâche planifiée.</p>',
      btn("Semaine " + ico("ArrowUpRight", 14), "nav", 1, "link"),
    ) +
    section(
      "Bilan du jour",
      pair(
        "Temps prévu",
        duration(tasks.reduce((a, t) => a + t.minutes * 60, 0)),
      ) +
        pair(
          "En session, hors pauses",
          duration(sessions.reduce((a, x) => a + x.elapsed, 0)),
        ) +
        pair(
          "Temps actif",
          S.settings.tracking
            ? duration(total)
            : btn("Activer le suivi", "nav", 6, "link"),
        ) +
        pair(
          "À traiter",
          btn(
            S.notes.filter((x) => !x.done).length + " interruptions",
            "nav",
            3,
            "link",
          ),
        ),
    ) +
    "</div>"
  );
}
function orbitArc(progress) {
  let lines = "";
  for (let i = 0; i < 72; i++)
    lines +=
      '<path d="M120 7 V' +
      (i % 6 ? 13 : 18) +
      '" transform="rotate(' +
      5 * i +
      ' 120 120)" stroke="' +
      (i % 6 ? "var(--dim)" : "var(--hi)") +
      '" opacity="' +
      (i % 6 ? 0.55 : 1) +
      '"/>';
  return (
    '<svg viewBox="0 0 240 240" width="100%" height="100%">' +
    lines +
    '<circle cx="120" cy="120" r="91" fill="none" stroke="var(--rail)" stroke-width="8"/><circle cx="120" cy="120" r="91" fill="none" pathLength="1" stroke-dasharray="' +
    progress +
    ' 1" stroke="var(--hi)" stroke-linecap="round" stroke-width="8" transform="rotate(-90 120 120)"/></svg>'
  );
}
function localDate(ts) {
  let d = new Date(ts * 1000);
  return new Date(+d - d.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 10);
}
function plan() {
  const start = add(
    S.today,
    week * 7 - ((new Date(S.today + "T12:00").getDay() + 6) % 7),
  );
  const range = Array.from({ length: 7 }, (_, i) => add(start, i)),
    all = S.tasks.filter((t) => range.includes(t.day));
  return (
    '<div class="pair subhead"><div class="flex">' +
    iconBtn("ChevronLeft", "week", -1, "Semaine précédente") +
    "<b>" +
    human(start) +
    " au " +
    human(range[6]) +
    "</b>" +
    iconBtn("ChevronRight", "week", 1, "Semaine suivante") +
    "</div><small>" +
    all.filter((x) => x.done).length +
    " / " +
    all.length +
    " tâches · " +
    duration(all.reduce((a, t) => a + t.minutes * 60, 0)) +
    ' prévues</small></div><div class="sheet">' +
    join(
      range.map(
        (d) =>
          '<div class="day"><b class="' +
          (d === S.today ? "accent" : "") +
          '">' +
          new Date(d + "T12:00").toLocaleDateString("fr", {
            weekday: "long",
            day: "numeric",
          }) +
          '</b><div class="grow">' +
          (join(all.filter((t) => t.day === d).map((t) => taskRow(t, true))) ||
            "<small>Libre</small>") +
          "</div>" +
          iconBtn("Plus", "newTask", d, "Planifier") +
          "</div>",
      ),
    ) +
    "</div>"
  );
}
function focus() {
  const r = S.session,
    t = r || primary();
  if (!t)
    return (
      empty(
        "Une tâche à la fois",
        "Planifier une tâche ou lancer un profil rapide ci-dessous.",
        addTask(),
      ) + quickPresets()
    );
  const next =
    stage === 0
      ? durations() +
        btn(ico("Play", 16) + "Démarrer la session", "start", t.id, "primary")
      : stage === 4
        ? '<div class="banner">' + esc(r.reason) + "</div>"
        : '<div class="flex">' +
          btn(
            ico(stage === 2 ? "Play" : "Pause", 16) +
              (stage === 2 ? "Reprendre" : "Pause"),
            stage === 2 ? "resume" : "pause",
            "",
            "primary",
          ) +
          (r.stopAt
            ? btn("Continuer la session", "keepGoing")
            : btn("Terminer", "stop")) +
          "</div>" +
          (r.stopAt
            ? '<div class="banner">Arrêt dans <b id="stopclock">' +
              display(Math.max(0, r.stopAt - now())) +
              "</b>. Le blocage reste actif jusque-là.</div>"
            : "");
  const isBlack = t.mode === "blacklist";
  const shownList = isBlack ? t.blocked_sites || [] : t.resources || [];
  const picks = shownList.map(
    (x) =>
      '<div class="entry">' +
      ico(isSite(x) ? "Globe" : "Monitor", 17) +
      '<span class="grow">' +
      esc(x) +
      '</span><span class="accent">' +
      ico(isBlack ? "LockKeyhole" : "Check", 16) +
      "</span></div>",
  );
  let recent = S.log.find(
    (x) => x.at > (r?.started || Infinity) && now() - x.at < 60,
  );
  let info =
    stage === 4
      ? pair("Durée prévue", duration(minutes * 60)) +
        pair("Pauses", duration(r.paused)) +
        pair("Accès bloqués", r.attempts) +
        '<h2 class="smalltitle prompt">Résultat atteint ?</h2><div class="answer">' +
        join(Object.entries(labels).map(([k, v]) => btn(v, "review", k, ""))) +
        "</div>"
      : section(
          isBlack ? "Distractions bloquées" : "Accès autorisés",
          join(picks) ||
            (isBlack
              ? '<p class="hint">Aucune distraction listée.</p>'
              : '<p class="hint">Aucun accès. Session hors écran.</p>'),
          !r
            ? btn("Modifier " + ico("Pencil", 14), "edit", t.id, "link")
            : btn("Exception", "exception", "", "link"),
        ) +
        '<div class="excluded flex">' +
        ico("LockKeyhole", 16) +
        "<p>" +
        (isBlack
          ? "Mode focus souple : seules ces distractions sont bloquées" +
            ((t.exclude || []).length
              ? " (sauf " + esc(t.exclude.join(", ")) + ")"
              : "") +
            "."
          : "Tout le reste est bloqué, pauses comprises.") +
        "</p></div>" +
        (r
          ? '<div class="note">' +
            (recent
              ? '<div class="banner">' +
                esc(recent.name) +
                " · " +
                esc(recent.reason) +
                "</div>"
              : "") +
            noteForm() +
            "<small>" +
            r.attempts +
            " tentatives bloquées · " +
            r.extras.filter((x) => x.until > now()).length +
            " exceptions actives</small></div>"
          : '<p class="hint">' +
            (S.browsers.length
              ? "Extensions détectées · " + esc(S.browsers.join(", "))
              : "Sans extension connectée, le navigateur entier peut être écarté.") +
            "</p>");
  return (
    '<section class="focus"><div class="timer">' +
    dial() +
    next +
    '</div><div class="flow">' +
    taskLabel(t) +
    info +
    "</div></section>"
  );
}
function noteForm() {
  return (
    '<form data-form="note" class="noteline"><input name="text" aria-label="Idée" placeholder="Noter pour plus tard…" required maxlength="400" value="' +
    esc(draft) +
    '"><button aria-label="Ajouter">' +
    ico("Plus", 18) +
    "</button></form>"
  );
}
function inbox() {
  return (
    '<div class="split"><section><div class="note">' +
    noteForm() +
    '</div><div class="screen">' +
    section(
      "À reprendre",
      join(
        S.notes.map(
          (x) =>
            '<div class="entry">' +
            iconBtn(
              x.done ? "CircleCheck" : "CircleDot",
              "toggleNote",
              x.id,
              "Changer l’état",
            ) +
            '<span class="grow ' +
            (x.done ? "struck" : "") +
            '">' +
            esc(x.text) +
            "</span>" +
            iconBtn("CalendarDays", "schedule", x.id, "Planifier") +
            "</div>",
        ),
      ) || '<p class="hint">Aucune note.</p>',
    ) +
    "</div></section>" +
    section(
      "Accès bloqués",
      join(
        S.log.map(
          (x) =>
            '<div class="bar"><b>' +
            esc(x.name) +
            '</b><p class="short">' +
            esc(x.reason) +
            " · " +
            new Date(x.at * 1000).toLocaleString("fr") +
            "</p></div>",
        ),
      ) || '<p class="hint">Aucune interruption bloquée.</p>',
    ) +
    "</div>"
  );
}
function chart(kind, cls, extra = "") {
  return (
    '<div class="chart ' +
    cls +
    '" data-kind="' +
    kind +
    '"><canvas></canvas>' +
    extra +
    "<output></output></div>"
  );
}
function grouped() {
  let v = S.stats.rows.slice(0, 4).map((x) => ({ name: x.name, m: x.seconds }));
  if (S.stats.rows.length > 4)
    v.push({
      name: "Autres",
      m: S.stats.rows.slice(4).reduce((a, x) => a + x.seconds, 0),
    });
  return v;
}
// Icônes locales (thème système, cache des navigateurs) ; repli générique sinon.
const glyphs = new Map();
let glyphAsk = null;
function glyph(x) {
  const key = x.kind + ":" + x.name,
    src = glyphs.get(key);
  if (src === undefined && !capture) {
    glyphs.set(key, null);
    (glyphAsk ||= new Set()).add(key);
    queueMicrotask(fetchGlyphs);
  }
  return (
    '<span class="glyph">' +
    (src && /^data:image\/(png|svg\+xml|x-icon|webp|gif|jpeg);base64,[\w+/=]+$/.test(src)
      ? '<img src="' + src + '" alt="" width="20" height="20" decoding="async">'
      : ico(x.kind === "site" ? "Globe" : "Monitor", 18)) +
    "</span>"
  );
}
function fetchGlyphs() {
  if (!glyphAsk) return;
  const keys = [...glyphAsk];
  glyphAsk = null;
  api("icons", { items: keys.map((k) => [k.slice(0, k.indexOf(":")), k.slice(k.indexOf(":") + 1)]) })
    .then((found) => {
      let hit = false;
      for (const [k, v] of Object.entries(found || {}))
        if (v && glyphs.has(k)) {
          glyphs.set(k, v);
          hit = true;
        }
      if (hit) render();
    })
    .catch(() => {});
}
function rank(limit = Infinity) {
  let rows = S.stats.rows
    .map((x, i) => ({ ...x, i }))
    .filter(
      (x) =>
        limit < Infinity || !scope || x.kind === (scope === 1 ? "site" : "app"),
    );
  if (sort && limit === Infinity) rows.sort((a, b) => b.opens - a.opens);
  return (
    '<div class="apps">' +
    (join(
      rows
        .slice(0, limit)
        .map((x) =>
          btn(
            glyph(x) +
              "<span>" +
              esc(x.name) +
              "<small>" +
              x.opens +
              ' ouvertures</small></span><div class="track"><i style="width:' +
              (100 * x.seconds) / total +
              "%;background:" +
              tints[Math.min(4, x.i)] +
              '"></i></div><b>' +
              duration(x.seconds) +
              "</b>",
            "detail",
            x.i,
            "row",
          ),
        ),
    ) || '<p class="hint">Aucune donnée sur cette période.</p>') +
    "</div>"
  );
}
function stats() {
  let s = S.stats;
  let html =
    '<div class="pair subhead">' +
    tabs(["Activité", "Classement", "Sessions"], statView, "view") +
    '<div class="date">' +
    iconBtn("ChevronLeft", "offset", 1, "Précédent") +
    (days === 1 ? human(s.start) : human(s.start) + " au " + human(s.end)) +
    iconBtn("ChevronRight", "offset", -1, "Suivant", offset === 0) +
    "</div>" +
    tabs(["Jour", "7 j", "30 j"], [1, 7, 30].indexOf(days), "days") +
    "</div>";
  if (statView === 2) {
    let rows = S.history.filter(
      (r) => localDate(r.ended) >= s.start && localDate(r.ended) <= s.end,
    );
    return (
      html +
      section(
        "Sessions Focus",
        pair(
          "Durée hors pauses",
          duration(rows.reduce((a, r) => a + r.elapsed, 0)),
        ) +
          pair(
            "Résultats atteints",
            rows.filter((x) => x.result === "done").length +
              " / " +
              rows.length,
          ) +
          join(
            rows.map((r) =>
              btn(
                '<span class="grow">' +
                  esc(r.title) +
                  "<small>" +
                  human(localDate(r.ended)) +
                  " · " +
                  r.attempts +
                  " accès bloqués</small></span><b>" +
                  duration(r.elapsed) +
                  '</b><span class="short">' +
                  labels[r.result] +
                  "</span>",
                "recap",
                r.id,
                "entry wide",
              ),
            ),
          ),
      )
    );
  }
  if (!total)
    return (
      html +
      empty(
        "Aucune activité mesurée",
        S.settings.tracking
          ? "Seul le temps actif est compté. Les navigateurs ont besoin de leur extension pour distinguer les sites."
          : "Le suivi est désactivé. Les sessions restent disponibles.",
        btn("Réglages du suivi", "nav", 6),
      )
    );
  if (statView === 1)
    return (
      html +
      '<div class="sheet"><div class="pair bar">' +
      tabs(["Tout", "Sites", "Applications"], scope, "scope") +
      tabs(["Durée", "Ouvertures"], sort, "sort") +
      "</div>" +
      rank() +
      "</div>"
    );
  return (
    html +
    '<div class="split"><div class="panel"><h2>Temps actif</h2>' +
    chart(
      "ring",
      "ring",
      '<div class="center"><strong>' +
        duration(total) +
        "</strong><small>" +
        s.rows.reduce((a, x) => a + x.opens, 0) +
        " ouvertures</small></div>",
    ) +
    '</div><div class="panel"><div class="pair"><h2>Usages principaux</h2>' +
    btn("Tout voir", "view", 1, "link") +
    "</div>" +
    rank(5) +
    '</div></div><div class="panel lower"><h2>' +
    (days === 1 ? "Activité par heure" : "Activité par jour") +
    "</h2>" +
    chart("bars", "bars") +
    "</div>"
  );
}
// Limite quotidienne fixe, tenue par le garde : lecture seule, aucun réglage.
function dailyLimits() {
  const d = S.daily || {},
    title = "15 min par jour et par réseau";
  if (!d.nets?.length)
    return section(
      title,
      '<p class="hint">Limite quotidienne inactive : le garde de l’ordinateur ne répond pas.</p>',
    );
  const nets = join(
    d.nets.map((n) => {
      const done = (d.blocked || []).includes(n.id),
        used = done ? d.limit : Math.min(d.limit, Math.max(0, n.used)),
        left = Math.ceil((d.limit - used) / 60),
        text = done
          ? "Terminé · retour à minuit"
          : left + (left > 1 ? " min restantes" : " min restante");
      return (
        '<li class="net' +
        (done ? " done" : "") +
        '"><div class="netline"><span>' +
        esc(n.name) +
        "</span><small>" +
        (done ? ico("Ban", 13) : "") +
        esc(text) +
        '</small></div><div class="track" role="progressbar" aria-label="' +
        esc(n.name) +
        '" aria-valuemin="0" aria-valuemax="' +
        esc(d.limit) +
        '" aria-valuenow="' +
        esc(Math.floor(used)) +
        '" aria-valuetext="' +
        esc(text) +
        '"><i style="width:' +
        (100 * used) / d.limit +
        '%"></i></div></li>'
      );
    }),
  );
  return section(
    title,
    '<ul class="nets">' + nets + "</ul>" + unlockLine(d),
  );
}
function unlockLine(d) {
  if (d.open > 0)
    return (
      '<div class="unlock"><p>Limites levées jusqu’au ' +
      esc(
        new Date(d.open * 1000).toLocaleString("fr", {
          day: "numeric",
          month: "long",
          hour: "2-digit",
          minute: "2-digit",
        }),
      ) +
      ".</p></div>"
    );
  let text =
    "Déblocage : " + d.need + " saisies du mot de passe, espacées de 8 h.";
  if (d.codes > 0) {
    text += " Saisie " + d.codes + " sur " + d.need + " faite.";
    const next = moment(d.next),
      late = moment(d.late);
    text +=
      " Prochaine possible " +
      (d.next > now()
        ? (next.day ? next.day + " " : "") + "à " + next.time
        : "maintenant") +
      (d.late
        ? ", avant " + late.time + (late.day ? " (" + late.day + ")" : "")
        : "") +
      ".";
  }
  return (
    '<div class="unlock"><p>' +
    esc(text) +
    "</p>" +
    btn("Saisir le mot de passe", "unlockCode", "", "quiet", d.next > now()) +
    "</div>"
  );
}
// Heure et jour (vide pour aujourd’hui) d’un instant en secondes.
function moment(ts) {
  const date = new Date(ts * 1000),
    tomorrow = new Date();
  tomorrow.setDate(tomorrow.getDate() + 1);
  return {
    time: date.toLocaleTimeString("fr", {
      hour: "2-digit",
      minute: "2-digit",
    }),
    day:
      date.toDateString() === new Date().toDateString()
        ? ""
        : date.toDateString() === tomorrow.toDateString()
          ? "demain"
          : "le " +
            date.toLocaleDateString("fr", { day: "numeric", month: "short" }),
  };
}
function limits() {
  const hasSocial = S.limits.some(
    (x) =>
      x.kind === "hold" &&
      ["x.com", "youtube.com", "instagram.com", "tiktok.com"].includes(x.target) &&
      x.until > now(),
  );
  return (
    dailyLimits() +
    '<div class="subhead dayrules"><p class="short">Les limites quotidiennes repartent à zéro à minuit.</p><div class="flex">' +
    btn(
      ico("LockKeyhole", 16) +
        (hasSocial ? "Lever blocage social" : "Bloquer réseaux sociaux (1 h)"),
      "socialHold",
      hasSocial ? "off" : "60",
      hasSocial ? "quiet" : "primary",
    ) +
    btn(ico("Plus", 16) + "Ajouter une règle", "hold") +
    "</div></div>" +
    section(
      "Règles actives",
      join(
        S.limits.map(
          (x) =>
            '<div class="entry">' +
            ico("Hourglass") +
            '<div class="grow"><b>' +
            esc(x.target) +
            "</b><small>" +
            (x.until
              ? "Bloqué jusqu’au " +
                new Date(x.until * 1000).toLocaleString("fr")
              : x.value +
                (x.kind === "minutes" ? " min" : " ouvertures") +
                " par jour") +
            ((x.exclude || []).length
              ? " · sauf " + esc(x.exclude.join(", "))
              : "") +
            "</small></div>" +
            iconBtn("Trash2", "removeLimit", x.id, "Supprimer") +
            "</div>",
        ),
      ) || '<p class="hint">Aucune limite.</p>',
    ) +
    '<p class="hint">Le blocage immédiat et les limites priment sur les exceptions. Le suivi doit rester actif pour les quotas quotidiens.</p>'
  );
}
function settings() {
  const check = (k, title, info, off = false) =>
    '<label class="settings"><span><b>' +
    title +
    "</b><small>" +
    info +
    '</small></span><input type="checkbox" data-setting="' +
    k +
    '" ' +
    (S.settings[k] && !off ? "checked" : "") +
    (off ? " disabled" : "") +
    "></label>";
  return (
    '<div class="split"><div class="sheet">' +
    check(
      "tracking",
      "Suivre le temps actif",
      "Classes des applications et domaines, uniquement sur ce PC.",
    ) +
    check(
      "idle",
      "Exclure les périodes inactives",
      S.idleAvailable
        ? "Après deux minutes sans interaction."
        : "Capteur Wayland indisponible : réglage sans effet.",
      !S.idleAvailable,
    ) +
    check(
      "quiet",
      "Silence pendant le focus",
      "Mode Ne pas déranger global, appels compris.",
    ) +
    check(
      "workspace",
      "Bureau dédié",
      "Déplacer Orbite et les applications autorisées déjà ouvertes.",
    ) +
    check(
      "morning",
      "Rituel du matin",
      "Ouvrir Orbite une fois entre 5 h et 16 h si le service fonctionne.",
    ) +
    check(
      "friction",
      "Délai anti-rechute (10 s)",
      "Imposer 10 secondes de réflexion avant un arrêt anticipé ou une exception.",
    ) +
    "</div><div>" +
    section(
      "Navigateurs",
      '<p class="hint">' +
        esc(S.browsers.join(", ") || "Aucune extension connectée") +
        '</p><p class="hint">Charger le dossier chromium ou le manifeste firefox dans chaque profil.</p>' +
        btn("Afficher les extensions", "extensions", "", "link"),
    ) +
    '<div class="screen">' +
    section(
      "Assistant local",
      '<form data-form="model" class="field bar"><label>Modèle Ollama facultatif<input name="model" maxlength="100" placeholder="Règles locales" value="' +
        esc(S.settings.model) +
        '"></label><button class="quiet">Enregistrer</button></form><p class="hint">Consulté seulement sur « Suggérer » dans une tâche. Il reçoit le titre et un catalogue prédéfini, jamais les applications ouvertes.</p>',
    ) +
    '</div><div class="pair screen">' +
    btn("Commentaire", "feedback") +
    btn("Effacer les mesures", "clearUsage", "", "link") +
    "</div></div></div>"
  );
}

// ---- État et rendu ----
let lastSig = "",
  offline = false,
  pickedFor = "",
  answer = null,
  ed = null,
  readySent = false,
  resizeTimer;
const pages = [today, plan, focus, inbox, stats, limits, settings];
const live = () => stage === 1 || stage === 2;
const taskById = (id) => S.tasks.find((t) => t.id === id);
const isSite = (x) =>
  x.includes("://") ||
  (/\.[a-z]{2,}$/i.test(x) && !/^(org|com|io|dev|net|app)\./i.test(x));
const field = (label, control) =>
  '<label class="field">' + esc(label) + control + "</label>";
const err = () => '<p class="formerror" data-error role="alert"></p>';
const frozen = "Réglages figés pendant la session.";

function durations() {
  const list = [25, 50, 90, 120];
  if (!list.includes(minutes)) list.push(minutes);
  return (
    '<div class="tabs" role="group" aria-label="Durée de la session">' +
    join(
      list
        .sort((a, b) => a - b)
        .map((m) => btn(m + " min", "minutes", m, m === minutes ? "on" : "")),
    ) +
    "</div>"
  );
}
function derive() {
  const r = S.session;
  const was = stage;
  stage = !r ? 0 : r.status === "running" ? 1 : r.status === "paused" ? 2 : 4;
  if (stage === 4 && (was === 1 || was === 2) && !capture) {
    page = 2;
    if (D.open) D.close();
    try {
      window.focus();
    } catch (_) {}
    window.scrollTo(0, 0);
  }
  total = S.stats.rows.reduce((a, x) => a + x.seconds, 0);
  if (r) {
    minutes = r.minutes;
    elapsed = r.elapsed || 0;
  } else {
    const t = primary();
    if (t && pickedFor !== t.id) minutes = t.minutes;
  }
}
async function load(force = false) {
  const v = ++version,
    s = await api("state", { days, offset });
  if (v !== version) return;
  const sig = JSON.stringify(s),
    theme = JSON.stringify(s.theme || {});
  if (theme !== lastTheme) {
    lastTheme = theme;
    colors(s.theme || {});
    force = true;
  }
  if (offline) {
    offline = false;
    force = true;
  }
  if (!force && sig === lastSig) return;
  lastSig = sig;
  S = s;
  derive();
  render();
}
function fail(e) {
  if (!S) return paintFailure(e.message);
  if (!offline) {
    offline = true;
    render();
  }
}
function statusHtml() {
  if (offline)
    return '<div class="status warn"><span class="flex"><i></i><span class="label">Service injoignable</span></span></div>';
  const text =
    stage === 1
      ? 'Focus · <b id="clock">' + display(remaining()) + "</b>"
      : stage === 2
        ? "Session en pause"
        : stage === 4
          ? "Bilan à compléter"
          : S.settings.tracking
            ? "Suivi actif"
            : "Suivi désactivé";
  return (
    '<div class="status' +
    (stage || S.settings.tracking ? "" : " idle") +
    '"><button type="button" data-do="nav" data-id="' +
    (stage ? 2 : 6) +
    '"><i></i><span class="label">' +
    text +
    '</span></button><small class="label">Données conservées sur ce PC</small></div>'
  );
}
function shell() {
  const alerts = [
    S.warning,
    !S.guard &&
      "Blocage limité aux navigateurs reliés : le garde de l’ordinateur n’est pas installé ou ne répond pas.",
    !S.hypr && "Hyprland non détecté : suivi et blocage inactifs.",
  ].filter(Boolean);
  const tools =
    page === 0
      ? S.tasks.some((t) => t.day === S.today)
        ? addTask()
        : ""
      : page === 1
        ? (week ? btn("Cette semaine", "weekReset") : "") + addTask()
        : "";
  const nav = join(
    titles.map(
      (x, i) =>
        '<button type="button" class="nav' +
        (i === page ? " on" : "") +
        '" data-do="nav" data-id="' +
        i +
        '" title="' +
        esc(x) +
        '"' +
        (i === page ? ' aria-current="page"' : "") +
        ">" +
        ico(symbols[i]) +
        "<span>" +
        esc(x) +
        "</span></button>",
    ),
  );
  return (
    '<div class="shell A"><aside><div class="brand"><span class="mark">' +
    ico("Orbit", 24) +
    '</span><span class="label">Orbite</span></div><nav aria-label="Sections">' +
    nav +
    "</nav>" +
    statusHtml() +
    "</aside><article><header><h1>" +
    esc(titles[page]) +
    '</h1><div class="tools">' +
    tools +
    "</div></header>" +
    (alerts.length
      ? '<div class="alerts">' +
        join(
          alerts.map(
            (a) =>
              '<div class="banner warn">' +
              ico("CircleAlert", 16) +
              "<span>" +
              esc(a) +
              "</span></div>",
          ),
        ) +
        "</div>"
      : "") +
    pages[page]() +
    "</article></div>"
  );
}
function selectorOf(a) {
  if (!a || !root.contains(a)) return "";
  if (a.dataset.do)
    return (
      '[data-do="' +
      a.dataset.do +
      '"][data-id="' +
      CSS.escape(a.dataset.id || "") +
      '"]'
    );
  if (a.dataset.setting) return '[data-setting="' + a.dataset.setting + '"]';
  const f = a.name && a.closest("[data-form]");
  return f
    ? '[data-form="' + f.dataset.form + '"] [name="' + a.name + '"]'
    : "";
}
function render() {
  if (capture) return paintCapture();
  if (!S) return;
  const a = document.activeElement,
    sel = selectorOf(a),
    pos = a && a.selectionStart;
  const html = shell();
  if (html === lastHtml && root.firstChild) return;
  const fresh = !root.querySelector(".shell") || !lastHtml;
  lastHtml = html;
  if (fresh) root.innerHTML = html;
  else {
    const t = document.createElement("template");
    t.innerHTML = html;
    morph(root, t.content);
  }
  const el = sel && root.querySelector(sel);
  if (el && el !== document.activeElement) {
    el.focus({ preventScroll: true });
    if (typeof pos === "number")
      try {
        el.setSelectionRange(pos, pos);
      } catch (_) {}
  }
  guard();
  draw();
  if (location.hash === "#smoke" && !readySent && root.textContent.trim()) {
    readySent = true;
    api("ready");
  }
}
// Réconcilie le DOM existant avec le nouveau rendu : les nœuds identiques ne sont
// pas touchés, ce qui garde le focus, la saisie en cours et les canevas.
function morph(into, from) {
  const a = [...into.childNodes],
    b = [...from.childNodes];
  b.forEach((n, i) => {
    const o = a[i];
    if (!o) return into.appendChild(n);
    if (o.isEqualNode(n)) return;
    if (o.nodeType !== n.nodeType || o.nodeName !== n.nodeName || o.nodeType !== 1) {
      if (o.nodeType === 3 && n.nodeType === 3) o.nodeValue = n.nodeValue;
      else into.replaceChild(n, o);
      return;
    }
    for (const { name } of [...o.attributes])
      if (!n.hasAttribute(name)) o.removeAttribute(name);
    for (const { name, value } of [...n.attributes])
      if (o.getAttribute(name) !== value) {
        o.setAttribute(name, value);
        if (name === "value" && o !== document.activeElement) o.value = value;
        if (name === "checked") o.checked = true;
      }
    if (o.type === "checkbox" && !n.hasAttribute("checked")) o.checked = false;
    if (o.nodeName === "CANVAS") return;
    morph(o, n);
  });
  for (let i = a.length - 1; i >= b.length; i--) into.removeChild(a[i]);
}
function guard() {
  if (!live()) return;
  root
    .querySelectorAll(
      '[data-setting],[data-form="model"] input,[data-form="model"] button,[data-do="hold"],[data-do="socialHold"],[data-do="removeLimit"],[data-do="clearUsage"]',
    )
    .forEach((x) => {
      x.disabled = true;
      x.title = frozen;
    });
}
function draw() {
  if (!capture)
    root
      .querySelectorAll(".chart")
      .forEach((el) => plot(el, el.dataset.kind === "ring" ? grouped() : null));
}
function paintFailure(msg) {
  root.innerHTML =
    '<section class="empty failure"><span class="mark">' +
    ico("Orbit", 32) +
    '</span><h2>Service Orbite injoignable</h2><p class="bodytext">' +
    esc(msg) +
    '</p><p class="bodytext">Vérifier que le service Orbite fonctionne, puis réessayer.</p>' +
    btn("Réessayer", "retry", "", "primary") +
    "</section>";
}
function captureLine() {
  const r = S && S.session;
  return !r
    ? ""
    : r.status === "running"
      ? r.title + " · " + display(remaining())
      : r.status === "paused"
        ? r.title + " · en pause"
        : "Bilan à compléter";
}
function paintCapture() {
  if (!$("#capture")) {
    document.body.classList.add("capturemode");
    root.innerHTML =
      '<section id="capture" class="capture"><div class="pair"><span class="brand"><span class="mark">' +
      ico("Orbit", 20) +
      '</span>Capture rapide</span><small id="capline"></small></div><form data-form="capture"><input name="text" aria-label="Idée à noter" placeholder="Noter pour plus tard…" required maxlength="400" autocomplete="off"><button class="primary" aria-label="Enregistrer">' +
      ico("Plus", 18) +
      "</button></form><small>Entrée pour enregistrer · Échap pour fermer</small></section>";
    root.querySelector("input").focus();
  }
  $("#capline").textContent = captureLine();
}
function tick() {
  // Le délai avant la saisie suivante expire sans que l’état ne change.
  if (
    page === 5 &&
    S?.daily?.next <= now() &&
    root.querySelector('[data-do="unlockCode"]:disabled')
  )
    render();
  if (S?.session?.stopAt && stage !== 4) {
    const left = S.session.stopAt - now(),
      s = $("#stopclock");
    if (s) s.textContent = display(Math.max(0, left));
    if (left <= 0) load(true).catch(fail);
  }
  if (!S || stage !== 1) return;
  if (remaining() <= 0) load(true).catch(fail);
  if (capture) {
    const c = $("#capline");
    if (c) c.textContent = captureLine();
    return;
  }
  const d = root.querySelector(".dial");
  if (d && !dialUpdate(d)) d.outerHTML = dial();
  const c = $("#clock");
  if (c) c.textContent = display(remaining());
}

// ---- Dialogues ----
function openDialog(html, cls = "") {
  if (answer) {
    const a = answer;
    answer = null;
    a(false);
  }
  D.className = cls;
  D.innerHTML = html;
  if (!D.open) D.showModal();
  const f =
    D.querySelector("input:not([type=checkbox]),textarea,select") ||
    D.querySelector(".primary");
  if (f) f.focus();
}
function ask(title, text, label, css = "primary") {
  openDialog(
    '<div class="stack"><h2>' +
      esc(title) +
      '</h2><p class="bodytext">' +
      esc(text) +
      '</p><div class="flex end">' +
      btn("Annuler", "close") +
      btn(esc(label), "confirm", "", css) +
      "</div></div>",
  );
  return new Promise((r) => (answer = r));
}
function fillApps(id) {
  const cur = ed;
  api("apps")
    .then((list) => {
      if (id) {
        const dl = D.querySelector("#" + id);
        if (dl)
          for (const x of list) {
            const o = document.createElement("option");
            o.value = x;
            dl.append(o);
          }
      } else if (cur && cur === ed) {
        cur.apps = list;
        drawRes();
      }
    })
    .catch(() => {});
}
function taskEditor(t = {}, note = "") {
  ed = {
    id: t.id || "",
    note,
    sel: new Set(t.resources || []),
    opts: [...(t.resources || [])],
    apps: [],
    suggested: [],
    source: "",
  };
  const v = (k) => esc(t[k] ?? ""),
    model = S.settings.model;
  const scopeText = model
    ? "Sur demande uniquement. Le modèle local « " +
      model +
      " » reçoit le titre et un catalogue prédéfini ; les applications ouvertes restent traitées par les règles locales."
    : "Sur demande uniquement, par règles locales à partir du titre et des applications ouvertes.";
  openDialog(
    '<form data-form="task" class="stack"><h2>' +
      (t.id ? "Modifier la tâche" : "Nouvelle tâche") +
      "</h2>" +
      field(
        "Titre",
        '<input name="title" required maxlength="140" value="' +
          v("title") +
          '" placeholder="Ce qui doit avancer">',
      ) +
      field(
        "Résultat attendu",
        '<input name="goal" maxlength="300" value="' +
          v("goal") +
          '" placeholder="À quoi reconnaître que c’est fini">',
      ) +
      '<div class="grid2">' +
      field(
        "Projet",
        '<input name="project" maxlength="60" list="projects" value="' +
          v("project") +
          '">',
      ) +
      field(
        "Minutes",
        '<input type="number" name="minutes" min="1" max="480" step="1" required value="' +
          esc(t.minutes || 50) +
          '">',
      ) +
      field(
        "Jour",
        '<input type="date" name="day" required value="' +
          esc(t.day || S.today) +
          '">',
      ) +
      "</div>" +
      '<label class="settings"><span><b>Priorité du jour</b><small>Remplace la priorité actuelle de cette journée.</small></span><input type="checkbox" name="priority"' +
      (t.priority ? " checked" : "") +
      "></label>" +
      '<div class="sheethead"><h2 class="smalltitle">Accès autorisés pendant le focus</h2>' +
      btn(ico("Zap", 14) + "Suggérer", "suggest", "", "link") +
      '</div><p class="hint">' +
      esc(scopeText) +
      '</p><div id="reslist" class="list"></div>' +
      '<div class="addres"><input id="resinput" aria-label="Ajouter un accès" maxlength="1000" placeholder="Classe, domaine ou adresse précise"><button type="button" data-do="addRes">Ajouter</button></div>' +
      '<datalist id="projects">' +
      join(
        Object.keys(S.profiles || {}).map(
          (p) => '<option value="' + esc(p) + '">',
        ),
      ) +
      "</datalist>" +
      err() +
      '<div class="flex end">' +
      btn("Annuler", "close") +
      '<button class="primary">Enregistrer</button></div></form>',
    "bigmodal",
  );
  drawRes();
  fillApps();
}
function chip(x) {
  return (
    '<label class="chip"><input type="checkbox" data-res="' +
    esc(x) +
    '"' +
    (ed.sel.has(x) ? " checked" : "") +
    ">" +
    ico(isSite(x) ? "Globe" : "Monitor", 14) +
    "<span>" +
    esc(x) +
    "</span></label>"
  );
}
function drawRes() {
  const box = D.querySelector("#reslist");
  if (!box || !ed) return;
  const open = ed.apps.filter((x) => !ed.opts.includes(x));
  const source = ed.source
    ? '<div class="pair"><small>' +
      esc(ed.source) +
      "</small>" +
      (ed.suggested.length
        ? btn(
            ed.source === "Profil du projet"
              ? "Reprendre les accès du projet"
              : "Tout cocher",
            "pickAll",
            "",
            "link",
          )
        : "") +
      "</div>"
    : "";
  box.innerHTML =
    source +
    (ed.opts.length
      ? '<div class="chips">' + join(ed.opts.map(chip)) + "</div>"
      : '<p class="hint">Aucun accès : seule Orbite reste disponible pendant la session.</p>') +
    (open.length
      ? '<small class="group">Applications ouvertes</small><div class="chips">' +
        join(open.map(chip)) +
        "</div>"
      : "");
}
function addResource(x) {
  if (!ed.opts.includes(x)) ed.opts.push(x);
  ed.sel.add(x);
  drawRes();
}
async function suggest() {
  const f = D.querySelector('[data-form="task"]'),
    cur = ed,
    title = f.elements.title.value.trim();
  if (!title) {
    f.elements.title.focus();
    throw new Error("Saisir un titre avant de demander une suggestion.");
  }
  const b = D.querySelector('[data-do="suggest"]');
  b.disabled = true;
  b.textContent = "Recherche…";
  try {
    const r = await api("suggest", {
      title,
      project: f.elements.project.value.trim(),
    });
    if (cur !== ed) return;
    ed.source =
      r.source + (r.resources.length ? "" : " · aucune ressource reconnue");
    ed.suggested = r.resources;
    for (const x of r.resources) if (!ed.opts.includes(x)) ed.opts.push(x);
    drawRes();
  } finally {
    b.disabled = false;
    b.innerHTML = ico("Zap", 14) + "Suggérer";
  }
}
function armFriction(buttonSelector, finalLabel) {
  clearInterval(stopTimer);
  if (!S?.settings?.friction) return;
  const b = D.querySelector(buttonSelector);
  if (!b) return;
  let left = 10;
  b.disabled = true;
  b.textContent = finalLabel + " (" + left + " s)";
  stopTimer = setInterval(() => {
    if (!D.open) {
      clearInterval(stopTimer);
      return;
    }
    left -= 1;
    if (left <= 0) {
      clearInterval(stopTimer);
      b.disabled = false;
      b.textContent = finalLabel;
    } else {
      b.textContent = finalLabel + " (" + left + " s)";
    }
  }, 1000);
}
function stopEditor() {
  openDialog(
    '<form data-form="stop" class="stack"><h2>Demander l’arrêt ?</h2><p class="bodytext">Le blocage sera levé après 10 minutes d’attente. La demande peut être annulée à tout moment. Il reste ' +
      esc(duration(remaining())) +
      " de session.</p>" +
      field(
        "Raison",
        '<input name="reason" maxlength="140" value="Arrêt anticipé" required>',
      ) +
      err() +
      '<div class="flex end">' +
      btn("Continuer la session", "close") +
      '<button class="primary danger" data-friction>Demander l’arrêt</button></div></form>',
  );
  armFriction("[data-friction]", "Demander l’arrêt");
}
function exceptionEditor() {
  openDialog(
    '<form data-form="exception" class="stack"><h2>Exception limitée</h2><p class="bodytext">Un accès supplémentaire pour cette session seulement. Les blocages et limites quotidiennes restent prioritaires.</p>' +
      field(
        "Application ou domaine",
        '<input name="target" list="openapps" required maxlength="1000" placeholder="Classe, domaine ou adresse précise">',
      ) +
      field(
        "Justification",
        '<input name="reason" required maxlength="140" placeholder="Pourquoi cet accès est nécessaire">',
      ) +
      field(
        "Durée",
        '<select name="minutes">' +
          join(
            [5, 10, 15, 30].map(
              (m) =>
                '<option value="' +
                m +
                '"' +
                (m === 10 ? " selected" : "") +
                ">" +
                m +
                " min</option>",
            ),
          ) +
          "</select>",
      ) +
      '<datalist id="openapps"></datalist>' +
      err() +
      '<div class="flex end">' +
      btn("Annuler", "close") +
      '<button class="primary" data-friction>Autoriser</button></div></form>',
  );
  fillApps("openapps");
  armFriction("[data-friction]", "Autoriser");
}
const kinds = {
  hold: [
    "Bloquer maintenant",
    "Durée du blocage (min)",
    "Effet immédiat, prioritaire sur les exceptions de session.",
  ],
  minutes: [
    "Minutes par jour",
    "Minutes par jour",
    "Décompte remis à zéro à minuit, heure locale.",
  ],
  opens: [
    "Ouvertures par jour",
    "Ouvertures par jour",
    "Décompte remis à zéro à minuit, heure locale.",
  ],
};
function limitEditor(target = "") {
  const track = S.settings.tracking,
    names = [...new Set(S.stats.rows.map((x) => x.name))];
  const opts = join(
    Object.entries(kinds).map(
      ([k, [label]]) =>
        '<option value="' +
        k +
        '"' +
        (k !== "hold" && !track ? " disabled" : "") +
        ">" +
        label +
        (k !== "hold" && !track ? " (suivi requis)" : "") +
        "</option>",
    ),
  );
  openDialog(
    '<form data-form="limit" class="stack"><h2>Bloquer ou limiter</h2>' +
      field(
        "Application ou domaine",
        '<input name="target" list="targets" required maxlength="1000" value="' +
          esc(target) +
          '" placeholder="Classe ou domaine">',
      ) +
      '<div class="grid2 two">' +
      field("Règle", '<select name="kind">' + opts + "</select>") +
      '<label class="field"><span data-unit>' +
      kinds.hold[1] +
      '</span><input type="number" name="value" min="1" max="1440" step="1" value="60" required></label></div>' +
      field(
        "Sauf sous-domaines (facultatif)",
        '<input name="exclude" maxlength="300" placeholder="ex. studio.youtube.com, business.facebook.com">',
      ) +
      '<p class="hint" data-kindhint>' +
      kinds.hold[2] +
      '</p><datalist id="targets">' +
      join(names.map((n) => '<option value="' + esc(n) + '">')) +
      "</datalist>" +
      err() +
      '<div class="flex end">' +
      btn("Annuler", "close") +
      '<button class="primary">Appliquer</button></div></form>',
  );
  fillApps("targets");
}
function kindHint(form) {
  const k = kinds[form.elements.kind.value];
  form.querySelector("[data-unit]").textContent = k[1];
  form.querySelector("[data-kindhint]").textContent = k[2];
}
function feedbackEditor() {
  openDialog(
    '<form data-form="feedback" class="stack"><h2>Commentaire</h2>' +
      field(
        "Votre retour",
        '<textarea name="text" required maxlength="400" rows="4"></textarea>',
      ) +
      '<p class="hint">Enregistré localement dans feedback.txt sur ce PC. Orbite ne l’envoie pas.</p>' +
      err() +
      '<div class="flex end">' +
      btn("Annuler", "close") +
      '<button class="primary">Enregistrer</button></div></form>',
  );
}
function detailView(x) {
  if (!x) return;
  const src =
    x.kind === "site" ? Object.entries(x.sources || {}).filter(([k]) => k) : [];
  openDialog(
    '<div class="stack"><h2>' +
      esc(x.name) +
      "</h2><div>" +
      pair("Type", x.kind === "site" ? "Domaine" : "Application") +
      pair("Durée active", duration(x.seconds)) +
      pair("Ouvertures", x.opens) +
      join(src.map(([k, v]) => pair(esc(k), duration(v)))) +
      '</div><p class="hint">Fenêtre active uniquement, sans titres ni adresses.</p><div class="flex end">' +
      btn("Fermer", "close") +
      btn(
        ico("Hourglass", 16) + "Limiter",
        "limitFor",
        x.name,
        "primary",
        live(),
      ) +
      "</div></div>",
  );
}
function recapView(r) {
  if (!r) return;
  const t = taskById(r.task);
  openDialog(
    '<div class="stack"><h2>' +
      esc(r.title) +
      "</h2>" +
      (r.goal ? '<p class="bodytext">' + esc(r.goal) + "</p>" : "") +
      "<div>" +
      pair("Résultat déclaré", esc(labels[r.result] || "·")) +
      pair("Durée prévue", duration(r.minutes * 60)) +
      pair("En session, hors pauses", duration(r.elapsed)) +
      pair("Pauses", duration(r.paused)) +
      pair("Accès bloqués", r.attempts) +
      pair("Exceptions", r.extras.length) +
      pair("Fin", esc(r.reason)) +
      "</div>" +
      (r.resources.length
        ? '<div class="chips">' +
          join(
            r.resources.map(
              (x) =>
                '<span class="chip">' +
                ico(isSite(x) ? "Globe" : "Monitor", 14) +
                "<span>" +
                esc(x) +
                "</span></span>",
            ),
          ) +
          "</div>"
        : "") +
      '<div class="flex end">' +
      btn("Fermer", "close") +
      (t && !t.done
        ? btn("Reprendre la tâche", "prepare", t.id, "primary", live())
        : "") +
      "</div></div>",
  );
}
D.addEventListener("close", () => {
  clearInterval(stopTimer);
  if (answer) {
    const a = answer;
    answer = null;
    a(false);
  }
});

// ---- Actions ----
async function call(a, p = {}, msg = "") {
  await api(a, p);
  if (msg) toast(msg);
  await load(true);
}
function run(fn) {
  return Promise.resolve()
    .then(fn)
    .catch((e) => {
      const box = D.open && D.querySelector("[data-error]");
      if (box) box.textContent = e.message;
      else toast(e.message);
    });
}
const actions = {
  nav: (i) => {
    page = +i;
    if (D.open) D.close();
    if (page === 0 && (days !== 1 || offset !== 0)) {
      days = 1;
      offset = 0;
      window.scrollTo(0, 0);
      return load(true);
    }
    render();
    window.scrollTo(0, 0);
  },
  retry: () => load(true),
  newTask: (d) => taskEditor({ day: d || S.today }),
  edit: (id) => {
    const t = taskById(id);
    if (t) taskEditor(t);
  },
  toggleTask: (id) => call("toggleTask", { id }),
  removeTask: async (id) => {
    const t = taskById(id);
    if (
      t &&
      (await ask(
        "Supprimer la tâche ?",
        "« " + t.title + " » sera retirée du planning.",
        "Supprimer",
        "primary danger",
      ))
    )
      await call("removeTask", { id }, "Tâche supprimée.");
  },
  select: (id) => {
    const t = taskById(id);
    if (!t) return;
    if (live()) return toast("Terminer la session en cours avant d’en préparer une autre.");
    selected = id;
    pickedFor = "";
    minutes = t.minutes;
    page = 2;
    if (D.open) D.close();
    render();
    window.scrollTo(0, 0);
  },
  prepare: (id) => actions.select(id),
  week: (n) => {
    week += +n;
    render();
  },
  weekReset: () => {
    week = 0;
    render();
  },
  minutes: (m) => {
    minutes = +m;
    const t = primary();
    pickedFor = t ? t.id : "";
    render();
  },
  start: async (id) => {
    const t = taskById(id);
    if (!t) return;
    if (
      !t.resources.length &&
      !(await ask(
        "Démarrer sans accès ?",
        "Aucune ressource autorisée : tout sauf Orbite sera écarté pendant " +
          duration(minutes * 60) +
          ".",
        "Démarrer",
      ))
    )
      return;
    if (minutes !== t.minutes)
      await api("task", {
        id: t.id,
        title: t.title,
        goal: t.goal,
        project: t.project,
        minutes,
        resources: t.resources,
        day: t.day,
        priority: t.priority,
      });
    await api("start", { id });
    pickedFor = "";
    selected = "";
    page = 2;
    await load(true);
    toast(
      S.warning ||
        "Session démarrée. Orbite et la capture restent accessibles.",
    );
  },
  pause: () =>
    call("pause", {}, "Session en pause. Les règles restent appliquées."),
  resume: () => call("resume", {}, "Session reprise."),
  stop: () => stopEditor(),
  keepGoing: () => call("keepGoing", {}, "Arrêt annulé. La session continue."),
  review: (k) =>
    call(
      "review",
      { result: k },
      "Bilan enregistré : " + (labels[k] || "").toLowerCase() + ".",
    ),
  exception: () => exceptionEditor(),
  toggleNote: (id) => call("toggleNote", { id }),
  schedule: (id) => {
    const n = S.notes.find((x) => x.id === id);
    if (n)
      taskEditor(
        { title: n.text.slice(0, 140), day: add(S.today, 1), minutes: 30 },
        n.id,
      );
  },
  view: (i) => {
    statView = +i;
    render();
  },
  offset: (n) => {
    offset = Math.max(0, offset + +n);
    return load(true);
  },
  days: (i) => {
    days = [1, 7, 30][+i] || 1;
    offset = 0;
    return load(true);
  },
  scope: (i) => {
    scope = +i;
    render();
  },
  sort: (i) => {
    sort = +i;
    render();
  },
  detail: (i) => detailView(S.stats.rows[+i]),
  recap: (id) => recapView(S.history.find((x) => x.id === id)),
  quickStart: async (presetId) => {
    await api("quickStart", { presetId });
    pickedFor = "";
    selected = "";
    page = 2;
    await load(true);
    toast(S.warning || "Session démarrée.");
  },
  socialHold: async (arg) => {
    if (arg === "off") {
      await call("socialHold", { off: true }, "Blocage réseaux sociaux levé.");
    } else {
      await call(
        "socialHold",
        { minutes: parseInt(arg, 10) || 60 },
        "Réseaux sociaux bloqués pour 1 h (outils créateurs conservés).",
      );
    }
  },
  unlockCode: () =>
    call(
      "unlockCode",
      {},
      "Fenêtre du mot de passe ouverte. La saisie est comptée dès qu’elle est acceptée.",
    ),
  hold: () => limitEditor(""),
  limitFor: (name) => limitEditor(name),
  removeLimit: (id) => call("removeLimit", { id }, "Limite supprimée."),
  extensions: async () => {
    await api("extensions");
    toast(
      "Dossier ouvert : extensions chromium et firefox à charger dans chaque profil.",
    );
  },
  feedback: () => feedbackEditor(),
  clearUsage: async () => {
    if (
      await ask(
        "Effacer les mesures ?",
        "Les durées, ouvertures et le journal des accès bloqués seront supprimés de ce PC. Les tâches et sessions restent.",
        "Effacer",
        "primary danger",
      )
    )
      await call("clearUsage", {}, "Mesures effacées.");
  },
  close: () => D.close(),
  confirm: () => {
    const a = answer;
    answer = null;
    D.close();
    if (a) a(true);
  },
  suggest: () => suggest(),
  addRes: () => {
    const i = D.querySelector("#resinput");
    if (i && i.value.trim()) {
      addResource(i.value.trim());
      i.value = "";
      i.focus();
    }
  },
  pickAll: () => {
    ed.suggested.forEach((x) => ed.sel.add(x));
    drawRes();
  },
};
const forms = {
  note: async (d, f) => {
    await api("note", { text: d.text.trim() });
    draft = "";
    if (f) f.reset();
    toast("Idée notée pour plus tard.");
    await load(true);
  },
  capture: async (d, f) => {
    await api("note", { text: d.text.trim() });
    f.reset();
    toast("Idée enregistrée.");
    setTimeout(() => api("close"), 650);
  },
  model: async (d) => {
    const model = d.model.trim();
    await api("settings", { model });
    toast(
      model
        ? "Modèle enregistré, utilisé seulement sur « Suggérer »."
        : "Règles locales seules.",
    );
    await load(true);
  },
  task: async (d) => {
    const pending = D.querySelector("#resinput").value.trim(),
      cur = ed;
    if (pending) addResource(pending);
    const p = {
      title: d.title.trim(),
      goal: (d.goal || "").trim(),
      project: (d.project || "").trim(),
      minutes: parseInt(d.minutes, 10),
      day: d.day,
      priority: !!d.priority,
      resources: cur.opts.filter((x) => cur.sel.has(x)),
    };
    if (cur.id) p.id = cur.id;
    await api("task", p);
    const n = cur.note && S.notes.find((x) => x.id === cur.note);
    if (n && !n.done) await api("toggleNote", { id: n.id });
    D.close();
    toast(
      cur.id
        ? "Tâche mise à jour."
        : "Tâche planifiée le " + human(p.day) + ".",
    );
    await load(true);
  },
  stop: async (d) => {
    await api("stop", { reason: d.reason.trim() || "Arrêt anticipé" });
    D.close();
    toast("Arrêt demandé. Le blocage sera levé dans 10 min au plus.");
    await load(true);
  },
  exception: async (d) => {
    const m = parseInt(d.minutes, 10);
    await api("exception", {
      target: d.target.trim(),
      reason: d.reason.trim(),
      minutes: m,
    });
    D.close();
    toast("Exception accordée pour " + m + " min.");
    await load(true);
  },
  limit: async (d) => {
    const exclude = (d.exclude || "")
      .split(/[\s,;]+/)
      .map((x) => x.trim())
      .filter(Boolean);
    await api("limit", {
      target: d.target.trim(),
      kind: d.kind,
      value: parseInt(d.value, 10),
      exclude,
    });
    D.close();
    toast(
      d.kind === "hold"
        ? "Blocage appliqué."
        : "Limite quotidienne enregistrée.",
    );
    await load(true);
  },
  feedback: async (d) => {
    await api("feedback", { text: d.text.replace(/\s+/g, " ").trim() });
    D.close();
    toast("Merci. Commentaire enregistré sur ce PC.");
  },
};

// ---- Événements ----
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-do]");
  if (!b || b.disabled) return;
  const f = actions[b.dataset.do];
  if (f) {
    e.preventDefault();
    run(() => f(b.dataset.id, b));
  }
});
document.addEventListener("submit", (e) => {
  const f = e.target.closest("[data-form]");
  if (!f || !forms[f.dataset.form]) return;
  e.preventDefault();
  const b = f.querySelector("button:not([type=button])"),
    box = f.querySelector("[data-error]");
  if (box) box.textContent = "";
  if (b) b.disabled = true;
  run(() =>
    forms[f.dataset.form](Object.fromEntries(new FormData(f)), f),
  ).finally(() => {
    if (b) b.disabled = false;
  });
});
document.addEventListener("change", (e) => {
  const t = e.target;
  if (t.dataset.setting) {
    const k = t.dataset.setting,
      v = t.checked;
    run(() =>
      api("settings", { [k]: v }).then(
        () => load(true),
        (x) => {
          t.checked = !v;
          throw x;
        },
      ),
    );
  } else if (t.dataset.res !== undefined && ed) {
    const x = t.dataset.res,
      known = ed.opts.includes(x);
    if (t.checked) ed.sel.add(x);
    else ed.sel.delete(x);
    if (!known) {
      ed.opts.push(x);
      drawRes();
    }
  } else if (t.name === "kind" && t.form && t.form.dataset.form === "limit")
    kindHint(t.form);
});
document.addEventListener("input", (e) => {
  if (e.target.closest('[data-form="note"]')) draft = e.target.value;
});
document.addEventListener("keydown", (e) => {
  if (e.target.id === "resinput" && e.key === "Enter") {
    e.preventDefault();
    actions.addRes();
  } else if (capture && e.key === "Escape") {
    e.preventDefault();
    api("close");
  } else if (!capture && e.altKey && /^[1-7]$/.test(e.key) && !D.open) {
    e.preventDefault();
    actions.nav(+e.key - 1);
  }
});
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(draw, 120);
});
window.receive = receive;

function boot() {
  colors({});
  if (capture) {
    paintCapture();
    load(true).catch(() => {});
    setInterval(() => !document.hidden && load().catch(() => {}), 6000);
  } else {
    load(true).catch((e) => paintFailure(e.message));
    setInterval(() => !document.hidden && load().catch(fail), 4000);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) load().catch(fail);
    });
  }
  setInterval(tick, 1000);
}
boot();

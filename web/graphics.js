// Accepte #rgb, #rrggbb et rgb(); toute autre valeur retombe sur un gris neutre.
const rgb = (c) => {
    c = String(c || "").trim();
    let m = /^#([\da-f]{3}|[\da-f]{6})$/i.exec(c);
    if (m) {
      const h = m[1].length === 3 ? m[1].replace(/./g, "$&$&") : m[1];
      return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
    }
    m = /^rgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)/i.exec(c);
    return m ? m.slice(1, 4).map((x) => Math.min(255, +x)) : [128, 128, 128];
  },
  mix = (a, b, t) => {
    const x = rgb(a),
      y = rgb(b);
    return (
      "#" +
      x
        .map((v, i) =>
          Math.round(v * (1 - t) + y[i] * t)
            .toString(16)
            .padStart(2, "0"),
        )
        .join("")
    );
  },
  // Luminance relative WCAG, utilisée pour garantir un texte lisible sur l'accent.
  luminance = (c) =>
    rgb(c)
      .map((v) => ((v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
      .reduce((a, v, i) => a + v * [0.2126, 0.7152, 0.0722][i], 0),
  contrast = (a, b) => {
    const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p);
    return (x + 0.05) / (y + 0.05);
  },
  black = "#000000",
  white = "#ffffff",
  darken = (a, t) => mix(a, black, t),
  pale = (a, t) => mix(a, white, t);
function plot(el, v) {
  let c = el.querySelector("canvas"),
    ctx = c.getContext("2d"),
    W = el.clientWidth,
    H = el.clientHeight;
  if (!W || !H) return;
  let kind = el.dataset.kind;
  const sig = JSON.stringify([
    kind,
    W,
    H,
    palette.hi,
    palette.bg,
    kind === "ring" ? v : [days, S.stats.start, S.stats.series],
  ]);
  if (el.dataset.sig === sig && c.width === W * 2 && c.height === H * 2) return;
  el.dataset.sig = sig;
  c.width = W * 2;
  c.height = H * 2;
  ctx.scale(2, 2);
  let { hi, ink, dim, line, rail, plate } = palette,
    colors = tints,
    tau = 2 * Math.PI;
  const grad = (a, b, x, y, arr) => {
    let g = ctx.createLinearGradient(a, b, x, y);
    arr.forEach((s, i) => g.addColorStop(i / (arr.length - 1), s));
    return g;
  };
  function path(points, fill, stroke, width = 1) {
    ctx.beginPath();
    points.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
    if (fill) {
      ctx.closePath();
      ctx.fillStyle = fill;
      ctx.fill();
    }
    if (stroke) {
      ctx.strokeStyle = stroke;
      ctx.lineWidth = width;
      ctx.stroke();
    }
  }
  function label(s, x, y, col = dim, align = "center") {
    ctx.fillStyle = col;
    ctx.font = "500 11px Manrope, sans-serif";
    ctx.textAlign = align;
    ctx.fillText(s, x, y);
  }
  let o = el.querySelector("output");
  function handle(f) {
    el.onpointermove = (e) => {
      let r = c.getBoundingClientRect(),
        x = e.clientX - r.left,
        y = e.clientY - r.top;
      o.textContent = f(x, y) || "";
      o.style.left = Math.max(83, Math.min(W - 83, x)) + "px";
    };
    el.onpointerleave = () => (o.textContent = "");
  }
  if (kind === "ring") {
    const x = W / 2,
      y = H / 2,
      R = Math.min(W, H) / 2 - 2,
      w = Math.max(12, R * 0.13),
      r = R - 13 - w / 2,
      start = -tau / 4;
    const stroke = (a, b, rad, col, size, glow = 0) => {
      ctx.beginPath();
      ctx.arc(x, y, rad, a, b);
      ctx.strokeStyle = col;
      ctx.lineWidth = size;
      ctx.shadowColor = glow ? col : "transparent";
      ctx.shadowBlur = glow;
      ctx.stroke();
    };
    // Graduations fines, rappel du cadran Focus.
    for (let i = 0; i < 60; i++) {
      const a = (i * tau) / 60;
      path(
        [R - (i % 5 ? 3 : 7), R].map((q) => [x + Math.cos(a) * q, y + Math.sin(a) * q]),
        null,
        i % 5 ? rail : dim,
      );
    }
    stroke(0, tau, r, rail, w);
    stroke(0, tau, r - w / 2 - 6, line, 1);
    const gap = v.length > 1 ? 1.2 / r : 0;
    let ang = start;
    const parts = v.map((q, i) => {
      const a = ang;
      ang += (tau * q.m) / total;
      stroke(a + gap, Math.max(a + gap + 0.012, ang - gap), r, colors[i], w, 10);
      return { a, b: ang, q };
    });
    handle((u, h) => {
      const t = ((Math.atan2(h - y, u - x) - start + tau) % tau) + start,
        k = parts.find((p) => t >= p.a && t <= p.b),
        d = Math.hypot(u - x, h - y);
      return k && Math.abs(d - r) <= w ? k.q.name + " · " + duration(k.q.m) : "";
    });
    return;
  }
  let list = S.stats.series,
    max = Math.max(60, ...list),
    // Échelle ronde : trois paliers lisibles en secondes, minutes ou heures.
    step =
      [20, 60, 120, 300, 600, 900, 1200, 1800, 3600, 7200, 10800, 21600, 28800].find(
        (s) => s * 3 >= max,
      ) || max / 3,
    left = 48,
    base = H - 24,
    width = (W - left - 4) / list.length,
    bar = Math.max(2, Math.min(26, width * 0.64)),
    peak = list.indexOf(Math.max(...list));
  const rise = (v) => (v * (base - 20)) / (step * 3);
  let labels = list.map((n, i) =>
    days === 1 ? i + " h" : human(add(S.stats.start, i)),
  );
  for (let i = 0; i <= 3; i++) {
    const y = Math.round(base - rise(step * i)) + 0.5;
    path(
      [
        [left, y],
        [W - 4, y],
      ],
      null,
      i ? line : rail,
    );
    if (i) label(duration(step * i), left - 9, y + 4, dim, "right");
  }
  list.forEach((v, i) => {
    const x = left + i * width + (width - bar) / 2,
      y = base - (v ? Math.max(3, rise(v)) : 2),
      r = Math.min(7, bar / 2);
    ctx.beginPath();
    ctx.roundRect(x, y, bar, base - y, v ? [r, r, 2, 2] : 1);
    ctx.fillStyle = v
      ? grad(x, y, x, base, [i === peak ? mix(hi, ink, 0.45) : hi, mix(plate, hi, 0.38)])
      : rail;
    ctx.fill();
    // La valeur du pic s'écrit au-dessus de sa barre.
    if (v && i === peak)
      label(duration(v), Math.max(left + 22, Math.min(W - 26, x + bar / 2)), y - 7, ink);
    if (i % Math.ceil(56 / width) === 0)
      label(labels[i], left + (i + 0.5) * width, H - 5);
  });
  handle((x) => {
    let i = Math.max(0, Math.min(list.length - 1, Math.floor((x - left) / width)));
    return labels[i] + " · " + duration(list[i]);
  });
}
function dial() {
  let r =
      stage === 4
        ? Math.min(1, elapsed / (minutes * 60))
        : remaining() / (minutes * 60),
    col = palette.hi,
    uid = "dial",
    lines = "",
    a = r * 2 * Math.PI;
  for (let i = 0; i < 180; i++) {
    let thin = i % 15 !== 0,
      y1 = thin ? 24 : 14,
      y2 = thin ? 32 : 34;
    lines +=
      '<path class="tick" d="M200 ' +
      y1 +
      "V" +
      y2 +
      '" stroke="' +
      (i < r * 180 ? col : palette.dim) +
      '" opacity="' +
      (thin ? 0.49 : 0.98) +
      '" stroke-width="' +
      (thin ? 1 : 1.9) +
      '" transform="rotate(' +
      2 * i +
      ' 200 200)"/>';
  }
  let circle = (radius, fill, stroke, w) =>
    '<circle cx="200" cy="200" r="' +
    radius +
    '" fill="' +
    fill +
    '" stroke="' +
    stroke +
    '" stroke-width="' +
    w +
    '"/>';
  return (
    '<div class="dial"><svg class="face" viewBox="0 0 400 400" fill="none" aria-hidden="true"><defs><linearGradient id="' +
    uid +
    '" x1="0" y1="0" x2="0.75" y2="1"><stop stop-color="' +
    pale(col, 0.49) +
    '"/><stop offset=".55" stop-color="' +
    col +
    '"/><stop offset="1" stop-color="' +
    mix(col, "#e8722c", 0.5) +
    '"/></linearGradient><radialGradient id="f' +
    uid +
    '" cy=".2" r=".95"><stop stop-color="' +
    mix(palette.bg, palette.ink, 0.1) +
    '"/><stop offset=".55" stop-color="' +
    palette.bg +
    '"/><stop offset="1" stop-color="' +
    mix(palette.bg, col, 0.09) +
    '"/></radialGradient></defs>' +
    circle(196, "none", palette.line, 1) +
    lines +
    circle(150, "url(#f" + uid + ")", palette.rail, 9) +
    '<circle class="progress" cx="200" cy="200" r="150" pathLength="1" stroke-dasharray="' +
    r +
    ' 1" transform="rotate(-90 200 200)" stroke="url(#' +
    uid +
    ')" stroke-width="9" stroke-linecap="round"/>' +
    circle(134, "none", palette.line, 1) +
    '<circle class="bead" cx="' +
    (200 + 150 * Math.sin(a)) +
    '" cy="' +
    (200 - 150 * Math.cos(a)) +
    '" r="8" fill="' +
    palette.ink +
    '" stroke="' +
    col +
    '" stroke-width="4"/></svg><div class="dialbody"><span class="flex accent">' +
    ico(
      stage === 2
        ? "CirclePause"
        : stage === 4
          ? "CircleCheck"
          : stage
            ? "LockKeyhole"
            : "Timer",
      20,
    ) +
    '</span><div class="digits" data-time>' +
    display(stage === 4 ? elapsed : remaining()) +
    "</div><small>" +
    [
      "Durée de la session",
      "Temps restant",
      "En pause",
      "",
      "Temps de session",
    ][stage] +
    "</small></div></div>"
  );
}
// Mise à jour en place du cadran : seuls les traits qui changent d'état sont touchés.
function dialUpdate(el) {
  const r = remaining() / (minutes * 60),
    a = r * 2 * Math.PI,
    ticks = el.querySelectorAll(".tick");
  if (ticks.length !== 180) return false;
  ticks.forEach((t, i) => {
    const want = i < r * 180 ? palette.hi : palette.dim;
    if (t.getAttribute("stroke") !== want) t.setAttribute("stroke", want);
  });
  const p = el.querySelector(".progress"),
    b = el.querySelector(".bead"),
    d = el.querySelector("[data-time]");
  if (p) p.setAttribute("stroke-dasharray", r + " 1");
  if (b) {
    b.setAttribute("cx", 200 + 150 * Math.sin(a));
    b.setAttribute("cy", 200 - 150 * Math.cos(a));
  }
  if (d) d.textContent = display(remaining());
  return true;
}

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
  let { hi, ink, dim, line, bg, plate } = palette,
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
    let x = W / 2,
      y = H * 0.45,
      r = Math.min(W * 0.418, H * 0.542),
      s = 0.69,
      d = r * 0.182;
    function arc(a, b, rad, z = 0) {
      let p = [],
        n = Math.ceil(Math.abs(b - a) * 55);
      for (let i = 0; i <= n; i++) {
        let t = a + ((b - a) * i) / n;
        p.push([x + Math.cos(t) * rad, y + Math.sin(t) * rad * s + z]);
      }
      return p;
    }
    ctx.save();
    ctx.translate(x, y + d);
    ctx.scale(1, s);
    let shadow = ctx.createRadialGradient(0, 0, r * 0.4, 0, 0, r * 1.15);
    shadow.addColorStop(0, "#00000000");
    shadow.addColorStop(0.66, "#00000075");
    shadow.addColorStop(1, "#00000000");
    ctx.fillStyle = shadow;
    ctx.fillRect(-r * 1.2, -r * 1.2, r * 2.4, r * 2.4);
    ctx.restore();
    for (let i = 0; i < 120; i++)
      path(
        [
          ...arc(
            (i * tau) / 120,
            (i * tau) / 120 + 0.0001,
            r * 1.105,
            d * 0.42,
          ).slice(0, 1),
          ...arc(
            (i * tau) / 120,
            (i * tau) / 120 + 0.0001,
            r * (i % 5 ? 1.132 : 1.16),
            d * 0.42,
          ).slice(0, 1),
        ],
        null,
        i % 5 ? line : dim,
        1,
      );
    let start = -0.28,
      ang = start,
      ri = r * 0.63,
      parts = v.map((q, i) => {
        let a = ang;
        ang += (tau * q.m) / total;
        let col = colors[i];
        return {
          a: a + 0.016,
          b: ang - 0.016,
          col,
          q,
          outer: arc(a + 0.016, ang - 0.016, r, 0),
          inner: arc(ang - 0.016, a + 0.016, ri, 0),
          topGrad: grad(x - r, 0, x + r, 0, [
            pale(col, 0.44),
            col,
            pale(col, 0.14),
            col,
            pale(col, 0.32),
          ]),
          sideGrad: grad(x - r, 0, x + r, 0, [
            darken(col, 0.58),
            darken(col, 0.18),
            darken(col, 0.55),
            darken(col, 0.42),
            col,
            darken(col, 0.52),
          ]),
        };
      });
    const depth = Math.round(d);
    for (let z = depth; z >= 0; z--) {
      ctx.save();
      if (z) ctx.translate(0, z);
      for (let p of parts) {
        path(
          [...p.outer, ...p.inner],
          z === 0 ? p.topGrad : p.sideGrad,
          z === 0 ? pale(p.col, 0.52) : null,
          0.85,
        );
      }
      ctx.restore();
    }
    for (let { a, b, col } of parts) {
      for (let i = a + 0.014; i < b - 0.007; i += 0.017)
        path(
          [arc(i, i + 0.001, ri + 2)[0], arc(i, i + 0.001, r - 2)[0]],
          null,
          "#ffffff25",
          0.6,
        );
      path(arc(a, b, r - 2), null, "#ffffff52", 0.72);
    }
    handle((u, w) => {
      let dx = u - x,
        dy = (w - y) / s,
        t = ((Math.atan2(dy, dx) - start + tau) % tau) + start,
        k = parts.find((o) => t >= o.a && t <= o.b);
      return k && Math.hypot(dx, dy) > ri && Math.hypot(dx, dy) < r + d
        ? k.q.name + " · " + duration(k.q.m)
        : "";
    });
    return;
  }
  let list = S.stats.series,
    peak = Math.max(60, ...list),
    base = H - 28,
    width = (W - 12) / list.length;
  let labels = list.map((n, i) =>
    days === 1 ? i + " h" : human(add(S.stats.start, i)),
  );
  for (let i = 1; i <= 3; i++)
    path(
      [
        [4, (base * i) / 3],
        [W - 4, (base * i) / 3],
      ],
      null,
      line,
    );
  list.forEach((v, i) => {
    let x = 6 + i * width,
      y = base - (v * (base - 8)) / peak;
    if (v) {
      ctx.beginPath();
      ctx.roundRect(x + Math.min(2, width / 4), y, Math.max(1, width - 4), Math.max(2, base - y), [4, 4, 1, 1]);
      ctx.fillStyle = grad(x, y, x, base, [
        v === peak ? pale(hi, 0.4) : hi,
        mix(plate, hi, 0.5),
      ]);
      ctx.fill();
    }
    if (i % Math.ceil(56 / width) === 0) label(labels[i], x + width / 2, H - 5);
  });
  handle((x) => {
    let i = Math.max(0, Math.min(list.length - 1, Math.floor((x - 6) / width)));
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
    mix(col, palette.warm, 0.46) +
    '"/></linearGradient><radialGradient id="f' +
    uid +
    '"><stop offset=".55" stop-color="' +
    palette.bg +
    '"/><stop offset="1" stop-color="' +
    mix(palette.bg, col, 0.058) +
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

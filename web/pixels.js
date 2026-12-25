// Limpieza de las imagenes exportadas por Revit. Puro: d = RGBA.
const LIGHT = 100;               // un fondo mas oscuro no se toca

function mode(count) {
  let best = null, n = 0;
  for (const [k, v] of count) if (v > n) { best = k; n = v; }
  return best === null ? null : [best >> 16, (best >> 8) & 255, best & 255];
}

// Color de fondo: el mas comun del borde; si es oscuro (marco), el de dentro.
export function background(d, w, h) {
  const c = new Map();
  const add = (i) => { const k = (d[i] << 16) | (d[i + 1] << 8) | d[i + 2]; c.set(k, (c.get(k) || 0) + 1); };
  for (let x = 0; x < w; x++) { add(x * 4); add(((h - 1) * w + x) * 4); }
  for (let y = 0; y < h; y++) { add(y * w * 4); add((y * w + w - 1) * 4); }
  let b = mode(c);
  if (Math.min(...b) < LIGHT) {
    c.clear();
    const step = Math.max(1, Math.floor((w * h) / 50000));
    for (let i = 0; i < w * h; i += step) add(i * 4);
    b = mode(c);
  }
  return Math.min(...b) < LIGHT ? [255, 255, 255] : b;
}

// Fondo a blanco, en el sitio. Devuelve el recuadro con dibujo, o null.
// Solo se aclara el suavizado pegado al fondo: los sombreados no cambian.
export function clean(d, w, h) {
  const [r, g, b] = background(d, w, h), n = w * h;
  const bg = new Uint8Array(n);
  let x0 = w, y0 = h, x1 = -1, y1 = -1;
  for (let y = 0, i = 0; y < h; y++) for (let x = 0; x < w; x++, i++) {
    const p = i * 4;
    if (Math.abs(d[p] - r) < 3 && Math.abs(d[p + 1] - g) < 3 && Math.abs(d[p + 2] - b) < 3) bg[i] = 1;
    else {
      if (x < x0) x0 = x; if (x > x1) x1 = x;
      if (y < y0) y0 = y; if (y > y1) y1 = y;
    }
  }
  const white = r > 252 && g > 252 && b > 252;
  if (!white) for (let y = 0, i = 0; y < h; y++) for (let x = 0; x < w; x++, i++) {
    const p = i * 4;
    if (bg[i]) d[p] = d[p + 1] = d[p + 2] = 255;
    else if ((x > 0 && bg[i - 1]) || (x < w - 1 && bg[i + 1]) || (y > 0 && bg[i - w]) || (y < h - 1 && bg[i + w])) {
      d[p] = d[p] * 255 / r; d[p + 1] = d[p + 1] * 255 / g; d[p + 2] = d[p + 2] * 255 / b;
    }
  }
  return x1 < 0 ? null : { x: x0, y: y0, w: x1 - x0 + 1, h: y1 - y0 + 1 };
}

// Mitad de tamano, dando mas peso a lo oscuro: las lineas finas no se borran.
export function shrink(d, w, h) {
  const W = Math.ceil(w / 2), H = Math.ceil(h / 2), o = new Uint8ClampedArray(W * H * 4);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const xa = 2 * x, xb = Math.min(w - 1, xa + 1), ya = 2 * y * w, yb = Math.min(h - 1, 2 * y + 1) * w;
    const a = (ya + xa) * 4, b = (ya + xb) * 4, c = (yb + xa) * 4, e = (yb + xb) * 4, q = (y * W + x) * 4;
    for (let k = 0; k < 3; k++) {
      const s = d[a + k] + d[b + k] + d[c + k] + d[e + k];
      o[q + k] = s * 0.0875 + Math.min(d[a + k], d[b + k], d[c + k], d[e + k]) * 0.65;
    }
    o[q + 3] = 255;
  }
  return { d: o, w: W, h: H };
}

// Marco dibujado del membrete: distancia en px de cada lado al interior de la
// linea larga mas interior del 10 % exterior. null si falta algun lado.
export function findFrame(d, w, h) {
  const dark = (x, y) => { const p = (y * w + x) * 4; return d[p] + d[p + 1] + d[p + 2] < 420; };
  const scan = (size, len, at) => {
    let found = 0;
    for (let i = 0; i < size * 0.1; i++) {
      let n = 0;
      for (let j = 0; j < len; j++) if (at(i, j)) n++;
      if (n > len * 0.6) found = i + 1;
    }
    return found;
  };
  const f = {
    l: scan(w, h, (i, j) => dark(i, j)), t: scan(h, w, (i, j) => dark(j, i)),
    r: scan(w, h, (i, j) => dark(w - 1 - i, j)), b: scan(h, w, (i, j) => dark(j, h - 1 - i)),
  };
  return Math.min(f.l, f.t, f.r, f.b) > Math.max(w, h) * 0.003 ? f : null;
}

// Lineas rectas largas: [{dir: "h"|"v", at, a, b}] en px (at = eje de la linea).
// min = largo minimo; thick = grosor maximo (mas gordo es una mancha o logotipo).
export function findLines(d, w, h, min, thick) {
  const out = [];
  const scan = (dir, rows, len, idx) => {
    let open = [];                 // lineas que pueden seguir en la fila siguiente
    const close = (l) => { if (l.n <= thick) out.push({ dir, at: l.from + l.n / 2, a: l.a, b: l.b }); };
    for (let r = 0; r < rows; r++) {
      const next = [];
      const run = (a, b) => {
        if (b - a < min) return;
        const l = open.find((o) => !o.used && Math.min(o.b, b) - Math.max(o.a, a) > 0.7 * Math.max(o.b - o.a, b - a));
        if (l) { l.used = true; next.push({ from: l.from, n: l.n + 1, a: Math.min(a, l.a), b: Math.max(b, l.b) }); }
        else next.push({ from: r, n: 1, a, b });
      };
      let a = -1, last = -1;
      for (let i = 0; i < len; i++) {
        const p = idx(r, i) * 4;
        if (d[p] + d[p + 1] + d[p + 2] < 600) { if (a < 0) a = i; last = i; }
        else if (a >= 0 && i - last > 2) { run(a, last + 1); a = -1; }
      }
      if (a >= 0) run(a, last + 1);
      open.forEach((l) => { if (!l.used) close(l); });
      open = next;
    }
    open.forEach(close);
  };
  scan("h", h, w, (r, i) => r * w + i);
  scan("v", w, h, (r, i) => i * w + r);
  return out;
}

// Alineacion al arrastrar. Puro: rect = {x, y, w, h} en mm, Y hacia arriba.
const near = (d, best, tol) =>
  Math.abs(d) <= tol && (best === null || Math.abs(d) < Math.abs(best.d) - 1e-9);

// others: rects vecinos; bounds: {x0,y0,x1,y1}; gap: [gx, gy]; tol en mm
export function snap(r, others, bounds, gap, tol, pts = []) {
  const xs = [[r.x, bounds.x0], [r.x + r.w, bounds.x1]];
  const ys = [[r.y, bounds.y0], [r.y + r.h, bounds.y1]];
  for (const [x, y] of pts) { xs.push([r.x, x], [r.x + r.w, x]); ys.push([r.y, y], [r.y + r.h, y]); }
  for (const o of others) {
    xs.push([r.x, o.x], [r.x + r.w, o.x + o.w], [r.x + r.w / 2, o.x + o.w / 2],
      [r.x, o.x + o.w + gap[0]], [r.x + r.w, o.x - gap[0]]);
    ys.push([r.y, o.y], [r.y + r.h, o.y + o.h], [r.y + r.h / 2, o.y + o.h / 2],
      [r.y, o.y + o.h + gap[1]], [r.y + r.h, o.y - gap[1]]);
  }
  const pick = (list) => {
    let best = null;
    for (const [mine, target] of list) {
      const d = target - mine;
      if (near(d, best, tol)) best = { d, at: target };
    }
    return best;
  };
  const bx = pick(xs), by = pick(ys);
  return {
    x: r.x + (bx ? bx.d : 0), y: r.y + (by ? by.d : 0),
    gx: bx ? bx.at : null, gy: by ? by.at : null,
  };
}

export const hits = (a, b, e = 0.05) =>
  a.x < b.x + b.w - e && b.x < a.x + a.w - e && a.y < b.y + b.h - e && b.y < a.y + a.h - e;

export const outside = (r, b, e = 0.05) =>
  r.x < b.x0 - e || r.y < b.y0 - e || r.x + r.w > b.x1 + e || r.y + r.h > b.y1 + e;

// Rectangulo dentro del contorno. Misma regla que inside() de lzs_layout.py.
export function inside(r, pts, e = 0.05) {
  const x0 = r.x + e, y0 = r.y + e, x1 = r.x + r.w - e, y1 = r.y + r.h - e;
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
  let odd = false;
  for (let i = 0; i < pts.length; i++) {
    const [ax, ay] = pts[i], [bx, by] = pts[(i + pts.length - 1) % pts.length];
    if ((ay > cy) !== (by > cy) && cx < ax + (bx - ax) * (cy - ay) / (by - ay)) odd = !odd;
    let t0 = 0, t1 = 1;
    for (const [p, q] of [[ax - bx, ax - x0], [bx - ax, x1 - ax], [ay - by, ay - y0], [by - ay, y1 - ay]]) {
      if (p === 0) { if (q <= 0) t1 = -1; }
      else if (p < 0) t0 = Math.max(t0, q / p);
      else t1 = Math.min(t1, q / p);
    }
    if (t0 < t1) return false;
  }
  return odd;
}

// Punto del contorno: se alinea con los demas puntos y con las lineas del
// membrete (refs) que pasan cerca. Una linea casi igual a un punto no cuenta:
// dejaria el lado ligeramente torcido.
export function snapPoint(p, others, tol, refs = [], reach = 10) {
  const axis = (i) => {
    const pts = others.map((o) => o[i]);
    const lines = refs.filter((l) => l.dir === (i ? "h" : "v") && p[1 - i] > l.a - reach && p[1 - i] < l.b + reach &&
      !pts.some((t) => Math.abs(t - l.at) < 1.5)).map((l) => l.at);
    return [...pts, ...lines].reduce((b, t) =>
      (Math.abs(t - p[i]) <= tol && (b === null || Math.abs(t - p[i]) < Math.abs(b - p[i])) ? t : b), null);
  };
  const x = axis(0), y = axis(1);
  return { p: [x ?? p[0], y ?? p[1]], gx: x, gy: y };
}

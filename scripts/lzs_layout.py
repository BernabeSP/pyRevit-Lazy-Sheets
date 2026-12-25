# -*- coding: utf-8 -*-
"""Lazy Sheets: estado y distribucion de los planos. Python puro, sin Revit.

Unidades: mm de papel. Origen: esquina inferior izquierda del membrete, Y arriba.
Cada elemento ocupa un rectangulo (vista + titulo) dado por su esquina
inferior izquierda.
"""
import re

EPS = 0.05          # mm: tocarse no es solaparse
MAX_UNDO = 60
SLACK = 15.0        # mm que se puede pisar una linea antes de cambiar de plano
DROP = 15.0         # mm que puede bajar un elemento dentro de su fila


def overlaps(a, b, gx=0.0, gy=0.0):
    """True si dos rectangulos (x, y, w, h) quedan a menos de gx / gy."""
    return (a[0] < b[0] + b[2] + gx - EPS and b[0] < a[0] + a[2] + gx - EPS and
            a[1] < b[1] + b[3] + gy - EPS and b[1] < a[1] + a[3] + gy - EPS)


def inside(r, pts):
    """True si el rectangulo cabe en el poligono (tocar el borde vale).

    Ningun lado puede atravesar su interior y su centro ha de estar dentro."""
    x0, y0 = r[0] + EPS, r[1] + EPS
    x1, y1 = r[0] + r[2] - EPS, r[1] + r[3] - EPS
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    odd = False
    for i, (ax, ay) in enumerate(pts):
        bx, by = pts[i - 1]
        if (ay > cy) != (by > cy) and \
                cx < ax + (bx - ax) * (cy - ay) / float(by - ay):
            odd = not odd
        t0, t1 = 0.0, 1.0               # recorte del lado (Liang-Barsky)
        for p, q in ((ax - bx, ax - x0), (bx - ax, x1 - ax),
                     (ay - by, ay - y0), (by - ay, y1 - ay)):
            if p == 0:
                if q <= 0:
                    t1 = -1.0
            elif p < 0:
                t0 = max(t0, q / float(p))
            else:
                t1 = min(t1, q / float(p))
        if t0 < t1:
            return False
    return odd


def footprint(box, label, gap):
    """Tamaño que ocupa una vista con su titulo a gap por debajo.

    box, label = (x, y, w, h); gap negativo mete el titulo en la vista.
    Devuelve ((w, h), box, label) con el origen en la esquina inferior izq."""
    bx, by, bw, bh = box
    x0, y0, x1, y1 = bx, by, bx + bw, by + bh
    if label:
        lx, lw, lh = label[0], label[2], label[3]
        ly = by - gap - lh
        x0, y0 = min(x0, lx), min(y0, ly)
        x1, y1 = max(x1, lx + lw), max(y1, ly + lh)
        label = [lx - x0, ly - y0, lw, lh]
    return (x1 - x0, y1 - y0), [bx - x0, by - y0, bw, bh], label


def valid_outline(pts):
    """Contorno con superficie y sin lados que se crucen."""
    n = len(pts)
    if n < 3:
        return False
    area = sum(pts[i - 1][0] * pts[i][1] - pts[i][0] * pts[i - 1][1]
               for i in range(n)) / 2.0
    if abs(area) < 100:
        return False

    def side(a, b, c):
        return ((b[0] - a[0]) * (c[1] - a[1]) -
                (b[1] - a[1]) * (c[0] - a[0]))

    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        for j in range(i + 2, n):
            if (j + 1) % n == i:
                continue
            c, d = pts[j], pts[(j + 1) % n]
            if (side(a, b, c) * side(a, b, d) < 0 and
                    side(c, d, a) * side(c, d, b) < 0):
                return False
    return True


def find_spot(w, h, bounds, rects, lines, gx, gy, pts=()):
    """Hueco mas alto y, a igual altura, mas a la izquierda. None si no hay.

    bounds = (x0, y0, x1, y1). El mejor hueco siempre toca por arriba y por
    la izquierda un borde, otro elemento o una linea: basta probar esos.
    lines = [(x, y, w, h)] con w o h = 0: ningun elemento las cruza.
    pts = contorno a medida, o vacio."""
    xs, tops = edges(w, bounds, rects, lines, gx, gy, pts)
    return first_free(w, h, xs, tops, bounds, rects, lines, gx, gy, pts)


def edges(w, bounds, rects, lines, gx, gy, pts):
    """Posiciones X y bordes superiores que merece la pena probar."""
    x0, _, x1, y1 = bounds
    xs, tops = set([x0]), set([y1])
    for r in rects:
        xs.add(r[0] + r[2] + gx)
        tops.add(r[1] - gy)
    for z in lines:
        xs.add(z[0] + z[2])
        tops.add(z[1])
    for p in pts:
        xs.add(p[0])
        tops.add(p[1])
    return [x for x in xs if x0 - EPS <= x and x + w <= x1 + EPS], tops


def first_free(w, h, xs, tops, bounds, rects, lines, gx, gy, pts):
    """Primera posicion libre: de arriba a abajo y de izquierda a derecha."""
    x0, y0, x1, y1 = bounds
    xs = sorted(xs)
    for top in sorted(tops, reverse=True):
        y = top - h
        if top > y1 + EPS or y < y0 - EPS:
            continue
        for x in xs:
            c = (x, y, w, h)
            if x < x0 - EPS or x + w > x1 + EPS:
                continue
            if any(overlaps(c, r, gx, gy) for r in rects):
                continue
            if any(overlaps(c, z) for z in lines):
                continue
            if pts and not inside(c, pts):
                continue
            return x, y
    return None


def step(c, z):
    """mm que c se monta en la linea z, por su lado corto. 0 = no la pisa."""
    if not overlaps(c, z):
        return 0.0
    i = 0 if z[2] == 0 else 1
    return min(z[i] - c[i], c[i] + c[i + 2] - z[i])


def slack_spot(w, h, bounds, rects, lines, gx, gy, pts):
    """Hueco que pisa lo menos posible una linea, hasta SLACK. O None."""
    x0, y0, x1, y1 = bounds
    xs, tops = edges(w, bounds, rects, lines, gx, gy, pts)
    corners = [(x0, y0), (x1, y1)] + list(pts)
    xs = set(xs) | set(p[0] - w for p in corners)       # pegado a la derecha
    tops = set(tops) | set(p[1] + h for p in corners)   # o abajo
    best = None
    for top in tops:
        for x in xs:
            c = (x, top - h, w, h)
            over = max([step(c, z) for z in lines] or [0.0])
            if over > SLACK:
                continue
            rank = (round(over, 3), -top, x)
            if best is not None and rank >= best:
                continue
            if first_free(w, h, [x], [top], bounds, rects, [], gx, gy, pts):
                best = rank
    return None if best is None else (best[2], -best[1] - h)


def row_spot(w, h, bounds, rects, lines, gx, gy, pts, row):
    """Siguiente posicion leyendo por filas, de izquierda a derecha.

    1) a la derecha, alineado arriba con la fila; 2) debajo del anterior, sin
    pasar del alto de la fila (tablas apiladas), y antes que 1 si este obliga a
    pasar al otro lado de una linea divisoria; 3) fila nueva, bajo toda la
    anterior. row = fila en curso o None. Devuelve ((x, y), fila) o None."""
    xs, tops = edges(w, bounds, rects, lines, gx, gy, pts)
    args = (bounds, rects, lines, gx, gy, pts)
    limit = bounds[3]
    if row:
        at = row["right"] + gx
        spot = first_free(w, h, [at] + [x for x in xs if x > at],
                          [row["top"]] + [t for t in tops if
                                          row["top"] - DROP <= t < row["top"]],
                          *args)
        past = spot and any(        # al otro lado de una linea vertical
            z[2] == 0 and row["col_x"] < z[0] - EPS and
            z[0] < spot[0] + EPS and z[1] < row["top"] - EPS and
            z[1] + z[3] > row["bottom"] + EPS for z in lines)
        if spot is None or past:
            under = row["col_y"] - gy
            if under - h >= row["bottom"] - EPS:
                spot = first_free(w, h, [row["col_x"]], [under],
                                  *args) or spot
        if spot is not None:
            return spot, join_row(row, spot + (w, h))
        limit = row["bottom"] - gy
    spot = first_free(w, h, xs, [limit] + [t for t in tops if t < limit],
                      *args)
    return None if spot is None else (spot, join_row(None, spot + (w, h)))


def join_row(row, r):
    """Fila en curso tras colocar r = (x, y, w, h)."""
    new = dict(top=r[1] + r[3], bottom=r[1], right=r[0] + r[2],
               col_x=r[0], col_y=r[1])
    if row:
        new["top"] = row["top"]
        new["bottom"] = min(row["bottom"], new["bottom"])
        new["right"] = max(row["right"], new["right"])
    return new


def same_row(row, r):
    """True si r esta, en mas de la mitad de su alto, a la altura de row."""
    return (min(row["top"], r[1] + r[3]) - max(row["bottom"], r[1]) >
            r[3] / 2.0)


def next_number(text):
    """'E099' -> 'E100'. Sin cifras al final: agrega '-1'."""
    m = re.match(r"^(.*?)(\d+)$", text)
    if not m:
        return text + "-1"
    return m.group(1) + str(int(m.group(2)) + 1).zfill(len(m.group(2)))


class Model(object):
    """Orden, posiciones, candados, lineas divisorias y deshacer."""

    def __init__(self):
        self.frame = None               # (ancho, alto) del membrete
        self.margins = dict(l=15.0, t=15.0, r=15.0, b=15.0)
        self.gap = (5.0, 20.0)
        self.mode = "order"             # order | single
        self.sizes = {}                 # key -> (w, h) con titulo
        self.order = []
        self.placed = {}                # key -> {s, x, y, lock, out}
        self.nofit = []
        self.group = {}                 # key -> leyenda: una vez por plano
        self.lines = []                 # divisorias [[x, y, w, h]], w o h = 0
        self.contour = None             # [(x, y)] a medida; None = margenes
        self.meta = []                  # por plano: {num, name} (None = auto)
        self._undo = []
        self._redo = []

    # --- consultas -----------------------------------------------------------
    def bounds(self):
        """Area util, o la caja del contorno: (x0, y0, x1, y1)."""
        if self.contour:
            xs = [p[0] for p in self.contour]
            ys = [p[1] for p in self.contour]
            return (min(xs), min(ys), max(xs), max(ys))
        w, h = self.frame
        m = self.margins
        return (float(m["l"]), float(m["b"]), w - m["r"], h - m["t"])

    def outline(self):
        """Puntos del area util."""
        if self.contour:
            return [list(p) for p in self.contour]
        x0, y0, x1, y1 = self.bounds()
        return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]

    def count(self):
        """Numero de planos."""
        return max([p["s"] for p in self.placed.values()] or [-1]) + 1

    def rect(self, key):
        """Rectangulo colocado."""
        p, s = self.placed[key], self.sizes[key]
        return (p["x"], p["y"], s[0], s[1])

    def on_sheet(self, sheet, skip=None):
        """Claves de un plano, en el orden de la lista."""
        return [k for k in self.order if k != skip and k in self.placed and
                self.placed[k]["s"] == sheet]

    def errors(self):
        """{key: motivo} de lo que no se puede crear asi."""
        out = {}
        if self.frame is None:
            return out
        x0, y0, x1, y1 = self.bounds()
        for s in range(self.count()):
            keys = self.on_sheet(s)
            for i, k in enumerate(keys):
                r = self.rect(k)
                if (r[0] < x0 - EPS or r[1] < y0 - EPS or
                        r[0] + r[2] > x1 + EPS or r[1] + r[3] > y1 + EPS or
                        (self.contour and not inside(r, self.contour))):
                    out[k] = u"fuera del área útil"
                elif self._repeated(k, s):
                    out[k] = u"esa leyenda ya está en este plano"
                for j in keys[i + 1:]:
                    if overlaps(r, self.rect(j)):
                        out.setdefault(k, u"se solapa con otro elemento")
                        out.setdefault(j, u"se solapa con otro elemento")
        return out

    def numbers(self, first, used):
        """Numero de cada plano: el escrito o el siguiente libre."""
        fixed = set(m["num"] for m in self.meta if m["num"])
        used = set(used)
        out, cur = [], first
        for i in range(self.count()):
            num = self.meta[i]["num"]
            if not num:
                while cur in used or cur in fixed:
                    cur = next_number(cur)
                num = cur
                used.add(num)
            out.append(num)
        return out

    # --- deshacer --------------------------------------------------------------
    def _snap(self):
        return (list(self.order),
                dict((k, dict(p)) for k, p in self.placed.items()),
                list(self.nofit), [list(z) for z in self.lines],
                [dict(m) for m in self.meta], self.contour)

    def _load(self, s):
        (self.order, self.placed, self.nofit, self.lines, self.meta,
         self.contour) = s

    def mark(self):
        """Guarda el estado antes de un cambio de la usuaria."""
        self._undo.append(self._snap())
        del self._undo[:-MAX_UNDO]
        self._redo = []

    def can_undo(self):
        """Hay algo que deshacer."""
        return bool(self._undo)

    def can_redo(self):
        """Hay algo que rehacer."""
        return bool(self._redo)

    def undo(self):
        """Vuelve al estado anterior."""
        if self._undo:
            self._redo.append(self._snap())
            self._load(self._undo.pop())

    def redo(self):
        """Repite lo deshecho."""
        if self._redo:
            self._undo.append(self._snap())
            self._load(self._redo.pop())

    def clear_history(self):
        """Olvida el historial (los elementos o el membrete cambiaron)."""
        self._undo, self._redo = [], []

    # --- cambios -----------------------------------------------------------------
    def move(self, key, x, y):
        """Posicion a mano: queda con candado."""
        self.mark()
        p = self.placed[key]
        p["x"], p["y"], p["lock"] = float(x), float(y), True

    def send(self, key, sheet):
        """Pasa a otro plano (-1 = nuevo), al primer hueco libre.

        Sin hueco se deja arriba a la izquierda, en rojo, a la vista."""
        self.mark()
        self._put(key, sheet)

    def repeat(self, key, copies, same=False):
        """Copia una leyenda en otros planos: copies = [(clave nueva, plano)].

        same = en la misma ubicacion, aunque choque (se ve en rojo); si no,
        en el primer hueco libre de cada plano."""
        self.mark()
        if same:                        # que siga coincidiendo con las copias
            self.placed[key]["lock"] = True
        for new, sheet in copies:
            self.sizes[new] = self.sizes[key]
            self.group[new] = self.group[key]
            self.order.append(new)
            if same:
                self.placed[new] = dict(self.placed[key], s=sheet, lock=True,
                                        out=False)
            else:
                self._put(new, sheet)

    def _put(self, key, sheet):
        if sheet < 0 or sheet > self.count():
            sheet = self.count()
        spot = self._spot(key, sheet) or self._slack(key, sheet)
        if spot is None:
            b = self.bounds()
            spot = (b[0], b[3] - self.sizes[key][1])
        if key in self.nofit:
            self.nofit.remove(key)
        self.placed[key] = dict(s=sheet, x=spot[0], y=spot[1], lock=True)
        self._check_order(key)
        self._compact()

    def reorder(self, order, moved):
        """Cambia el orden de la lista y redistribuye."""
        self.mark()
        self.order = list(order)
        for k in moved:
            if k in self.placed:
                self._check_order(k)
        self.redistribute()

    def _check_order(self, key):
        """out = va adelantado: hay elementos posteriores en planos previos.
        Asi se coloca donde se pidio sin arrastrar a los que le siguen."""
        p = self.placed[key]
        later = self.order[self.order.index(key) + 1:]
        p["out"] = any(self.placed[k]["s"] < p["s"] for k in later
                       if k in self.placed)

    def unlock(self, key=None):
        """Suelta un candado, o todos."""
        self.mark()
        for k in ([key] if key is not None else list(self.placed)):
            if k in self.placed:
                self.placed[k]["lock"] = False

    def set_lines(self, lines):
        """Lineas divisorias nuevas; recoloca lo que no tiene candado."""
        self.mark()
        self.lines = [[float(v) for v in z] for z in lines]
        self.redistribute()

    def set_contour(self, pts):
        """Contorno a medida (None = margenes); no mueve nada.

        False, sin cambios, si los lados se cruzan o no encierra area."""
        if pts is not None:
            pts = [(float(p[0]), float(p[1])) for p in pts]
            if not valid_outline(pts):
                return False
        self.mark()
        self.contour = pts
        return True

    def set_meta(self, sheet, num, name):
        """Numero y nombre del plano (None = automatico)."""
        self._fit_meta()
        self.meta[sheet] = dict(num=num or None, name=name or None)

    def remove(self, keys):
        """Quita elementos de la lista y de los planos."""
        self.mark()
        keys = set(keys)
        self.order = [k for k in self.order if k not in keys]
        self.nofit = [k for k in self.nofit if k not in keys]
        for k in keys:
            self.placed.pop(k, None)
        self._compact()

    def redistribute(self):
        """Coloca todo segun la lista; lo que tiene candado no se mueve."""
        if self.frame is None:
            return
        self.placed = dict((k, p) for k, p in self.placed.items()
                           if p["lock"] and k in self.order)
        self.nofit = []
        first = 0                       # "order": no volver a planos previos
        rows = {}                       # "order": fila en curso por plano
        for k in self.order:
            if k in self.placed or k not in self.sizes:
                p = self.placed.get(k)
                if p and self.mode == "order" and not p.get("out"):
                    s, r = p["s"], self.rect(k)
                    first = max(first, s)
                    old = rows.get(s)
                    rows[s] = join_row(
                        old if old and same_row(old, r) else None, r)
                continue
            n = self.count()
            found = None
            if self.mode == "single":
                used = set(p["s"] for p in self.placed.values())
                free = [s for s in range(n + 1) if s not in used][0]
                found = self._center(k) or self._spot(k, free)
                sheet = free
            else:
                again = any(self.group.get(j) == self.group[k]
                            for j in self.placed) if k in self.group else False
                # una leyenda repetida busca plano sin ella antes de abrir otro
                for sheet in (list(range(first, n)) +
                              (list(range(first)) if again else []) + [n]):
                    found = (self._next(k, sheet, rows) or
                             self._spot(k, sheet) or
                             self._slack(k, sheet))
                    if found is not None:
                        break
                if found is not None:
                    first = max(first, sheet)
            if found is None:
                self.nofit.append(k)
            else:
                self.placed[k] = dict(s=sheet, x=found[0], y=found[1],
                                      lock=False)
        self._compact()

    # --- interno -------------------------------------------------------------------
    def _repeated(self, key, sheet):
        """La misma leyenda ya esta en ese plano (Revit no lo admite)."""
        g = self.group.get(key)
        return g is not None and any(
            self.group.get(k) == g for k in self.on_sheet(sheet, key))

    def _walls(self, key):
        """Lineas que respeta: ninguna si no cabe a ningun lado de ellas."""
        w, h = self.sizes[key]
        if self.lines and find_spot(w, h, self.bounds(), [], self.lines, 0, 0,
                                    self.contour or ()) is None:
            return []
        return self.lines

    def _next(self, key, sheet, rows):
        """Sitio por filas; actualiza la fila en curso del plano."""
        if self._repeated(key, sheet):
            return None
        w, h = self.sizes[key]
        out = row_spot(w, h, self.bounds(),
                       [self.rect(k) for k in self.on_sheet(sheet, key)],
                       self._walls(key), self.gap[0], self.gap[1],
                       self.contour or (), rows.get(sheet))
        if out is None:
            return None
        rows[sheet] = out[1]
        return out[0]

    def _slack(self, key, sheet):
        """Ultimo intento en el plano: pisar un poco una linea divisoria."""
        lines = self._walls(key)
        if not lines or self._repeated(key, sheet):
            return None
        w, h = self.sizes[key]
        return slack_spot(w, h, self.bounds(),
                          [self.rect(k) for k in self.on_sheet(sheet, key)],
                          lines, self.gap[0], self.gap[1],
                          self.contour or ())

    def _spot(self, key, sheet):
        if self._repeated(key, sheet):
            return None
        w, h = self.sizes[key]
        rects = [self.rect(k) for k in self.on_sheet(sheet, key)]
        return find_spot(w, h, self.bounds(), rects, self._walls(key),
                         self.gap[0], self.gap[1], self.contour or ())

    def _center(self, key):
        """Centro del area util, si no lo cruza una linea."""
        w, h = self.sizes[key]
        x0, y0, x1, y1 = self.bounds()
        if w > x1 - x0 + EPS or h > y1 - y0 + EPS:
            return None
        c = ((x0 + x1 - w) / 2.0, (y0 + y1 - h) / 2.0)
        if any(overlaps((c[0], c[1], w, h), z) for z in self._walls(key)):
            return None
        if self.contour and not inside((c[0], c[1], w, h), self.contour):
            return None
        return c

    def _fit_meta(self):
        n = self.count()
        del self.meta[n:]
        while len(self.meta) < n:
            self.meta.append(dict(num=None, name=None))

    def _compact(self):
        """Quita planos vacios y conserva el numero y nombre de los demas."""
        used = sorted(set(p["s"] for p in self.placed.values()))
        new = dict((s, i) for i, s in enumerate(used))
        self.meta = [self.meta[s] if s < len(self.meta) else
                     dict(num=None, name=None) for s in used]
        for p in self.placed.values():
            p["s"] = new[p["s"]]

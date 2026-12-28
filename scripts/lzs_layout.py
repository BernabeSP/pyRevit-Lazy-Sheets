# -*- coding: utf-8 -*-
"""Lazy Sheets: state and layout of the sheets. Pure Python, no Revit.

Units: paper mm. Origin: bottom left corner of the title block, Y up.
Each item takes a rectangle (view + title) given by its bottom left
corner.
"""
import re

EPS = 0.05          # mm: touching is not overlapping
MAX_UNDO = 60
SLACK = 15.0        # mm over a line before moving to another sheet
DROP = 15.0         # mm an item may drop within its row


def overlaps(a, b, gx=0.0, gy=0.0):
    """True if two rectangles (x, y, w, h) are closer than gx / gy."""
    return (a[0] < b[0] + b[2] + gx - EPS and b[0] < a[0] + a[2] + gx - EPS and
            a[1] < b[1] + b[3] + gy - EPS and b[1] < a[1] + a[3] + gy - EPS)


def inside(r, pts):
    """True if the rectangle fits in the polygon (touching the edge is fine).

    No side may cross its interior and its center must be inside."""
    x0, y0 = r[0] + EPS, r[1] + EPS
    x1, y1 = r[0] + r[2] - EPS, r[1] + r[3] - EPS
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    odd = False
    for i, (ax, ay) in enumerate(pts):
        bx, by = pts[i - 1]
        if (ay > cy) != (by > cy) and \
                cx < ax + (bx - ax) * (cy - ay) / float(by - ay):
            odd = not odd
        t0, t1 = 0.0, 1.0               # clips the side (Liang-Barsky)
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
    """Size taken by a view with its title gap mm below.

    box, label = (x, y, w, h); a negative gap moves the title into the view.
    Returns ((w, h), box, label) with the origin at the bottom left corner."""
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
    """Outline with an area and no crossing sides."""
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
    """Highest free spot and, at equal height, the leftmost. None if none.

    bounds = (x0, y0, x1, y1). The best spot always touches an edge, another
    item or a line at its top and left: trying those is enough.
    lines = [(x, y, w, h)] with w or h = 0: no item crosses them.
    pts = custom outline, or empty."""
    xs, tops = edges(w, bounds, rects, lines, gx, gy, pts)
    return first_free(w, h, xs, tops, bounds, rects, lines, gx, gy, pts)


def edges(w, bounds, rects, lines, gx, gy, pts):
    """X positions and top edges worth trying."""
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
    """First free position: top to bottom, then left to right."""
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
    """mm that c steps over line z, on its short side. 0 = not at all."""
    if not overlaps(c, z):
        return 0.0
    i = 0 if z[2] == 0 else 1
    return min(z[i] - c[i], c[i] + c[i + 2] - z[i])


def slack_spot(w, h, bounds, rects, lines, gx, gy, pts):
    """Spot stepping on a line as little as possible, up to SLACK. Or None."""
    x0, y0, x1, y1 = bounds
    xs, tops = edges(w, bounds, rects, lines, gx, gy, pts)
    corners = [(x0, y0), (x1, y1)] + list(pts)
    xs = set(xs) | set(p[0] - w for p in corners)       # flush right
    tops = set(tops) | set(p[1] + h for p in corners)   # or bottom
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
    """Next position reading by rows, from left to right.

    1) to the right, top-aligned with the row; 2) below the previous item,
    within the row height (stacked tables), and before 1 if 1 would cross to
    the other side of a dividing line; 3) a new row, below the whole previous
    one. row = current row or None. Returns ((x, y), row) or None."""
    xs, tops = edges(w, bounds, rects, lines, gx, gy, pts)
    args = (bounds, rects, lines, gx, gy, pts)
    limit = bounds[3]
    if row:
        at = row["right"] + gx
        spot = first_free(w, h, [at] + [x for x in xs if x > at],
                          [row["top"]] + [t for t in tops if
                                          row["top"] - DROP <= t < row["top"]],
                          *args)
        past = spot and any(        # on the other side of a vertical line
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
    """Current row after placing r = (x, y, w, h)."""
    new = dict(top=r[1] + r[3], bottom=r[1], right=r[0] + r[2],
               col_x=r[0], col_y=r[1])
    if row:
        new["top"] = row["top"]
        new["bottom"] = min(row["bottom"], new["bottom"])
        new["right"] = max(row["right"], new["right"])
    return new


def same_row(row, r):
    """True if more than half of the height of r is level with row."""
    return (min(row["top"], r[1] + r[3]) - max(row["bottom"], r[1]) >
            r[3] / 2.0)


def next_number(text):
    """'E099' -> 'E100'. Without trailing digits: appends '-1'."""
    m = re.match(r"^(.*?)(\d+)$", text)
    if not m:
        return text + "-1"
    return m.group(1) + str(int(m.group(2)) + 1).zfill(len(m.group(2)))


class Model(object):
    """Order, positions, locks, dividing lines and undo."""

    def __init__(self):
        self.frame = None               # (width, height) of the title block
        self.margins = dict(l=15.0, t=15.0, r=15.0, b=15.0)
        self.gap = (5.0, 20.0)
        self.mode = "order"             # order | single
        self.sizes = {}                 # key -> (w, h) with title
        self.order = []
        self.placed = {}                # key -> {s, x, y, lock, out}
        self.nofit = []
        self.group = {}                 # key -> legend: once per sheet
        self.lines = []                 # dividing [[x, y, w, h]], w or h = 0
        self.contour = None             # custom [(x, y)]; None = margins
        self.meta = []                  # per sheet: {num, name} (None = auto)
        self._undo = []
        self._redo = []

    # --- queries -------------------------------------------------------------
    def bounds(self):
        """Usable area, or the box of the outline: (x0, y0, x1, y1)."""
        if self.contour:
            xs = [p[0] for p in self.contour]
            ys = [p[1] for p in self.contour]
            return (min(xs), min(ys), max(xs), max(ys))
        w, h = self.frame
        m = self.margins
        return (float(m["l"]), float(m["b"]), w - m["r"], h - m["t"])

    def outline(self):
        """Points of the usable area."""
        if self.contour:
            return [list(p) for p in self.contour]
        x0, y0, x1, y1 = self.bounds()
        return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]

    def count(self):
        """Number of sheets."""
        return max([p["s"] for p in self.placed.values()] or [-1]) + 1

    def rect(self, key):
        """Placed rectangle."""
        p, s = self.placed[key], self.sizes[key]
        return (p["x"], p["y"], s[0], s[1])

    def on_sheet(self, sheet, skip=None):
        """Keys of a sheet, in list order."""
        return [k for k in self.order if k != skip and k in self.placed and
                self.placed[k]["s"] == sheet]

    def errors(self):
        """{key: key in lzs_lang} of what cannot be created like this."""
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
                    out[k] = "err_outside"
                elif self._repeated(k, s):
                    out[k] = "err_repeated"
                for j in keys[i + 1:]:
                    if overlaps(r, self.rect(j)):
                        out.setdefault(k, "err_overlap")
                        out.setdefault(j, "err_overlap")
        return out

    def numbers(self, first, used):
        """Number of each sheet: the typed one or the next free one."""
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

    # --- undo ------------------------------------------------------------------
    def _snap(self):
        return (list(self.order),
                dict((k, dict(p)) for k, p in self.placed.items()),
                list(self.nofit), [list(z) for z in self.lines],
                [dict(m) for m in self.meta], self.contour)

    def _load(self, s):
        (self.order, self.placed, self.nofit, self.lines, self.meta,
         self.contour) = s

    def mark(self):
        """Saves the state before a change made by the user."""
        self._undo.append(self._snap())
        del self._undo[:-MAX_UNDO]
        self._redo = []

    def can_undo(self):
        """There is something to undo."""
        return bool(self._undo)

    def can_redo(self):
        """There is something to redo."""
        return bool(self._redo)

    def undo(self):
        """Goes back to the previous state."""
        if self._undo:
            self._redo.append(self._snap())
            self._load(self._undo.pop())

    def redo(self):
        """Repeats what was undone."""
        if self._redo:
            self._undo.append(self._snap())
            self._load(self._redo.pop())

    def clear_history(self):
        """Forgets the history (the items or the title block changed)."""
        self._undo, self._redo = [], []

    # --- changes ---------------------------------------------------------------
    def move(self, key, x, y):
        """Manual position: gets locked."""
        self.mark()
        p = self.placed[key]
        p["x"], p["y"], p["lock"] = float(x), float(y), True

    def send(self, key, sheet):
        """Moves to another sheet (-1 = new), to the first free spot.

        Without a spot it is left at the top left, in red, in plain sight."""
        self.mark()
        self._put(key, sheet)

    def repeat(self, key, copies, same=False):
        """Copies a legend to other sheets: copies = [(new key, sheet)].

        same = in the same location, even if it collides (shown in red);
        otherwise, in the first free spot of each sheet."""
        self.mark()
        if same:                        # so that it keeps matching the copies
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
        """Changes the list order and redistributes."""
        self.mark()
        self.order = list(order)
        for k in moved:
            if k in self.placed:
                self._check_order(k)
        self.redistribute()

    def _check_order(self, key):
        """out = ahead of its turn: later items sit on earlier sheets.
        It goes where requested without dragging the ones that follow it."""
        p = self.placed[key]
        later = self.order[self.order.index(key) + 1:]
        p["out"] = any(self.placed[k]["s"] < p["s"] for k in later
                       if k in self.placed)

    def unlock(self, key=None):
        """Releases one lock, or all of them."""
        self.mark()
        for k in ([key] if key is not None else list(self.placed)):
            if k in self.placed:
                self.placed[k]["lock"] = False

    def set_lines(self, lines):
        """New dividing lines; relocates whatever is not locked."""
        self.mark()
        self.lines = [[float(v) for v in z] for z in lines]
        self.redistribute()

    def set_contour(self, pts):
        """Custom outline (None = margins); moves nothing.

        False, unchanged, if the sides cross or it encloses no area."""
        if pts is not None:
            pts = [(float(p[0]), float(p[1])) for p in pts]
            if not valid_outline(pts):
                return False
        self.mark()
        self.contour = pts
        return True

    def set_meta(self, sheet, num, name):
        """Number and name of the sheet (None = automatic)."""
        self._fit_meta()
        self.meta[sheet] = dict(num=num or None, name=name or None)

    def remove(self, keys):
        """Removes items from the list and from the sheets."""
        self.mark()
        keys = set(keys)
        self.order = [k for k in self.order if k not in keys]
        self.nofit = [k for k in self.nofit if k not in keys]
        for k in keys:
            self.placed.pop(k, None)
        self._compact()

    def redistribute(self):
        """Places everything following the list; locked items do not move."""
        if self.frame is None:
            return
        self.placed = dict((k, p) for k, p in self.placed.items()
                           if p["lock"] and k in self.order)
        self.nofit = []
        first = 0                       # "order": never back to earlier sheets
        rows = {}                       # "order": current row per sheet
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
                # a repeated legend tries every sheet before a new one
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

    # --- internal --------------------------------------------------------------
    def _repeated(self, key, sheet):
        """That legend is already on the sheet (Revit does not allow it)."""
        g = self.group.get(key)
        return g is not None and any(
            self.group.get(k) == g for k in self.on_sheet(sheet, key))

    def _walls(self, key):
        """Lines it respects: none if it fits on neither side of them."""
        w, h = self.sizes[key]
        if self.lines and find_spot(w, h, self.bounds(), [], self.lines, 0, 0,
                                    self.contour or ()) is None:
            return []
        return self.lines

    def _next(self, key, sheet, rows):
        """Spot by rows; updates the current row of the sheet."""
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
        """Last try on the sheet: stepping slightly on a dividing line."""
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
        """Center of the usable area, unless a line crosses it."""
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
        """Removes empty sheets; the others keep their number and name."""
        used = sorted(set(p["s"] for p in self.placed.values()))
        new = dict((s, i) for i, s in enumerate(used))
        self.meta = [self.meta[s] if s < len(self.meta) else
                     dict(num=None, name=None) for s in used]
        for p in self.placed.values():
            p["s"] = new[p["s"]]

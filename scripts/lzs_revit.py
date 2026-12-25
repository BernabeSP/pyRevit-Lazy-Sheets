# -*- coding: utf-8 -*-
"""Lazy Sheets: todo lo que toca Revit. Llamar siempre en contexto de API.

La medicion usa un plano temporal dentro de una transaccion que se revierte:
el modelo queda igual. Medidas de salida en mm.
"""
import os
import shutil
import tempfile

from Autodesk.Revit.DB import (
    BuiltInCategory, BuiltInParameter, ElementId, ElementType, ExportRange,
    FilteredElementCollector, ImageExportOptions, ImageFileType,
    ImageResolution, ScheduleSheetInstance, SectionType, Transaction,
    TransactionGroup, TransactionStatus, View, ViewSchedule, ViewSheet,
    ViewType, Viewport, XYZ, ZoomFitType,
)

from lzs_layout import footprint
from lzs_utils import (eid_int, get_family_type_label, get_type_name,
                       silence_warnings, to_element_id)

FT = 304.8                  # mm por pie
SIZE_TOL = 2.0              # mm: diferencia admitida al crear
MAX_ROWS = 150              # filas dibujadas de una tabla

KIND_LABEL = {"view": u"Vista", "table": u"Tabla", "legend": u"Leyenda"}


class Changed(Exception):
    """El modelo ya no coincide con la vista previa."""


class Entry(object):
    """Vista, leyenda o tabla (o segmento de tabla) que se puede colocar."""

    def __init__(self, key, vid, seg, kind, name, title, scale, used):
        self.key = key
        self.vid = vid
        self.seg = seg              # segmento de tabla dividida, o None
        self.kind = kind
        self.name = name
        self.title = title
        self.scale = scale
        self.used = used            # ya esta en algun plano
        self.box = None             # vista dentro del elemento: x, y, w, h
        self.label = None           # titulo dentro del elemento, o None
        self.vp_type = None         # tipo de viewport propio (None = general)

    @property
    def uid(self):
        """Identidad estable entre recargas."""
        return (self.vid, self.seg)

    def clone(self, key):
        """Otra colocacion de la misma leyenda."""
        e = Entry(key, self.vid, self.seg, self.kind, self.name, self.title,
                  self.scale, self.used)
        e.box, e.label, e.vp_type = self.box, self.label, self.vp_type
        return e


# ---------------------------------------------------------
# LECTURA
# ---------------------------------------------------------
def _sheets(doc):
    return [s for s in FilteredElementCollector(doc).OfClass(ViewSheet)
            if not s.IsPlaceholder and not s.IsTemplate]


def sheet_numbers(doc):
    """Numeros ya usados (incluye los marcadores de plano)."""
    return [s.SheetNumber for s in
            FilteredElementCollector(doc).OfClass(ViewSheet)]


def collect(doc):
    """[Entry] de lo que se puede colocar. key = indice, se reasigna fuera."""
    placed = set(eid_int(v.ViewId) for v in
                 FilteredElementCollector(doc).OfClass(Viewport))
    on_sheet = set(eid_int(s.ScheduleId) for s in
                   FilteredElementCollector(doc).OfClass(ScheduleSheetInstance)
                   if not s.IsTitleblockRevisionSchedule)
    out = []
    sheets = _sheets(doc)
    temp = None
    if not sheets:                          # proyecto sin planos
        temp = Transaction(doc, u"Lazy Sheets: temporal")
        temp.Start()
        sheets = [ViewSheet.Create(doc, ElementId.InvalidElementId)]
    try:
        sid = sheets[0].Id
        for v in FilteredElementCollector(doc).OfClass(View):
            if v.IsTemplate or isinstance(v, (ViewSchedule, ViewSheet)):
                continue
            vid = eid_int(v.Id)
            legend = v.ViewType == ViewType.Legend
            if not legend and (vid in placed or
                               not Viewport.CanAddViewToSheet(doc, sid, v.Id)):
                continue
            try:
                scale = v.Scale
            except Exception:
                scale = 0
            p = v.get_Parameter(BuiltInParameter.VIEW_DESCRIPTION)
            title = (p.AsString() if p is not None else None) or v.Name
            out.append(Entry(0, vid, None, "legend" if legend else "view",
                             v.Name, title, scale, vid in placed))
    finally:
        if temp is not None:
            temp.RollBack()
    for s in FilteredElementCollector(doc).OfClass(ViewSchedule):
        if s.IsTemplate or s.IsTitleblockRevisionSchedule:
            continue
        vid = eid_int(s.Id)
        n = s.GetSegmentCount() if s.IsSplit() else 1
        for i in range(n):
            name = s.Name if n == 1 else u"{0} ({1}/{2})".format(
                s.Name, i + 1, n)
            out.append(Entry(0, vid, None if n == 1 else i, "table", name,
                             name, 0, vid in on_sheet))
    rank = {"view": 0, "legend": 1, "table": 2}
    out.sort(key=lambda e: (rank[e.kind], e.name.lower()))
    return out


def titleblocks(doc):
    """[(texto, id)] ordenado."""
    out = [(get_family_type_label(t), eid_int(t.Id)) for t in
           FilteredElementCollector(doc)
           .OfCategory(BuiltInCategory.OST_TitleBlocks)
           .WhereElementIsElementType()]
    return sorted(out)


def viewport_types(doc):
    """[(texto, id)]. No necesita que haya viewports en el proyecto."""
    out = [(get_type_name(t), eid_int(t.Id)) for t in
           FilteredElementCollector(doc).OfClass(ElementType)
           if t.get_Parameter(BuiltInParameter.VIEWPORT_ATTR_SHOW_LABEL)
           is not None]
    return sorted(out)


def _shows_title(vp_type):
    """False si el tipo de viewport tiene «Mostrar título» = No."""
    p = vp_type.get_Parameter(BuiltInParameter.VIEWPORT_ATTR_SHOW_LABEL)
    return p is None or (p.AsValueString() or u"").strip().lower() != u"no"


def no_title_type(doc, vps):
    """Id del tipo sin titulo del proyecto, o None."""
    for name, tid in vps:
        if not _shows_title(doc.GetElement(to_element_id(tid))):
            return tid
    for name, tid in vps:
        if name.strip().lower() in (u"no title", u"sin título",
                                    u"sin titulo"):
            return tid
    return None


# ---------------------------------------------------------
# PLANO: membrete, colocacion y medida
# ---------------------------------------------------------
def _new_sheet(doc, tb_id):
    """Plano nuevo y su membrete (x0, y0, ancho, alto) en pies."""
    sym = doc.GetElement(to_element_id(tb_id))
    if sym is None:
        raise Changed(u"El membrete elegido ya no existe.")
    if not sym.IsActive:
        sym.Activate()
    sheet = ViewSheet.Create(doc, sym.Id)
    doc.Regenerate()
    tb = (FilteredElementCollector(doc, sheet.Id)
          .OfCategory(BuiltInCategory.OST_TitleBlocks)
          .WhereElementIsNotElementType().FirstElement())
    bb = tb.get_BoundingBox(sheet) if tb is not None else None
    if bb is None:
        raise ValueError(u"El membrete no tiene geometría visible.")
    return sheet, (bb.Min.X, bb.Min.Y, bb.Max.X - bb.Min.X,
                   bb.Max.Y - bb.Min.Y)


def _place(doc, sheet, entry, vp_type, point):
    """Coloca un elemento; devuelve Viewport o ScheduleSheetInstance."""
    vid = to_element_id(entry.vid)
    if doc.GetElement(vid) is None:
        raise Changed(u"«{0}» ya no existe.".format(entry.name))
    if entry.kind == "table":
        if entry.seg is None:
            return ScheduleSheetInstance.Create(doc, sheet.Id, vid, point)
        return ScheduleSheetInstance.Create(doc, sheet.Id, vid, point,
                                            entry.seg)
    if not Viewport.CanAddViewToSheet(doc, sheet.Id, vid):
        raise Changed(u"«{0}» ya está en otro plano o no se puede "
                      u"colocar.".format(entry.name))
    vp = Viewport.Create(doc, sheet.Id, vid, point)
    if vp is None:
        raise ValueError(u"Revit no pudo colocar «{0}».".format(entry.name))
    tid = entry.vp_type or vp_type
    if tid is not None:
        vp.ChangeTypeId(to_element_id(tid))
    return vp


def _outline(o):
    a, b = o.MinimumPoint, o.MaximumPoint
    return (a.X, a.Y, b.X - a.X, b.Y - a.Y)


def _box(el, sheet):
    """Rectangulo (x, y, w, h) en pies, sin titulo."""
    if isinstance(el, Viewport):
        return _outline(el.GetBoxOutline())
    bb = el.get_BoundingBox(sheet)
    return (bb.Min.X, bb.Min.Y, bb.Max.X - bb.Min.X, bb.Max.Y - bb.Min.Y)


def _label(el):
    """Rectangulo del titulo, o None si el tipo no lo muestra."""
    if (not isinstance(el, Viewport) or
            not _shows_title(el.Document.GetElement(el.GetTypeId()))):
        return None
    try:
        r = _outline(el.GetLabelOutline())
    except Exception:
        return None
    return r if r[2] > 1e-6 and r[3] > 1e-6 else None


def _center_titles(doc, els, gap):
    """Titulo centrado, a gap mm bajo el borde inferior de la vista."""
    vps = [e for e in els if isinstance(e, Viewport) and _label(e)]
    if not vps:
        return
    for vp in vps:
        vp.LabelLineLength = 0
    doc.Regenerate()
    for vp in vps:
        lab = _label(vp)
        if lab is None:
            continue
        b = _outline(vp.GetBoxOutline())
        down = b[1] - gap / FT - (lab[1] + lab[3])      # segun lo medido
        vp.LabelOffset = XYZ((b[2] - lab[2]) / 2.0,
                             vp.LabelOffset.Y + down, 0)
        vp.LabelLineLength = lab[2]
    doc.Regenerate()


def read_frame(doc, tb_id, folder):
    """{size, png, number}: membrete vacio medido y exportado."""
    tg = TransactionGroup(doc, u"Lazy Sheets: temporal")
    tg.Start()
    t = Transaction(doc, u"Lazy Sheets: temporal")
    try:
        t.Start()
        silence_warnings(t)
        sheet, fr = _new_sheet(doc, tb_id)
        number = sheet.SheetNumber
        if t.Commit() != TransactionStatus.Committed:
            raise ValueError(u"Revit no pudo crear el plano temporal.")
        try:
            png = export_image(doc, sheet.Id, folder)
        except Exception:
            png = None              # sin imagen: queda el contorno
        return dict(size=(fr[2] * FT, fr[3] * FT), png=png, number=number)
    finally:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        tg.RollBack()


def measure(doc, entries, tb_id, vp_type, gap):
    """Mide y rellena box / label. Devuelve ({key: (w, h)}, [errores])."""
    sizes, errors = {}, []
    t = Transaction(doc, u"Lazy Sheets: temporal")
    t.Start()
    try:
        silence_warnings(t)
        sheet, _ = _new_sheet(doc, tb_id)
        done = []
        for e in entries:
            try:
                done.append((e, _place(doc, sheet, e, vp_type,
                                       XYZ(0, 0, 0))))
            except Exception as ex:
                errors.append((e, u"{0}".format(ex)))
        doc.Regenerate()
        _center_titles(doc, [x for _, x in done], gap)
        for e, el in done:
            try:
                b, lab = _box(el, sheet), _label(el)
                if b[2] < 1e-6 or b[3] < 1e-6:
                    raise ValueError(u"«{0}» está vacía.".format(e.name))
                sizes[e.key], e.box, e.label = footprint(
                    [v * FT for v in b], lab and [v * FT for v in lab], gap)
            except Exception as ex:
                errors.append((e, u"{0}".format(ex)))
    finally:
        t.RollBack()
    return sizes, errors


# ---------------------------------------------------------
# IMAGENES Y TABLAS
# ---------------------------------------------------------
def export_image(doc, view_id, folder):
    """PNG de una vista a tamaño real de papel (150 ppp). Devuelve la ruta."""
    from System.Collections.Generic import List
    out = tempfile.mkdtemp(dir=folder)      # carpeta propia: nombre lo da Revit
    o = ImageExportOptions()
    o.ExportRange = ExportRange.SetOfViews
    o.SetViewsAndSheets(List[ElementId]([view_id]))
    o.FilePath = os.path.join(out, "v")
    o.ZoomType = ZoomFitType.Zoom
    o.Zoom = 100
    o.ImageResolution = ImageResolution.DPI_150
    o.HLRandWFViewsFileType = ImageFileType.PNG
    o.ShadowViewsFileType = ImageFileType.PNG
    doc.ExportImage(o)
    files = [f for f in os.listdir(out) if f.lower().endswith(".png")]
    return os.path.join(out, files[0]) if files else None


def read_table(doc, entry):
    """{cols, rows} para dibujar la tabla; None si no se puede."""
    s = doc.GetElement(to_element_id(entry.vid))
    if s is None or entry.seg is not None:
        return None
    data = s.GetTableData()
    body = data.GetSectionData(SectionType.Body)
    cols = [body.GetColumnWidth(c + body.FirstColumnNumber) * FT
            for c in range(body.NumberOfColumns)]
    if not cols or body.NumberOfRows > MAX_ROWS:
        return None
    rows = []
    for kind in (SectionType.Header, SectionType.Body):
        sec = data.GetSectionData(kind)
        if sec is None:
            continue
        r0, c0 = sec.FirstRowNumber, sec.FirstColumnNumber
        for r in range(r0, r0 + sec.NumberOfRows):
            texts = [s.GetCellText(kind, r, k) or u"" for k in
                     range(c0, c0 + sec.NumberOfColumns)]
            if (kind == SectionType.Header and
                    len([x for x in texts if x]) <= 1):
                # titulo de la tabla: una celda a todo el ancho
                rows.append(dict(h=sec.GetRowHeight(r) * FT, cells=[
                    [0, len(cols) - 1, u"".join(texts)]]))
                continue
            cells, c = [], c0
            while c < c0 + sec.NumberOfColumns:
                end = max(c, min(sec.GetMergedCell(r, c).Right,
                                 c0 + sec.NumberOfColumns - 1))
                last = len(cols) - 1
                i, j = min(c - c0, last), min(end - c0, last)
                cells.append([i, j, texts[c - c0]])
                c = end + 1
            rows.append(dict(h=sec.GetRowHeight(r) * FT, cells=cells))
    return dict(cols=cols, rows=rows)


# ---------------------------------------------------------
# CREACION
# ---------------------------------------------------------
def create(doc, plan, tb_id, vp_type, frame, gap):
    """Crea los planos en una sola transaccion (un Deshacer).

    plan = [{num, name, items: [(Entry, x, y)]}] en mm; x, y = esquina
    inferior izquierda. Si algo no coincide con la vista previa, no crea nada.
    Devuelve [id de plano]."""
    ids = []
    t = Transaction(doc, u"Lazy Sheets: crear planos")
    t.Start()
    try:
        silence_warnings(t)
        for sh in plan:
            sheet, fr = _new_sheet(doc, tb_id)
            if (abs(fr[2] * FT - frame[0]) > SIZE_TOL or
                    abs(fr[3] * FT - frame[1]) > SIZE_TOL):
                raise Changed(u"El membrete cambió de tamaño.")
            if sheet.SheetNumber != sh["num"]:
                sheet.SheetNumber = sh["num"]
            if sh["name"]:
                sheet.Name = sh["name"]
            els = []
            for e, x, y in sh["items"]:
                want = (fr[0] + (x + e.box[0]) / FT, fr[1] +
                        (y + e.box[1]) / FT, e.box[2] / FT, e.box[3] / FT)
                pt = (XYZ(want[0], want[1] + want[3], 0) if e.kind == "table"
                      else XYZ(want[0] + want[2] / 2.0,
                               want[1] + want[3] / 2.0, 0))
                els.append((e, want, _place(doc, sheet, e, vp_type, pt)))
            doc.Regenerate()
            _center_titles(doc, [x[2] for x in els], gap)
            for e, want, el in els:
                b = _box(el, sheet)
                if (abs(b[2] - want[2]) * FT > SIZE_TOL or
                        abs(b[3] - want[3]) * FT > SIZE_TOL):
                    raise Changed(u"«{0}» cambió de tamaño.".format(e.name))
                d = XYZ(want[0] - b[0], want[1] - b[1], 0)
                if d.GetLength() * FT < 0.01:
                    continue
                if isinstance(el, Viewport):
                    el.SetBoxCenter(el.GetBoxCenter() + d)
                else:
                    el.Point = el.Point + d
            ids.append(eid_int(sheet.Id))
        if t.Commit() != TransactionStatus.Committed:
            raise ValueError(u"Revit canceló la creación.")
    finally:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
    return ids


def new_folder():
    """Carpeta temporal para las imagenes."""
    return tempfile.mkdtemp(prefix="LazySheets_")


def drop_folder(path):
    """Borra la carpeta temporal creada por new_folder."""
    if path and os.path.basename(path).startswith("LazySheets_"):
        shutil.rmtree(path, True)

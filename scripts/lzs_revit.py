# -*- coding: utf-8 -*-
"""Lazy Sheets: everything that touches Revit. Always call in API context.

Measuring uses a temporary sheet inside a transaction that is rolled back:
the model stays the same. Output sizes in mm.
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

from lzs_lang import Message, tr
from lzs_layout import footprint
from lzs_utils import (eid_int, get_family_type_label, get_type_name,
                       silence_warnings, to_element_id)

FT = 304.8                  # mm per foot
SIZE_TOL = 2.0              # mm: difference allowed when creating
MAX_ROWS = 150              # table rows drawn


class Changed(Message):
    """The model no longer matches the preview."""


class Entry(object):
    """View, legend or schedule (or schedule segment) that can be placed."""

    def __init__(self, key, vid, seg, kind, name, title, scale, used):
        self.key = key
        self.vid = vid
        self.seg = seg              # segment of a split schedule, or None
        self.kind = kind
        self.name = name
        self.title = title
        self.scale = scale
        self.used = used            # already on some sheet
        self.box = None             # view inside the item: x, y, w, h
        self.label = None           # title inside the item, or None
        self.vp_type = None         # own viewport type (None = general)

    @property
    def uid(self):
        """Identity that is stable between reloads."""
        return (self.vid, self.seg)

    def clone(self, key):
        """Another placement of the same legend."""
        e = Entry(key, self.vid, self.seg, self.kind, self.name, self.title,
                  self.scale, self.used)
        e.box, e.label, e.vp_type = self.box, self.label, self.vp_type
        return e


# ---------------------------------------------------------
# READING
# ---------------------------------------------------------
def _sheets(doc):
    return [s for s in FilteredElementCollector(doc).OfClass(ViewSheet)
            if not s.IsPlaceholder and not s.IsTemplate]


def sheet_numbers(doc):
    """Numbers already used (includes placeholder sheets)."""
    return [s.SheetNumber for s in
            FilteredElementCollector(doc).OfClass(ViewSheet)]


def collect(doc):
    """[Entry] that can be placed. The keys are assigned by the caller."""
    placed = set(eid_int(v.ViewId) for v in
                 FilteredElementCollector(doc).OfClass(Viewport))
    on_sheet = set(eid_int(s.ScheduleId) for s in
                   FilteredElementCollector(doc).OfClass(ScheduleSheetInstance)
                   if not s.IsTitleblockRevisionSchedule)
    out = []
    sheets = _sheets(doc)
    temp = None
    if not sheets:                          # project without sheets
        temp = Transaction(doc, tr("undo_temp"))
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
    """Sorted [(text, id)]."""
    out = [(get_family_type_label(t), eid_int(t.Id)) for t in
           FilteredElementCollector(doc)
           .OfCategory(BuiltInCategory.OST_TitleBlocks)
           .WhereElementIsElementType()]
    return sorted(out)


def viewport_types(doc):
    """[(text, id)]. The project does not need to have any viewport."""
    out = [(get_type_name(t), eid_int(t.Id)) for t in
           FilteredElementCollector(doc).OfClass(ElementType)
           if t.get_Parameter(BuiltInParameter.VIEWPORT_ATTR_SHOW_LABEL)
           is not None]
    return sorted(out)


def _shows_title(vp_type):
    """False if the viewport type has "Show Title" = No."""
    p = vp_type.get_Parameter(BuiltInParameter.VIEWPORT_ATTR_SHOW_LABEL)
    return p is None or (p.AsValueString() or u"").strip().lower() != u"no"


def no_title_type(doc, vps):
    """Id of the project's untitled type, or None."""
    for name, tid in vps:
        if not _shows_title(doc.GetElement(to_element_id(tid))):
            return tid
    for name, tid in vps:
        if name.strip().lower() in (u"no title", u"sin título",
                                    u"sin titulo"):
            return tid
    return None


# ---------------------------------------------------------
# SHEET: title block, placement and size
# ---------------------------------------------------------
def _new_sheet(doc, tb_id):
    """New sheet and its title block (x0, y0, width, height) in feet."""
    sym = doc.GetElement(to_element_id(tb_id))
    if sym is None:
        raise Changed("tb_gone")
    if not sym.IsActive:
        sym.Activate()
    sheet = ViewSheet.Create(doc, sym.Id)
    doc.Regenerate()
    tb = (FilteredElementCollector(doc, sheet.Id)
          .OfCategory(BuiltInCategory.OST_TitleBlocks)
          .WhereElementIsNotElementType().FirstElement())
    bb = tb.get_BoundingBox(sheet) if tb is not None else None
    if bb is None:
        raise Message("tb_empty")
    return sheet, (bb.Min.X, bb.Min.Y, bb.Max.X - bb.Min.X,
                   bb.Max.Y - bb.Min.Y)


def _place(doc, sheet, entry, vp_type, point):
    """Places an item; returns a Viewport or ScheduleSheetInstance."""
    vid = to_element_id(entry.vid)
    if doc.GetElement(vid) is None:
        raise Changed("item_gone", entry.name)
    if entry.kind == "table":
        if entry.seg is None:
            return ScheduleSheetInstance.Create(doc, sheet.Id, vid, point)
        return ScheduleSheetInstance.Create(doc, sheet.Id, vid, point,
                                            entry.seg)
    if not Viewport.CanAddViewToSheet(doc, sheet.Id, vid):
        raise Changed("item_taken", entry.name)
    vp = Viewport.Create(doc, sheet.Id, vid, point)
    if vp is None:
        raise Message("item_failed", entry.name)
    tid = entry.vp_type or vp_type
    if tid is not None:
        vp.ChangeTypeId(to_element_id(tid))
    return vp


def _outline(o):
    a, b = o.MinimumPoint, o.MaximumPoint
    return (a.X, a.Y, b.X - a.X, b.Y - a.Y)


def _box(el, sheet):
    """Rectangle (x, y, w, h) in feet, without the title."""
    if isinstance(el, Viewport):
        return _outline(el.GetBoxOutline())
    bb = el.get_BoundingBox(sheet)
    return (bb.Min.X, bb.Min.Y, bb.Max.X - bb.Min.X, bb.Max.Y - bb.Min.Y)


def _label(el):
    """Title rectangle, or None if the type does not show it."""
    if (not isinstance(el, Viewport) or
            not _shows_title(el.Document.GetElement(el.GetTypeId()))):
        return None
    try:
        r = _outline(el.GetLabelOutline())
    except Exception:
        return None
    return r if r[2] > 1e-6 and r[3] > 1e-6 else None


def _center_titles(doc, els, gap):
    """Centered title, gap mm below the bottom edge of the view."""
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
        down = b[1] - gap / FT - (lab[1] + lab[3])      # as measured
        vp.LabelOffset = XYZ((b[2] - lab[2]) / 2.0,
                             vp.LabelOffset.Y + down, 0)
        vp.LabelLineLength = lab[2]
    doc.Regenerate()


def read_frame(doc, tb_id, folder):
    """{size, png, number}: empty title block, measured and exported."""
    tg = TransactionGroup(doc, tr("undo_temp"))
    tg.Start()
    t = Transaction(doc, tr("undo_temp"))
    try:
        t.Start()
        silence_warnings(t)
        sheet, fr = _new_sheet(doc, tb_id)
        number = sheet.SheetNumber
        if t.Commit() != TransactionStatus.Committed:
            raise Message("temp_failed")
        try:
            png = export_image(doc, sheet.Id, folder)
        except Exception:
            png = None              # no image: the outline remains
        return dict(size=(fr[2] * FT, fr[3] * FT), png=png, number=number)
    finally:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        tg.RollBack()


def measure(doc, entries, tb_id, vp_type, gap):
    """Measures and fills box / label. Returns ({key: (w, h)}, [errors])."""
    sizes, errors = {}, []
    t = Transaction(doc, tr("undo_temp"))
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
                errors.append((e, ex))
        doc.Regenerate()
        _center_titles(doc, [x for _, x in done], gap)
        for e, el in done:
            try:
                b, lab = _box(el, sheet), _label(el)
                if b[2] < 1e-6 or b[3] < 1e-6:
                    raise Message("item_empty", e.name)
                sizes[e.key], e.box, e.label = footprint(
                    [v * FT for v in b], lab and [v * FT for v in lab], gap)
            except Exception as ex:
                errors.append((e, ex))
    finally:
        t.RollBack()
    return sizes, errors


# ---------------------------------------------------------
# IMAGES AND TABLES
# ---------------------------------------------------------
def export_image(doc, view_id, folder):
    """PNG of a view at real paper size (150 dpi). Returns the path."""
    from System.Collections.Generic import List
    out = tempfile.mkdtemp(dir=folder)      # Revit chooses the file name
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
    """{cols, rows} to draw the table; None if not possible."""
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
                # table title: a single full-width cell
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
# CREATION
# ---------------------------------------------------------
def create(doc, plan, tb_id, vp_type, frame, gap):
    """Creates the sheets in a single transaction (one Undo).

    plan = [{num, name, items: [(Entry, x, y)]}] in mm; x, y = bottom left
    corner. If anything does not match the preview, nothing is created.
    Returns [sheet id]."""
    ids = []
    t = Transaction(doc, tr("undo_create"))
    t.Start()
    try:
        silence_warnings(t)
        for sh in plan:
            sheet, fr = _new_sheet(doc, tb_id)
            if (abs(fr[2] * FT - frame[0]) > SIZE_TOL or
                    abs(fr[3] * FT - frame[1]) > SIZE_TOL):
                raise Changed("tb_size")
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
                    raise Changed("item_size", e.name)
                d = XYZ(want[0] - b[0], want[1] - b[1], 0)
                if d.GetLength() * FT < 0.01:
                    continue
                if isinstance(el, Viewport):
                    el.SetBoxCenter(el.GetBoxCenter() + d)
                else:
                    el.Point = el.Point + d
            ids.append(eid_int(sheet.Id))
        if t.Commit() != TransactionStatus.Committed:
            raise Message("cancelled")
    finally:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
    return ids


def new_folder():
    """Temporary folder for the images."""
    return tempfile.mkdtemp(prefix="LazySheets_")


def drop_folder(path):
    """Deletes the temporary folder created by new_folder."""
    if path and os.path.basename(path).startswith("LazySheets_"):
        shutil.rmtree(path, True)

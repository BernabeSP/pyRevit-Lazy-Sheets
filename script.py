# -*- coding: utf-8 -*-
# Lazy Sheets: sheets with a preview. Title, author and tooltip: bundle.yaml
__version__ = "v1.14"
__persistentengine__ = True

import io
import json
import os
import sys
import time

##from _brandkit import EF_BrandWindow          # first: loads the WPF assemblies
from pyrevit.forms import WPFWindow          

from Autodesk.Revit.UI import (ExternalEvent, ExternalEventRequest,
                               IExternalEventHandler, TaskDialog)

from System import Action
from System.Windows import (HorizontalAlignment, TextTrimming, Thickness,
                            Visibility, WindowState)
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Controls import (CheckBox, Dock, DockPanel, ListBoxItem,
                                     TextBlock)
from System.Windows.Input import Key
from System.Windows.Media import VisualTreeHelper
from System.Windows.Threading import DispatcherPriority

from pyrevit import revit, forms

HERE = os.path.dirname(os.path.abspath(__file__))
PATH_SCRIPTS = os.path.join(HERE, "scripts")
if PATH_SCRIPTS not in sys.path:
    sys.path.insert(0, PATH_SCRIPTS)

# persistent engine: always reload them
import lzs_lang                                                 # noqa: E402
import lzs_layout                                               # noqa: E402
import lzs_utils                                                # noqa: E402
import lzs_revit                                                # noqa: E402
import lzs_web                                                  # noqa: E402
for _mod in (lzs_lang, lzs_layout, lzs_utils, lzs_revit, lzs_web):
    reload(_mod)                                                # noqa: F821 (IronPython 2)

import lzs_lang as lang                                         # noqa: E402
import lzs_layout as layout                                     # noqa: E402
import lzs_revit as lr                                          # noqa: E402
import lzs_web as web                                           # noqa: E402
from lzs_lang import Message, text, tr                          # noqa: E402
from lzs_utils import to_element_id                             # noqa: E402

PATH_XAML = os.path.join(HERE, "xaml", "LazySheets.xaml")
PATH_WEB = os.path.join(HERE, "web")
PATH_CFG = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                        "pyRevit", "LazySheets.json")

MODES = [(Message("mode_order"), "order"), (Message("mode_single"), "single")]
KINDS = [(Message("filter_all"), None), (Message("filter_view"), "view"),
         (Message("filter_legend"), "legend"),
         (Message("filter_table"), "table")]
COLUMNS = ("col_sheet", "col_name", "col_item", "col_kind", "col_scale",
           "col_state")


def load_cfg():
    """Settings saved on this computer."""
    try:
        with io.open(PATH_CFG, encoding="utf-8") as f:
            return json.loads(f.read())
    except Exception:
        return {}


def save_cfg(cfg):
    """Saves the settings (ASCII-only JSON)."""
    try:
        folder = os.path.dirname(PATH_CFG)
        if not os.path.isdir(folder):
            os.makedirs(folder)
        with io.open(PATH_CFG, "w", encoding="utf-8") as f:
            f.write(web.dumps(cfg))
    except Exception:
        pass


DEFAULT_MARGINS = [15, 15, 15, 15]
STEP_SECONDS = 1.5          # target duration of each measuring batch

try:
    import ctypes
    _user32 = ctypes.windll.user32
except Exception:
    _user32 = None


def foreground_is_ours():
    """True if the active Windows window belongs to this Revit."""
    try:
        pid = ctypes.c_ulong()
        _user32.GetWindowThreadProcessId(
            ctypes.c_void_p(_user32.GetForegroundWindow()),
            ctypes.byref(pid))
        return pid.value == os.getpid()
    except Exception:
        return False


def fmt(v):
    """15.0 -> '15'."""
    return u"{0:g}".format(v)


def find_tag(root, tag):
    """First element of the visual tree with that Tag, or None."""
    for i in range(VisualTreeHelper.GetChildrenCount(root)):
        el = VisualTreeHelper.GetChild(root, i)
        if getattr(el, "Tag", None) == tag:
            return el
        el = find_tag(el, tag)
        if el is not None:
            return el
    return None


class Row(object):
    """Row of the Sheets tab."""

    def __init__(self, num, name, item, kind, scale, state, sheet, sid=None):
        self.num = num
        self.name = name
        self.item = item
        self.kind_id = kind         # "view", "legend" or "table"
        self.scale = scale
        self.state_id = state       # key in lzs_lang
        self.sheet = sheet          # index of the sheet to create
        self.sid = sid              # id of the sheet already created
        self.translate()

    def translate(self):
        """Texts in the current language."""
        self.kind = tr("kind_" + self.kind_id)
        self.state = tr(self.state_id)


class LazyHandler(IExternalEventHandler):
    """The only place that touches Revit; one short step per call."""

    def __init__(self):
        self.window = None

    def Execute(self, uiapp):
        w = self.window
        if w is not None:
            w.revit_step(uiapp)

    def GetName(self):
        return "Lazy Sheets"


class LazyWindow(WPFWindow):
    """Main window (modeless)."""
    tool_name = u"Lazy Sheets"
    tool_version = __version__

    def __init__(self, doc, handler, event):
        WPFWindow.__init__(self, PATH_XAML, handle_esc=False)
        self.doc = doc
        self.handler = handler
        self.event = event
        self.folder = lr.new_folder()
        self.cfg = load_cfg()
        self.lang = lang.use(self.cfg.get("lang"))
        self.said = u""             # message at the bottom
        self.title_gap = float(self.cfg.get("title_gap", 0))

        self.model = layout.Model()
        self.entries = {}           # key -> Entry
        self.next_key = 0
        self.copies = {}            # placed legend -> its key in the list
        self.checked = set()        # keys ticked in Available
        self.cur = 0
        self.first_number = "1"
        self.frame_id = ""
        self.created = []           # rows of sheets already created
        self.problems = {}          # key -> reason (could not be measured)

        self.action = None          # (name, data) requested by a button
        self.need_frame = False
        self.to_measure = []
        self.to_image = []
        self.total = 0              # items in the batch (progress bar)
        self.batch = 1              # how many are measured per step
        self.detected = None        # margins of the title block frame
        self.seen = set()           # keys whose image or table was requested
        self.captions = []          # (minimize / close button, text key)
        self.closed = False
        self.user_min = False       # minimized on purpose
        self.raised = False
        self.loading = True

        self.tbs = lr.titleblocks(doc)
        self.vps = lr.viewport_types(doc)
        self.no_title = lr.no_title_type(doc, self.vps)
        self._fill()
        self._translate()
        self._set_entries(lr.collect(doc))
        self.viewer = web.WebViewer(self.UI_web_host, self.UI_web_msg,
                                    PATH_WEB, on_message=self.on_web)
        self.send_language()
        self._wire()
        self.loading = False
        self.pick_titleblock()
        handler.window = self
        self.Closed += self.on_closed
        self.refresh()
        self.Show()
        self.pump()

    # -----------------------------------------------------
    # SETUP
    # -----------------------------------------------------
    def _fill(self):
        """Combo boxes and saved values."""
        def combo(cb, items, saved):
            for it in items:
                cb.Items.Add(it[0])
            names = [i[0] for i in items]
            cb.SelectedIndex = names.index(saved) if saved in names else 0

        combo(self.UI_tb, self.tbs, self.cfg.get("tb"))
        combo(self.UI_vp, self.vps, self.cfg.get("vp"))
        self.titles = [(Message("title_general"), None)]
        if self.no_title is not None:
            self.titles.append((Message("title_none"), self.no_title))
        self.titles += [v for v in self.vps if v[1] != self.no_title]
        # up to v1.13 the method was saved by its Spanish name
        single = self.cfg.get("mode") in ("single",
                                          u"Vista individual por plano")
        self.combos = [(self.UI_mode, MODES), (self.UI_kind, KINDS),
                       (self.UI_title, self.titles)]
        for cb, items in self.combos:
            for it in items:
                cb.Items.Add(text(it[0]))
            cb.SelectedIndex = 1 if single and items is MODES else 0
        self.UI_lang_es.IsChecked = self.lang == "es"
        self.UI_lang_en.IsChecked = self.lang == "en"
        self.model.mode = MODES[self.UI_mode.SelectedIndex][1]
        self.UI_gt.Text = fmt(self.title_gap)

    def _wire(self):
        """Events."""
        self.Loaded += self.on_loaded
        self.UI_lang_es.Checked += lambda s, e: self.set_language("es")
        self.UI_lang_en.Checked += lambda s, e: self.set_language("en")
        self.UI_tb.SelectionChanged += self.on_titleblock
        self.UI_vp.SelectionChanged += self.on_viewport
        self.UI_mode.SelectionChanged += self.on_mode
        self.UI_kind.SelectionChanged += self.on_kind
        self.UI_search.TextChanged += lambda s, e: self.show_available()
        for tb in self._number_boxes():
            tb.LostFocus += self.on_numbers
            tb.KeyDown += self.on_enter
        self.UI_gt.LostFocus += self.on_title_gap
        self.UI_gt.KeyDown += self.on_enter
        for tb in (self.UI_num, self.UI_name):
            tb.LostFocus += self.on_meta
            tb.KeyDown += self.on_enter
        self.UI_all.Click += lambda s, e: self.check_visible(True)
        self.UI_none.Click += lambda s, e: self.check_visible(False)
        self.UI_add.Click += self.on_add
        self.UI_up.Click += lambda s, e: self.shift(-1)
        self.UI_down.Click += lambda s, e: self.shift(1)
        self.UI_remove.Click += self.on_remove
        self.UI_order.SelectionChanged += self.on_order_selected
        self.UI_title.SelectionChanged += self.on_title
        self.UI_tab_prev.Checked += self.on_tab
        self.UI_tab_list.Checked += self.on_tab
        self.UI_grid.MouseDoubleClick += self.on_grid
        self.UI_layout.Click += self.on_layout
        self.UI_reload.Click += lambda s, e: self.ask("reload")
        self.UI_create.Click += self.on_create

    def _number_boxes(self):
        return (self.UI_ml, self.UI_mt, self.UI_mr, self.UI_mb,
                self.UI_gx, self.UI_gy)

    def _on_key(self, sender, e):
        """Esc does not close: the arrangement would be lost."""

    def _set_entries(self, entries):
        """List read from the model; unchanged items keep their key."""
        old = dict((e.uid, k) for k, e in self.entries.items()
                   if k not in self.copies)
        before, self.entries = self.entries, {}
        for e in entries:
            key = old.get(e.uid)
            if key is None:
                key = self.next_key
                self.next_key += 1
            else:                       # previous size until measured again
                o = before[key]
                e.box, e.label, e.vp_type = o.box, o.label, o.vp_type
            e.key = key
            self.entries[key] = e
        self.sorted_keys = [e.key for e in entries]
        for k, src in list(self.copies.items()):
            if src in self.entries and k in before:
                e, o = self.entries[src].clone(k), before[k]
                e.box, e.label, e.vp_type = o.box, o.label, o.vp_type
                self.entries[k] = e
            else:                           # the legend no longer exists
                del self.copies[k]
        self.checked &= set(self.entries)
        self.used = lr.sheet_numbers(self.doc)

    def tb(self):
        """(text, id) of the chosen title block."""
        return self.tbs[self.UI_tb.SelectedIndex]

    def vp(self):
        """Id of the viewport type, or None."""
        i = self.UI_vp.SelectedIndex
        return self.vps[i][1] if i >= 0 else None

    # -----------------------------------------------------
    # LANGUAGE
    # -----------------------------------------------------
    def on_loaded(self, sender, e):
        """Moves the language tabs next to the minimize button. BrandKit
        only: without its header they stay in the toolbar."""
        if self.captions:
            return
        for tag, key in (("ef:min", "cap_min"), ("ef:close", "cap_close")):
            button = find_tag(self, tag)
            if button is not None:
                self.captions.append((button, key))
        self._translate_captions()
        if not self.captions:
            return
        el, panel = None, self.captions[0][0]
        while panel is not None and not isinstance(panel, DockPanel):
            el, panel = panel, VisualTreeHelper.GetParent(panel)
        if panel is not None:
            self.UI_settings.Children.Remove(self.UI_lang)
            DockPanel.SetDock(self.UI_lang, Dock.Right)
            panel.Children.Insert(panel.Children.IndexOf(el) + 1,
                                  self.UI_lang)

    def _translate_captions(self):
        for button, key in self.captions:
            button.ToolTip = tr(key)

    def _translate(self):
        """Fixed texts of the window. The XAML reads them as resources."""
        for key in lang.TEXTS:
            self.Resources["lzs_" + key] = tr(key)
        for col, key in zip(self.UI_grid.Columns, COLUMNS):
            col.Header = tr(key)
        self._translate_captions()

    def send_language(self):
        """Texts of the preview."""
        self.viewer.send({"type": "lang", "code": self.lang,
                          "texts": lang.web_texts()})
        self.viewer.show_error()

    def set_language(self, code):
        """Switches the whole interface; nothing is measured or moved."""
        if self.loading or code == self.lang:
            return
        self.lang = self.cfg["lang"] = lang.use(code)
        save_cfg(self.cfg)
        self._translate()
        was, self.loading = self.loading, True
        for cb, items in self.combos:
            i = cb.SelectedIndex
            cb.Items.Clear()
            for it in items:
                cb.Items.Add(text(it[0]))
            cb.SelectedIndex = i
        self.loading = was
        for row in self.created:
            row.translate()
        self.send_language()
        self.status(self.said)
        self.refresh()

    # -----------------------------------------------------
    # QUEUE TO REVIT
    # -----------------------------------------------------
    def ask(self, name, data=None):
        """Action of a button: goes before the reading steps."""
        self.action = (name, data)
        self.pump()

    def pending(self):
        """What is left to read (Message), or None."""
        if self.action:
            return {"create": Message("creating"),
                    "reload": Message("reading")}.get(self.action[0], u"")
        if self.need_frame:
            return Message("reading_tb")
        if self.model.frame is None:
            return None
        if self.to_measure:
            return Message("measuring", len(self.to_measure))
        if self.to_image:
            return Message("imaging", len(self.to_image))
        return None

    def pump(self):
        """Requests the next step once the window has been painted."""
        if self.closed or self.raised:
            return
        txt = self.pending()
        self.show_progress()
        if txt is None:
            return
        self.raised = True
        if txt:
            self.status(txt)
        self.Dispatcher.BeginInvoke(DispatcherPriority.ContextIdle,
                                    Action(self._raise))

    def show_progress(self):
        """Progress bar: measuring and imaging count separately."""
        left = 2 * len(self.to_measure) + len(self.to_image)
        self.total = max(self.total, left) if left else 0
        self.UI_progress.Visibility = (Visibility.Visible if left
                                       else Visibility.Collapsed)
        if left:
            self.UI_progress.Maximum = self.total
            self.UI_progress.Value = self.total - left

    def _on_click(self, sender, e):
        """Remembers a deliberate minimize. BrandKit only."""
        EF_BrandWindow._on_click(self, sender, e)
        if self.WindowState == WindowState.Minimized:
            self.user_min = True

    def keep_visible(self, ours, state, took):
        """After a long step Windows may minimize the window or send Revit
        to the back. Only what changed during the step is corrected."""
        if self.closed:
            return
        if (self.WindowState == WindowState.Minimized and
                state != WindowState.Minimized and not self.user_min):
            self.WindowState = state
            self.Activate()
        elif (ours and took > 3 and state != WindowState.Minimized and
              not foreground_is_ours()):
            owner = WindowInteropHelper(self).Owner
            try:
                if _user32.IsIconic(ctypes.c_void_p(owner.ToInt64())):
                    _user32.ShowWindow(ctypes.c_void_p(owner.ToInt64()), 9)
            except Exception:
                pass
            self.Activate()

    def _raise(self):
        if self.closed:
            return
        if self.event.Raise() not in (ExternalEventRequest.Accepted,
                                      ExternalEventRequest.Pending):
            self.raised = False
            self.status(Message("busy"))

    def revit_step(self, uiapp):
        """One step in API context (called by the ExternalEvent)."""
        self.raised = False
        if self.closed:
            return
        action, self.action = self.action, None
        go_on = True
        ours, state = foreground_is_ours(), self.WindowState
        start = time.time()
        if state != WindowState.Minimized:
            self.user_min = False
        try:
            active = uiapp.ActiveUIDocument
            if not self.doc.IsValidObject:
                go_on = False
                self.status(Message("doc_closed"))
            elif active is None or not active.Document.Equals(self.doc):
                go_on = False
                self.status(Message("other_doc", self.doc.Title))
            elif action:
                getattr(self, "do_" + action[0])(active, action[1])
            else:
                self._read_step()
        except Exception as ex:
            self.status(ex)
            if not action:
                self.to_measure = []        # do not repeat the same failure
            if action or not isinstance(ex, lr.Changed):
                TaskDialog.Show(u"Lazy Sheets", text(ex))
        if not (action and action[0] == "open"):
            took = time.time() - start
            self.Dispatcher.BeginInvoke(
                DispatcherPriority.ContextIdle,
                Action(lambda: self.keep_visible(ours, state, took)))
        if go_on:
            self.pump()

    def _read_step(self):
        """Title block, sizes or one image. Dequeued before reading, so a
        failure is not repeated forever."""
        if self.need_frame:
            self.need_frame = False
            fr = lr.read_frame(self.doc, self.tb()[1], self.folder)
            self.model.frame = fr["size"]
            self.first_number = fr["number"]
            self.frame_id = "f{0}".format(self.tb()[1])
            if fr["png"]:
                self.viewer.send_image(self.frame_id, fr["png"])
            self.status(Message("ready"))
            self.model.redistribute()
            self.refresh()
        elif self.to_measure:
            # a few at a time: the window responds between batches
            n, start = self.batch, time.time()
            keys, vids = [], set()      # a legend, once per sheet
            for k in self.to_measure:
                e = self.entries.get(k)
                if e is not None and len(keys) < n and (
                        e.kind == "table" or e.vid not in vids):
                    keys.append(k)
                    vids.add(e.vid)
            self.to_measure = [k for k in self.to_measure if k not in keys and
                               k in self.entries]
            items = [self.entries[k] for k in keys if k in self.entries]
            boxes = dict((e.key, e.box) for e in items)
            sizes, errors = lr.measure(self.doc, items, self.tb()[1],
                                       self.vp(), self.title_gap)
            for e in items:                 # the drawing stays put
                p = self.model.placed.get(e.key)    # when its title changes
                if p and boxes[e.key] and e.key in sizes:
                    p["x"] += boxes[e.key][0] - e.box[0]
                    p["y"] += boxes[e.key][1] - e.box[1]
            self.model.sizes.update(sizes)
            for e, msg in errors:
                self.problems[self.copies.get(e.key, e.key)] = msg
            bad = set(e.key for e, _ in errors)
            self.model.order = [k for k in self.model.order if k not in bad]
            took = time.time() - start
            if took < STEP_SECONDS / 2:
                self.batch = min(16, n * 2)
            elif took > STEP_SECONDS:
                self.batch = max(1, n // 2)
            if self.to_measure:
                return                  # placed when all are measured
            self.model.clear_history()
            self.model.redistribute()
            self.status(Message("ready"))
            self.queue_images()
            self.refresh()
        elif self.to_image:
            e = self.entries.get(self.to_image.pop(0))
            if e is not None:
                try:
                    if e.kind == "table":
                        t = lr.read_table(self.doc, e)
                        if t:
                            self.viewer.send({"type": "table", "table": t,
                                              "id": "t%d" % e.key})
                    else:
                        png = lr.export_image(
                            self.doc, to_element_id(e.vid), self.folder)
                        if png:
                            self.viewer.send_image("v%d" % e.vid, png)
                except Exception:
                    pass                    # the box with the name stays
            if not self.to_image:
                self.status(Message("ready"))

    # -----------------------------------------------------
    # ACTIONS IN REVIT
    # -----------------------------------------------------
    def do_reload(self, active, data):
        """Reads the model again; keeps order and locks."""
        self._set_entries(lr.collect(self.doc))
        m = self.model
        gone = [k for k in m.order if k not in self.entries]
        m.remove(gone)
        self.problems = {}
        self.seen = set()
        self.viewer.send({"type": "forget"})
        self.to_image = []
        self.to_measure = list(m.order)
        self.need_frame = True
        self.refresh()

    def do_open(self, active, sid):
        """Opens a created sheet."""
        sheet = self.doc.GetElement(to_element_id(sid))
        if sheet is None:
            self.status(Message("sheet_gone"))
        else:
            active.RequestViewChange(sheet)

    def do_create(self, active, data):
        """Creates the sheets and empties the list."""
        m = self.model
        used = lr.sheet_numbers(self.doc)
        nums = m.numbers(self.first_number, used)
        dup = [n for i, n in enumerate(nums) if n in used or n in nums[:i]]
        if dup:
            raise Message("same_number", u", ".join(dup))
        plan = []
        for s in range(m.count()):
            plan.append(dict(
                num=nums[s], name=m.meta[s]["name"],
                items=[(self.entries[k], m.placed[k]["x"], m.placed[k]["y"])
                       for k in m.on_sheet(s)]))
        try:
            ids = lr.create(self.doc, plan, self.tb()[1], self.vp(), m.frame,
                            self.title_gap)
        except lr.Changed as ex:
            self.do_reload(active, None)
            raise lr.Changed("not_created", ex)
        for sid, sh in zip(ids, plan):
            for e, _, _ in sh["items"]:
                self.created.append(Row(
                    sh["num"], self.doc.GetElement(to_element_id(sid)).Name,
                    e.name, e.kind, self._scale(e), "state_created", -1, sid))
        left = list(m.nofit)
        m.remove([k for k in m.order if k not in left])
        m.meta = []
        m.clear_history()
        self._set_entries(lr.collect(self.doc))
        self.first_number = nums[-1]        # the numbering goes on
        self.cur = 0
        self.UI_tab_list.IsChecked = True
        self.refresh()
        self.status(Message("created", len(ids)))
        active.RequestViewChange(self.doc.GetElement(to_element_id(ids[0])))

    # -----------------------------------------------------
    # SETTINGS
    # -----------------------------------------------------
    def pick_titleblock(self):
        """Applies the chosen title block with its saved margins and lines."""
        s = self.cfg.get("areas", {}).get(self.tb()[0], {})
        m = self.model
        mg = s.get("margins", DEFAULT_MARGINS)
        m.margins = dict(l=mg[0], t=mg[1], r=mg[2], b=mg[3])
        m.gap = tuple(s.get("gap", [5, 20]))
        m.lines = [[float(v) for v in z] for z in s.get("lines", [])]
        c = s.get("contour")
        m.contour = [tuple(p) for p in c] if c else None
        self.detected = None
        for p in m.placed.values():
            p["lock"] = False
        m.clear_history()
        m.frame = None                      # no editing until it is measured
        self._show_numbers()
        self.need_frame = True

    def _show_numbers(self):
        m = self.model
        vals = [m.margins[k] for k in "ltrb"] + list(m.gap)
        for tb, v in zip(self._number_boxes(), vals):
            tb.Text = fmt(v)

    def save(self):
        """Saves the settings of the current title block."""
        m = self.model
        name = self.tb()[0]
        self.cfg["tb"] = name
        self.cfg["vp"] = self.UI_vp.SelectedItem
        self.cfg["mode"] = m.mode
        area = self.cfg.setdefault("areas", {}).setdefault(name, {})
        area.update(margins=[m.margins[k] for k in "ltrb"], gap=list(m.gap),
                    lines=m.lines, contour=m.contour)
        save_cfg(self.cfg)

    def on_detected(self, margins):
        """Frame read from the title block image. Applied only once, and
        only if the margins are still the default ones."""
        self.detected = [round(v, 1) for v in margins]
        m = self.model
        area = self.cfg.setdefault("areas", {}).setdefault(self.tb()[0], {})
        if area.get("auto"):
            return
        area["auto"] = True
        if (m.contour is None and
                [m.margins[k] for k in "ltrb"] == DEFAULT_MARGINS):
            m.margins = dict(zip("ltrb", self.detected))
            self._show_numbers()
            m.redistribute()
            self.refresh()
            self.status(Message("frame_found"))
        self.save()

    def on_contour(self, pts):
        """Edited outline, or None to go back to the initial rectangle."""
        m = self.model
        if not m.set_contour(pts):
            self.refresh()
            return self.status(Message("outline_bad"))
        if pts is None and self.detected:
            m.margins = dict(zip("ltrb", self.detected))
            self._show_numbers()
        self.save()
        self.refresh()
        self.status(Message("outline_saved"))

    def on_titleblock(self, sender, e):
        """Another title block: measures the paper and releases the locks."""
        if self.UI_tb.SelectedIndex < 0:
            return
        self.pick_titleblock()
        self.save()
        self.pump()

    def on_viewport(self, sender, e):
        """Another title type: changes the size of the views."""
        m = self.model
        self.to_measure = list(m.order)
        for k in list(m.sizes):
            if k not in m.order:
                del m.sizes[k]
        self.save()
        self.pump()

    def on_mode(self, sender, e):
        """Several views per sheet / one view per sheet."""
        if self.loading:
            return
        self.model.mode = MODES[self.UI_mode.SelectedIndex][1]
        self.save()
        self.on_layout(None, None)

    def on_enter(self, sender, e):
        """Enter applies the text box."""
        if e.Key == Key.Enter:
            if sender in (self.UI_num, self.UI_name):
                self.on_meta(sender, None)
            elif sender is self.UI_gt or sender == self.UI_gt:
                self.on_title_gap(sender, None)
            else:
                self.on_numbers(sender, None)

    def on_numbers(self, sender, e):
        """Margins and spacing."""
        m = self.model
        old = [m.margins[k] for k in "ltrb"] + list(m.gap)
        try:
            new = [float(tb.Text.strip().replace(u",", u"."))
                   for tb in self._number_boxes()]
            if min(new) < 0:
                raise ValueError
        except ValueError:
            self._show_numbers()
            return self.status(Message("bad_number"))
        w, h = m.frame or (1e9, 1e9)
        if new[0] + new[2] >= w or new[1] + new[3] >= h:
            self._show_numbers()
            return self.status(Message("bad_margins"))
        if new == old:
            return
        m.margins = dict(zip("ltrb", new[:4]))
        m.gap = (new[4], new[5])
        self.save()
        self.on_layout(None, None)

    def on_title_gap(self, sender, e):
        """View-to-title distance: recalculated without measuring again."""
        try:
            gap = float(self.UI_gt.Text.strip().replace(u",", u"."))
            if not -200 <= gap <= 200:
                raise ValueError
        except ValueError:
            self.UI_gt.Text = fmt(self.title_gap)
            return self.status(Message("bad_title_gap"))
        if gap == self.title_gap:
            return
        self.title_gap = self.cfg["title_gap"] = gap
        m = self.model
        for k, en in self.entries.items():
            if en.box is None or en.label is None or k not in m.sizes:
                continue
            old = en.box
            m.sizes[k], en.box, en.label = layout.footprint(
                en.box, en.label, gap)
            p = m.placed.get(k)
            if p:                           # the drawing stays put
                p["x"] += old[0] - en.box[0]
                p["y"] += old[1] - en.box[1]
        m.clear_history()
        m.redistribute()
        self.save()
        self.refresh()

    def on_meta(self, sender, e):
        """Number and name of the sheet shown."""
        m = self.model
        if self.loading or not m.count():
            return
        nums = m.numbers(self.first_number, self.used)
        meta = m.meta[self.cur]
        num = self.UI_num.Text.strip()
        if num == nums[self.cur] and not meta["num"]:
            num = None                      # still automatic
        name = self.UI_name.Text.strip()
        if (num or None, name or None) == (meta["num"], meta["name"]):
            return
        m.set_meta(self.cur, num, name)
        self.refresh()

    # -----------------------------------------------------
    # LISTS
    # -----------------------------------------------------
    @staticmethod
    def _text(s):
        """One-line text (TextBlock: '_' is not an access key)."""
        t = TextBlock()
        t.Text = s
        t.TextTrimming = TextTrimming.CharacterEllipsis
        t.ToolTip = s
        return t

    def visible_keys(self):
        """Available items after filter and search."""
        kind = KINDS[max(0, self.UI_kind.SelectedIndex)][1]
        find = (self.UI_search.Text or u"").strip().lower()
        order = set(self.model.order)
        return [k for k in self.sorted_keys if k not in order and
                (kind is None or self.entries[k].kind == kind) and
                find in self.entries[k].name.lower()]

    def on_kind(self, sender, e):
        """Filter by kind."""
        if not self.loading:
            self.show_available()

    def show_available(self):
        """List on the left."""
        self.UI_avail.Items.Clear()
        for k in self.visible_keys():
            e = self.entries[k]
            s = u"{0} · {1}".format(tr("kind_" + e.kind), e.name)
            n = len([c for c in self.model.order
                     if self.copies.get(c) == k])
            if n:
                s += u"  " + tr("in_list", n)
            elif e.used:
                s += u"  " + tr("on_sheet")
            if k in self.problems:
                s = u"⚠ " + s
            c = CheckBox()
            c.Content = self._text(s)
            c.Tag = k
            c.IsChecked = k in self.checked
            c.Click += self.on_check
            if k in self.problems:
                c.ToolTip = text(self.problems[k])
            self.UI_avail.Items.Add(c)

    def on_check(self, sender, e):
        """Checkbox of an item."""
        k = int(sender.Tag)
        if sender.IsChecked:
            self.checked.add(k)
        else:
            self.checked.discard(k)

    def check_visible(self, on):
        """All / None, on the filtered items."""
        keys = set(self.visible_keys())
        self.checked = self.checked | keys if on else self.checked - keys
        self.show_available()

    def on_add(self, sender, e):
        """Adds the ticked items at the end of the order."""
        m = self.model
        keys = [k for k in self.sorted_keys
                if k in self.checked and k not in m.order]
        if not keys:
            return self.status(Message("tick_one"))
        for k in keys:
            self.problems.pop(k, None)
        keys = [self.copy_legend(k) if self.entries[k].kind == "legend"
                else k for k in keys]
        self.checked = set()
        m.order.extend(keys)
        m.clear_history()
        self.to_measure = [k for k in m.order if k not in m.sizes]
        if not self.to_measure:
            m.redistribute()
            self.queue_images()
        self.refresh()
        self.pump()

    def copy_legend(self, key):
        """New placement of a legend; the original stays in the list."""
        new = self.next_key
        self.next_key += 1
        self.copies[new] = self.copies.get(key, key)
        self.entries[new] = self.entries[key].clone(new)
        self.model.group[new] = self.entries[key].vid
        return new

    def queue_images(self):
        """Images and tables not requested yet (one per view)."""
        for k in self.model.order:
            e = self.entries[k]
            sid = ("t", k) if e.kind == "table" else ("v", e.vid)
            if sid not in self.seen and k in self.model.sizes:
                self.seen.add(sid)
                self.to_image.append(k)

    def selected(self):
        """Keys selected in the order list."""
        return [int(i.Tag) for i in self.UI_order.SelectedItems]

    def shift(self, step):
        """Moves the selected items up or down and redistributes."""
        sel = set(self.selected())
        m = self.model
        if not sel:
            return
        order = list(m.order)
        idx = range(len(order)) if step < 0 else range(len(order))[::-1]
        for i in idx:
            j = i + step
            if (order[i] in sel and 0 <= j < len(order) and
                    order[j] not in sel):
                order[i], order[j] = order[j], order[i]
        m.reorder(order, sel)
        self.refresh()

    def on_remove(self, sender, e):
        """Sends the selected items back to Available."""
        sel = self.selected()
        if sel:
            self.model.remove(sel)
            self.model.clear_history()
            self.refresh()

    def on_order_selected(self, sender, e):
        """Shows the sheet of the selected item."""
        if self.loading:
            return
        sel = self.selected()
        self.show_title(sel)
        p = self.model.placed.get(sel[0]) if len(sel) == 1 else None
        if p is not None and p["s"] != self.cur:
            self.cur = p["s"]
            self.show_sheets()

    def show_title(self, sel):
        """Title of the selected items (empty if they differ)."""
        was, self.loading = self.loading, True
        own = set(self.entries[k].vp_type for k in sel
                  if self.entries[k].kind != "table")
        self.UI_title.IsEnabled = bool(own)
        ids = [t[1] for t in self.titles]
        one = list(own)[0] if len(own) == 1 else -1
        self.UI_title.SelectedIndex = ids.index(one) if one in ids else -1
        self.loading = was

    def on_title(self, sender, e):
        """Own viewport type for the selected items."""
        i = self.UI_title.SelectedIndex
        if not self.loading and i >= 0:
            self.set_title(self.selected(), self.titles[i][1])

    def set_title(self, keys, type_id):
        """Assigns the type (None = general) and measures only those again."""
        keys = [k for k in keys if self.entries[k].kind != "table" and
                self.entries[k].vp_type != type_id]
        if not keys:
            return
        for k in keys:
            self.entries[k].vp_type = type_id
        self.to_measure += [k for k in keys if k not in self.to_measure]
        self.refresh()
        self.pump()

    def title_note(self, e):
        """Mark in the order list."""
        if e.vp_type is None or e.kind == "table":
            return u""
        names = dict((t[1], t[0]) for t in self.titles)
        return u" · {0}".format(text(names.get(e.vp_type, u"?")).lower())

    # -----------------------------------------------------
    # DRAWING
    # -----------------------------------------------------
    def status(self, said):
        """Message at the bottom. It is kept, to translate it later."""
        self.said = said
        self.UI_status.Text = text(said)

    def _scale(self, e):
        return u"1:{0}".format(e.scale) if e.scale else u"-"

    def refresh(self):
        """Lists, preview and table. Keeps the selection."""
        select = set(self.selected())
        was, self.loading = self.loading, True
        m = self.model
        self.show_available()
        self.UI_order.Items.Clear()
        for i, k in enumerate(m.order):
            it = ListBoxItem()
            p = m.placed.get(k)
            row = DockPanel()               # the sheet number is never trimmed
            to = TextBlock()
            to.Text = u"→ {0}".format(p["s"] + 1) if p else u"–"
            to.Margin = Thickness(8, 0, 0, 0)
            DockPanel.SetDock(to, Dock.Right)
            row.Children.Add(to)
            row.Children.Add(self._text(u"{0}. {1}{2}".format(
                i + 1, self.entries[k].name,
                self.title_note(self.entries[k]))))
            it.Content = row
            it.HorizontalContentAlignment = HorizontalAlignment.Stretch
            it.Tag = k
            it.IsSelected = k in select
            self.UI_order.Items.Add(it)
        lines = []
        if m.nofit:
            lines.append(tr("no_fit"))
            lines += [u"{0} ({1:.0f} × {2:.0f} mm)".format(
                self.entries[k].name, *m.sizes[k]) for k in m.nofit]
        bad = [k for k in self.problems if k in self.entries]
        if bad:
            lines.append(tr("no_place"))
            lines += [u"{0}: {1}".format(self.entries[k].name,
                                         text(self.problems[k]))
                      for k in bad]
        self.UI_nofit.Text = u"\n".join(lines)
        self.UI_nofit.ToolTip = u"\n".join(lines) or None
        self.UI_nofit.Visibility = (Visibility.Visible if lines
                                    else Visibility.Collapsed)
        self.show_title(self.selected())
        self.loading = was
        self.show_sheets()

    def show_sheets(self):
        """Preview, sheet table, number and name."""
        was, self.loading = self.loading, True
        m = self.model
        n = m.count()
        m._fit_meta()
        self.cur = max(0, min(self.cur, n - 1))
        nums = m.numbers(self.first_number, self.used)
        errs = m.errors()
        sheets, rows = [], []
        for s in range(n):
            name = m.meta[s]["name"] or u""
            items = []
            for k in m.on_sheet(s):
                e, (x, y, w, h) = self.entries[k], m.rect(k)
                err = errs.get(k)
                items.append(dict(
                    key=k, vid=e.vid, name=e.name, title=e.title, x=x, y=y,
                    w=w, h=h, box=e.box, label=e.label,
                    err=tr(err) if err else u"", kind=e.kind,
                    lock=m.placed[k]["lock"], scale=e.scale))
                rows.append(Row(nums[s], name, e.name, e.kind,
                                self._scale(e), err or "state_pending", s))
            sheets.append(dict(num=nums[s], name=name, items=items))
        self.UI_grid.ItemsSource = rows + self.created
        if m.frame:
            self.viewer.send(dict(
                type="state", frame=list(m.frame), frameId=self.frame_id,
                bounds=list(m.bounds()), outline=m.outline(),
                own=m.contour is not None, gap=list(m.gap), lines=m.lines,
                sheets=sheets, cur=self.cur, undo=m.can_undo(),
                redo=m.can_redo()))
        self.UI_num.IsEnabled = self.UI_name.IsEnabled = n > 0
        self.UI_num.Text = nums[self.cur] if n else u""
        self.UI_name.Text = (m.meta[self.cur]["name"] or u"") if n else u""
        self.UI_create.IsEnabled = n > 0
        for tb in self._number_boxes()[:4]:     # not used with an own outline
            tb.IsEnabled = m.contour is None
        self.loading = was

    # -----------------------------------------------------
    # BUTTONS AND WEB
    # -----------------------------------------------------
    def on_layout(self, sender, e):
        """Redistribute."""
        self.model.mark()
        self.model.redistribute()
        self.refresh()

    def on_tab(self, sender, e):
        """Preview / Sheets."""
        prev = bool(self.UI_tab_prev.IsChecked)
        self.UI_pane_prev.Visibility = (Visibility.Visible if prev
                                        else Visibility.Collapsed)
        self.UI_grid.Visibility = (Visibility.Collapsed if prev
                                   else Visibility.Visible)

    def on_grid(self, sender, e):
        """Double click: opens the created sheet or shows the planned one."""
        row = self.UI_grid.SelectedItem
        if row is None:
            return
        if row.sid is not None:
            return self.ask("open", row.sid)
        self.cur = row.sheet
        self.UI_tab_prev.IsChecked = True
        self.show_sheets()

    def on_create(self, sender, e):
        """Checks and creates."""
        m = self.model
        if self.to_measure or self.need_frame or m.frame is None:
            return self.status(Message("wait"))
        errs = m.errors()
        if errs:
            k = sorted(errs, key=lambda i: m.placed[i]["s"])[0]
            self.cur = m.placed[k]["s"]
            self.UI_tab_prev.IsChecked = True
            self.show_sheets()
            return self.status(Message("fix_red", u" · ".join(
                self.entries[i].name for i in list(errs)[:4])))
        self.ask("create")

    def on_web(self, msg):
        """Gestures of the preview."""
        kind, m = msg.get("type"), self.model
        if m.frame is None:
            return
        key = msg.get("key")
        if key is not None:
            key = int(key)
            if key not in m.placed:
                return
        if kind == "move":
            m.move(key, msg["x"], msg["y"])
        elif kind == "send":
            m.send(key, int(msg["sheet"]))
            self.cur = m.placed[key]["s"]
        elif kind == "repeat":
            if self.entries[key].kind != "legend":
                return
            vid = self.entries[key].vid
            to = [s for s in sorted(set(int(i) for i in msg["sheets"]))
                  if 0 <= s < m.count() and
                  vid not in [self.entries[k].vid for k in m.on_sheet(s)]]
            if not to:
                return
            copies = [(self.copy_legend(key), s) for s in to]
            m.repeat(key, copies, bool(msg["same"]))
            errs = m.errors()
            bad = [str(s + 1) for k, s in copies if k in errs]
            self.status(Message("repeated_hit" if bad else "repeated",
                                len(to), u", ".join(bad)))
        elif kind == "unlock":
            m.unlock(key)
        elif kind == "remove":
            m.remove([key])
            m.clear_history()
        elif kind == "detected":
            if msg["id"] == self.frame_id:
                self.on_detected(msg["margins"])
            return
        elif kind == "contour":
            return self.on_contour(msg["pts"])
        elif kind == "lines":
            m.set_lines(msg["lines"])
            self.save()
            self.status(Message("lines_saved"))
        elif kind in ("undo", "redo"):
            getattr(m, kind)()
            self.save()
        elif kind == "sheet":
            self.cur = int(msg["i"])
            return self.show_sheets()
        else:
            return
        self.refresh()

    def on_closed(self, sender, e):
        """Releases the viewer and the temporary folder."""
        self.closed = True
        self.viewer.dispose()
        lr.drop_folder(self.folder)
        if self.handler.window is self:
            self.handler.window = None


def main():
    """Initial checks and window."""
    doc = revit.doc
    lang.use(load_cfg().get("lang"))
    if not lr.titleblocks(doc):
        return forms.alert(tr("no_titleblock"))
    if not lr.viewport_types(doc):
        return forms.alert(tr("no_viewport"))
    handler = LazyHandler()
    LazyWindow(doc, handler, ExternalEvent.Create(handler))


main()

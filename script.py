# -*- coding: utf-8 -*-
# Lazy Sheets: planos con vista previa. Titulo, autor y descripcion: bundle.yaml
__version__ = "v1.12"
__persistentengine__ = True

import io
import json
import os
import sys
import time

from _brandkit import EF_BrandWindow          # primero: carga los ensamblados WPF

from Autodesk.Revit.UI import (ExternalEvent, ExternalEventRequest,
                               IExternalEventHandler, TaskDialog)

from System import Action
from System.Windows import (HorizontalAlignment, TextTrimming, Thickness,
                            Visibility, WindowState)
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Controls import (CheckBox, Dock, DockPanel, ListBoxItem,
                                     TextBlock)
from System.Windows.Input import Key
from System.Windows.Threading import DispatcherPriority

from pyrevit import revit, forms

HERE = os.path.dirname(os.path.abspath(__file__))
PATH_SCRIPTS = os.path.join(HERE, "scripts")
if PATH_SCRIPTS not in sys.path:
    sys.path.insert(0, PATH_SCRIPTS)

# motor persistente: se recargan siempre
import lzs_layout                                               # noqa: E402
import lzs_utils                                                # noqa: E402
import lzs_revit                                                # noqa: E402
import lzs_web                                                  # noqa: E402
for _mod in (lzs_layout, lzs_utils, lzs_revit, lzs_web):
    reload(_mod)                                                # noqa: F821 (IronPython 2)

import lzs_layout as layout                                     # noqa: E402
import lzs_revit as lr                                          # noqa: E402
import lzs_web as web                                           # noqa: E402
from lzs_utils import to_element_id                             # noqa: E402

PATH_XAML = os.path.join(HERE, "xaml", "LazySheets.xaml")
PATH_WEB = os.path.join(HERE, "web")
PATH_CFG = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                        "pyRevit", "LazySheets.json")

MODES = [(u"Composición múltiple", "order"),
         (u"Composición individual", "single")]
KINDS = [(u"Todo", None), (u"Vistas", "view"), (u"Leyendas", "legend"),
         (u"Tablas", "table")]


def load_cfg():
    """Ajustes guardados en este equipo."""
    try:
        with io.open(PATH_CFG, encoding="utf-8") as f:
            return json.loads(f.read())
    except Exception:
        return {}


def save_cfg(cfg):
    """Guarda los ajustes (JSON solo ASCII)."""
    try:
        folder = os.path.dirname(PATH_CFG)
        if not os.path.isdir(folder):
            os.makedirs(folder)
        with io.open(PATH_CFG, "w", encoding="utf-8") as f:
            f.write(web.dumps(cfg))
    except Exception:
        pass


DEFAULT_MARGINS = [15, 15, 15, 15]
STEP_SECONDS = 1.5          # duracion buscada de cada bloque de medidas

try:
    import ctypes
    _user32 = ctypes.windll.user32
except Exception:
    _user32 = None


def foreground_is_ours():
    """True si la ventana activa de Windows es de este Revit."""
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


class Row(object):
    """Fila de la pestaña Planos."""

    def __init__(self, num, name, item, kind, scale, state, sheet, sid=None):
        self.num = num
        self.name = name
        self.item = item
        self.kind = kind
        self.scale = scale
        self.state = state
        self.sheet = sheet          # indice del plano por crear
        self.sid = sid              # id del plano ya creado


class LazyHandler(IExternalEventHandler):
    """Unico punto que toca Revit; un paso corto por llamada."""

    def __init__(self):
        self.window = None

    def Execute(self, uiapp):
        w = self.window
        if w is not None:
            w.revit_step(uiapp)

    def GetName(self):
        return "Lazy Sheets"


class LazyWindow(EF_BrandWindow):
    """Ventana principal (no modal)."""
    tool_name = u"Lazy Sheets"
    tool_version = __version__

    def __init__(self, doc, handler, event):
        EF_BrandWindow.__init__(self, PATH_XAML, webview2_support=True)
        self.doc = doc
        self.handler = handler
        self.event = event
        self.folder = lr.new_folder()
        self.cfg = load_cfg()
        self.title_gap = float(self.cfg.get("title_gap", 0))

        self.model = layout.Model()
        self.entries = {}           # key -> Entry
        self.next_key = 0
        self.copies = {}            # leyenda colocada -> su clave de lista
        self.checked = set()        # keys marcadas en Disponibles
        self.cur = 0
        self.first_number = "1"
        self.frame_id = ""
        self.created = []           # filas de planos ya creados
        self.problems = {}          # key -> motivo (no se pudo medir)

        self.action = None          # (nombre, dato) pedido por un boton
        self.need_frame = False
        self.to_measure = []
        self.to_image = []
        self.total = 0              # elementos de la tanda (barra de avance)
        self.batch = 1              # cuantos se miden por paso
        self.detected = None        # margenes del marco del membrete
        self.seen = set()           # keys con imagen o tabla ya pedida
        self.closed = False
        self.user_min = False       # minimizada a proposito
        self.raised = False
        self.loading = True

        self.tbs = lr.titleblocks(doc)
        self.vps = lr.viewport_types(doc)
        self.no_title = lr.no_title_type(doc, self.vps)
        self._fill()
        self._set_entries(lr.collect(doc))
        self.viewer = web.WebViewer(self.UI_web_host, self.UI_web_msg,
                                    PATH_WEB, on_message=self.on_web)
        self._wire()
        self.loading = False
        self.pick_titleblock()
        handler.window = self
        self.Closed += self.on_closed
        self.refresh()
        self.Show()
        self.pump()

    # -----------------------------------------------------
    # CONSTRUCCION
    # -----------------------------------------------------
    def _fill(self):
        """Combos y valores guardados."""
        def combo(cb, items, saved):
            for it in items:
                cb.Items.Add(it[0])
            names = [i[0] for i in items]
            cb.SelectedIndex = names.index(saved) if saved in names else 0

        combo(self.UI_tb, self.tbs, self.cfg.get("tb"))
        combo(self.UI_vp, self.vps, self.cfg.get("vp"))
        combo(self.UI_mode, MODES, self.cfg.get("mode"))
        combo(self.UI_kind, KINDS, None)
        self.titles = [(u"General (Tipo de viewport)", None)]
        if self.no_title is not None:
            self.titles.append((u"Sin título", self.no_title))
        self.titles += [v for v in self.vps if v[1] != self.no_title]
        combo(self.UI_title, self.titles, None)
        self.model.mode = MODES[self.UI_mode.SelectedIndex][1]
        self.UI_gt.Text = fmt(self.title_gap)

    def _wire(self):
        """Eventos."""
        self.UI_tb.SelectionChanged += self.on_titleblock
        self.UI_vp.SelectionChanged += self.on_viewport
        self.UI_mode.SelectionChanged += self.on_mode
        self.UI_kind.SelectionChanged += lambda s, e: self.show_available()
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
        """Esc no cierra: se perderia lo acomodado."""

    def _set_entries(self, entries):
        """Lista leida del modelo; conserva la clave de lo que sigue igual."""
        old = dict((e.uid, k) for k, e in self.entries.items()
                   if k not in self.copies)
        before, self.entries = self.entries, {}
        for e in entries:
            key = old.get(e.uid)
            if key is None:
                key = self.next_key
                self.next_key += 1
            else:                       # medida anterior hasta volver a medir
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
            else:                           # la leyenda ya no existe
                del self.copies[k]
        self.checked &= set(self.entries)
        self.used = lr.sheet_numbers(self.doc)

    def tb(self):
        """(texto, id) del membrete elegido."""
        return self.tbs[self.UI_tb.SelectedIndex]

    def vp(self):
        """Id del tipo de viewport, o None."""
        i = self.UI_vp.SelectedIndex
        return self.vps[i][1] if i >= 0 else None

    # -----------------------------------------------------
    # COLA HACIA REVIT
    # -----------------------------------------------------
    def ask(self, name, data=None):
        """Accion de un boton: tiene prioridad sobre las lecturas."""
        self.action = (name, data)
        self.pump()

    def pending(self):
        """Que falta por leer (texto), o None."""
        if self.action:
            return {"create": u"Creando planos…",
                    "reload": u"Leyendo el modelo…"}.get(self.action[0], u"")
        if self.need_frame:
            return u"Leyendo el membrete…"
        if self.model.frame is None:
            return None
        if self.to_measure:
            return u"Midiendo: faltan {0}…".format(len(self.to_measure))
        if self.to_image:
            return u"Generando imágenes: faltan {0}…".format(
                len(self.to_image))
        return None

    def pump(self):
        """Pide el siguiente paso cuando la ventana ya esta pintada."""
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
        """Barra de avance: medir y generar imagen cuentan por separado."""
        left = 2 * len(self.to_measure) + len(self.to_image)
        self.total = max(self.total, left) if left else 0
        self.UI_progress.Visibility = (Visibility.Visible if left
                                       else Visibility.Collapsed)
        if left:
            self.UI_progress.Maximum = self.total
            self.UI_progress.Value = self.total - left

    def _on_click(self, sender, e):
        """Recuerda si se minimizo a proposito. Solo con BrandKit."""
        EF_BrandWindow._on_click(self, sender, e)
        if self.WindowState == WindowState.Minimized:
            self.user_min = True

    def keep_visible(self, ours, state, took):
        """Tras un paso largo Windows puede minimizar la ventana o mandar
        Revit atras. Solo se corrige lo que cambio durante el paso."""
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
            self.status(u"Revit está ocupado. Termina el comando activo y "
                        u"pulsa Actualizar.")

    def revit_step(self, uiapp):
        """Un paso en contexto de API (lo llama el ExternalEvent)."""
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
                self.status(u"El proyecto se cerró. Cierra esta ventana.")
            elif active is None or not active.Document.Equals(self.doc):
                go_on = False
                self.status(u"Vuelve al proyecto «{0}» y pulsa "
                            u"Actualizar.".format(self.doc.Title))
            elif action:
                getattr(self, "do_" + action[0])(active, action[1])
            else:
                self._read_step()
        except Exception as ex:
            self.status(u"{0}".format(ex))
            if not action:
                self.to_measure = []        # no repetir el mismo fallo
            if action or not isinstance(ex, lr.Changed):
                TaskDialog.Show(self.tool_name, u"{0}".format(ex))
        if not (action and action[0] == "open"):
            took = time.time() - start
            self.Dispatcher.BeginInvoke(
                DispatcherPriority.ContextIdle,
                Action(lambda: self.keep_visible(ours, state, took)))
        if go_on:
            self.pump()

    def _read_step(self):
        """Membrete, medidas o una imagen. Se descuenta antes de leer: un
        fallo no se repite sin fin."""
        if self.need_frame:
            self.need_frame = False
            fr = lr.read_frame(self.doc, self.tb()[1], self.folder)
            self.model.frame = fr["size"]
            self.first_number = fr["number"]
            self.frame_id = "f{0}".format(self.tb()[1])
            if fr["png"]:
                self.viewer.send_image(self.frame_id, fr["png"])
            self.status(u"Listo.")
            self.model.redistribute()
            self.refresh()
        elif self.to_measure:
            # pocos cada vez: la ventana responde entre bloque y bloque
            n, start = self.batch, time.time()
            keys, vids = [], set()      # una leyenda, una vez por plano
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
            for e in items:                 # el dibujo no se mueve al
                p = self.model.placed.get(e.key)    # cambiar el titulo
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
                return                  # se coloca al terminar
            self.model.clear_history()
            self.model.redistribute()
            self.status(u"Listo.")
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
                    pass                    # queda el recuadro con el nombre
            if not self.to_image:
                self.status(u"Listo.")

    # -----------------------------------------------------
    # ACCIONES EN REVIT
    # -----------------------------------------------------
    def do_reload(self, active, data):
        """Vuelve a leer el modelo; conserva orden y candados."""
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
        """Abre un plano creado."""
        sheet = self.doc.GetElement(to_element_id(sid))
        if sheet is None:
            self.status(u"Ese plano ya no existe.")
        else:
            active.RequestViewChange(sheet)

    def do_create(self, active, data):
        """Crea los planos y vacia la lista."""
        m = self.model
        used = lr.sheet_numbers(self.doc)
        nums = m.numbers(self.first_number, used)
        dup = [n for i, n in enumerate(nums) if n in used or n in nums[:i]]
        if dup:
            raise ValueError(u"Número de plano repetido: {0}. Cámbialo en la "
                             u"casilla «Número».".format(u", ".join(dup)))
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
            raise lr.Changed(u"No se creó ningún plano: el modelo cambió. "
                             u"{0}\n\nLa vista previa se está actualizando; "
                             u"revísala y vuelve a crear.".format(ex))
        for sid, sh in zip(ids, plan):
            for e, _, _ in sh["items"]:
                self.created.append(Row(
                    sh["num"], self.doc.GetElement(to_element_id(sid)).Name,
                    e.name, lr.KIND_LABEL[e.kind], self._scale(e),
                    u"✔ Creado", -1, sid))
        left = list(m.nofit)
        m.remove([k for k in m.order if k not in left])
        m.meta = []
        m.clear_history()
        self._set_entries(lr.collect(self.doc))
        self.first_number = nums[-1]        # sigue la numeracion
        self.cur = 0
        self.UI_tab_list.IsChecked = True
        self.refresh()
        self.status(u"{0} plano(s) creados. Doble clic en la tabla para "
                    u"abrirlos; Ctrl+Z en Revit los revierte.".format(len(ids)))
        active.RequestViewChange(self.doc.GetElement(to_element_id(ids[0])))

    # -----------------------------------------------------
    # AJUSTES
    # -----------------------------------------------------
    def pick_titleblock(self):
        """Aplica el membrete elegido con sus margenes y lineas guardados."""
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
        m.frame = None                      # sin editar hasta medirlo
        self._show_numbers()
        self.need_frame = True

    def _show_numbers(self):
        m = self.model
        vals = [m.margins[k] for k in "ltrb"] + list(m.gap)
        for tb, v in zip(self._number_boxes(), vals):
            tb.Text = fmt(v)

    def save(self):
        """Guarda los ajustes del membrete actual."""
        m = self.model
        name = self.tb()[0]
        self.cfg["tb"] = name
        self.cfg["vp"] = self.UI_vp.SelectedItem
        self.cfg["mode"] = self.UI_mode.SelectedItem
        area = self.cfg.setdefault("areas", {}).setdefault(name, {})
        area.update(margins=[m.margins[k] for k in "ltrb"], gap=list(m.gap),
                    lines=m.lines, contour=m.contour)
        save_cfg(self.cfg)

    def on_detected(self, margins):
        """Marco leido en la imagen del membrete. Se aplica solo una vez y
        si los margenes siguen siendo los de fabrica."""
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
            self.status(u"Área inicial tomada del marco del membrete.")
        self.save()

    def on_contour(self, pts):
        """Contorno editado, o None para volver al rectangulo inicial."""
        m = self.model
        if not m.set_contour(pts):
            self.refresh()
            return self.status(u"Ese contorno se cruza a sí mismo; se "
                               u"mantiene el anterior.")
        if pts is None and self.detected:
            m.margins = dict(zip("ltrb", self.detected))
            self._show_numbers()
        self.save()
        self.refresh()
        self.status(u"Contorno guardado para este membrete. Pulsa "
                    u"Redistribuir para aplicarlo.")

    def on_titleblock(self, sender, e):
        """Otro membrete: mide el papel y suelta los candados."""
        if self.UI_tb.SelectedIndex < 0:
            return
        self.pick_titleblock()
        self.save()
        self.pump()

    def on_viewport(self, sender, e):
        """Otro tipo de titulo: cambia el tamaño de las vistas."""
        m = self.model
        self.to_measure = list(m.order)
        for k in list(m.sizes):
            if k not in m.order:
                del m.sizes[k]
        self.save()
        self.pump()

    def on_mode(self, sender, e):
        """Distribuir / un plano por vista."""
        self.model.mode = MODES[self.UI_mode.SelectedIndex][1]
        self.save()
        self.on_layout(None, None)

    def on_enter(self, sender, e):
        """Enter aplica la casilla."""
        if e.Key == Key.Enter:
            if sender in (self.UI_num, self.UI_name):
                self.on_meta(sender, None)
            elif sender is self.UI_gt or sender == self.UI_gt:
                self.on_title_gap(sender, None)
            else:
                self.on_numbers(sender, None)

    def on_numbers(self, sender, e):
        """Margenes y separaciones."""
        m = self.model
        old = [m.margins[k] for k in "ltrb"] + list(m.gap)
        try:
            new = [float(tb.Text.strip().replace(u",", u"."))
                   for tb in self._number_boxes()]
            if min(new) < 0:
                raise ValueError
        except ValueError:
            self._show_numbers()
            return self.status(u"Escribe un número en mm, cero o mayor.")
        w, h = m.frame or (1e9, 1e9)
        if new[0] + new[2] >= w or new[1] + new[3] >= h:
            self._show_numbers()
            return self.status(u"Los márgenes no dejan área útil.")
        if new == old:
            return
        m.margins = dict(zip("ltrb", new[:4]))
        m.gap = (new[4], new[5])
        self.save()
        self.on_layout(None, None)

    def on_title_gap(self, sender, e):
        """Distancia vista-titulo: se recalcula sin volver a medir."""
        try:
            gap = float(self.UI_gt.Text.strip().replace(u",", u"."))
            if not -200 <= gap <= 200:
                raise ValueError
        except ValueError:
            self.UI_gt.Text = fmt(self.title_gap)
            return self.status(u"Escribe un número entre -200 y 200 mm.")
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
            if p:                           # el dibujo no se mueve
                p["x"] += old[0] - en.box[0]
                p["y"] += old[1] - en.box[1]
        m.clear_history()
        m.redistribute()
        self.save()
        self.refresh()

    def on_meta(self, sender, e):
        """Numero y nombre del plano mostrado."""
        m = self.model
        if self.loading or not m.count():
            return
        nums = m.numbers(self.first_number, self.used)
        meta = m.meta[self.cur]
        num = self.UI_num.Text.strip()
        if num == nums[self.cur] and not meta["num"]:
            num = None                      # sigue siendo automatico
        name = self.UI_name.Text.strip()
        if (num or None, name or None) == (meta["num"], meta["name"]):
            return
        m.set_meta(self.cur, num, name)
        self.refresh()

    # -----------------------------------------------------
    # LISTAS
    # -----------------------------------------------------
    @staticmethod
    def _text(s):
        """Texto en una linea (TextBlock: '_' no es tecla de acceso)."""
        t = TextBlock()
        t.Text = s
        t.TextTrimming = TextTrimming.CharacterEllipsis
        t.ToolTip = s
        return t

    def visible_keys(self):
        """Disponibles segun filtro y busqueda."""
        kind = KINDS[max(0, self.UI_kind.SelectedIndex)][1]
        text = (self.UI_search.Text or u"").strip().lower()
        order = set(self.model.order)
        return [k for k in self.sorted_keys if k not in order and
                (kind is None or self.entries[k].kind == kind) and
                text in self.entries[k].name.lower()]

    def show_available(self):
        """Lista de la izquierda."""
        self.UI_avail.Items.Clear()
        for k in self.visible_keys():
            e = self.entries[k]
            s = u"{0} · {1}".format(lr.KIND_LABEL[e.kind], e.name)
            n = len([c for c in self.model.order
                     if self.copies.get(c) == k])
            if n:
                s += u"  (en la lista ×{0})".format(n)
            elif e.used:
                s += u"  (ya en plano)"
            if k in self.problems:
                s = u"⚠ " + s
            c = CheckBox()
            c.Content = self._text(s)
            c.Tag = k
            c.IsChecked = k in self.checked
            c.Click += self.on_check
            if k in self.problems:
                c.ToolTip = self.problems[k]
            self.UI_avail.Items.Add(c)

    def on_check(self, sender, e):
        """Casilla de un elemento."""
        k = int(sender.Tag)
        if sender.IsChecked:
            self.checked.add(k)
        else:
            self.checked.discard(k)

    def check_visible(self, on):
        """Todos / Ninguno, sobre lo filtrado."""
        keys = set(self.visible_keys())
        self.checked = self.checked | keys if on else self.checked - keys
        self.show_available()

    def on_add(self, sender, e):
        """Agrega los marcados al final del orden."""
        m = self.model
        keys = [k for k in self.sorted_keys
                if k in self.checked and k not in m.order]
        if not keys:
            return self.status(u"Marca al menos una vista o tabla.")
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
        """Nueva colocacion de una leyenda; la original sigue en la lista."""
        new = self.next_key
        self.next_key += 1
        self.copies[new] = self.copies.get(key, key)
        self.entries[new] = self.entries[key].clone(new)
        self.model.group[new] = self.entries[key].vid
        return new

    def queue_images(self):
        """Imagenes y tablas que aun no se pidieron (una por vista)."""
        for k in self.model.order:
            e = self.entries[k]
            sid = ("t", k) if e.kind == "table" else ("v", e.vid)
            if sid not in self.seen and k in self.model.sizes:
                self.seen.add(sid)
                self.to_image.append(k)

    def selected(self):
        """Claves elegidas en la lista de orden."""
        return [int(i.Tag) for i in self.UI_order.SelectedItems]

    def shift(self, step):
        """Sube o baja los elegidos y redistribuye."""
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
        """Devuelve los elegidos a Disponibles."""
        sel = self.selected()
        if sel:
            self.model.remove(sel)
            self.model.clear_history()
            self.refresh()

    def on_order_selected(self, sender, e):
        """Muestra el plano del elemento elegido."""
        if self.loading:
            return
        sel = self.selected()
        self.show_title(sel)
        p = self.model.placed.get(sel[0]) if len(sel) == 1 else None
        if p is not None and p["s"] != self.cur:
            self.cur = p["s"]
            self.show_sheets()

    def show_title(self, sel):
        """Titulo de los elegidos (vacio si no coinciden)."""
        was, self.loading = self.loading, True
        own = set(self.entries[k].vp_type for k in sel
                  if self.entries[k].kind != "table")
        self.UI_title.IsEnabled = bool(own)
        ids = [t[1] for t in self.titles]
        one = list(own)[0] if len(own) == 1 else -1
        self.UI_title.SelectedIndex = ids.index(one) if one in ids else -1
        self.loading = was

    def on_title(self, sender, e):
        """Tipo de viewport propio para los elegidos."""
        i = self.UI_title.SelectedIndex
        if not self.loading and i >= 0:
            self.set_title(self.selected(), self.titles[i][1])

    def set_title(self, keys, type_id):
        """Asigna el tipo (None = general) y vuelve a medir solo esos."""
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
        """Marca en la lista de orden."""
        if e.vp_type is None or e.kind == "table":
            return u""
        return u" · {0}".format(dict((t[1], t[0]) for t in self.titles)
                                .get(e.vp_type, u"?").lower())

    # -----------------------------------------------------
    # PINTAR
    # -----------------------------------------------------
    def status(self, text):
        """Mensaje inferior."""
        self.UI_status.Text = text

    def _scale(self, e):
        return u"1:{0}".format(e.scale) if e.scale else u"-"

    def refresh(self):
        """Listas, vista previa y tabla. Conserva la seleccion."""
        select = set(self.selected())
        was, self.loading = self.loading, True
        m = self.model
        self.show_available()
        self.UI_order.Items.Clear()
        for i, k in enumerate(m.order):
            it = ListBoxItem()
            p = m.placed.get(k)
            row = DockPanel()               # el plano no se recorta nunca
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
            lines.append(u"No caben ni en un plano vacío:")
            lines += [u"{0} ({1:.0f} × {2:.0f} mm)".format(
                self.entries[k].name, *m.sizes[k]) for k in m.nofit]
        bad = [k for k in self.problems if k in self.entries]
        if bad:
            lines.append(u"No se pueden colocar:")
            lines += [u"{0}: {1}".format(self.entries[k].name,
                                         self.problems[k]) for k in bad]
        self.UI_nofit.Text = u"\n".join(lines)
        self.UI_nofit.ToolTip = u"\n".join(lines) or None
        self.UI_nofit.Visibility = (Visibility.Visible if lines
                                    else Visibility.Collapsed)
        self.show_title(self.selected())
        self.loading = was
        self.show_sheets()

    def show_sheets(self):
        """Vista previa, tabla de planos, numero y nombre."""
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
                err = errs.get(k, u"")
                items.append(dict(
                    key=k, vid=e.vid, name=e.name, title=e.title, x=x, y=y,
                    w=w, h=h, box=e.box, label=e.label, err=err,
                    lock=m.placed[k]["lock"], scale=e.scale, kind=e.kind))
                rows.append(Row(nums[s], name, e.name, lr.KIND_LABEL[e.kind],
                                self._scale(e), err or u"Por crear", s))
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
        for tb in self._number_boxes()[:4]:     # con contorno no se usan
            tb.IsEnabled = m.contour is None
        self.loading = was

    # -----------------------------------------------------
    # BOTONES Y WEB
    # -----------------------------------------------------
    def on_layout(self, sender, e):
        """Redistribuir."""
        self.model.mark()
        self.model.redistribute()
        self.refresh()

    def on_tab(self, sender, e):
        """Vista previa / Planos."""
        prev = bool(self.UI_tab_prev.IsChecked)
        self.UI_pane_prev.Visibility = (Visibility.Visible if prev
                                        else Visibility.Collapsed)
        self.UI_grid.Visibility = (Visibility.Collapsed if prev
                                   else Visibility.Visible)

    def on_grid(self, sender, e):
        """Doble clic: abre el plano creado o muestra el previsto."""
        row = self.UI_grid.SelectedItem
        if row is None:
            return
        if row.sid is not None:
            return self.ask("open", row.sid)
        self.cur = row.sheet
        self.UI_tab_prev.IsChecked = True
        self.show_sheets()

    def on_create(self, sender, e):
        """Comprueba y crea."""
        m = self.model
        if self.to_measure or self.need_frame or m.frame is None:
            return self.status(u"Espera a que terminen las medidas.")
        errs = m.errors()
        if errs:
            k = sorted(errs, key=lambda i: m.placed[i]["s"])[0]
            self.cur = m.placed[k]["s"]
            self.UI_tab_prev.IsChecked = True
            self.show_sheets()
            return self.status(u"Corrige primero lo marcado en rojo: " +
                               u" · ".join(self.entries[i].name
                                           for i in list(errs)[:4]))
        self.ask("create")

    def on_web(self, msg):
        """Gestos de la vista previa."""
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
            text = u"Leyenda repetida en {0} plano(s).".format(len(to))
            if bad:
                text += (u" Choca en: {0}. Pulsa Redistribuir para que lo "
                         u"demás le haga sitio, o muévela.").format(
                             u", ".join(bad))
            self.status(text)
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
            self.status(u"Líneas divisorias guardadas para este membrete.")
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
        """Libera el visor y la carpeta temporal."""
        self.closed = True
        self.viewer.dispose()
        lr.drop_folder(self.folder)
        if self.handler.window is self:
            self.handler.window = None


def main():
    """Comprobaciones previas y ventana."""
    doc = revit.doc
    if not lr.titleblocks(doc):
        return forms.alert(u"Carga primero una familia de membrete "
                           u"en el proyecto.")
    if not lr.viewport_types(doc):
        return forms.alert(u"El proyecto no tiene tipos de viewport.")
    handler = LazyHandler()
    LazyWindow(doc, handler, ExternalEvent.Create(handler))


main()

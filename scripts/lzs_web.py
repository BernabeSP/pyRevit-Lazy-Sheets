# -*- coding: utf-8 -*-
"""Vista previa web (WebView2). Mismo patron que Vista 3D Etiquetada Web."""
import json
import os
import time

import clr
from System import Action, AppDomain, Convert
from System.IO import File
from System.Threading.Tasks import Task
from System.Windows import Visibility

CORE_DLL = "Microsoft.Web.WebView2.Core"
WPF_DLL = "Microsoft.Web.WebView2.Wpf"


# ---------------------------------------------------------
# CARGA DE WEBVIEW2: Revit trae su propia Core; Wpf y Core de la misma carpeta
# ---------------------------------------------------------
def _loaded(name):
    """Ensamblado ya cargado en Revit, o None."""
    for a in AppDomain.CurrentDomain.GetAssemblies():
        try:
            if a.GetName().Name == name:
                return a
        except Exception:
            pass
    return None


def _load_webview2():
    """Si Core ya esta cargada, toma Wpf de su carpeta (versiones iguales)."""
    core_asm = _loaded(CORE_DLL)
    if core_asm is not None and _loaded(WPF_DLL) is None:
        try:
            cand = os.path.join(os.path.dirname(core_asm.Location),
                                WPF_DLL + ".dll")
            if os.path.isfile(cand):
                clr.AddReferenceToFileAndPath(cand)
        except Exception:
            pass
    for name in (CORE_DLL, WPF_DLL):
        asm = _loaded(name)
        clr.AddReference(asm if asm is not None else name)


def webview2_versions():
    """Versiones y rutas de las DLL de WebView2 cargadas (diagnostico)."""
    out = []
    for a in AppDomain.CurrentDomain.GetAssemblies():
        try:
            n = a.GetName()
            if n.Name.startswith("Microsoft.Web.WebView2"):
                loc = a.Location if not a.IsDynamic else u"(dinamico)"
                out.append(u"{0} {1}  {2}".format(n.Name, n.Version, loc))
        except Exception:
            pass
    return u"\n".join(out) or u"(ninguna)"


_load_webview2()
from Microsoft.Web.WebView2.Wpf import WebView2                   # noqa: E402
from Microsoft.Web.WebView2.Core import (                         # noqa: E402
    CoreWebView2Environment, CoreWebView2HostResourceAccessKind)

HOST_NAME = "lzs.local"            # carpeta web/ servida como https://lzs.local
DATA_FOLDER = "pyRevit_LazySheets"   # cache de WebView2 en %TEMP%


# ---------------------------------------------------------
# JSON: propio, porque el json de IronPython 2 falla con ñ, á, ², Ø
# (trata el texto como bytes y lo decodifica como UTF-8)
# ---------------------------------------------------------
_ESC = {u'"': u'\\"', u"\\": u"\\\\", u"\n": u"\\n", u"\r": u"\\r",
        u"\t": u"\\t"}


def _jstr(s):
    """Texto -> literal JSON solo ASCII (\\uXXXX para lo demas)."""
    out = []
    for c in s:
        e = _ESC.get(c)
        if e is not None:
            out.append(e)
        elif u" " <= c <= u"~":
            out.append(c)
        else:
            out.append(u"\\u%04x" % ord(c))
    return u'"' + u"".join(out) + u'"'


def dumps(o):
    """Objeto (dict, list, texto, numero, bool, None) -> JSON."""
    if o is None:
        return u"null"
    if o is True:
        return u"true"
    if o is False:
        return u"false"
    if isinstance(o, float):
        return repr(o) if o == o and abs(o) != float("inf") else u"null"
    if isinstance(o, (int, long)):                              # noqa: F821
        return u"%d" % o
    if isinstance(o, basestring):                               # noqa: F821
        return _jstr(o)
    if isinstance(o, dict):
        return u"{" + u",".join(_jstr(u"%s" % k) + u":" + dumps(v)
                                for k, v in o.items()) + u"}"
    if isinstance(o, (list, tuple)):
        return u"[" + u",".join(dumps(v) for v in o) + u"]"
    return _jstr(u"%s" % o)


# ---------------------------------------------------------
# VISOR WEB
# ---------------------------------------------------------
class WebViewer(object):
    """WebView2 en un Grid de WPF; mensajes JSON en los dos sentidos."""

    def __init__(self, host, msg_block, web_folder, on_message=None):
        """Crea el WebView2 y empieza su inicializacion asincrona."""
        self.host = host
        self.msg_block = msg_block
        self.web_folder = web_folder
        self.on_message = on_message
        self.ready = False
        self.error = None
        self._queue = []

        self.web = None
        try:
            self.web = WebView2()
            self.web.CoreWebView2InitializationCompleted += self._on_init
            self.host.Children.Add(self.web)
            # entorno propio, sin CoreWebView2CreationProperties: esta usa un
            # constructor de opciones que no existe si la Core de Revit es
            # mas antigua que la Wpf (MissingMethodException)
            udf = os.path.join(
                os.environ.get("TEMP", os.path.expanduser("~")), DATA_FOLDER)
            task = CoreWebView2Environment.CreateAsync(None, udf, None)
            task.ContinueWith(
                Action[Task[CoreWebView2Environment]](self._on_env))
        except Exception as ex:
            self._fail(ex)

    # --- inicializacion ------------------------------------------------------
    def _fail(self, ex):
        """Sin WebView2: mensaje en lugar del visor."""
        txt = u"{0}".format(ex)
        if "MissingMethod" in txt or "TypeLoad" in txt:
            hint = (u"Conflicto de versiones entre las DLL de WebView2 "
                    u"cargadas (Core / Wpf).")
        else:
            hint = (u"Revisa que esté instalado «Microsoft Edge WebView2 "
                    u"Runtime».")
        self.error = u"{0}\n{1}\n\nDLL cargadas:\n{2}".format(
            hint, txt, webview2_versions())
        self.msg_block.Text = (u"No se pudo iniciar la vista previa.\n{0}"
                               ).format(self.error)
        if self.on_message is not None:     # tambien en Diagnostico
            try:
                self.on_message({"type": "fatal", "msg": u"WebView2: " +
                                 self.error})
            except Exception:
                pass
        self.msg_block.Visibility = Visibility.Visible
        if self.web is not None:
            try:
                self.host.Children.Remove(self.web)
            except Exception:
                pass

    def _on_env(self, task):
        """Entorno creado (hilo del pool): sigue en el hilo de la ventana."""
        def go():
            if self.web is None:
                return
            try:
                if task.IsFaulted:
                    ex = task.Exception
                    return self._fail(ex.InnerException or ex)
                self.web.EnsureCoreWebView2Async(task.Result)
            except Exception as ex:
                self._fail(ex)
        self.host.Dispatcher.BeginInvoke(Action(go))

    def _on_init(self, sender, e):
        """CoreWebView2 listo: carpeta virtual, ajustes y navegacion."""
        if not e.IsSuccess:
            return self._fail(e.InitializationException)
        core2 = self.web.CoreWebView2
        st = core2.Settings
        st.AreDefaultContextMenusEnabled = False   # boton derecho = desplazar
        st.IsZoomControlEnabled = False             # Ctrl+rueda no escala la web
        st.IsStatusBarEnabled = False
        st.AreDevToolsEnabled = True                # F12 para depurar
        core2.SetVirtualHostNameToFolderMapping(
            HOST_NAME, self.web_folder,
            CoreWebView2HostResourceAccessKind.Allow)
        core2.WebMessageReceived += self._on_message
        core2.Navigate("https://{0}/index.html?t={1}".format(
            HOST_NAME, int(time.time())))

    # --- mensajes ------------------------------------------------------------
    def send(self, msg):
        """Envia un dict (o JSON ya armado) a la pagina."""
        text = msg if isinstance(msg, basestring) else dumps(msg)  # noqa: F821
        if not self.ready:
            self._queue.append(text)
            return
        try:
            self.web.CoreWebView2.PostWebMessageAsJson(text)
        except Exception:
            pass

    def _on_message(self, sender, e):
        """Mensaje de JS (hilo de la interfaz)."""
        try:
            msg = json.loads(e.TryGetWebMessageAsString())
        except Exception:
            return
        kind = msg.get("type")
        if kind == "ready":
            self.ready = True
            self.msg_block.Visibility = Visibility.Collapsed
            queue, self._queue = self._queue, []
            for text in queue:
                self.web.CoreWebView2.PostWebMessageAsJson(text)
            return
        if self.on_message is not None:
            self.on_message(msg)

    def send_image(self, key, path):
        """Envia un PNG como data URL (base64 es ASCII: no pasa por _jstr)."""
        b64 = Convert.ToBase64String(File.ReadAllBytes(path))
        self.send(u'{"type":"image","id":' + dumps(key) +
                  u',"src":"data:image/png;base64,' + b64 + u'"}')

    def dispose(self):
        """Libera el navegador."""
        if self.web is not None:
            try:
                self.web.Dispose()
            except Exception:
                pass
            self.web = None

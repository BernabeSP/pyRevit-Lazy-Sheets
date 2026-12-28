# -*- coding: utf-8 -*-
"""Web preview (WebView2). Same pattern as Vista 3D Etiquetada Web."""
import json
import os
import time

import clr
from System import Action, AppDomain, Convert
from System.IO import File
from System.Threading.Tasks import Task
from System.Windows import Visibility

from lzs_lang import Message, text

CORE_DLL = "Microsoft.Web.WebView2.Core"
WPF_DLL = "Microsoft.Web.WebView2.Wpf"


# ---------------------------------------------------------
# LOADING WEBVIEW2: Revit ships its own Core; Wpf and Core from one folder
# ---------------------------------------------------------
def _loaded(name):
    """Assembly already loaded in Revit, or None."""
    for a in AppDomain.CurrentDomain.GetAssemblies():
        try:
            if a.GetName().Name == name:
                return a
        except Exception:
            pass
    return None


def _load_webview2():
    """If Core is already loaded, takes Wpf from its folder (same version)."""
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
    """Versions and paths of the loaded WebView2 DLLs (diagnostics)."""
    out = []
    for a in AppDomain.CurrentDomain.GetAssemblies():
        try:
            n = a.GetName()
            if n.Name.startswith("Microsoft.Web.WebView2"):
                loc = a.Location if not a.IsDynamic else u"(dynamic)"
                out.append(u"{0} {1}  {2}".format(n.Name, n.Version, loc))
        except Exception:
            pass
    return u"\n".join(out) or u"(-)"


_load_webview2()
from Microsoft.Web.WebView2.Wpf import WebView2                   # noqa: E402
from Microsoft.Web.WebView2.Core import (                         # noqa: E402
    CoreWebView2Environment, CoreWebView2HostResourceAccessKind)

HOST_NAME = "lzs.local"            # web/ folder served as https://lzs.local
DATA_FOLDER = "pyRevit_LazySheets"   # WebView2 cache in %TEMP%


# ---------------------------------------------------------
# JSON: own writer, because IronPython 2's json fails with ñ, á, ², Ø
# (it treats text as bytes and decodes it as UTF-8)
# ---------------------------------------------------------
_ESC = {u'"': u'\\"', u"\\": u"\\\\", u"\n": u"\\n", u"\r": u"\\r",
        u"\t": u"\\t"}


def _jstr(s):
    """Text -> ASCII-only JSON literal (\\uXXXX for the rest)."""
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
    """Object (dict, list, text, number, bool, None) -> JSON."""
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
# WEB VIEWER
# ---------------------------------------------------------
class WebViewer(object):
    """WebView2 in a WPF Grid; JSON messages both ways."""

    def __init__(self, host, msg_block, web_folder, on_message=None):
        """Creates the WebView2 and starts its asynchronous initialization."""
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
            # own environment, without CoreWebView2CreationProperties: that one
            # uses an options constructor that is missing if Revit's Core is
            # older than Wpf (MissingMethodException)
            udf = os.path.join(
                os.environ.get("TEMP", os.path.expanduser("~")), DATA_FOLDER)
            task = CoreWebView2Environment.CreateAsync(None, udf, None)
            task.ContinueWith(
                Action[Task[CoreWebView2Environment]](self._on_env))
        except Exception as ex:
            self._fail(ex)

    # --- initialization ------------------------------------------------------
    def _fail(self, ex):
        """Without WebView2: a message instead of the viewer."""
        txt = u"{0}".format(ex)
        if "MissingMethod" in txt or "TypeLoad" in txt:
            hint = Message("web_versions")
        else:
            hint = Message("web_missing")
        self.error = Message("web_failed", hint, txt, webview2_versions())
        self.show_error()
        if self.on_message is not None:     # also in diagnostics
            try:
                self.on_message({"type": "fatal", "msg": text(self.error)})
            except Exception:
                pass
        self.msg_block.Visibility = Visibility.Visible
        if self.web is not None:
            try:
                self.host.Children.Remove(self.web)
            except Exception:
                pass

    def show_error(self):
        """Startup failure, if any, in the current language."""
        if self.error is not None:
            self.msg_block.Text = text(self.error)

    def _on_env(self, task):
        """Environment created (pool thread): goes on in the window thread."""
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
        """CoreWebView2 ready: virtual folder, settings and navigation."""
        if not e.IsSuccess:
            return self._fail(e.InitializationException)
        core2 = self.web.CoreWebView2
        st = core2.Settings
        st.AreDefaultContextMenusEnabled = False   # right button = own menu
        st.IsZoomControlEnabled = False             # no Ctrl+wheel scaling
        st.IsStatusBarEnabled = False
        st.AreDevToolsEnabled = True                # F12 to debug
        core2.SetVirtualHostNameToFolderMapping(
            HOST_NAME, self.web_folder,
            CoreWebView2HostResourceAccessKind.Allow)
        core2.WebMessageReceived += self._on_message
        core2.Navigate("https://{0}/index.html?t={1}".format(
            HOST_NAME, int(time.time())))

    # --- messages ------------------------------------------------------------
    def send(self, msg):
        """Sends a dict (or ready-made JSON) to the page."""
        text = msg if isinstance(msg, basestring) else dumps(msg)  # noqa: F821
        if not self.ready:
            self._queue.append(text)
            return
        try:
            self.web.CoreWebView2.PostWebMessageAsJson(text)
        except Exception:
            pass

    def _on_message(self, sender, e):
        """Message from JS (UI thread)."""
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
        """Sends a PNG as a data URL (base64 is ASCII: skips _jstr)."""
        b64 = Convert.ToBase64String(File.ReadAllBytes(path))
        self.send(u'{"type":"image","id":' + dumps(key) +
                  u',"src":"data:image/png;base64,' + b64 + u'"}')

    def dispose(self):
        """Releases the browser."""
        if self.web is not None:
            try:
                self.web.Dispose()
            except Exception:
                pass
            self.web = None

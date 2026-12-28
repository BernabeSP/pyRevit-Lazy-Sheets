# -*- coding: utf-8 -*-
"""Lazy Sheets: every text of the interface, in Spanish and English.

To change a text, edit it here. To add one, give it both languages.
XAML reads them as {DynamicResource lzs_<key>}; the web preview receives the
keys that start with "w_". {0}, {1}... are filled in when shown."""

LANGS = ("es", "en")            # order of the texts below; the first = default

TEXTS = {
    # --- window: settings ----------------------------------------------------
    "titleblock": (u"MEMBRETE", u"TITLE BLOCK"),
    "titleblock_tip": (u"Familia : Tipo del membrete de los planos nuevos",
                       u"Family : Type of the title block for new sheets"),
    "viewport": (u"TIPO DE VIEWPORT", u"VIEWPORT TYPE"),
    "viewport_tip": (
        u"Tipo con el que se colocan las vistas (define el título)",
        u"Type used to place the views (it defines the title)"),
    "mode": (u"MÉTODO", u"METHOD"),
    "mode_tip": (
        u"Múltiples vistas por plano: se colocan en el orden de la lista. "
        u"Vista individual por plano: un plano para cada vista, centrada",
        u"Multiple views per sheet: placed in list order. "
        u"Single view per sheet: one sheet for each view, centered"),
    "mode_order": (u"Múltiples vistas por plano", u"Multiple views per sheet"),
    "mode_single": (u"Vista individual por plano", u"Single view per sheet"),
    "margins": (u"MÁRGENES: IZQ. · SUP. · DER. · INF. (mm)",
                u"MARGINS: LEFT · TOP · RIGHT · BOTTOM (mm)"),
    "margin_l": (u"Margen izquierdo (mm)", u"Left margin (mm)"),
    "margin_t": (u"Margen superior (mm)", u"Top margin (mm)"),
    "margin_r": (u"Margen derecho (mm)", u"Right margin (mm)"),
    "margin_b": (u"Margen inferior (mm)", u"Bottom margin (mm)"),
    "gap": (u"SEPARACIÓN X · Y (mm)", u"SPACING X · Y (mm)"),
    "gap_x": (u"Separación horizontal entre elementos (mm)",
              u"Horizontal spacing between items (mm)"),
    "gap_y": (u"Separación vertical entre elementos (mm)",
              u"Vertical spacing between items (mm)"),
    "title_gap": (u"VISTA A TÍTULO (mm)", u"VIEW TO TITLE (mm)"),
    "title_gap_tip": (
        u"Distancia del borde inferior de la vista a su título. 0 = justo "
        u"debajo. Negativo = lo sube dentro de la vista, si tiene blanco "
        u"abajo",
        u"Distance from the bottom edge of the view to its title. 0 = right "
        u"below. Negative = moves it up into the view, if it has blank "
        u"space at the bottom"),
    "cap_min": (u"Minimizar", u"Minimize"),
    "cap_close": (u"Cerrar", u"Close"),

    # --- window: lists -------------------------------------------------------
    "available": (u"DISPONIBLES", u"AVAILABLE"),
    "search_tip": (u"Filtra por nombre", u"Filter by name"),
    "all": (u"Todos", u"All"),
    "all_tip": (u"Marca lo que muestra el filtro",
                u"Ticks what the filter shows"),
    "none": (u"Ninguno", u"None"),
    "add": (u"Agregar", u"Add"),
    "add_tip": (u"Pasa los marcados al final de la lista de orden",
                u"Sends the ticked items to the end of the order list"),
    "filter_all": (u"Todo", u"Everything"),
    "filter_view": (u"Vistas", u"Views"),
    "filter_legend": (u"Leyendas", u"Legends"),
    "filter_table": (u"Tablas", u"Schedules"),
    "kind_view": (u"Vista", u"View"),
    "kind_legend": (u"Leyenda", u"Legend"),
    "kind_table": (u"Tabla", u"Schedule"),
    "in_list": (u"(en la lista ×{0})", u"(in the list ×{0})"),
    "on_sheet": (u"(ya en plano)", u"(already on a sheet)"),
    "order": (u"ORDEN DE COLOCACIÓN", u"PLACEMENT ORDER"),
    "up_tip": (u"Subir en el orden", u"Move up"),
    "down_tip": (u"Bajar en el orden", u"Move down"),
    "remove_tip": (u"Quitar de la lista", u"Remove from the list"),
    "title": (u"TÍTULO DE LOS ELEGIDOS", u"TITLE OF THE SELECTED ITEMS"),
    "title_tip": (
        u"Elige una o varias vistas de la lista (Ctrl / Mayús) y cambia su "
        u"título, o quítalo. «General» usa el que elegiste en Tipo de "
        u"viewport",
        u"Select one or more views in the list (Ctrl / Shift) and change "
        u"their title, or remove it. \"General\" uses the one chosen in "
        u"Viewport type"),
    "title_general": (u"General (Tipo de viewport)",
                      u"General (Viewport type)"),
    "title_none": (u"Sin título", u"No title"),
    "no_fit": (u"No caben ni en un plano vacío:",
               u"Too large even for an empty sheet:"),
    "no_place": (u"No se pueden colocar:", u"Cannot be placed:"),

    # --- window: preview, sheets and actions ---------------------------------
    "tab_preview": (u"Vista previa", u"Preview"),
    "tab_sheets": (u"Planos", u"Sheets"),
    "number": (u"Número", u"Number"),
    "number_tip": (u"Número del plano mostrado. Vacío = automático",
                   u"Number of the sheet shown. Empty = automatic"),
    "name": (u"Nombre", u"Name"),
    "name_tip": (
        u"Nombre del plano mostrado. Vacío = el de Revit por defecto",
        u"Name of the sheet shown. Empty = Revit's default"),
    "opening": (u"Abriendo la vista previa…", u"Opening the preview…"),
    "grid_tip": (
        u"Doble clic: muestra el plano (o lo abre en Revit si ya está "
        u"creado)",
        u"Double click: shows the sheet (or opens it in Revit if already "
        u"created)"),
    "col_sheet": (u"Plano", u"Sheet"),
    "col_name": (u"Nombre", u"Name"),
    "col_item": (u"Elemento", u"Item"),
    "col_kind": (u"Clase", u"Kind"),
    "col_scale": (u"Escala", u"Scale"),
    "col_state": (u"Estado", u"Status"),
    "state_pending": (u"Por crear", u"To create"),
    "state_created": (u"✔ Creado", u"✔ Created"),
    "create": (u"Crear planos", u"Create sheets"),
    "create_tip": (
        u"Crea en Revit los planos tal como se ven. Un solo Deshacer los "
        u"revierte",
        u"Creates the sheets in Revit just as shown. A single Undo reverts "
        u"them"),
    "layout": (u"Redistribuir", u"Redistribute"),
    "layout_tip": (
        u"Vuelve a colocar todo según la lista. Lo movido a mano (candado) "
        u"no cambia",
        u"Places everything again following the list. Items moved by hand "
        u"(locked) stay put"),
    "reload": (u"Actualizar", u"Refresh"),
    "reload_tip": (
        u"Vuelve a leer vistas, medidas e imágenes del modelo",
        u"Reads views, sizes and images from the model again"),

    # --- messages at the bottom ----------------------------------------------
    "ready": (u"Listo.", u"Ready."),
    "creating": (u"Creando planos…", u"Creating sheets…"),
    "reading": (u"Leyendo el modelo…", u"Reading the model…"),
    "reading_tb": (u"Leyendo el membrete…", u"Reading the title block…"),
    "measuring": (u"Midiendo: faltan {0}…", u"Measuring: {0} left…"),
    "imaging": (u"Generando imágenes: faltan {0}…",
                u"Generating images: {0} left…"),
    "busy": (
        u"Revit está ocupado. Termina el comando activo y pulsa Actualizar.",
        u"Revit is busy. Finish the active command and click Refresh."),
    "doc_closed": (u"El proyecto se cerró. Cierra esta ventana.",
                   u"The project was closed. Close this window."),
    "other_doc": (u"Vuelve al proyecto «{0}» y pulsa Actualizar.",
                  u"Go back to the project \"{0}\" and click Refresh."),
    "sheet_gone": (u"Ese plano ya no existe.",
                   u"That sheet no longer exists."),
    "created": (
        u"{0} plano(s) creados. Doble clic en la tabla para abrirlos; "
        u"Ctrl+Z en Revit los revierte.",
        u"{0} sheet(s) created. Double click in the table to open them; "
        u"Ctrl+Z in Revit reverts them."),
    "frame_found": (u"Área inicial tomada del marco del membrete.",
                    u"Initial area taken from the title block frame."),
    "outline_bad": (
        u"Ese contorno se cruza a sí mismo; se mantiene el anterior.",
        u"That outline crosses itself; the previous one is kept."),
    "outline_saved": (
        u"Contorno guardado para este membrete. Pulsa Redistribuir para "
        u"aplicarlo.",
        u"Outline saved for this title block. Click Redistribute to apply "
        u"it."),
    "lines_saved": (u"Líneas divisorias guardadas para este membrete.",
                    u"Dividing lines saved for this title block."),
    "bad_number": (u"Escribe un número en mm, cero o mayor.",
                   u"Enter a number in mm, zero or greater."),
    "bad_margins": (u"Los márgenes no dejan área útil.",
                    u"The margins leave no usable area."),
    "bad_title_gap": (u"Escribe un número entre -200 y 200 mm.",
                      u"Enter a number between -200 and 200 mm."),
    "tick_one": (u"Marca al menos una vista o tabla.",
                 u"Tick at least one view or schedule."),
    "wait": (u"Espera a que terminen las medidas.",
             u"Wait until measuring is finished."),
    "fix_red": (u"Corrige primero lo marcado en rojo: {0}",
                u"First fix the items marked in red: {0}"),
    "repeated": (u"Leyenda repetida en {0} plano(s).",
                 u"Legend repeated on {0} sheet(s)."),
    "repeated_hit": (
        u"Leyenda repetida en {0} plano(s). Choca en: {1}. Pulsa "
        u"Redistribuir para que lo demás le haga sitio, o muévela.",
        u"Legend repeated on {0} sheet(s). It collides on: {1}. Click "
        u"Redistribute so the rest makes room for it, or move it."),

    # --- problems and errors -------------------------------------------------
    "err_outside": (u"fuera del área útil", u"outside the usable area"),
    "err_repeated": (u"esa leyenda ya está en este plano",
                     u"that legend is already on this sheet"),
    "err_overlap": (u"se solapa con otro elemento",
                    u"overlaps another item"),
    "same_number": (
        u"Número de plano repetido: {0}. Cámbialo en la casilla «Número».",
        u"Repeated sheet number: {0}. Change it in the \"Number\" box."),
    "not_created": (
        u"No se creó ningún plano: el modelo cambió. {0}\n\nLa vista previa "
        u"se está actualizando; revísala y vuelve a crear.",
        u"No sheet was created: the model has changed. {0}\n\nThe preview is "
        u"being updated; check it and create again."),
    "tb_gone": (u"El membrete elegido ya no existe.",
                u"The chosen title block no longer exists."),
    "tb_empty": (u"El membrete no tiene geometría visible.",
                 u"The title block has no visible geometry."),
    "tb_size": (u"El membrete cambió de tamaño.",
                u"The title block has changed size."),
    "item_gone": (u"«{0}» ya no existe.", u"\"{0}\" no longer exists."),
    "item_taken": (
        u"«{0}» ya está en otro plano o no se puede colocar.",
        u"\"{0}\" is already on another sheet or cannot be placed."),
    "item_failed": (u"Revit no pudo colocar «{0}».",
                    u"Revit could not place \"{0}\"."),
    "item_empty": (u"«{0}» está vacía.", u"\"{0}\" is empty."),
    "item_size": (u"«{0}» cambió de tamaño.", u"\"{0}\" has changed size."),
    "temp_failed": (u"Revit no pudo crear el plano temporal.",
                    u"Revit could not create the temporary sheet."),
    "cancelled": (u"Revit canceló la creación.",
                  u"Revit cancelled the creation."),
    "no_titleblock": (
        u"Carga primero una familia de membrete en el proyecto.",
        u"Load a title block family into the project first."),
    "no_viewport": (u"El proyecto no tiene tipos de viewport.",
                    u"The project has no viewport types."),
    "undo_create": (u"Lazy Sheets: crear planos",
                    u"Lazy Sheets: create sheets"),
    "undo_temp": (u"Lazy Sheets: temporal", u"Lazy Sheets: temporary"),
    "web_failed": (
        u"No se pudo iniciar la vista previa.\n{0}\n{1}\n\nDLL cargadas:"
        u"\n{2}",
        u"The preview could not be started.\n{0}\n{1}\n\nLoaded DLLs:"
        u"\n{2}"),
    "web_versions": (
        u"Conflicto de versiones entre las DLL de WebView2 cargadas "
        u"(Core / Wpf).",
        u"Version conflict between the loaded WebView2 DLLs (Core / Wpf)."),
    "web_missing": (
        u"Revisa que esté instalado «Microsoft Edge WebView2 Runtime».",
        u"Check that \"Microsoft Edge WebView2 Runtime\" is installed."),

    # --- web preview: toolbar ------------------------------------------------
    "w_prev_tip": (u"Plano anterior", u"Previous sheet"),
    "w_next_tip": (u"Plano siguiente", u"Next sheet"),
    "w_undo_tip": (u"Deshacer (Ctrl+Z)", u"Undo (Ctrl+Z)"),
    "w_redo_tip": (u"Rehacer (Ctrl+Y)", u"Redo (Ctrl+Y)"),
    "w_unlock": (u"Soltar todos", u"Unlock all"),
    "w_unlock_tip": (u"Suelta todos los elementos movidos a mano",
                     u"Releases every item moved by hand"),
    "w_contour": (u"Editar contorno", u"Edit outline"),
    "w_contour_tip": (
        u"Ajusta el área útil: arrastra los puntos o haz clic en un lado "
        u"para añadir uno",
        u"Adjusts the usable area: drag the points or click a side to add "
        u"one"),
    "w_reset": (u"Restablecer", u"Reset"),
    "w_reset_tip": (
        u"Vuelve al rectángulo inicial (marco detectado del membrete)",
        u"Back to the initial rectangle (detected title block frame)"),
    "w_divide": (u"Línea divisoria", u"Dividing line"),
    "w_divide_tip": (
        u"Separa el área útil en partes: al distribuir, nada cruza la línea "
        u"y se usan los dos lados",
        u"Splits the usable area: nothing crosses the line when "
        u"distributing, and both sides are used"),
    "w_fit": (u"Ajustar", u"Fit"),
    "w_fit_tip": (u"Ver el plano completo (doble clic en vacío)",
                  u"See the whole sheet (double click on empty space)"),
    "w_no_sheets": (u"Sin planos", u"No sheets"),
    "w_sheet_of": (u"Plano {0} de {1} · {2}", u"Sheet {0} of {1} · {2}"),

    # --- web preview: hints --------------------------------------------------
    "w_hint": (
        u"Arrastra para acomodar · clic derecho: enviar a otro plano · "
        u"rueda: zoom · botón central: desplazar",
        u"Drag to arrange · right click: send to another sheet · wheel: "
        u"zoom · middle button: pan"),
    "w_hint_contour": (
        u"Clic en un lado: añade un punto · arrastra los puntos (se pegan a "
        u"las líneas azules; Alt = libre) · clic derecho o Supr: quita el "
        u"punto",
        u"Click a side: adds a point · drag the points (they snap to the "
        u"blue lines; Alt = free) · right click or Del: removes the point"),
    "w_hint_divide": (
        u"Clic en una línea azul para usarla, o arrastra para trazar una · "
        u"arrastra una línea roja para moverla · clic derecho o Supr: la "
        u"quita",
        u"Click a blue line to use it, or drag to draw one · drag a red "
        u"line to move it · right click or Del: removes it"),
    "w_problem": (u"{0} (plano {1}): {2}", u"{0} (sheet {1}): {2}"),
    "w_more": (u"(+{0} más)", u"(+{0} more)"),
    "w_no_room": (u"no cabe aquí", u"does not fit here"),

    # --- web preview: right-click menu and list of sheets --------------------
    "w_repeat_free": (u"Repetir en otros planos…",
                      u"Repeat on other sheets…"),
    "w_repeat_same": (u"Repetir en la misma ubicación…",
                      u"Repeat in the same location…"),
    "w_send": (u"Enviar al plano {0} · {1}", u"Send to sheet {0} · {1}"),
    "w_send_new": (u"Enviar a un plano nuevo", u"Send to a new sheet"),
    "w_release": (u"Soltar candado", u"Unlock"),
    "w_remove": (u"Quitar de la lista", u"Remove from the list"),
    "w_pick_free": (u"Repetir en el primer hueco libre: {0}",
                    u"Repeat in the first free spot: {0}"),
    "w_pick_same": (u"Repetir en la misma ubicación: {0}",
                    u"Repeat in the same location: {0}"),
    "w_pick_here": (u"(ya está)", u"(already there)"),
    "w_all": (u"Todos", u"All"),
    "w_none": (u"Ninguno", u"None"),
    "w_range": (u"Mayús + clic marca un tramo",
                u"Shift + click ticks a range"),
    "w_cancel": (u"Cancelar", u"Cancel"),
    "w_repeat": (u"Repetir", u"Repeat"),
    "w_repeat_n": (u"Repetir en {0}", u"Repeat on {0}"),
}

_now = [0]                      # index of the language in use


class Message(Exception):
    """Text not translated yet: it follows the language when shown."""

    def __init__(self, key, *values):
        Exception.__init__(self, key)
        self.key = key
        self.values = values


def use(code):
    """Sets the language; returns the one applied."""
    _now[0] = LANGS.index(code) if code in LANGS else 0
    return LANGS[_now[0]]


def tr(key, *values):
    """Text of a key in the current language."""
    s = TEXTS[key][_now[0]]
    return s.format(*[text(v) for v in values]) if values else s


def text(o):
    """Message, exception or plain value -> text to show."""
    if hasattr(o, "key") and hasattr(o, "values"):
        return tr(o.key, *o.values)
    return u"{0}".format(o)


def web_texts():
    """{key without "w_": text} for the preview."""
    return dict((k[2:], tr(k)) for k in TEXTS if k.startswith("w_"))

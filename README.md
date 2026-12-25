# Lazy Sheets

Herramienta pyRevit que previsualiza y crea planos con vistas, leyendas y tablas. La ventana es no modal: se puede seguir trabajando en Revit.

## Requisitos

- Autodesk Revit 2023–2027 y pyRevit (IronPython 2.7)
- Microsoft Edge WebView2 Runtime (vista previa)
- Una familia de membrete cargada y al menos un tipo de viewport

## Uso

1. Elige **Membrete**, **Tipo de viewport** y **Método**.
2. Ajusta el área útil, si hace falta: **Editar contorno** y **Línea divisoria**.
3. Marca elementos en **Disponibles** y pulsa **Agregar**. Ordénalos con ↑ ↓; ✕ los quita de la lista.
4. Acomoda en la vista previa y completa **Número** y **Nombre** de cada plano.
5. Pulsa **Crear planos**. Un solo Ctrl+Z en Revit los revierte.

## Parámetros

| Parámetro | Nota |
|---|---|
| Composición múltiple | Varias vistas por plano, en el orden de la lista y de izquierda a derecha |
| Composición individual | Un plano para cada vista, centrada |
| Márgenes [mm] | Área inicial; no se usan si hay contorno propio |
| Separación X / Y [mm] | Distancia mínima entre elementos al distribuir |
| Vista a título [mm] | Distancia de la vista a su título; negativa lo sube dentro de la vista |
| Título de los elegidos | Tipo de viewport propio, o sin título, para las vistas elegidas en la lista |


## Vista previa

| Acción | Cómo |
|---|---|
| Mover | Arrastrar (Alt = sin alineación). Queda con candado: al redistribuir no se mueve |
| Enviar a otro plano, quitar, soltar candado | Clic derecho sobre el elemento |
| Repetir una leyenda en varios planos | Clic derecho → **Repetir en otros planos…** o **Repetir en la misma ubicación…** |
| Contorno | Clic en un lado añade un punto; arrastrar lo mueve; clic derecho o Supr lo quita |
| Línea divisoria | Clic en una línea azul del membrete, o arrastrar para trazarla; clic derecho o Supr la quita |
| Zoom / desplazar | Rueda / botón central |

## Notas

- Lo marcado en rojo se solapa, sale del área o repite una leyenda en el plano: hay que corregirlo antes de crear.
- La línea divisoria no quita espacio: se usan los dos lados y nada queda en medio. Si a un elemento le faltan hasta 15 mm, la pisa antes que cambiar de plano; el que no cabe en ningún lado la ignora.
- Revit admite cada leyenda una sola vez por plano, pero en tantos planos como se quiera.
- Contorno, líneas, márgenes y separación se guardan por membrete en `%APPDATA%\pyRevit\LazySheets.json`.
- Si el modelo cambia con la ventana abierta, pulsa **Actualizar**.

## Archivos

```
LazySheets.pushbutton/
├── script.py              Ventana y ExternalEvent (pyRevit lo exige en la raíz)
├── bundle.yaml            Título, autor y descripción del botón
├── icon.png
├── scripts/
│   ├── lzs_layout.py      Distribución de los planos; Python puro, sin Revit
│   ├── lzs_revit.py       API de Revit: lectura, medidas, imágenes y creación
│   ├── lzs_utils.py       Ids, nombres y advertencias de Revit
│   └── lzs_web.py         Puente con la vista previa (WebView2)
├── xaml/
│   └── LazySheets.xaml    Interfaz
└── web/                   Vista previa: index.html, viewer.css, viewer.js, snap.js, pixels.js
```

Todo lo que usa el botón está en su carpeta: solo depende del BrandKit.

Al cambiar algo en `web/`, sube el `?v=` de `index.html` y `viewer.js`; si no, WebView2 puede mostrar la versión anterior.

## Ventana: con o sin BrandKit

La ventana usa el **BrandKit** de la extensión (`lib/_brandkit`), que agrega encabezado y pie, botones de minimizar y cerrar, arrastre de la ventana y los estilos. El XAML es plano: no depende del kit para funcionar. La vista previa tampoco: tiene su propio `viewer.css`.

### Con BrandKit (como está)

```python
from _brandkit import EF_BrandWindow          # primero: carga los ensamblados WPF

class LazyWindow(EF_BrandWindow):
    tool_name = u"Lazy Sheets"                # encabezado (opcional)
    tool_version = __version__                # pie (opcional)

    def __init__(self, doc, handler, event):
        # webview2_support: sin transparencia, o la vista previa no se dibuja
        EF_BrandWindow.__init__(self, PATH_XAML, webview2_support=True)
```

### Sin BrandKit (ventana WPF estándar o XAML propio)

```python
#1. ❌ from _brandkit import EF_BrandWindow
from pyrevit.forms import WPFWindow          # primero: carga los ensamblados WPF

#2. ❌ class LazyWindow(EF_BrandWindow):
class LazyWindow(WPFWindow):
    #3. ❌ tool_name / tool_version (el título sale del Title del XAML)

    def __init__(self, doc, handler, event):
        #4. ❌ EF_BrandWindow.__init__(self, PATH_XAML, webview2_support=True)
        WPFWindow.__init__(self, PATH_XAML, handle_esc=False)   # Esc no cierra: se perdería lo acomodado

    #5. ❌ def _on_click(...): borrar el método; solo atiende el botón de minimizar del kit
```

## Demo
![LazySheets Demo](Example/LazySheets_Ejemplo01.gif)


Al quitar el BrandKit, ten en cuenta:
- **Marco:** se usa el marco normal de Windows, con el título `Lazy Sheets` del XAML.
- **Estilos:** `BTN_acc`, `TB_label`, `RB_seg`… se usan como `DynamicResource`; si no existen, los controles salen con el estilo por defecto, sin error.
- **WebView2:** con XAML propio, no uses `AllowsTransparency="True"`: la vista previa no se vería.
- **Controles por nombre:** siguen accesibles como `self.UI_tb`, `self.UI_order`… El resto del `script.py` no cambia.

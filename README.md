# Lazy Sheets

pyRevit tool that previews and creates sheets with views, legends and schedules. The window is modeless: you can keep working in Revit.

## Requirements

- Autodesk Revit 2023–2027 and pyRevit (IronPython 2.7)
- Microsoft Edge WebView2 Runtime (preview)
- A loaded title block family and at least one viewport type

## Usage

1. Choose **Title block**, **Viewport type** and **Method**.
2. Adjust the usable area if needed: **Edit outline** and **Dividing line**.
3. Tick items in **Available** and click **Add**. Sort them with ↑ ↓; ✕ removes them from the list.
4. Arrange them in the preview and fill in the **Number** and **Name** of each sheet.
5. Click **Create sheets**. A single Ctrl+Z in Revit reverts them.

## Parameters

| Parameter | Note |
|---|---|
| Multiple views per sheet | Placed in list order, from left to right |
| Single view per sheet | One sheet for each view, centered |
| Margins [mm] | Initial area; not used with a custom outline |
| Spacing X / Y [mm] | Minimum distance between items when distributing |
| View to title [mm] | Distance from the view to its title; a negative value moves it up into the view |
| Title of the selected items | Own viewport type, or no title, for the views selected in the list |

## Preview

| Action | How |
|---|---|
| Move | Drag (Alt = no alignment). The item gets locked: redistributing does not move it |
| Send to another sheet, remove, unlock | Right click on the item |
| Repeat a legend on several sheets | Right click → **Repeat on other sheets…** or **Repeat in the same location…** |
| Outline | Clicking a side adds a point; dragging moves it; right click or Del removes it |
| Dividing line | Click a blue line of the title block, or drag to draw one; right click or Del removes it |
| Zoom / pan | Wheel / middle button |

## Language

The **ES | EN** tabs, next to the minimize button, switch the whole interface between Spanish and English. The change is immediate: the arrangement is kept and nothing is measured again. The choice is remembered; the first time it opens in Spanish.

- All the texts are in `scripts/lzs_lang.py`, each one in both languages. Edit them there.
- The ribbon tooltip is in `bundle.yaml` and follows the language of pyRevit or Revit, not the tabs.
- Names that come from the model (views, types, title blocks) are not translated.

## Notes

- Items in red overlap, fall outside the area or repeat a legend on the sheet: fix them before creating.
- The dividing line takes no space: both sides are used and nothing is left across it. If an item is up to 15 mm too large, it steps on the line rather than moving to another sheet; an item that fits on neither side ignores it.
- Revit allows each legend only once per sheet, but on as many sheets as you like.
- Outline, lines, margins and spacing are saved per title block in `%APPDATA%\pyRevit\LazySheets.json`.
- If the model changes while the window is open, click **Refresh**.

## Files

```
LazySheets.pushbutton/
├── script.py              Window and ExternalEvent (pyRevit requires it at the root)
├── bundle.yaml            Title, author and tooltip of the button
├── icon.png
├── scripts/
│   ├── lzs_lang.py        Texts of the interface, in Spanish and English
│   ├── lzs_layout.py      Layout of the sheets; pure Python, no Revit
│   ├── lzs_revit.py       Revit API: reading, sizes, images and creation
│   ├── lzs_utils.py       Revit ids, names and warnings
│   └── lzs_web.py         Bridge to the preview (WebView2)
├── xaml/
│   └── LazySheets.xaml    Interface
├── web/                   Preview: index.html, viewer.css, viewer.js, snap.js, pixels.js
└── Example/               Sample recording
```

Everything the button uses is in its folder: it only depends on the BrandKit.

After changing anything in `web/`, raise the `?v=` in `index.html` and `viewer.js`; otherwise WebView2 may show the previous version.

## Window: with or without BrandKit

The window uses the extension's **BrandKit** (`lib/_brandkit`), which adds the header and footer, the minimize and close buttons, window dragging and the styles. The XAML is plain: it does not need the kit to work. Neither does the preview: it has its own `viewer.css`.

### With BrandKit (as it is)

```python
from _brandkit import EF_BrandWindow          # first: loads the WPF assemblies

class LazyWindow(EF_BrandWindow):
    tool_name = u"Lazy Sheets"                # header (optional)
    tool_version = __version__                # footer (optional)

    def __init__(self, doc, handler, event):
        # webview2_support: no transparency, or the preview is not drawn
        EF_BrandWindow.__init__(self, PATH_XAML, webview2_support=True)
```

### Without BrandKit (standard WPF window or your own XAML)

```python
#1. ❌ from _brandkit import EF_BrandWindow
from pyrevit.forms import WPFWindow          # first: loads the WPF assemblies

#2. ❌ class LazyWindow(EF_BrandWindow):
class LazyWindow(WPFWindow):
    #3. ❌ tool_name / tool_version (the title comes from the XAML Title)

    def __init__(self, doc, handler, event):
        #4. ❌ EF_BrandWindow.__init__(self, PATH_XAML, webview2_support=True)
        WPFWindow.__init__(self, PATH_XAML, handle_esc=False)   # Esc does not close: the arrangement would be lost

    #5. ❌ def _on_click(...): delete the method; it only handles the kit's minimize button
```

When removing the BrandKit, keep in mind:
- **Frame:** the normal Windows frame is used, with the XAML title `Lazy Sheets`.
- **Styles:** `BTN_acc`, `TB_label`, `RB_seg`… are used as `DynamicResource`; if missing, the controls get the default style, without errors.
- **Language:** without the kit header, the **ES | EN** tabs stay in the toolbar.
- **WebView2:** with your own XAML, do not use `AllowsTransparency="True"`: the preview would not show.
- **Named controls:** still available as `self.UI_tb`, `self.UI_order`… The rest of `script.py` does not change.

## Demo


![Lazy Shhet Demo](Example/LazySheets_Ejemplo01.gif)


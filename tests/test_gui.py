# SPDX-License-Identifier: LGPL-2.1-or-later
"""GUI test for Shop Floor Setup Sheet: the buttons, the Make dialog, the setup picture and the
settings dialog, in FreeCAD 26.3. Run with tests/run_gui_test.sh."""

import base64
import os
import re
import sys
import time
import traceback

import FreeCAD
import FreeCADGui
from PySide import QtCore, QtGui

OUT = os.environ["OUT"]
sys.path.insert(0, os.environ["SFSS_REPO"])
sys.path.insert(0, os.path.join(os.environ["SFSS_REPO"], "tests"))
LOG = open(os.path.join(OUT, "gui.log"), "w")
RESULTS = []


def log(msg):
    LOG.write(msg + "\n")
    LOG.flush()


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    log("%s %s %s" % ("PASS" if ok else "FAIL", name, detail))


def settle(n=10):
    for _ in range(n):
        QtGui.QApplication.processEvents()
        time.sleep(0.05)
    QtGui.QApplication.processEvents()


PREFERENCES = {}  # what the test sees in FreeCAD's preferences while they are open


def watchdog():
    """Close any dialog that should not be there, so the test never waits for a click."""
    for w in QtGui.QApplication.topLevelWidgets():
        if not (isinstance(w, QtGui.QDialog) and w.isVisible()):
            continue
        if w.metaObject().className() == "Gui::Dialog::DlgPreferencesImp":
            if not PREFERENCES.get("handled"):
                preferences_open(w)
            continue
        if w.objectName() != "sfssMakeDialog":
            text = w.text() if isinstance(w, QtGui.QMessageBox) else w.windowTitle()
            log("UNEXPECTED dialog %s: %r" % (w.metaObject().className(), text))
            RESULTS.append(False)
            w.reject()


def preferences_open(dlg):
    """In FreeCAD's preferences, opened at this add-on's page: what is shown, a screenshot,
    the shop name changed on the page, then OK."""
    PREFERENCES["handled"] = True
    page = dlg.findChild(QtGui.QWidget, "sfssSettingsPage")
    PREFERENCES["visible"] = bool(page is not None and page.isVisible())
    for view in dlg.findChildren(QtGui.QAbstractItemView):
        model = view.model()
        if not view.isVisible() or model is None or view.selectionModel() is None:
            continue
        selected = view.selectionModel().selectedIndexes()
        if selected:
            PREFERENCES["selected"] = selected[0].data()
            PREFERENCES["group"] = selected[0].parent().data() if selected[0].parent().isValid() else None
        for row in range(model.rowCount()):
            group = model.index(row, 0)
            if group.data() == "CAM":
                PREFERENCES["cam_pages"] = [model.index(r, 0, group).data() for r in range(model.rowCount(group))]
    if page is not None:
        page.findChild(QtGui.QLineEdit, "sfssShop").setText("Shop from Preferences")
        settle(5)
        shot(dlg, "preferences.png")
    for b in dlg.findChildren(QtGui.QDialogButtonBox):
        ok = b.button(QtGui.QDialogButtonBox.Ok)
        if ok is not None:
            ok.click()
            return
    dlg.accept()


def shot(widget, name):
    widget.grab().save(os.path.join(OUT, name))
    log("screenshot " + name)


def actions_after(container, name):
    names = [a.objectName() for a in container.actions()]
    return names[names.index(name) + 1] if name in names and names.index(name) + 1 < len(names) else None


def main():
    import common
    from shop_floor_sheet import command, config, data, preferences

    FreeCADGui.activateWorkbench("CAMWorkbench")
    settle(20)
    mw = FreeCADGui.getMainWindow()
    bars = [tb for tb in mw.findChildren(QtGui.QToolBar) if "CAM_Sanity" in [a.objectName() for a in tb.actions()]]
    check(
        "the button is in the CAM toolbar, right after Sanity Check",
        bars and actions_after(bars[0], "CAM_Sanity") == command.COMMAND,
        [a.objectName() for a in bars[0].actions()] if bars else "no toolbar with CAM_Sanity",
    )
    menus = [m for m in mw.findChildren(QtGui.QMenu) if "CAM_Sanity" in [a.objectName() for a in m.actions()]]
    check(
        "and in the menu after it (its settings are in Edit > Preferences, not the menu)",
        menus and actions_after(menus[0], "CAM_Sanity") == command.COMMAND
        and not any("ShopFloorSetupSheet_Settings" == a.objectName() for m in menus for a in m.actions()),
        [a.objectName() for a in menus[0].actions()] if menus else "no menu",
    )

    doc = FreeCAD.newDocument("SheetGui")
    job, model, ops, plane = common.build(doc, program_number=100)  # FreeCAD's own, set for the machine's post
    doc.recompute()
    FreeCADGui.SendMsgToActiveView("ViewFit")
    settle(10)
    FreeCADGui.Selection.addSelection(ops["top"])
    check("the selected operation's job is the one the button makes the sheet of", command.selected_job() == job)
    FreeCADGui.Selection.clearSelection()

    dlg = command.MakeDialog(job)
    dlg.dialog.show()
    settle(10)
    rows = [f["key"] for f in config.load()["job_fields"]]
    check("the Make dialog lists the job's own fields, empty for a new job", list(dlg.editors) == rows and not any(dlg.values().values()), list(dlg.editors))
    check(
        "it would save the sheet next to the document, named from the program number as the post writes it",
        dlg.path.text().endswith("O0100 setup sheet.html"),
        dlg.path.text(),
    )
    dlg.editors["part_number"].setText("PN-GUI-1")
    dlg.editors["notes"].setPlainText("Clamp on the 60 mm faces.\nIndicate the back edge.")
    settle(5)
    shot(dlg.dialog, "make-dialog.png")

    view = FreeCADGui.ActiveDocument.ActiveView
    camera = view.getCamera()
    cube = view.getViewer().isEnabledNaviCube()
    view.setAnimationEnabled(True)  # as a user has it: the picture must put the camera back all the same
    seen = {o.Name: o.ViewObject.Visibility for o in doc.Objects if getattr(o, "ViewObject", None) is not None}
    path = os.path.join(OUT, "gui-sheet.html")
    command.make(dlg.current, dlg.settings, dlg.values(), path, open_after=False)
    dlg.dialog.reject()
    settle(10)
    text = open(path, encoding="utf-8").read()
    check("the sheet is made, with the setup picture in it", "data:image/png;base64," in text.split('class="setup"')[1].split("</section>")[0])
    picture = base64.b64decode(text.split('class="setup"')[1].split("base64,")[1].split('"')[0])
    img = QtGui.QImage.fromData(picture)
    corner = img.copy(img.width() - 150, 0, 150, 150)
    marks = sum(1 for x in range(0, 150, 3) for y in range(0, 150, 3) if QtGui.QColor(corner.pixel(x, y)).lightness() < 235)
    img.save(os.path.join(OUT, "setup-picture.png"))
    check("the setup picture has no navigation cube in its corner", marks < 20, "%d dark points" % marks)
    after = {o.Name: o.ViewObject.Visibility for o in doc.Objects if getattr(o, "ViewObject", None) is not None}
    check(
        "the 3D view's camera, its navigation cube and every object's visibility are as they were",
        view.getCamera() == camera and after == seen and view.getViewer().isEnabledNaviCube() == cube,
        [k for k in seen if seen[k] != after.get(k)] if view.getCamera() == camera else "camera %r / %r" % (camera, view.getCamera()),
    )
    values = data.job_field_values(job, config.load())
    check("the job's own fields are saved on the job", values["part_number"] == "PN-GUI-1" and "Indicate" in values["notes"], values["part_number"])

    # --- the work offsets' axes in the setup picture ---
    from shop_floor_sheet import pictures as pics

    def axis_pixels(uri):
        img = QtGui.QImage.fromData(base64.b64decode(uri.split("base64,")[1]))
        counts = [0, 0, 0]
        for x in range(0, img.width(), 2):
            for y in range(0, img.height(), 2):
                c = QtGui.QColor(img.pixel(x, y))
                rgb = (c.red(), c.green(), c.blue())
                for i, want in enumerate(pics.AXIS_COLORS):
                    if all(abs(v - 255 * w) < 40 for v, w in zip(rgb, want)):
                        counts[i] += 1
        return counts, img

    scene = pics.objects_root(view)
    children = scene.getNumChildren()
    frames = data.work_offset_frames(data.trace_job(job))
    on, img_on = axis_pixels(pics.setup_picture(job, 960, 640, frames))
    off, _ = axis_pixels(pics.setup_picture(job, 960, 640, None))
    img_on.save(os.path.join(OUT, "setup-gnomons.png"))
    check(
        "with the work offsets shown, the picture has their red X, green Y and blue Z axes (G54 and G55); without, none",
        [f["label"] for f in frames] == ["G54", "G55"] and all(n > 30 for n in on) and all(n < 5 for n in off)
        and scene.getTypeId().getName().getString() == "SoFCUnifiedSelection",
        "on %s, off %s" % (on, off),
    )
    check("and the 3D view's scene is as it was", scene.getNumChildren() == children, "%d / %d" % (scene.getNumChildren(), children))

    # --- the setup picture stands on the work plane the program starts on, its Z up ---
    class Recording:  # the 3D view, noting the camera each picture is taken with
        def __init__(self, view):
            self._view, self.taken = view, []

        def __getattr__(self, name):
            return getattr(self._view, name)

        def saveImage(self, *args):
            self.taken.append(FreeCAD.Rotation(self._view.getCameraOrientation()))
            return self._view.saveImage(*args)

    camera_before = FreeCAD.Rotation(view.getCameraOrientation())
    rec = Recording(view)
    real_view, pics._view = pics._view, lambda gdoc: rec
    first = job.Operations.Group[0]
    kept_plane = first.Workplane
    try:
        pics.setup_picture(job, 480, 320)
        first.Workplane = plane  # its Z is the document's +X
        doc.recompute()
        on_side = pics.setup_picture(job, 480, 320)
        with open(os.path.join(OUT, "setup-on-side-plane.png"), "wb") as f:
            f.write(base64.b64decode(on_side.split("base64,")[1]))
        flipped = [round(v, 6) for v in first.Placement.Rotation.multVec(FreeCAD.Vector(0, 0, 1))]
    finally:
        pics._view = real_view
        first.Workplane = kept_plane
        doc.recompute()
    up = [r.inverted().multVec(z) for r, z in zip(rec.taken, (FreeCAD.Vector(0, 0, 1), plane.Placement.Rotation.multVec(FreeCAD.Vector(0, 0, 1))))]
    check(
        "the setup picture is FreeCAD's isometric view of the first operation's work plane: its Z straight up the "
        "picture (on no plane, the document's Z; on the Side plane, the document's +X)",
        len(up) == 2 and all(abs(u.x) < 1e-6 and u.y > 0.8 for u in up) and flipped == [1, 0, 0]
        and not rec.taken[0].isSame(rec.taken[1], 1e-6),
        "%s %s" % (up, flipped),
    )
    check("and the view's camera is put back", FreeCAD.Rotation(view.getCameraOrientation()).isSame(camera_before, 1e-9))
    check("and the sheet shows them", "PN-GUI-1" in text and "Indicate the back edge." in text)
    doc.undo()
    check("saving them is one step to undo", not data.job_field_values(job, config.load())["part_number"])
    doc.redo()

    # --- the settings dialog ---
    # --- Edit > Preferences > CAM > Shop Floor Setup Sheet, as the Settings button opens it ---
    dlg = command.MakeDialog(job)
    dlg.dialog.show()
    settle(5)
    custom_out = os.path.join(OUT, "custom-picked.html")
    dlg.path.setText(custom_out)
    dlg._custom_path = True
    dlg.open.setChecked(False)
    dlg.edit_settings()  # FreeCAD's own preferences, modal: the watchdog looks in and clicks OK
    settle(5)
    check(
        "Settings… opens FreeCAD's preferences at the page: CAM > Shop Floor Setup Sheet",
        PREFERENCES.get("visible") and PREFERENCES.get("selected") == "Shop Floor Setup Sheet" and PREFERENCES.get("group") == "CAM",
        PREFERENCES,
    )
    check(
        "it comes after CAM's own pages, so CAM's preferences still open on CAM's first page",
        PREFERENCES.get("cam_pages") and PREFERENCES["cam_pages"][-1] == "Shop Floor Setup Sheet" and len(PREFERENCES["cam_pages"]) > 1,
        PREFERENCES.get("cam_pages"),
    )
    check("OK there saves what was changed on the page", config.load()["shop"]["name"] == "Shop from Preferences", config.load()["shop"])
    check("user-chosen output path and open checkbox survive Settings closing", dlg.path.text() == custom_out and not dlg.open.isChecked(), (dlg.path.text(), dlg.open.isChecked()))
    dlg.dialog.reject()

    # --- the page itself, as FreeCAD makes, loads and saves it ---
    pref = preferences.ShopFloorSetupSheetPreferences()
    pref.loadSettings()
    sd = pref.page
    sd.dialog.resize(760, 520)
    sd.dialog.show()
    settle(10)
    shot(sd.dialog, "settings-sheet.png")
    sd.shop.setText("i-machine-things")
    size = sd.setup_size
    size.set(480, 320, True)
    size.width.setValue(600)
    linked = size.height.value() == 400
    size.height.setValue(250)
    linked = linked and size.width.value() == 375
    size.lock.setChecked(False)
    size.width.setValue(700)
    size.set(480, 320, True)
    size.width.setValue(120)
    clamped_ok = (size.width.value(), size.height.value()) == (150, 100)
    size.set(600, 400, True)
    size.lock.setChecked(False)
    size.width.setValue(700)
    size.height.setValue(250)
    check(
        "Lock aspect ratio: the setup picture's height follows its width (480×320 to 600 wide: 400), "
        "keeps ratio at limits (120 -> 150×100), and unlocked they are set apart",
        linked and clamped_ok and (size.width.value(), size.height.value()) == (700, 250),
        "%d × %d" % (size.width.value(), size.height.value()),
    )
    size.set(600, 400, True)
    tool = sd.tool_size
    tool.set(64, 64, True)
    tool.height.setValue(100)
    ok = tool.width.value() == 100
    tool.lock.setChecked(False)
    tool.width.setValue(40)
    tool.height.setValue(80)
    check("and the same for the tool pictures", ok and (tool.width.value(), tool.height.value()) == (40, 80))
    sd.tabs.setCurrentIndex(1)
    keys = [s["key"] for s in sd.settings["sections"]]
    sd.sections.setCurrentRow(keys.index("job"))
    settle(2)
    job_fields = [f["key"] for f in config.section(sd.settings, "job")["fields"]]
    sd.fields.topLevelItem(job_fields.index("jf:part_number")).setText(1, "Part ID")
    sd.sections.setCurrentRow(keys.index("operations"))
    settle(5)
    fields = [f["key"] for f in config.section(sd.settings, "operations")["fields"]]
    sd.fields.topLevelItem(fields.index("type")).setCheckState(0, QtCore.Qt.Unchecked)
    sd.fields.topLevelItem(fields.index("name")).setText(1, "Op name")
    check("Add property puts a property of the operation in the list", sd.add_property("StepDown", "Step down") and sd.fields.topLevelItemCount() == len(fields) + 1)
    settle(5)
    shot(sd.dialog, "settings-sections.png")
    sd.tabs.setCurrentIndex(2)
    sd.add_job_field("Heat lot")
    sd.job_fields.item(1, 0).setText("")
    sd.job_fields.setCurrentCell(0, 0)
    sd._move_job_field(1)
    move_ok = sd.job_fields.currentRow() == 1 and sd.job_fields.item(0, 0).text() == "" and sd.job_fields.item(1, 0).text() == "Part number"
    sd._move_job_field(-1)
    sd.job_fields.item(1, 0).setText("Revision")
    check("moving job fields keeps blank-labeled rows in place", move_ok)
    pn_row = next(r for r in range(sd.job_fields.rowCount()) if sd.job_fields.item(r, 0).data(QtCore.Qt.UserRole) == "part_number")
    sd.job_fields.item(pn_row, 0).setText("Part code")  # renamed on the Job fields tab, not applied yet
    sd.tabs.setCurrentIndex(1)
    sd.sections.setCurrentRow(keys.index("job"))
    settle(2)
    pn_index = [f["key"] for f in config.section(sd.settings, "job")["fields"]].index("jf:part_number")
    sd.fields.topLevelItem(pn_index).setText(1, "Part code")
    same_as_draft = not config.section(sd.settings, "job")["fields"][pn_index].get("custom_label")
    sd.fields.topLevelItem(pn_index).setText(1, "Part ID")
    sd.job_fields.item(pn_row, 0).setText("Part number")
    sd.tabs.setCurrentIndex(2)
    check(
        "a Sections label the same as the Job fields tab's current, unapplied one is no override",
        same_as_draft and config.section(sd.settings, "job")["fields"][pn_index].get("custom_label"),
    )
    settle(5)
    shot(sd.dialog, "settings-job-fields.png")
    sd.tabs.setCurrentIndex(5)
    from shop_floor_sheet import TEMPLATE

    old = os.path.join(OUT, "old-template.html")
    text_old = open(TEMPLATE, encoding="utf-8").read().replace(' style="{{picture_style}}"', "").replace(' style="{{image_style}}"', "")
    open(old, "w", encoding="utf-8").write(text_old)
    sd.template.setText(old)
    sd.custom.setChecked(True)
    settle(5)
    note = sd.template_note.text()
    shown = sd.template_note.isVisible()
    shot(sd.dialog, "settings-template-old.png")
    sd.builtin.setChecked(True)
    settle(2)
    check(
        "a template that does not use the picture sizes gets a note under it saying so (both pictures); "
        "the built-in one none",
        shown and "setup picture" in note and "tool pictures" in note and not sd.template_note.isVisible(),
        note[:120],
    )
    bad_utf8 = os.path.join(OUT, "bad-utf8.html")
    open(bad_utf8, "wb").write(b"\xff\xfe<html>")
    sd.template.setText(bad_utf8)
    sd.custom.setChecked(True)
    settle(2)
    bad_note = sd.template_note.text()
    check("invalid UTF-8 template shows a read warning instead of raising", "cannot be read" in bad_note, bad_note)
    copy = os.path.join(OUT, "my-template.html")
    sd.copy_template(copy)
    settle(5)
    shot(sd.dialog, "settings-template.png")
    check(
        "Save a copy of the built-in template writes it and picks it; it uses the sizes, so no note",
        os.path.isfile(copy) and sd.custom.isChecked() and sd.template.text() == copy and not sd.template_note.isVisible(),
    )
    sd.sections.setCurrentRow(keys.index("job"))
    settle(2)
    customer = next(r for r in range(sd.job_fields.rowCount()) if sd.job_fields.item(r, 0).data(QtCore.Qt.UserRole) == "customer")
    sd.job_fields.setCurrentCell(customer, 0)
    sd._remove_job_field()
    sd.save()  # Apply: the page stays open
    shown = [sd.fields.topLevelItem(i).text(0) for i in range(sd.fields.topLevelItemCount())]
    check(
        "Apply after removing a job field shows the Job section's fields as saved, so the next edit lands on the right one",
        len(shown) == len(config.section(sd.settings, "job")["fields"]) and not any("Customer" in t for t in shown),
        shown,
    )
    pref.saveSettings()
    sd.dialog.close()
    settle(5)
    s = config.load()
    job_sec_fields = {f["key"]: f for f in config.section(s, "job")["fields"]}
    check("renaming a job field label in Sections survives Apply", job_sec_fields["jf:part_number"]["label"] == "Part ID", job_sec_fields["jf:part_number"])
    ops_fields = {f["key"]: f for f in config.section(s, "operations")["fields"]}
    check(
        "OK saves the picture sizes and locks",
        (s["pictures"]["width"], s["pictures"]["height"], s["pictures"]["lock"], s["pictures"]["tool_width"], s["pictures"]["tool_height"], s["pictures"]["tool_lock"])
        == (600, 400, True, 40, 80, False),
        s["pictures"],
    )
    check(
        "OK saves the settings: the shop name, the unticked and renamed fields, the property, the job field, the template",
        s["shop"]["name"] == "i-machine-things" and not ops_fields["type"]["show"] and ops_fields["name"]["label"] == "Op name"
        and "prop:StepDown" in ops_fields and any(f["label"] == "Heat lot" for f in s["job_fields"]) and s["template"] == copy,
        s["shop"],
    )

    dlg = command.MakeDialog(job)
    dlg.dialog.show()
    settle(5)
    check("the Make dialog then asks for the new job field too, and keeps what was saved", "heat_lot" in dlg.editors and dlg.editors["part_number"].text() == "PN-GUI-1", list(dlg.editors))
    dlg.editors["heat_lot"].setText("H-4471")
    path2 = os.path.join(OUT, "gui-sheet-2.html")
    command.make(dlg.current, dlg.settings, dlg.values(), path2, open_after=False)
    dlg.dialog.reject()
    text2 = open(path2, encoding="utf-8").read()
    table = text2.split('class="table operations"')[1].split("</table>")[0]
    setup = text2.split('class="setup"')[1].split("</section>")[0]
    img = QtGui.QImage.fromData(base64.b64decode(setup.split("base64,")[1].split('"')[0]))
    check(
        "the setup picture is made at twice the size it is shown at (600 × 400 shown: 1200 × 800), shown 600 wide",
        (img.width(), img.height()) == (1200, 800) and "width:600px;" in setup,
        "%d × %d" % (img.width(), img.height()),
    )
    tools_table = text2.split('class="table tools"')[1].split("</table>")[0]
    styles = re.findall(r'<img src="data:[^"]*" style="([^"]*)"', tools_table)
    check("both tools' pictures at 40 × 80, stretched (unlocked)", styles == ["width:40px;height:80px;object-fit:fill"] * 2, styles)
    check(
        "the next sheet follows the settings: shop name, renamed and added columns, no Type, the new job field",
        "i-machine-things" in text2 and "<th>Op name</th>" in table and "<th>Step down</th>" in table and "<th>Type</th>" not in table and "H-4471" in text2,
    )


timer = QtCore.QTimer()
timer.timeout.connect(watchdog)
timer.start(500)
try:
    main()
except Exception:
    log(traceback.format_exc())
    RESULTS.append(False)
log("%d pass, %d fail" % (sum(RESULTS), len(RESULTS) - sum(RESULTS)))
LOG.close()
os._exit(0)

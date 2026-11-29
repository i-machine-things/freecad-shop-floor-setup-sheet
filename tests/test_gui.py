# SPDX-License-Identifier: LGPL-2.1-or-later
"""GUI test for Shop Floor Setup Sheet: the buttons, the Make dialog, the setup picture and the
settings dialog, in FreeCAD 26.3. Run with tests/run_gui_test.sh."""

import os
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


def watchdog():
    """Close any dialog that should not be there, so the test never waits for a click."""
    for w in QtGui.QApplication.topLevelWidgets():
        if isinstance(w, QtGui.QDialog) and w.isVisible() and w.objectName() not in ("sfssMakeDialog", "sfssSettingsDialog"):
            text = w.text() if isinstance(w, QtGui.QMessageBox) else w.windowTitle()
            log("UNEXPECTED dialog %s: %r" % (w.metaObject().className(), text))
            RESULTS.append(False)
            w.reject()


def shot(widget, name):
    widget.grab().save(os.path.join(OUT, name))
    log("screenshot " + name)


def actions_after(container, name):
    names = [a.objectName() for a in container.actions()]
    return names[names.index(name) + 1] if name in names and names.index(name) + 1 < len(names) else None


def main():
    import common
    from shop_floor_sheet import command, config, data, settings_dialog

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
        "and in the menu after it, with its settings next",
        menus and actions_after(menus[0], "CAM_Sanity") == command.COMMAND and actions_after(menus[0], command.COMMAND) == command.SETTINGS_COMMAND,
        [a.objectName() for a in menus[0].actions()] if menus else "no menu",
    )

    doc = FreeCAD.newDocument("SheetGui")
    job, model, ops, plane = common.build(doc)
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
    check("it would save the sheet next to the document, named from the program", dlg.path.text().endswith("Job setup sheet.html"), dlg.path.text())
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
    import base64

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
    check("and the sheet shows them", "PN-GUI-1" in text and "Indicate the back edge." in text)
    doc.undo()
    check("saving them is one step to undo", not data.job_field_values(job, config.load())["part_number"])
    doc.redo()

    # --- the settings dialog ---
    sd = settings_dialog.SettingsDialog(mw)
    sd.dialog.show()
    settle(10)
    shot(sd.dialog, "settings-sheet.png")
    sd.shop.setText("i-machine-things")
    sd.tabs.setCurrentIndex(1)
    keys = [s["key"] for s in sd.settings["sections"]]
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
    settle(5)
    shot(sd.dialog, "settings-job-fields.png")
    sd.tabs.setCurrentIndex(5)
    copy = os.path.join(OUT, "my-template.html")
    sd.copy_template(copy)
    settle(5)
    shot(sd.dialog, "settings-template.png")
    check("Save a copy of the built-in template writes it and picks it", os.path.isfile(copy) and sd.custom.isChecked() and sd.template.text() == copy)
    sd.accept()
    settle(5)
    s = config.load()
    ops_fields = {f["key"]: f for f in config.section(s, "operations")["fields"]}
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

# SPDX-License-Identifier: LGPL-2.1-or-later
"""The Shop Floor Setup Sheet buttons in the CAM workbench."""

import FreeCAD
import FreeCADGui

from . import ICON

COMMAND = "ShopFloorSetupSheet_Make"
TITLE = "Shop Floor Setup Sheet"


def is_job(obj):
    return hasattr(obj, "Operations") and hasattr(obj, "Stock") and hasattr(obj, "Tools")


def jobs_of(doc):
    return [o for o in doc.Objects if is_job(o)] if doc else []


def selected_job():
    """The job of the selection, or the only job in the document."""
    for obj in FreeCADGui.Selection.getSelection():
        for o in [obj] + list(obj.InListRecursive):
            if is_job(o):
                return o
    jobs = jobs_of(FreeCAD.ActiveDocument)
    return jobs[0] if len(jobs) == 1 else None


class MakeDialog:
    """Pick the job, fill in its own fields, choose where the sheet goes."""

    def __init__(self, job):
        from PySide import QtGui

        from . import config

        self.settings = config.load()
        self.jobs = jobs_of(job.Document)
        d = self.dialog = QtGui.QDialog(FreeCADGui.getMainWindow())
        d.setObjectName("sfssMakeDialog")
        d.setWindowTitle(TITLE)
        d.setMinimumWidth(560)
        layout = QtGui.QVBoxLayout(d)
        top = QtGui.QFormLayout()
        self.job = QtGui.QComboBox()
        self.job.setObjectName("sfssJob")
        for j in self.jobs:
            self.job.addItem(j.Label)
        self.job.setCurrentIndex(self.jobs.index(job))
        top.addRow("Job", self.job)
        layout.addLayout(top)
        self.fields_box = QtGui.QGroupBox("Job fields (saved with the job)")
        self.fields_box.setObjectName("sfssFields")
        self.form = QtGui.QFormLayout(self.fields_box)
        layout.addWidget(self.fields_box)
        where = QtGui.QHBoxLayout()
        self.path = QtGui.QLineEdit()
        self.path.setObjectName("sfssPath")
        browse = QtGui.QPushButton("Browse…")
        browse.clicked.connect(self.browse)
        where.addWidget(QtGui.QLabel("Save to"))
        where.addWidget(self.path, 1)
        where.addWidget(browse)
        layout.addLayout(where)
        self.open = QtGui.QCheckBox("Open the sheet when it is made")
        self.open.setObjectName("sfssOpen")
        layout.addWidget(self.open)
        buttons = QtGui.QDialogButtonBox()
        self.make_button = buttons.addButton("Make sheet", QtGui.QDialogButtonBox.AcceptRole)
        self.make_button.setObjectName("sfssMake")
        settings = buttons.addButton("Settings…", QtGui.QDialogButtonBox.ActionRole)
        settings.setObjectName("sfssSettings")
        settings.setToolTip("Edit > Preferences > CAM > Shop Floor Setup Sheet")
        buttons.addButton(QtGui.QDialogButtonBox.Cancel)
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        settings.clicked.connect(self.edit_settings)
        layout.addWidget(buttons)
        self.job.currentIndexChanged.connect(lambda *_: self._job_changed())
        self.path.textEdited.connect(lambda *_: setattr(self, "_custom_path", True))
        self.open.toggled.connect(lambda *_: None if self._loading else setattr(self, "_custom_open", True))
        self.editors = {}
        self._loading = False
        self._custom_path = False
        self._custom_open = False
        self.load_job()

    @property
    def current(self):
        return self.jobs[self.job.currentIndex()]

    def _job_changed(self):
        self._custom_path = False
        self._custom_open = False
        self.load_job()

    def load_job(self):
        from PySide import QtGui

        from . import data, sheet

        while self.form.rowCount():
            self.form.removeRow(0)
        self.editors = {}
        values = data.job_field_values(self.current, self.settings)
        for f in self.settings["job_fields"]:
            if f.get("kind") == "text":
                w = QtGui.QPlainTextEdit(values.get(f["key"], ""))
                w.setFixedHeight(w.fontMetrics().lineSpacing() * 4 + 12)
            else:
                w = QtGui.QLineEdit(values.get(f["key"], ""))
            w.setObjectName("sfss_jf_" + f["key"])
            self.form.addRow(f["label"], w)
            self.editors[f["key"]] = w
        self.fields_box.setVisible(bool(self.editors))
        machine = None
        if getattr(self.current, "Machine", ""):
            try:
                from Machine.models.machine import MachineFactory

                machine = MachineFactory.get_machine(self.current.Machine)
            except Exception:
                machine = None
        self._loading = True
        try:
            if not self._custom_path:
                self.path.setText(sheet.output_path(self.current, self.settings, data.program_number(self.current, machine)))
            if not self._custom_open:
                self.open.setChecked(bool(self.settings["output"].get("open", True)))
        finally:
            self._loading = False

    def values(self):
        out = {}
        for key, w in self.editors.items():
            out[key] = w.toPlainText() if hasattr(w, "toPlainText") else w.text()
        return out

    def browse(self):
        from PySide import QtGui

        path, _ = QtGui.QFileDialog.getSaveFileName(self.dialog, TITLE, self.path.text(), "Web page (*.html)")
        if path:
            if not path.lower().endswith((".html", ".htm")):
                path += ".html"
            self._custom_path = True
            self.path.setText(path)

    def edit_settings(self):
        """FreeCAD's preferences at this add-on's page; then the dialog as they now say."""
        from . import config, preferences

        values = self.values()
        preferences.show()
        self.settings = config.load()
        self.load_job()
        for key, w in self.editors.items():  # keep what was typed
            if key in values:
                if hasattr(w, "setPlainText"):
                    w.setPlainText(values[key])
                else:
                    w.setText(values[key])

    def exec_(self):
        return self.dialog.exec_()


def make(job, settings, values, path, open_after=True, pictures=True):
    """Save values on job, make its sheet at path, open it. Returns the path."""
    from . import data
    from . import pictures as pics
    from . import sheet

    doc = job.Document
    doc.openTransaction("Shop Floor Setup Sheet fields")
    changed = data.store_job_fields(job, values)
    if changed:
        doc.commitTransaction()
    else:
        doc.abortTransaction()
    found = {}
    tr = data.trace_job(job)  # once, for the picture's work offsets and the sheet
    if pictures:
        if settings["pictures"].get("setup", True):
            frames = data.work_offset_frames(tr) if settings["pictures"].get("gnomons", True) else None
            # made at twice the size it is shown at, to print sharp
            found["setup"] = pics.setup_picture(
                job, 2 * int(settings["pictures"].get("width", 480)), 2 * int(settings["pictures"].get("height", 320)), frames, scale=2
            )
        if settings["pictures"].get("tools", True):
            found["tools"] = pics.tool_pictures(job)
    text, _ = sheet.make(job, settings, values, found, tr)
    sheet.write(path, text)
    FreeCAD.Console.PrintMessage("Shop Floor Setup Sheet: %s\n" % path)
    if open_after:
        from PySide import QtCore, QtGui

        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(path))
    return path


class MakeSheet:
    def GetResources(self):
        return {
            "Pixmap": ICON,
            "MenuText": TITLE,
            "ToolTip": (
                "Make a printable setup sheet of the selected job for the machine operator:\n"
                "work offsets, stock, tools, operations, times, notes and sign-off.\n"
                "What it shows is set in Edit > Preferences > CAM > Shop Floor Setup Sheet."
            ),
        }

    def IsActive(self):
        return bool(jobs_of(FreeCAD.ActiveDocument))

    def Activated(self):
        from PySide import QtCore, QtGui

        from . import render

        job = selected_job()
        if job is None:
            QtGui.QMessageBox.information(FreeCADGui.getMainWindow(), TITLE, "Select a CAM job.")
            return
        dlg = MakeDialog(job)
        if not dlg.exec_():
            return
        path = dlg.path.text().strip()
        if not path:
            return
        QtGui.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        error = None
        try:
            make(dlg.current, dlg.settings, dlg.values(), path, dlg.open.isChecked())
        except (render.TemplateError, OSError, ValueError) as e:
            error = e
        finally:
            QtGui.QApplication.restoreOverrideCursor()
        if error is not None:
            FreeCAD.Console.PrintError("Shop Floor Setup Sheet: %s\n" % error)
            QtGui.QMessageBox.warning(FreeCADGui.getMainWindow(), TITLE, str(error))


class _Manipulator:
    """Puts the button right after FreeCAD's Sanity Check, in the CAM workbench only (its
    commands are nowhere else): in its toolbar (before Post, which follows Sanity Check there:
    a toolbar takes a command only before another), its menu and the job's context menu."""

    def modifyToolBars(self):
        return [{"insert": COMMAND, "toolItem": "CAM_PostTools"}]

    def modifyMenuBar(self):
        return [{"insert": COMMAND, "menuItem": "CAM_Sanity", "after": ""}]

    def modifyContextMenu(self, recipient):
        if recipient == "Tree":
            return [{"insert": COMMAND, "menuItem": "CAM_Sanity", "after": ""}]
        return []


def register():
    FreeCADGui.addCommand(COMMAND, MakeSheet())
    if not getattr(FreeCADGui, "_ShopFloorSetupSheetManipulator", None):
        FreeCADGui._ShopFloorSetupSheetManipulator = _Manipulator()
        FreeCADGui.addWorkbenchManipulator(FreeCADGui._ShopFloorSetupSheetManipulator)
    try:  # the settings' page in Edit > Preferences; the button does not depend on it
        from . import preferences

        preferences.register()
    except Exception as e:
        FreeCAD.Console.PrintError("Shop Floor Setup Sheet: no preferences page (%s)\n" % e)

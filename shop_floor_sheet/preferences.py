# SPDX-License-Identifier: LGPL-2.1-or-later
"""The settings of the shop floor setup sheet, a page of FreeCAD's preferences (Edit >
Preferences > CAM > Shop Floor Setup Sheet): what it shows, in what order and under what names,
the job's own fields, the sign-off boxes, where it is saved and which template lays it out."""

import copy
import shutil

from PySide import QtCore, QtGui

from . import TEMPLATE, config, render

TITLE = "Shop Floor Setup Sheet"
PAGE = "ShopFloorSetupSheetPreferences"  # the page's name in FreeCAD's preferences (its class)
CHECKED = QtCore.Qt.Checked
UNCHECKED = QtCore.Qt.Unchecked


class LinkedSize:
    """A width and a height spin box, and a Lock aspect ratio check box: while it is ticked,
    changing one changes the other, at the ratio they had when it was ticked."""

    def __init__(self, width, height, lock):
        self.width, self.height, self.lock = width, height, lock
        self.ratio = 1.0
        self._busy = False
        width.valueChanged.connect(self._width_changed)
        height.valueChanged.connect(self._height_changed)
        lock.toggled.connect(self._locked)

    def set(self, width, height, locked):
        self._busy = True
        self.width.setValue(width)
        self.height.setValue(height)
        self._busy = False
        self.lock.setChecked(locked)
        self.ratio = self.height.value() / max(1, self.width.value())

    def _locked(self, on):
        if on:
            self.ratio = self.height.value() / max(1, self.width.value())

    def _sync(self, source, target, value, to_target, to_source):
        if self._busy or not self.lock.isChecked():
            return
        other = round(to_target(value))
        lo, hi = target.minimum(), target.maximum()
        self._busy = True
        try:
            if other < lo or other > hi:
                other = max(lo, min(hi, other))
                clamped = max(source.minimum(), min(source.maximum(), round(to_source(other))))
                if clamped != value:
                    source.setValue(clamped)
            target.setValue(other)
        finally:
            self._busy = False

    def _width_changed(self, value):
        self._sync(
            self.width,
            self.height,
            value,
            lambda w: w * self.ratio,
            lambda h: h / self.ratio if self.ratio else h,
        )

    def _height_changed(self, value):
        self._sync(
            self.height,
            self.width,
            value,
            lambda h: h / self.ratio if self.ratio else h,
            lambda w: w * self.ratio,
        )


def _move(widget, rows, delta):
    """Move the current row of a list/tree widget by delta in rows (a list kept in step)."""
    i = widget.currentRow() if hasattr(widget, "currentRow") else widget.indexOfTopLevelItem(widget.currentItem())
    j = i + delta
    if i < 0 or j < 0 or j >= len(rows):
        return None
    rows[i], rows[j] = rows[j], rows[i]
    return j


class SettingsWidget:
    """The settings' tabs, with Import, Export and Restore defaults: the preference page's
    form."""

    def __init__(self, settings=None):
        self.settings = copy.deepcopy(settings or config.load())
        d = self.dialog = QtGui.QWidget()  # the parent of the questions it asks
        d.setObjectName("sfssSettingsPage")
        d.setWindowTitle(TITLE)
        layout = QtGui.QVBoxLayout(d)
        layout.setContentsMargins(0, 0, 0, 0)
        self.tabs = QtGui.QTabWidget()
        layout.addWidget(self.tabs)
        self._sheet_tab()
        self._sections_tab()
        self._job_fields_tab()
        self._signoff_tab()
        self._output_tab()
        self._template_tab()
        row = QtGui.QHBoxLayout()
        for text, name, slot in (
            ("Import…", "sfssImport", self.import_settings),
            ("Export…", "sfssExport", self.export_settings),
            ("Restore defaults", "sfssDefaults", self.restore_defaults),
        ):
            b = QtGui.QPushButton(text)
            b.setObjectName(name)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        layout.addLayout(row)
        self.load()

    # --- the tabs ---------------------------------------------------------------------------

    def _sheet_tab(self):
        w = QtGui.QWidget()
        f = QtGui.QFormLayout(w)
        self.title = QtGui.QLineEdit()
        self.title.setObjectName("sfssTitle")
        f.addRow("Title", self.title)
        self.shop = QtGui.QLineEdit()
        self.shop.setObjectName("sfssShop")
        f.addRow("Shop name", self.shop)
        logo = QtGui.QHBoxLayout()
        self.logo = QtGui.QLineEdit()
        self.logo.setObjectName("sfssLogo")
        b = QtGui.QPushButton("Browse…")
        b.clicked.connect(lambda: self._browse_open(self.logo, "Pictures (*.png *.jpg *.jpeg *.svg)"))
        logo.addWidget(self.logo, 1)
        logo.addWidget(b)
        f.addRow("Logo", logo)
        self.footer = QtGui.QLineEdit()
        self.footer.setObjectName("sfssFooter")
        f.addRow("Footer", self.footer)
        self.units = QtGui.QComboBox()
        self.units.setObjectName("sfssUnits")
        for text, key in (("As the program is written (G20 / G21)", "program"), ("Inch", "inch"), ("Millimetre", "mm")):
            self.units.addItem(text, key)
        f.addRow("Units", self.units)
        dec = QtGui.QHBoxLayout()
        self.dec_inch = QtGui.QSpinBox()
        self.dec_mm = QtGui.QSpinBox()
        for s in (self.dec_inch, self.dec_mm):
            s.setRange(*config.RANGES["decimals.mm"])
        dec.addWidget(QtGui.QLabel("inch"))
        dec.addWidget(self.dec_inch)
        dec.addWidget(QtGui.QLabel("mm"))
        dec.addWidget(self.dec_mm)
        self.trim = QtGui.QCheckBox("Leave off trailing zeros")
        dec.addWidget(self.trim)
        dec.addStretch(1)
        f.addRow("Decimal places", dec)
        self.hide_empty = QtGui.QCheckBox("Leave out empty fields, and table columns with nothing in them")
        self.hide_empty.setObjectName("sfssHideEmpty")
        f.addRow("", self.hide_empty)
        self.used_only = QtGui.QCheckBox("List only the tools the program uses")
        f.addRow("Tools", self.used_only)
        self.pic_setup, self.setup_size = self._picture_row(f, "Setup picture", "sfssPicSetup", *config.RANGES["pictures.width"])
        self.pic_setup.setToolTip("The part on its stock, with the job's work planes. Made at twice this size, to print sharp.")
        self.gnomons = QtGui.QCheckBox("Show each work offset's axes in it, labelled with its number (G54, G55…)")
        self.gnomons.setObjectName("sfssGnomons")
        self.gnomons.setToolTip(
            "At each work offset's X0 Y0 Z0 on the part, its X (red), Y (green) and Z (blue) as the\n"
            "program's numbers point them, worked out from the operations cut under it.\n"
            "In place of the work planes' own axes."
        )
        f.addRow("", self.gnomons)
        self.pic_tools, self.tool_size = self._picture_row(f, "Tool pictures", "sfssPicTools", *config.RANGES["pictures.tool_width"])
        self.tool_size.lock.setToolTip(
            "Ticked: the width and height change together, and each tool's picture keeps its own\n"
            "proportions in this box. Unticked: the picture is stretched to the box."
        )
        self.tc_time = QtGui.QDoubleSpinBox()
        self.tc_time.setRange(*config.RANGES["tool_change_time"])
        self.tc_time.setDecimals(1)
        self.tc_time.setSuffix(" s")
        self.tc_time.setToolTip("Added to the estimated cycle time for each tool change.")
        f.addRow("Tool change time", self.tc_time)
        self.tabs.addTab(w, "Sheet")

    def _picture_row(self, form, label, name, low, high):
        row = QtGui.QHBoxLayout()
        show = QtGui.QCheckBox("Show")
        show.setObjectName(name)
        width, height = QtGui.QSpinBox(), QtGui.QSpinBox()
        for s, which in ((width, "W"), (height, "H")):
            s.setRange(low, high)
            s.setSuffix(" px")
            s.setObjectName(name + which)
        lock = QtGui.QCheckBox("Lock aspect ratio")
        lock.setObjectName(name + "Lock")
        for x in (show, QtGui.QLabel("Width"), width, QtGui.QLabel("Height"), height, lock):
            row.addWidget(x)
        row.addStretch(1)
        form.addRow(label, row)
        return show, LinkedSize(width, height, lock)

    def _sections_tab(self):
        w = QtGui.QWidget()
        h = QtGui.QHBoxLayout(w)
        left = QtGui.QVBoxLayout()
        left.addWidget(QtGui.QLabel("Sections (tick to show, double-click to rename)"))
        self.sections = QtGui.QListWidget()
        self.sections.setObjectName("sfssSections")
        left.addWidget(self.sections, 1)
        lb = QtGui.QHBoxLayout()
        for text, delta in (("Up", -1), ("Down", 1)):
            b = QtGui.QPushButton(text)
            b.clicked.connect(lambda _=False, dl=delta: self._move_section(dl))
            lb.addWidget(b)
        left.addLayout(lb)
        h.addLayout(left, 2)
        right = QtGui.QVBoxLayout()
        self.fields_label = QtGui.QLabel()
        right.addWidget(self.fields_label)
        self.fields = QtGui.QTreeWidget()
        self.fields.setObjectName("sfssFieldList")
        self.fields.setHeaderLabels(["Field", "Label on the sheet"])
        self.fields.setRootIsDecorated(False)
        self.fields.header().setStretchLastSection(True)
        self.fields.setColumnWidth(0, 200)
        right.addWidget(self.fields, 1)
        rb = QtGui.QHBoxLayout()
        for text, delta in (("Up", -1), ("Down", 1)):
            b = QtGui.QPushButton(text)
            b.clicked.connect(lambda _=False, dl=delta: self._move_field(dl))
            rb.addWidget(b)
        self.add_prop = QtGui.QPushButton("Add property…")
        self.add_prop.setObjectName("sfssAddProperty")
        self.add_prop.setToolTip(
            "Show any property of the operation (or of the tool bit, in Tools) by its name,\n"
            "as FreeCAD's property editor lists it: StepDown, StepOver, Comment, CornerRadius…"
        )
        self.add_prop.clicked.connect(self._add_property)
        self.remove_prop = QtGui.QPushButton("Remove")
        self.remove_prop.clicked.connect(self._remove_property)
        rb.addWidget(self.add_prop)
        rb.addWidget(self.remove_prop)
        right.addLayout(rb)
        h.addLayout(right, 3)
        self.sections.currentRowChanged.connect(lambda *_: self._show_fields())
        self.sections.itemChanged.connect(self._section_changed)
        self.fields.itemChanged.connect(self._field_changed)
        self.tabs.addTab(w, "Sections")

    def _job_fields_tab(self):
        w = QtGui.QWidget()
        v = QtGui.QVBoxLayout(w)
        v.addWidget(
            QtGui.QLabel(
                "Your own fields, typed in when you make a sheet and saved with the job. A line "
                "is listed in the Job section;\na paragraph has a place of its own in the Notes section."
            )
        )
        self.job_fields = QtGui.QTableWidget(0, 3)
        self.job_fields.setObjectName("sfssJobFields")
        self.job_fields.setHorizontalHeaderLabels(["Label", "Kind", "Default"])
        self.job_fields.horizontalHeader().setStretchLastSection(True)
        self.job_fields.setColumnWidth(0, 200)
        self.job_fields.setColumnWidth(1, 110)
        v.addWidget(self.job_fields, 1)
        row = QtGui.QHBoxLayout()
        for text, slot in (("Add", self._add_job_field), ("Remove", self._remove_job_field), ("Up", lambda: self._move_job_field(-1)), ("Down", lambda: self._move_job_field(1))):
            b = QtGui.QPushButton(text)
            b.setObjectName("sfssJobField" + text)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        self.tabs.addTab(w, "Job fields")

    def _signoff_tab(self):
        w = QtGui.QWidget()
        v = QtGui.QVBoxLayout(w)
        v.addWidget(QtGui.QLabel("One box per line, with lines for a name and a date. Double-click to rename."))
        self.signoff = QtGui.QListWidget()
        self.signoff.setObjectName("sfssSignoff")
        v.addWidget(self.signoff, 1)
        row = QtGui.QHBoxLayout()
        for text, slot in (("Add", self._add_signoff), ("Remove", self._remove_signoff)):
            b = QtGui.QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        self.tabs.addTab(w, "Sign-off")

    def _output_tab(self):
        w = QtGui.QWidget()
        f = QtGui.QFormLayout(w)
        self.folder = QtGui.QComboBox()
        self.folder.setObjectName("sfssFolder")
        for text, key in (
            ("Next to the job's G-code (last posted)", "gcode"),
            ("Next to the document", "document"),
            ("In this folder", "fixed"),
        ):
            self.folder.addItem(text, key)
        f.addRow("Save the sheet", self.folder)
        fixed = QtGui.QHBoxLayout()
        self.fixed = QtGui.QLineEdit()
        b = QtGui.QPushButton("Browse…")
        b.clicked.connect(self._browse_folder)
        fixed.addWidget(self.fixed, 1)
        fixed.addWidget(b)
        f.addRow("Folder", fixed)
        self.name = QtGui.QLineEdit()
        self.name.setObjectName("sfssName")
        f.addRow("File name", self.name)
        f.addRow("", QtGui.QLabel("{program}, {job}, {document} and {date} are filled in; .html is added."))
        self.open_after = QtGui.QCheckBox("Open the sheet when it is made")
        f.addRow("", self.open_after)
        self.tabs.addTab(w, "Output")

    def _template_tab(self):
        w = QtGui.QWidget()
        v = QtGui.QVBoxLayout(w)
        self.builtin = QtGui.QRadioButton("The built-in layout")
        self.builtin.setObjectName("sfssBuiltin")
        self.custom = QtGui.QRadioButton("My own template:")
        self.custom.setObjectName("sfssCustom")
        v.addWidget(self.builtin)
        row = QtGui.QHBoxLayout()
        row.addWidget(self.custom)
        self.template = QtGui.QLineEdit()
        self.template.setObjectName("sfssTemplate")
        b = QtGui.QPushButton("Browse…")
        b.clicked.connect(lambda: self._browse_open(self.template, "HTML templates (*.html *.htm)", self.custom))
        row.addWidget(self.template, 1)
        row.addWidget(b)
        v.addLayout(row)
        copy_button = QtGui.QPushButton("Save a copy of the built-in template to start from…")
        copy_button.setObjectName("sfssCopyTemplate")
        copy_button.clicked.connect(self._copy_template)
        v.addWidget(copy_button)
        self.template_note = QtGui.QLabel()
        self.template_note.setObjectName("sfssTemplateNote")
        self.template_note.setWordWrap(True)
        self.template_note.setStyleSheet("color: #b35c00;")
        v.addWidget(self.template_note)
        self.template.textChanged.connect(lambda *_: self._check_template())
        self.custom.toggled.connect(lambda *_: self._check_template())
        v.addWidget(
            QtGui.QLabel(
                "A template is a web page with names in double braces: {{program}}, {{#tools}}…{{/tools}}.\n"
                "The add-on's README lists them all. The built-in one shows the sections and fields\n"
                "chosen in the other tabs; your own can use those, or any value by its name."
            )
        )
        v.addStretch(1)
        self.tabs.addTab(w, "Template")

    # --- settings <-> widgets ---------------------------------------------------------------

    def load(self):
        s = self.settings
        self.title.setText(s["title"])
        self.shop.setText(s["shop"].get("name", ""))
        self.logo.setText(s["shop"].get("logo", ""))
        self.footer.setText(s["shop"].get("footer", ""))
        self.units.setCurrentIndex(max(0, self.units.findData(s["units"])))
        self.dec_inch.setValue(int(s["decimals"]["inch"]))
        self.dec_mm.setValue(int(s["decimals"]["mm"]))
        self.trim.setChecked(bool(s.get("trim_zeros", True)))
        self.hide_empty.setChecked(bool(s.get("hide_empty", True)))
        self.used_only.setChecked(bool(s.get("used_tools_only", True)))
        p = s["pictures"]
        self.pic_setup.setChecked(bool(p.get("setup", True)))
        self.setup_size.set(int(p.get("width", 480)), int(p.get("height", 320)), bool(p.get("lock", True)))
        self.gnomons.setChecked(bool(p.get("gnomons", True)))
        self.pic_tools.setChecked(bool(p.get("tools", True)))
        self.tool_size.set(int(p.get("tool_width", 64)), int(p.get("tool_height", 64)), bool(p.get("tool_lock", True)))
        self.tc_time.setValue(float(s.get("tool_change_time", 0.0)))
        self._fill_sections()
        self._fill_job_fields()
        self.signoff.clear()
        for label in s["signoff"]:
            self._signoff_item(label)
        out = s["output"]
        self.folder.setCurrentIndex(max(0, self.folder.findData(out.get("folder", "gcode"))))
        self.fixed.setText(out.get("path", ""))
        self.name.setText(out.get("name", ""))
        self.open_after.setChecked(bool(out.get("open", True)))
        self.template.setText(s.get("template", ""))
        (self.custom if s.get("template") else self.builtin).setChecked(True)
        self._check_template()

    def collect(self):
        s = self.settings
        s["title"] = self.title.text()
        s["shop"] = {"name": self.shop.text(), "logo": self.logo.text().strip(), "footer": self.footer.text()}
        s["units"] = self.units.currentData()
        s["decimals"] = {"inch": self.dec_inch.value(), "mm": self.dec_mm.value()}
        s["trim_zeros"] = self.trim.isChecked()
        s["hide_empty"] = self.hide_empty.isChecked()
        s["used_tools_only"] = self.used_only.isChecked()
        s["pictures"] = {
            "setup": self.pic_setup.isChecked(),
            "width": self.setup_size.width.value(),
            "height": self.setup_size.height.value(),
            "lock": self.setup_size.lock.isChecked(),
            "gnomons": self.gnomons.isChecked(),
            "tools": self.pic_tools.isChecked(),
            "tool_width": self.tool_size.width.value(),
            "tool_height": self.tool_size.height.value(),
            "tool_lock": self.tool_size.lock.isChecked(),
        }
        s["tool_change_time"] = self.tc_time.value()
        self._collect_job_fields()
        s["signoff"] = [self.signoff.item(i).text() for i in range(self.signoff.count()) if self.signoff.item(i).text().strip()]
        s["output"] = {
            "folder": self.folder.currentData(),
            "path": self.fixed.text().strip(),
            "name": self.name.text().strip() or "{program} setup sheet",
            "open": self.open_after.isChecked(),
        }
        s["template"] = self.template.text().strip() if self.custom.isChecked() else ""
        config.sync_job_fields(s)
        return s

    # --- sections and fields ----------------------------------------------------------------

    def _fill_sections(self):
        self.sections.blockSignals(True)
        self.sections.clear()
        for sec in self.settings["sections"]:
            it = QtGui.QListWidgetItem(sec["title"])
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEditable)
            it.setCheckState(CHECKED if sec["show"] else UNCHECKED)
            self.sections.addItem(it)
        self.sections.blockSignals(False)
        self.sections.setCurrentRow(0)
        self._show_fields()

    def _section(self):
        i = self.sections.currentRow()
        return self.settings["sections"][i] if 0 <= i < len(self.settings["sections"]) else None

    def _section_changed(self, item):
        i = self.sections.row(item)
        sec = self.settings["sections"][i]
        sec["title"] = item.text()
        sec["show"] = item.checkState() == CHECKED

    def _move_section(self, delta):
        j = _move(self.sections, self.settings["sections"], delta)
        if j is not None:
            self._fill_sections()
            self.sections.setCurrentRow(j)

    def _field_name(self, sec, key):
        if key.startswith(config.PROP):
            return "Property " + key[len(config.PROP):]
        if key.startswith(config.JOB_FIELD):
            return "Job field: " + next((f["label"] for f in self.settings["job_fields"] if config.JOB_FIELD + f["key"] == key), key)
        return next((label for k, label, _ in config.FIELDS.get(sec["key"], []) if k == key), key)

    def _show_fields(self):
        sec = self._section()
        self.fields.blockSignals(True)
        self.fields.clear()
        has = sec is not None and "fields" in sec
        self.fields.setEnabled(has)
        self.add_prop.setEnabled(has and sec["key"] in ("tools", "operations"))
        self.remove_prop.setEnabled(has and sec["key"] in ("tools", "operations"))
        if sec is None:
            self.fields_label.setText("")
        elif not has:
            self.fields_label.setText("%s has no fields to choose: %s" % (sec["title"], {
                "notes": "it shows the job fields of kind Paragraph",
                "checks": "it lists what the sheet found wrong with the job",
                "signoff": "its boxes are set in the Sign-off tab",
            }.get(sec["key"], "")))
        else:
            self.fields_label.setText("Fields of %s (tick to show, double-click a label to rename)" % sec["title"])
            for f in sec["fields"]:
                it = QtGui.QTreeWidgetItem([self._field_name(sec, f["key"]), f["label"]])
                it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEditable)
                it.setCheckState(0, CHECKED if f["show"] else UNCHECKED)
                self.fields.addTopLevelItem(it)
        self.fields.blockSignals(False)

    def _field_changed(self, item, column):
        sec = self._section()
        i = self.fields.indexOfTopLevelItem(item)
        f = sec["fields"][i]
        f["show"] = item.checkState(0) == CHECKED
        if column == 1:
            f["label"] = item.text(1)
            if f["key"].startswith(config.JOB_FIELD):
                jf_key = f["key"][len(config.JOB_FIELD):]
                jf_label = self._job_field_label(jf_key)
                if jf_label is not None and f["label"] != jf_label:
                    f["custom_label"] = True
                else:
                    f.pop("custom_label", None)
        elif item.text(0) != self._field_name(sec, f["key"]):
            self.fields.blockSignals(True)
            item.setText(0, self._field_name(sec, f["key"]))  # the field's own name stays
            self.fields.blockSignals(False)

    def _move_field(self, delta):
        sec = self._section()
        if sec is None or "fields" not in sec:
            return
        i = self.fields.indexOfTopLevelItem(self.fields.currentItem())
        j = i + delta
        if i < 0 or j < 0 or j >= len(sec["fields"]):
            return
        sec["fields"][i], sec["fields"][j] = sec["fields"][j], sec["fields"][i]
        self._show_fields()
        self.fields.setCurrentItem(self.fields.topLevelItem(j))

    def add_property(self, name, label=None):
        """Add the property name as a field of the current section (Tools or Operations)."""
        sec = self._section()
        name = name.strip()
        if sec is None or sec["key"] not in ("tools", "operations") or not name:
            return False
        key = config.PROP + name
        if any(f["key"] == key for f in sec["fields"]):
            return False
        sec["fields"].append({"key": key, "label": label or name, "show": True})
        self._show_fields()
        return True

    def _add_property(self):
        name, ok = QtGui.QInputDialog.getText(
            self.dialog, TITLE, "Property name, as the property editor lists it (StepDown, StepOver, Comment…):"
        )
        if ok and name.strip():
            self.add_property(name)

    def _remove_property(self):
        sec = self._section()
        i = self.fields.indexOfTopLevelItem(self.fields.currentItem())
        if sec is None or i < 0:
            return
        if not sec["fields"][i]["key"].startswith(config.PROP):
            QtGui.QMessageBox.information(self.dialog, TITLE, "Only an added property can be removed; untick a field to hide it.")
            return
        del sec["fields"][i]
        self._show_fields()

    # --- job fields -------------------------------------------------------------------------

    def _fill_job_fields(self):
        t = self.job_fields
        t.setRowCount(0)
        for f in self.settings["job_fields"]:
            self._job_field_row(f)

    def _job_field_row(self, f):
        t = self.job_fields
        r = t.rowCount()
        t.insertRow(r)
        label = QtGui.QTableWidgetItem(f["label"])
        label.setData(QtCore.Qt.UserRole, f["key"])
        t.setItem(r, 0, label)
        kind = QtGui.QComboBox()
        kind.addItem("Line", "line")
        kind.addItem("Paragraph", "text")
        kind.setCurrentIndex(1 if f.get("kind") == "text" else 0)
        t.setCellWidget(r, 1, kind)
        t.setItem(r, 2, QtGui.QTableWidgetItem(f.get("default", "")))

    def _job_field_label(self, key):
        """The label of job field key as the Job fields tab has it now, edits included."""
        t = self.job_fields
        for r in range(t.rowCount()):
            it = t.item(r, 0)
            if it is not None and it.data(QtCore.Qt.UserRole) == key:
                return it.text().strip()
        return next((jf["label"] for jf in self.settings["job_fields"] if jf["key"] == key), None)

    def _collect_job_fields(self, keep_empty=False):
        t = self.job_fields
        out, taken = [], set()
        for r in range(t.rowCount()):
            label = t.item(r, 0).text().strip() if t.item(r, 0) else ""
            if not label and not keep_empty:
                continue
            key = (t.item(r, 0).data(QtCore.Qt.UserRole) if t.item(r, 0) else None) or config.key_for(label or "field", taken)
            if key in taken:
                key = config.key_for(label or "field", taken)
            taken.add(key)
            out.append(
                {
                    "key": key,
                    "label": label,
                    "kind": t.cellWidget(r, 1).currentData(),
                    "default": t.item(r, 2).text() if t.item(r, 2) else "",
                }
            )
        self.settings["job_fields"] = out

    def add_job_field(self, label, kind="line", default=""):
        taken = {self.job_fields.item(r, 0).data(QtCore.Qt.UserRole) for r in range(self.job_fields.rowCount())}
        self._job_field_row({"key": config.key_for(label, taken), "label": label, "kind": kind, "default": default})

    def _add_job_field(self):
        self.add_job_field("New field")
        r = self.job_fields.rowCount() - 1
        self.job_fields.setCurrentCell(r, 0)
        self.job_fields.editItem(self.job_fields.item(r, 0))

    def _remove_job_field(self):
        r = self.job_fields.currentRow()
        if r >= 0:
            self.job_fields.removeRow(r)

    def _move_job_field(self, delta):
        r = self.job_fields.currentRow()
        j = r + delta
        if r < 0 or j < 0 or j >= self.job_fields.rowCount():
            return
        self._collect_job_fields(keep_empty=True)
        rows = self.settings["job_fields"]
        rows[r], rows[j] = rows[j], rows[r]
        self._fill_job_fields()
        self.job_fields.setCurrentCell(j, 0)

    # --- sign-off ---------------------------------------------------------------------------

    def _signoff_item(self, label):
        it = QtGui.QListWidgetItem(label)
        it.setFlags(it.flags() | QtCore.Qt.ItemIsEditable)
        self.signoff.addItem(it)
        return it

    def _add_signoff(self):
        it = self._signoff_item("Checked by")
        self.signoff.setCurrentItem(it)
        self.signoff.editItem(it)

    def _remove_signoff(self):
        r = self.signoff.currentRow()
        if r >= 0:
            self.signoff.takeItem(r)

    # --- files ------------------------------------------------------------------------------

    def _browse_open(self, line, pattern, check=None):
        path, _ = QtGui.QFileDialog.getOpenFileName(self.dialog, TITLE, line.text(), pattern)
        if path:
            line.setText(path)
            if check is not None:
                check.setChecked(True)

    def _browse_folder(self):
        path = QtGui.QFileDialog.getExistingDirectory(self.dialog, TITLE, self.fixed.text())
        if path:
            self.fixed.setText(path)
            self.folder.setCurrentIndex(self.folder.findData("fixed"))

    def _check_template(self):
        """A note under the template when it does not use the picture sizes set on the Sheet
        tab (a copy of an older built-in template, say)."""
        from . import sheet

        note = ""
        path = self.template.text().strip()
        if self.custom.isChecked() and path:
            try:
                with open(path, encoding="utf-8") as f:
                    missing = sheet.missing_sizes(f.read())
            except (OSError, UnicodeDecodeError) as e:
                missing = []
                note = "This template cannot be read: %s" % e
            if missing:
                note = (
                    "This template does not use %s size, so the sizes set on the Sheet tab do "
                    "nothing: it sizes its pictures itself. It may be a copy of an older built-in "
                    "template: save a new copy to start from, or add them to it." % " or ".join(missing)
                )
        self.template_note.setText(note)
        self.template_note.setVisible(bool(note))

    def copy_template(self, path):
        shutil.copyfile(TEMPLATE, path)
        self.template.setText(path)
        self.custom.setChecked(True)

    def _copy_template(self):
        path, _ = QtGui.QFileDialog.getSaveFileName(self.dialog, TITLE, "setup-sheet-template.html", "HTML templates (*.html)")
        if path:
            if not path.lower().endswith((".html", ".htm")):
                path += ".html"
            try:
                self.copy_template(path)
            except OSError as e:
                QtGui.QMessageBox.warning(self.dialog, TITLE, "Could not write %s: %s" % (path, e))

    def import_settings(self):
        path, _ = QtGui.QFileDialog.getOpenFileName(self.dialog, TITLE, "", "Settings (*.json)")
        if path:
            try:
                self.settings = config.import_file(path)
            except (OSError, ValueError) as e:
                QtGui.QMessageBox.warning(self.dialog, TITLE, "Could not read %s: %s" % (path, e))
                return
            self.load()

    def export_settings(self):
        path, _ = QtGui.QFileDialog.getSaveFileName(self.dialog, TITLE, "shop-floor-setup-sheet.json", "Settings (*.json)")
        if path:
            settings = self.collect()
            self._show_fields()  # collect() may drop a removed job field from the Job section
            try:
                config.export_file(settings, path)
            except OSError as e:
                QtGui.QMessageBox.warning(self.dialog, TITLE, "Could not write %s: %s" % (path, e))

    def restore_defaults(self):
        self.settings = config.defaults()
        self.load()

    # --- saving -----------------------------------------------------------------------------

    def save(self):
        """Save the settings. A template that cannot be used is not taken: the one saved before
        is kept, and a warning says why. Returns False then."""
        s = self.collect()
        self._show_fields()  # collect() may drop a removed job field from the Job section
        ok = True
        if s["template"]:
            try:
                with open(s["template"], encoding="utf-8") as f:
                    render.check(f.read())
            except (OSError, UnicodeDecodeError, render.TemplateError) as e:
                ok = False
                s["template"] = config.load().get("template", "")
                QtGui.QMessageBox.warning(
                    self.dialog,
                    TITLE,
                    "The template %s cannot be used: %s\n\nThe other settings are saved; the template "
                    "stays %s." % (self.template.text(), e, s["template"] or "the built-in one"),
                )
        config.save(s)
        return ok


class ShopFloorSetupSheetPreferences:
    """The settings as a page of FreeCAD's preferences: Edit > Preferences > CAM > Shop Floor
    Setup Sheet. FreeCAD makes it when the preferences open, loads it, and saves it on OK or
    Apply."""

    def __init__(self, parent=None):
        self.page = SettingsWidget()
        self.form = self.page.dialog

    def loadSettings(self):
        self.page.settings = config.load()
        self.page.load()

    def saveSettings(self):
        self.page.save()


_ADDED = []


def _workbench_activated(name):
    import FreeCADGui

    if name == "CAMWorkbench" and not _ADDED:
        _ADDED.append(True)
        FreeCADGui.addPreferencePage(ShopFloorSetupSheetPreferences, "CAM")


def register():
    """The page goes in the CAM group after CAM's own pages, which CAM adds when it is first
    opened: so it is added then too (the button is only in CAM)."""
    import FreeCADGui

    FreeCADGui.getMainWindow().workbenchActivated.connect(_workbench_activated)
    try:
        wb = FreeCADGui.activeWorkbench()  # raises while FreeCAD starts
    except Exception:
        wb = None
    if wb is not None and wb.name() == "CAMWorkbench":
        _workbench_activated("CAMWorkbench")


def show():
    """FreeCAD's preferences, at this page."""
    import FreeCADGui

    FreeCADGui.showPreferencesByName("CAM", PAGE)

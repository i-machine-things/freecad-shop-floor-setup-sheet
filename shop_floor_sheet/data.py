# SPDX-License-Identifier: LGPL-2.1-or-later
"""What the sheet says about a job: everything a template can show, formatted in the
program's units."""

import datetime
import json
import os
import re

import FreeCAD

from . import config, trace

JOB_FIELDS_PROPERTY = "ShopFloorFields"
PROPERTY_GROUP = "Shop Floor Setup Sheet"


# --- the job's own fields, saved on the job --------------------------------------------------


def job_field_values(job, settings):
    """{key: value} for the job's own fields: saved on the job, else the field's default."""
    saved = dict(getattr(job, JOB_FIELDS_PROPERTY, {}) or {})
    return {f["key"]: saved.get(f["key"], f.get("default", "")) for f in settings["job_fields"]}


def store_job_fields(job, values):
    """Save values on the job (a map property in the Shop Floor Setup Sheet group). Returns
    True if anything changed."""
    if not hasattr(job, JOB_FIELDS_PROPERTY):
        job.addProperty(
            "App::PropertyMap",
            JOB_FIELDS_PROPERTY,
            PROPERTY_GROUP,
            "The job's own fields on its shop floor setup sheet: part number, revision, notes...",
        )
    current = dict(getattr(job, JOB_FIELDS_PROPERTY) or {})
    new = dict(current)
    new.update({k: str(v) for k, v in values.items()})
    if new == current:
        return False
    setattr(job, JOB_FIELDS_PROPERTY, new)
    return True


# --- units ---------------------------------------------------------------------------------


class Units:
    """Lengths, feeds, times and angles as the sheet writes them."""

    def __init__(self, inch, decimals, trim):
        self.inch = inch
        self.decimals = decimals["inch"] if inch else decimals["mm"]
        self.trim = trim
        self.name = "inch" if inch else "mm"
        self.unit = "in" if inch else "mm"

    def _num(self, value, decimals):
        text = "%.*f" % (decimals, value)
        if self.trim and "." in text:
            text = text.rstrip("0").rstrip(".")
        if text in ("-0", ""):
            text = "0"
        return text

    def number(self, mm):
        return self._num(mm / 25.4 if self.inch else mm, self.decimals)

    def length(self, mm):
        if mm is None:
            return ""
        return "%s %s" % (self.number(mm), self.unit)

    def point(self, p):
        return "X%s Y%s Z%s" % tuple(self.number(v) for v in p)

    def size(self, d):
        return "%s × %s × %s %s" % (self.number(d[0]), self.number(d[1]), self.number(d[2]), self.unit)

    def feed(self, mm_per_s):
        if not mm_per_s:
            return ""
        per_min = mm_per_s * 60.0 / (25.4 if self.inch else 1.0)
        return "%s %s/min" % (self._num(per_min, 2 if self.inch else 0), self.unit)


def duration(seconds):
    s = int(round(seconds))
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    if h:
        return "%dh %02dm %02ds" % (h, m, s)
    if m:
        return "%dm %02ds" % (m, s)
    return "%ds" % s


def angle(value):
    return ("%.3f" % value).rstrip("0").rstrip(".") + "°"


def rotary_text(rotary):
    return " ".join("%s%s" % (k, angle(v)) for k, v in sorted(rotary.items()))


def _user_inch():
    try:
        unit = FreeCAD.Units.Quantity(1.0, FreeCAD.Units.Length).getUserPreferred()[2]
        return unit.strip() in ("in", '"', "thou", "ft", "'")
    except Exception:
        return False


# --- the job -------------------------------------------------------------------------------


def _name(obj):
    return getattr(obj, "Name", None)


def base_op(op):
    try:
        import Path.Dressup.Utils as PathDressup

        return PathDressup.baseOp(op)
    except Exception:
        return op


def _words_of_class(obj):
    mod = type(getattr(obj, "Proxy", None)).__module__ or ""
    name = mod.rsplit(".", 1)[-1]
    name = {"LeadInOut": "Lead In/Out", "DogboneII": "Dogbone", "Dogbone": "Dogbone"}.get(name, name)
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)


def op_type(op):
    base = base_op(op)
    kind = _words_of_class(base)
    dressups = []
    o = op
    while o is not None and o is not base:
        dressups.append(_words_of_class(o))
        o = getattr(o, "Base", None)
    return "%s (%s)" % (kind, ", ".join(reversed(dressups))) if dressups else kind


def program_frame(job):
    """The placement program zero is at in the document: the job's WCS (CAM WCS), else the
    document's origin."""
    wcs = getattr(job, "WorkCoordinateSystem", None)
    return wcs.Placement if wcs is not None else FreeCAD.Placement()


def _box_in(shape, frame):
    s = shape.copy()
    s.Placement = frame.inverse().multiply(s.Placement)
    return s.BoundBox


def tool_value(tc, name):
    """A tool bit's attribute, or None."""
    tool = getattr(tc, "Tool", None)
    if tool is None or not hasattr(tool, name):
        return None
    return getattr(tool, name)


def _quantity_text(value, units):
    if value is None:
        return ""
    unit = getattr(value, "Unit", None)
    if unit is not None and hasattr(value, "Value"):
        try:
            if unit == FreeCAD.Units.Length:
                return units.length(value.Value)
            if unit == FreeCAD.Units.Angle:
                return angle(value.Value)
            if unit == FreeCAD.Units.Velocity:
                return units.feed(value.Value)
        except Exception:
            pass
        return value.UserString
    if isinstance(value, float):
        return ("%.4f" % value).rstrip("0").rstrip(".")
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    return str(value)


def spindle_text(tc):
    speed = float(getattr(tc, "SpindleSpeed", 0.0) or 0.0)
    if not speed:
        return ""
    way = {"Forward": "CW", "Reverse": "CCW"}.get(getattr(tc, "SpindleDir", ""), "")
    return ("%d rpm %s" % (round(speed), way)).strip()


def _document_trace(job, machine=None):
    """The program as the document has it, when it cannot be posted: each active operation's
    placed toolpath, under its plane's work offset or the job's first."""
    import Path.Base.Util as PathUtil
    import PathScripts.PathUtils as PathUtils

    tr = trace.Trace()
    first = job.Fixtures[0] if getattr(job, "Fixtures", None) else ""
    frame = program_frame(job)
    prev_sig = None
    for op in job.Operations.Group:
        if not getattr(op, "Active", True) or not hasattr(op, "Path"):
            continue
        path = PathUtils.getPathWithPlacement(op)
        if not frame.isIdentity():
            path = PathUtil.applyPlacementToPath(frame.inverse(), path)
        base = base_op(op)
        tc = getattr(base, "ToolController", None)
        if tc is not None:
            sig = (getattr(tc, "ToolNumber", None), getattr(tc, "SpindleSpeed", None), getattr(tc, "SpindleDir", None))
            if sig != prev_sig:
                tr.tool_changes += 1
                prev_sig = sig
        st, _ = trace.path_stats(path.Commands, trace.rapid_rates(tc, machine))
        plane = getattr(base, "Workplane", None)
        tr.operations.append(
            {
                "op": op,
                "section": "",
                "tool": tc,
                "fixture": getattr(plane, "Fixture", "") or first,
                "rotary": {},
                "stats": st,
            }
        )
    return tr


def work_offset_frames(tr):
    """Each work offset (and rotary position) the program cuts at, in program order, with where
    its X0 Y0 Z0 is on the part and which way its axes point there, as its operations' toolpaths
    show: [{"label", "fixture", "rotary", "origin": Vector, "rotation": Rotation}]. A work offset
    with no operation that pins it down is left out."""
    import PathScripts.PathUtils as PathUtils

    rotaries = {}
    for e in tr.operations:
        rotaries.setdefault(e["fixture"] or "", set()).add(rotary_text(e["rotary"]))
    out, seen = [], {}
    for e in tr.operations:
        key = (e["fixture"] or "", rotary_text(e["rotary"]))
        if key in seen and seen[key] is not None:
            continue
        frame = None
        if e.get("framed"):
            try:
                document = PathUtils.getPathWithPlacement(e["op"]).Commands
                frame = trace.fit_frame(e["framed"], document)
            except Exception:
                frame = None
        seen[key] = frame
        if frame is None:
            continue
        r, t = frame
        m = FreeCAD.Matrix(r[0][0], r[0][1], r[0][2], 0, r[1][0], r[1][1], r[1][2], 0, r[2][0], r[2][1], r[2][2], 0)
        label = key[0] or "?"
        if len(rotaries.get(key[0], ())) > 1 and key[1]:
            label += " " + key[1]
        out.append({"label": label, "fixture": key[0], "rotary": key[1], "origin": FreeCAD.Vector(*t), "rotation": FreeCAD.Rotation(m)})
    return out


def trace_job(job):
    """The Trace of job's program: from its post-processor, else from the document."""
    items, post, note = trace.post_items(job)
    machine = None
    if getattr(job, "Machine", ""):
        try:
            from Machine.models.machine import MachineFactory

            machine = MachineFactory.get_machine(job.Machine)
        except Exception:
            machine = None
    if items is not None:
        tr = trace.walk(items, machine, base_op)
    else:
        tr = _document_trace(job, machine)
        tr.note = note
    tr.post = post
    tr.machine = machine
    return tr


def _machine_post(job, machine):
    """The job's machine's post-processor, or None."""
    if machine is None or not getattr(machine, "postprocessor_file_name", ""):
        return None
    try:
        import Path.Post.Processor as Processor

        p = Processor.PostProcessorFactory.get_post_processor(job, machine.postprocessor_file_name)
    except Exception:
        return None
    if p is None or isinstance(p, Exception):
        return None
    p._machine = machine  # its configuration starts from the machine's own post properties
    return p


def _effective_post_properties(job, machine):
    """The post-processor's effective configuration for job (machine defaults, schema defaults,
    and job overrides)."""
    p = _machine_post(job, machine)
    if p is not None and hasattr(p, "build_configuration_bundle"):
        try:
            return p.build_configuration_bundle()
        except Exception:
            pass
    props = dict(getattr(machine, "postprocessor_properties", {}) or {}) if machine is not None else {}
    raw = getattr(job, "PostProcessorPropertyOverrides", "") or ""
    if raw:
        try:
            overrides = json.loads(raw)
            if isinstance(overrides, dict):
                props.update(overrides)
        except Exception:
            pass
    return props


def program_number(job, machine):
    """The program number as the job's post writes it: FreeCAD's own per-job program number
    (the machine's, or the job's override from the Post dialog's Options tab), zero-padded as
    the post pads it (O0100; Haas O00100). Else the name of the file the job was last posted
    to; else the job's label."""
    try:
        number = int(_effective_post_properties(job, machine).get("program_number", 0) or 0)
    except (TypeError, ValueError):
        number = 0
    if number:
        digits = getattr(_machine_post(job, machine), "PROGRAM_NUMBER_DIGITS", 0) or 0
        return "O%0*d" % (int(digits), number)
    out = getattr(job, "LastPostProcessOutput", "") or ""
    if out:
        return os.path.splitext(os.path.basename(out))[0]
    return job.Label


def program_files(job, tr, machine=None):
    """The G-code file names the job's post writes to, as FreeCAD's Post command names them:
    the job's output file setting, one file per section when the job splits its output."""
    try:
        import Path.Post.Utils as PostUtils

        ext = None
        if machine is not None:  # the current posts: the extension from their configuration
            ext = _effective_post_properties(job, machine).get("file_extension") or None
        generator = PostUtils.FilenameGenerator(job=job, file_extension=ext)
        names = generator.generate_filenames()
        sections = list(getattr(tr, "sections", None) or []) if getattr(tr, "posted", False) else []
        out = []
        for section in sections or ["allitems"]:
            generator.set_subpartname("" if section == "allitems" else section)
            out.append(os.path.basename(next(names)))
        return out
    except Exception:
        last = getattr(job, "LastPostProcessOutput", "") or ""
        return [os.path.basename(last)] if last else []


def collect(job, settings, job_values=None, pictures=None, tr=None):
    """The sheet's data for job: a dict for the template (see the README's template reference).
    job_values: the job's own fields (default: as saved on the job). pictures: {"setup": data
    URI, "tools": {controller name or tool number: data URI}} (made in the GUI). tr: its Trace,
    if made already."""
    pictures = pictures or {}
    tr = tr or trace_job(job)
    machine = getattr(tr, "machine", None)
    if settings["units"] == "inch":
        inch = True
    elif settings["units"] == "mm":
        inch = False
    elif tr.units:
        inch = tr.units == "G20"
    else:
        inch = _user_inch()
    u = Units(inch, settings["decimals"], settings.get("trim_zeros", True))
    jv = job_values if job_values is not None else job_field_values(job, settings)
    frame = program_frame(job)
    checks = []
    if tr.note:
        checks.append(
            "The program could not be read from the post-processor (%s), so this sheet is made "
            "from the document's toolpaths: no index positions, tool changes are inferred from "
            "operation order, and positions in the %s's coordinates."
            % (tr.note, "WCS" if getattr(job, "WorkCoordinateSystem", None) else "document")
        )

    # --- operations ---
    ops = []
    n = len(tr.operations)
    total = trace.Stats()
    tools_order = []
    tool_ops = {}
    for i, e in enumerate(tr.operations):
        op, st, tc = e["op"], e["stats"], e["tool"]
        base = base_op(op)
        total.add(st)
        number = getattr(tc, "ToolNumber", None)
        if tc is not None and _name(tc) not in [_name(t) for t in tools_order]:
            tools_order.append(tc)
        tool_ops.setdefault(_name(tc), []).append(e)
        plane = getattr(base, "Workplane", None)
        time = st.time
        flag = st.no_feed > 1e-9 or st.no_rapid_rate or st.untracked_peck
        v = {
            "number": "%d/%d" % (i + 1, n),
            "name": op.Label,
            "type": op_type(op),
            "comment": getattr(base, "Comment", "") or "",
            "tool": ("T%s %s" % (number, getattr(getattr(tc, "Tool", None), "Label", ""))).strip() if tc is not None else "",
            "tool_number": "T%s" % number if number is not None else "",
            "work_offset": e["fixture"] or "",
            "rotary": rotary_text(e["rotary"]),
            "plane": getattr(plane, "Label", "") if plane is not None else "",
            "coolant": "" if getattr(base, "CoolantMode", "None") in ("None", "", None) else base.CoolantMode,
            "spindle": spindle_text(tc) if tc is not None else "",
            "feed": u.feed(st.feed_max),
            "z_min": u.length(st.zmin),
            "z_max": u.length(st.zmax),
            "cutting_distance": u.length(st.cut),
            "rapid_distance": u.length(st.rapid),
            "cycle_time": duration(time) + (" *" if flag else ""),
            "section": e["section"],
        }
        for f in config.section(settings, "operations")["fields"]:
            if f["key"].startswith(config.PROP):
                name = f["key"][len(config.PROP):]
                v[f["key"]] = _quantity_text(getattr(base, name, None) if hasattr(base, name) else getattr(op, name, None), u)
        ops.append(v)
        if st.no_feed > 1e-9:
            checks.append(
                "%s cuts %s with a feed of 0: set the feeds of %s. Its time is left out."
                % (op.Label, u.length(st.no_feed), getattr(tc, "Label", "its tool controller"))
            )
        if st.no_rapid_rate:
            checks.append(
                "%s: no rapid rate to time its rapids by: set the job's Rapid Speeds (Job > Setup > "
                "Default Values) or the machine's axis speeds. Its time leaves the rapids out." % op.Label
            )
        if st.untracked_peck:
            checks.append(
                "%s uses a peck cycle whose intermediate retracts are not timed." % op.Label
            )

    # --- tools ---
    if not settings.get("used_tools_only", True):
        for tc in job.Tools.Group:
            if _name(tc) not in [_name(t) for t in tools_order]:
                tools_order.append(tc)
    tools = []
    for tc in tools_order:
        entries = tool_ops.get(_name(tc), [])
        st = trace.Stats()
        for e in entries:
            st.add(e["stats"])
        number = getattr(tc, "ToolNumber", "")
        angle_value = tool_value(tc, "TipAngle")
        if angle_value is None:
            angle_value = tool_value(tc, "CuttingEdgeAngle")
        coolants = sorted({base_op(e["op"]).CoolantMode for e in entries if getattr(base_op(e["op"]), "CoolantMode", "None") not in ("None", "")})
        flag = st.no_feed > 1e-9 or st.no_rapid_rate or st.untracked_peck
        tools_pics = pictures.get("tools") or {}
        pic_uri = tools_pics[_name(tc)] if _name(tc) in tools_pics else tools_pics.get(number, "")
        v = {
            "number": "T%s" % number,
            "offsets": "H%s D%s" % (number, number),
            "description": getattr(getattr(tc, "Tool", None), "Label", ""),
            "type": str(tool_value(tc, "ShapeType") or ""),
            "diameter": _quantity_text(tool_value(tc, "Diameter"), u),
            "corner_radius": _quantity_text(tool_value(tc, "CornerRadius"), u),
            "angle": _quantity_text(angle_value, u),
            "flutes": _quantity_text(tool_value(tc, "Flutes"), u),
            "flute_length": _quantity_text(tool_value(tc, "CuttingEdgeHeight"), u),
            "length": _quantity_text(tool_value(tc, "Length"), u),
            "shank": _quantity_text(tool_value(tc, "ShankDiameter"), u),
            "material": str(tool_value(tc, "Material") or ""),
            "spindle": spindle_text(tc),
            "feed": u.feed(float(getattr(getattr(tc, "HorizFeed", None), "Value", 0.0) or 0.0)),
            "plunge": u.feed(float(getattr(getattr(tc, "VertFeed", None), "Value", 0.0) or 0.0)),
            "coolant": ", ".join(coolants),
            "operations": ", ".join(e["op"].Label for e in entries),
            "z_min": u.length(st.zmin),
            "cutting_distance": u.length(st.cut),
            "cycle_time": duration(st.time) + (" *" if flag else "") if entries else "",
            "controller": tc.Label,
            "picture": pic_uri,
        }
        for f in config.section(settings, "tools")["fields"]:
            if f["key"].startswith(config.PROP):
                v[f["key"]] = _quantity_text(tool_value(tc, f["key"][len(config.PROP):]), u)
        tools.append(v)
    numbers = [getattr(tc, "ToolNumber", None) for tc in tools_order]
    for dup in sorted({x for x in numbers if numbers.count(x) > 1}):
        checks.append("Tool number T%s is given to more than one tool controller." % dup)

    # --- work offsets, in the order the program selects them ---
    workplan = []
    for e in tr.operations:
        key = (e["fixture"] or "", rotary_text(e["rotary"]))
        row = next((r for r in workplan if r["_key"] == key), None)
        base = base_op(e["op"])
        plane = getattr(base, "Workplane", None)
        if row is None:
            row = {"_key": key, "offset": key[0], "rotary": key[1], "_planes": [], "_ops": []}
            workplan.append(row)
        if plane is not None and plane not in row["_planes"]:
            row["_planes"].append(plane)
        row["_ops"].append(e["op"].Label)
    for row in workplan:
        planes = row.pop("_planes")
        row["plane"] = ", ".join(p.Label for p in planes)
        row["origin"] = (
            u.point(tuple(frame.inverse().multVec(planes[0].Placement.Base)))
            if len(planes) == 1 and hasattr(planes[0], "Placement")
            else ""
        )
        row["operations"] = ", ".join(row.pop("_ops"))
        row.pop("_key")

    # --- setup and totals ---
    wcs = getattr(job, "WorkCoordinateSystem", None)
    first = job.Fixtures[0] if getattr(job, "Fixtures", None) else "G54"
    wcs_fixture = getattr(wcs, "Fixture", "") if wcs is not None else ""
    setup = {
        "wcs": "%s (%s)" % (wcs.Label, wcs_fixture or first) if wcs is not None else "The document's origin (%s)" % first,
        "work_offsets": ", ".join(dict.fromkeys(r["offset"] for r in workplan if r["offset"])),
        "picture": pictures.get("setup", ""),
    }
    stock = getattr(job, "Stock", None)
    if stock is not None and hasattr(stock, "Shape") and not stock.Shape.isNull():
        bb = _box_in(stock.Shape, frame)
        setup["stock_size"] = u.size((bb.XLength, bb.YLength, bb.ZLength))
        setup["stock_min"] = u.point((bb.XMin, bb.YMin, bb.ZMin))
        setup["stock_max"] = u.point((bb.XMax, bb.YMax, bb.ZMax))
    models = [m for m in getattr(getattr(job, "Model", None), "Group", []) if hasattr(m, "Shape") and not m.Shape.isNull()]
    if models:
        import Part

        bb = _box_in(Part.makeCompound([m.Shape for m in models]), frame)
        setup["part_size"] = u.size((bb.XLength, bb.YLength, bb.ZLength))
    spindles = [float(getattr(tc, "SpindleSpeed", 0.0) or 0.0) for tc in tools_order if tool_ops.get(_name(tc))]
    changes = getattr(tr, "tool_changes", 0)
    total_time = total.time + getattr(tr, "dwell", 0.0) + changes * float(settings.get("tool_change_time", 0.0) or 0.0)
    totals = {
        "operations": str(n),
        "tools": ", ".join("T%s" % getattr(tc, "ToolNumber", "") for tc in tools_order if tool_ops.get(_name(tc))),
        "tool_changes": ("%d (inferred)" % changes) if (not getattr(tr, "posted", False) and changes) else str(changes),
        "z_max": u.length(total.zmax),
        "z_min": u.length(total.zmin),
        "feed_max": u.feed(total.feed_max),
        "spindle_max": "%d rpm" % round(max(spindles)) if spindles and max(spindles) else "",
        "cutting_distance": u.length(total.cut),
        "rapid_distance": u.length(total.rapid),
        "cycle_time": duration(total_time)
        + (" *" if total.no_feed > 1e-9 or total.no_rapid_rate or total.untracked_peck or getattr(tr, "untimed_dwell", False) else ""),
    }

    # --- the job ---
    doc = job.Document
    gcode = getattr(job, "LastPostProcessOutput", "") or ""
    jobv = {
        "program": program_number(job, machine),
        "job": job.Label,
        "description": getattr(job, "Description", "") or "",
        "document": doc.FileName if doc.FileName else "%s (not saved)" % doc.Label,
        "machine": getattr(job, "Machine", "") or "",
        "post": tr.post,
        "gcode_file": ", ".join(program_files(job, tr, machine)) or os.path.basename(gcode),
        "units": "Inch (G20)" if inch else "Metric (G21)",
        "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    for f in settings["job_fields"]:
        jobv[config.JOB_FIELD + f["key"]] = jv.get(f["key"], "")
    if getattr(tr, "untimed_dwell", False):
        checks.append("A block the post writes as it stands has a dwell (G4) the cycle time leaves out.")
    if any("*" in o["cycle_time"] for o in ops) or "*" in totals["cycle_time"]:
        checks.append("* A time marked so leaves out what it could not time; see above.")

    # --- the pictures' sizes ---
    pic = settings["pictures"]
    sizes = {
        "setup_width": int(pic.get("width", 480)),
        "setup_height": int(pic.get("height", 320)),
        "tool_width": int(pic.get("tool_width", 64)),
        "tool_height": int(pic.get("tool_height", 64)),
        "tool_lock": bool(pic.get("tool_lock", True)),
    }
    # the setup picture is made at its own width and height: shown at its width, it keeps them
    sizes["setup_style"] = "width:%dpx;max-width:100%%;height:auto" % sizes["setup_width"]
    sizes["tool_style"] = "width:%dpx;height:%dpx;object-fit:%s" % (
        sizes["tool_width"],
        sizes["tool_height"],
        "contain" if sizes["tool_lock"] else "fill",
    )
    for t in tools:
        t["picture_style"] = sizes["tool_style"]

    # --- the sections, as the settings show them ---
    hide_empty = settings.get("hide_empty", True)
    values = {"job": jobv, "setup": setup, "totals": totals}
    rows = {"workplan": workplan, "tools": tools, "operations": ops}

    def shown(sec):
        return [f for f in sec.get("fields", []) if f["show"]]

    sections = []
    for sec in settings["sections"]:
        if not sec["show"]:
            continue
        s = {"key": sec["key"], "title": sec["title"], "is_" + sec["key"]: True}
        if sec["key"] in values:
            fields = []
            for f in shown(sec):
                value = values[sec["key"]].get(f["key"], "")
                if f["key"] == "picture":
                    if value and settings["pictures"].get("setup", True):
                        s["picture"] = value
                        s["picture_style"] = sizes["setup_style"]
                    continue
                if hide_empty and not value:
                    continue
                fields.append({"label": f["label"], "value": value})
            s["fields"] = fields
            s["has_content"] = bool(fields or s.get("picture"))
        elif sec["key"] in rows:
            cols = [f for f in shown(sec)]
            if sec["key"] == "tools" and not settings["pictures"].get("tools", True):
                cols = [c for c in cols if c["key"] != "picture"]
            if hide_empty:
                cols = [c for c in cols if any(r.get(c["key"]) for r in rows[sec["key"]])]
            s["columns"] = [{"label": "" if c["key"] == "picture" else c["label"], "key": c["key"]} for c in cols]
            s["rows"] = [
                {
                    "cells": [
                        {
                            "value": "" if c["key"] == "picture" else r.get(c["key"], ""),
                            "image": r.get(c["key"], "") if c["key"] == "picture" else "",
                            "image_style": sizes["tool_style"] if c["key"] == "picture" else "",
                            "key": c["key"],
                        }
                        for c in cols
                    ]
                }
                for r in rows[sec["key"]]
            ]
            s["is_table"] = True
            s["has_content"] = bool(s["rows"])
        elif sec["key"] == "notes":
            s["notes"] = [
                {"label": "" if f["label"] == sec["title"] else f["label"], "text": jv.get(f["key"], "")}
                for f in settings["job_fields"]
                if f.get("kind") == "text" and jv.get(f["key"], "").strip()
            ]
            s["has_content"] = bool(s["notes"])
        elif sec["key"] == "checks":
            s["items"] = [{"text": c} for c in checks]
            s["has_content"] = bool(checks)
        elif sec["key"] == "signoff":
            s["boxes"] = [{"label": label} for label in settings["signoff"] if label.strip()]
            s["has_content"] = bool(s["boxes"])
        if s.get("has_content"):
            sections.append(s)

    from . import VERSION

    return {
        "title": settings.get("title", "Setup Sheet"),
        "shop": dict(settings["shop"], logo=pictures.get("logo", "")),
        "program": jobv["program"],
        "job": jobv,
        "setup": setup,
        "totals": totals,
        "work_offsets": workplan,
        "tools": tools,
        "operations": ops,
        "notes": [{"label": f["label"], "text": jv.get(f["key"], "")} for f in settings["job_fields"] if f.get("kind") == "text"],
        "checks": [{"text": c} for c in checks],
        "signoff": [{"label": label} for label in settings["signoff"]],
        "sections": sections,
        "units": u.name,
        "pictures": sizes,
        "generator": "Shop Floor Setup Sheet %s" % VERSION,
        "generated": jobv["date"],
    }

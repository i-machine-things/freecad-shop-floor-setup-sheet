# SPDX-License-Identifier: LGPL-2.1-or-later
"""The sheet's settings: which sections and fields it shows, their labels and order, the job's
own fields, the shop's name and logo, units, pictures, where the sheet is saved and which
template lays it out. Kept in FreeCAD's parameters; they can be exported to a file and imported
on another computer."""

import copy
import json

PARAM_PATH = "User parameter:BaseApp/Preferences/Mod/ShopFloorSetupSheet"
VERSION = 1

# (key, default label, shown by default)
FIELDS = {
    "job": [
        ("program", "Program", True),
        ("job", "Job", True),
        ("description", "Description", True),
        ("document", "Document", True),
        ("machine", "Machine", True),
        ("post", "Post-processor", False),
        ("gcode_file", "G-code file", True),
        ("units", "Units", True),
        ("date", "Date", True),
    ],
    "setup": [
        ("wcs", "WCS", True),
        ("work_offsets", "Work offsets", True),
        ("stock_size", "Stock (X × Y × Z)", True),
        ("stock_min", "Stock lower corner", True),
        ("stock_max", "Stock upper corner", True),
        ("part_size", "Part (X × Y × Z)", False),
        ("picture", "Picture", True),
    ],
    "workplan": [
        ("offset", "Work offset", True),
        ("rotary", "Rotary", True),
        ("plane", "Work plane", True),
        ("origin", "Plane origin", False),
        ("operations", "Operations", True),
    ],
    "totals": [
        ("operations", "Operations", True),
        ("tools", "Tools", True),
        ("tool_changes", "Tool changes", False),
        ("z_max", "Highest Z", True),
        ("z_min", "Lowest Z", True),
        ("feed_max", "Fastest feed", True),
        ("spindle_max", "Top spindle speed", True),
        ("cutting_distance", "Cutting distance", True),
        ("rapid_distance", "Rapid distance", True),
        ("cycle_time", "Estimated cycle time", True),
    ],
    "tools": [
        ("picture", "Picture", True),
        ("number", "Tool", True),
        ("offsets", "Offsets", True),
        ("description", "Description", True),
        ("type", "Type", True),
        ("diameter", "Diameter", True),
        ("corner_radius", "Corner radius", True),
        ("angle", "Angle", True),
        ("flutes", "Flutes", True),
        ("flute_length", "Flute length", True),
        ("length", "Length", True),
        ("shank", "Shank", False),
        ("material", "Material", True),
        ("spindle", "Spindle", True),
        ("feed", "Feed", True),
        ("plunge", "Plunge feed", False),
        ("coolant", "Coolant", False),
        ("operations", "Operations", True),
        ("z_min", "Lowest Z", False),
        ("cutting_distance", "Cutting distance", False),
        ("cycle_time", "Time", True),
        ("controller", "Tool controller", False),
    ],
    "operations": [
        ("number", "#", True),
        ("name", "Operation", True),
        ("type", "Type", True),
        ("comment", "Comment", False),
        ("tool", "Tool", True),
        ("work_offset", "Work offset", True),
        ("rotary", "Rotary", True),
        ("plane", "Work plane", False),
        ("coolant", "Coolant", True),
        ("spindle", "Spindle", True),
        ("feed", "Feed", True),
        ("z_min", "Lowest Z", True),
        ("z_max", "Highest Z", False),
        ("cutting_distance", "Cutting distance", False),
        ("rapid_distance", "Rapid distance", False),
        ("cycle_time", "Time", True),
    ],
}

# (key, default title, shown by default); sections with fields are in FIELDS too
SECTIONS = [
    ("job", "Job", True),
    ("setup", "Setup", True),
    ("workplan", "Work offsets", True),
    ("totals", "Totals", True),
    ("tools", "Tools", True),
    ("operations", "Operations", True),
    ("notes", "Notes", True),
    ("checks", "Checks", True),
    ("signoff", "Sign-off", True),
]

# the job's own fields: typed in when the sheet is made, saved on the job. "line" fields are
# in the Job section's list (as "jf:<key>"); "text" fields are paragraphs in the Notes section
JOB_FIELDS = [
    {"key": "part_number", "label": "Part number", "kind": "line", "default": ""},
    {"key": "revision", "label": "Revision", "kind": "line", "default": ""},
    {"key": "material", "label": "Material", "kind": "line", "default": ""},
    {"key": "customer", "label": "Customer", "kind": "line", "default": ""},
    {"key": "programmer", "label": "Programmer", "kind": "line", "default": ""},
    {"key": "quantity", "label": "Quantity", "kind": "line", "default": ""},
    {"key": "notes", "label": "Notes", "kind": "text", "default": ""},
    {"key": "fixture_notes", "label": "Workholding", "kind": "text", "default": ""},
]

# where in the Job section's list the job's own fields go, by default: after "description"
JOB_FIELDS_AFTER = "description"

# a field read from a property, in the Tools or Operations section: "prop:<name>"
PROP = "prop:"
JOB_FIELD = "jf:"


def defaults():
    """The settings as the add-on ships them."""
    sections = []
    for key, title, shown in SECTIONS:
        s = {"key": key, "title": title, "show": shown}
        if key in FIELDS:
            s["fields"] = [{"key": k, "label": label, "show": on} for k, label, on in FIELDS[key]]
        sections.append(s)
    job = section(sections, "job")
    at = [f["key"] for f in job["fields"]].index(JOB_FIELDS_AFTER) + 1
    lines = [{"key": JOB_FIELD + f["key"], "label": f["label"], "show": True} for f in JOB_FIELDS if f["kind"] == "line"]
    job["fields"][at:at] = lines
    return {
        "version": VERSION,
        "title": "Setup Sheet",
        "shop": {"name": "", "logo": "", "footer": ""},
        "units": "program",
        "decimals": {"inch": 4, "mm": 3},
        "trim_zeros": True,
        "hide_empty": True,
        # sizes as shown on the sheet, in px; locked: the width and height keep their ratio
        # in the settings, and a tool picture its own proportions in its box (unlocked: it is
        # stretched to the box)
        "pictures": {
            "setup": True,
            "width": 480,
            "height": 320,
            "lock": True,
            "gnomons": True,  # each work offset's axes and number in the setup picture
            "tools": True,
            "tool_width": 64,
            "tool_height": 64,
            "tool_lock": True,
        },
        "used_tools_only": True,
        "tool_change_time": 0.0,
        "sections": sections,
        "job_fields": copy.deepcopy(JOB_FIELDS),
        "signoff": ["Programmed by", "Set up by", "First part checked by"],
        "output": {"folder": "gcode", "path": "", "name": "{program} setup sheet", "open": True},
        "template": "",
    }


def section(settings_or_sections, key):
    sections = settings_or_sections["sections"] if isinstance(settings_or_sections, dict) else settings_or_sections
    for s in sections:
        if s["key"] == key:
            return s
    return None


# the numbers' ranges, as the preferences page's spin boxes allow them
RANGES = {
    "decimals.inch": (0, 6),
    "decimals.mm": (0, 6),
    "pictures.width": (100, 4000),
    "pictures.height": (100, 4000),
    "pictures.tool_width": (16, 1000),
    "pictures.tool_height": (16, 1000),
    "tool_change_time": (0, 3600),  # seconds
}


def _in_range(name, value, strict):
    """Whether value lies in name's range (always, for a name without one); when strict, an
    error instead of False."""
    if name not in RANGES:
        return True
    low, high = RANGES[name]
    if low <= value <= high:  # False for NaN too
        return True
    if strict:
        raise ValueError("%s must be %g to %g" % (name, low, high))
    return False


def _flag(s, key, default, strict, name):
    """s[key] as a boolean: a JSON true or false, else default (an error when strict)."""
    value = s.get(key, default)
    if isinstance(value, bool):
        return value
    if strict:
        raise ValueError("%s must be true or false" % name)
    return default


def _coerce_value(default, value, strict, name):
    """Validate or coerce value to match default's type."""
    if isinstance(default, bool):
        if isinstance(value, bool):
            return value
        if strict:
            raise ValueError("%s must be a boolean" % name)
        return default  # "false" is not False: keep the default rather than guess
    if isinstance(default, int):
        if isinstance(value, bool) or not isinstance(value, int):
            if strict:
                raise ValueError("%s must be an integer" % name)
            try:
                return int(value)
            except (TypeError, ValueError, OverflowError):  # int(inf) overflows
                return default
        return value
    if isinstance(default, float):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            if strict:
                raise ValueError("%s must be a number" % name)
            try:
                return float(value)
            except (TypeError, ValueError, OverflowError):
                return default
        try:
            return float(value)
        except OverflowError:  # an integer of more than 308 digits
            if strict:
                raise ValueError("%s is out of range" % name)
            return default
    if isinstance(default, str):
        if not isinstance(value, str):
            if strict:
                raise ValueError("%s must be a string" % name)
            return default if value is None else str(value)
        return value
    return value


def merged(stored, strict=False):
    """stored settings (perhaps from an older version, or hand-edited) with anything they
    lack taken from the defaults; their own order and choices kept. When strict is True, raise
    ValueError on malformed types or missing required fields."""
    base = defaults()
    if not isinstance(stored, dict):
        if strict:
            raise ValueError("settings must be a JSON object")
        return base
    out = copy.deepcopy(base)
    for k, v in stored.items():
        if k in ("sections", "job_fields", "signoff"):
            continue
        if isinstance(out.get(k), dict):
            if not isinstance(v, dict):
                if strict:
                    raise ValueError("%s must be an object" % k)
                continue
            for dk, dv in v.items():
                if dk in out[k]:
                    name = "%s.%s" % (k, dk)
                    val = _coerce_value(out[k][dk], dv, strict, name)
                    if _in_range(name, val, strict):
                        out[k][dk] = val
        elif k in out:
            val = _coerce_value(out[k], v, strict, k)
            if k == "units" and val not in ("program", "inch", "mm"):
                if strict:
                    raise ValueError("units must be 'program', 'inch', or 'mm'")
                continue
            if not _in_range(k, val, strict):
                continue
            out[k] = val
    if "job_fields" in stored:
        raw_jf = stored["job_fields"]
        if not isinstance(raw_jf, list):
            if strict:
                raise ValueError("job_fields must be a list")
        else:
            jf_out, seen_jf = [], set()
            for f in raw_jf:
                key = f.get("key") if isinstance(f, dict) else None
                label = f.get("label") if isinstance(f, dict) else None
                if not isinstance(key, str) or not key.strip() or not isinstance(label, str) or not label.strip():
                    if strict:
                        raise ValueError("each job field must be an object with 'key' and 'label'")
                    continue
                if key in seen_jf:
                    continue
                seen_jf.add(key)
                kind = f.get("kind", "line")
                if kind not in ("line", "text"):
                    if strict:
                        raise ValueError("job field %r has invalid kind %r" % (key, kind))
                    kind = "line"
                default = f.get("default", "")
                if default is None:
                    default = ""
                elif not isinstance(default, str):
                    if strict:
                        raise ValueError("job field %r default must be a string" % key)
                    default = str(default)
                jf_out.append({"key": key, "label": label, "kind": kind, "default": default})
            out["job_fields"] = jf_out
    if "signoff" in stored:
        raw_so = stored["signoff"]
        if not isinstance(raw_so, list):
            if strict:
                raise ValueError("signoff must be a list")
        else:
            if strict and any(not isinstance(x, str) for x in raw_so):
                raise ValueError("signoff entries must be strings")
            out["signoff"] = [str(x) for x in raw_so if x is not None]
    raw_secs = stored.get("sections")
    if "sections" in stored and not isinstance(raw_secs, list):
        if strict:
            raise ValueError("sections must be a list")
        raw_secs = None
    if raw_secs is not None:
        sections = []
        known = {s["key"]: s for s in base["sections"]}
        for s in raw_secs:
            if not isinstance(s, dict):
                if strict:
                    raise ValueError("each section must be an object")
                continue
            if not isinstance(s.get("key"), str):
                if strict:
                    raise ValueError("each section needs a key")
                continue
            if s["key"] not in known:
                continue
            b = known.pop(s["key"])
            title = s.get("title", b["title"])
            if not isinstance(title, str):
                if strict:
                    raise ValueError("section %r title must be a string" % b["key"])
                title = b["title"]
            m = {"key": b["key"], "title": title, "show": _flag(s, "show", b["show"], strict, "section %r show" % b["key"])}
            if "fields" in b:
                raw_fields = s.get("fields")
                if raw_fields is not None and not isinstance(raw_fields, list):
                    if strict:
                        raise ValueError("section %r fields must be a list" % b["key"])
                    raw_fields = []
                fields, seen = [], set()
                for f in raw_fields or []:
                    fkey = f.get("key") if isinstance(f, dict) else None
                    if not isinstance(fkey, str) or not fkey or fkey in seen:
                        continue
                    seen.add(fkey)
                    flabel = f.get("label", fkey)
                    if not isinstance(flabel, str):
                        if strict:
                            raise ValueError("field %r label must be a string" % fkey)
                        flabel = fkey
                    entry = {"key": fkey, "label": flabel, "show": _flag(f, "show", True, strict, "field %r show" % fkey)}
                    if _flag(f, "custom_label", False, strict, "field %r custom_label" % fkey):
                        entry["custom_label"] = True
                    fields.append(entry)
                for f in b["fields"]:
                    if f["key"] not in seen and not f["key"].startswith(JOB_FIELD):
                        fields.append(dict(f))  # a field this version adds
                m["fields"] = fields
            sections.append(m)
        sections.extend(known.values())  # sections this version adds
        out["sections"] = sections
    sync_job_fields(out)
    return out


def sync_job_fields(settings):
    """The Job section lists every "line" job field once, and nothing for a field removed."""
    job = section(settings, "job")
    if job is None or "fields" not in job:
        return
    lines = {JOB_FIELD + f["key"]: f for f in settings["job_fields"] if f.get("kind", "line") == "line"}
    fields = [f for f in job["fields"] if not f["key"].startswith(JOB_FIELD) or f["key"] in lines]
    have = {f["key"] for f in fields}
    for key, f in lines.items():
        if key not in have:
            fields.append({"key": key, "label": f["label"], "show": True})
    for f in fields:
        if f["key"] in lines and not f.get("custom_label"):
            f["label"] = lines[f["key"]]["label"]
    job["fields"] = fields


def _params():
    import FreeCAD

    return FreeCAD.ParamGet(PARAM_PATH)


def load():
    text = _params().GetString("Settings", "")
    if not text:
        return defaults()
    try:
        return merged(json.loads(text))
    except (TypeError, ValueError):
        return defaults()


def save(settings):
    _params().SetString("Settings", json.dumps(settings))


def export_file(settings, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2, ensure_ascii=False)
        f.write("\n")


def import_file(path):
    with open(path, encoding="utf-8") as f:
        return merged(json.load(f), strict=True)


def key_for(label, taken):
    """A key for a new field labelled label, not one of taken."""
    import re

    base = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_") or "field"
    key, n = base, 2
    while key in taken:
        key, n = "%s_%d" % (base, n), n + 1
    return key

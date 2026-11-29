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


def merged(stored):
    """stored settings (perhaps from an older version, or hand-edited) with anything they
    lack taken from the defaults; their own order and choices kept."""
    base = defaults()
    if not isinstance(stored, dict):
        return base
    out = copy.deepcopy(base)
    for k, v in stored.items():
        if k in ("sections", "job_fields", "signoff"):
            continue
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        elif k in out:
            out[k] = v
    if isinstance(stored.get("job_fields"), list):
        out["job_fields"] = [dict(f) for f in stored["job_fields"] if isinstance(f, dict) and f.get("key")]
    if isinstance(stored.get("signoff"), list):
        out["signoff"] = [str(x) for x in stored["signoff"]]
    sections = []
    known = {s["key"]: s for s in base["sections"]}
    for s in stored.get("sections") or []:
        if not isinstance(s, dict) or s.get("key") not in known:
            continue
        b = known.pop(s["key"])
        m = {"key": b["key"], "title": s.get("title", b["title"]), "show": bool(s.get("show", b["show"]))}
        if "fields" in b:
            fields, seen = [], set()
            for f in s.get("fields") or []:
                if not isinstance(f, dict) or not f.get("key") or f["key"] in seen:
                    continue
                seen.add(f["key"])
                fields.append({"key": f["key"], "label": f.get("label", f["key"]), "show": bool(f.get("show", True))})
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
    lines = {JOB_FIELD + f["key"]: f for f in settings["job_fields"] if f.get("kind", "line") == "line"}
    fields = [f for f in job["fields"] if not f["key"].startswith(JOB_FIELD) or f["key"] in lines]
    have = {f["key"] for f in fields}
    for key, f in lines.items():
        if key not in have:
            fields.append({"key": key, "label": f["label"], "show": True})
    for f in fields:
        if f["key"] in lines:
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
    except ValueError:
        return defaults()


def save(settings):
    _params().SetString("Settings", json.dumps(settings))


def export_file(settings, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2, ensure_ascii=False)
        f.write("\n")


def import_file(path):
    with open(path, encoding="utf-8") as f:
        return merged(json.load(f))


def key_for(label, taken):
    """A key for a new field labelled label, not one of taken."""
    import re

    base = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_") or "field"
    key, n = base, 2
    while key in taken:
        key, n = "%s_%d" % (base, n), n + 1
    return key

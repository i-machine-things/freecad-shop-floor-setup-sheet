# SPDX-License-Identifier: LGPL-2.1-or-later
"""Making the sheet: the data, the template, the file."""

import base64
import datetime
import mimetypes
import os
import re

from . import TEMPLATE, data, render


def data_uri(path_or_bytes, mime="image/png"):
    """A picture as a data: URI, so the sheet is one file to print, mail or copy."""
    if isinstance(path_or_bytes, (bytes, bytearray)):
        raw = bytes(path_or_bytes)
    else:
        if not path_or_bytes or not os.path.isfile(path_or_bytes):
            return ""
        mime = mimetypes.guess_type(path_or_bytes)[0] or mime
        with open(path_or_bytes, "rb") as f:
            raw = f.read()
    if not raw:
        return ""
    if raw[:4] == b"\x89PNG":
        mime = "image/png"
    elif raw[:3] == b"\xff\xd8\xff":
        mime = "image/jpeg"
    elif raw.lstrip()[:5] in (b"<?xml", b"<svg ") or b"<svg" in raw[:512]:
        mime = "image/svg+xml"
    return "data:%s;base64,%s" % (mime, base64.b64encode(raw).decode("ascii"))


def template_text(settings):
    """The template the settings name, else the built-in one. Returns (text, path)."""
    path = settings.get("template") or ""
    if not path or not os.path.isfile(path):
        path = TEMPLATE
    with open(path, encoding="utf-8") as f:
        return f.read(), path


def missing_sizes(text):
    """The picture sizes a template leaves out: [] if it uses them all. A template saved from an
    older built-in one, or written by hand, sizes its pictures itself; the settings' sizes then
    do nothing."""
    missing = []
    if "picture_style" not in text and "setup_style" not in text:
        missing.append("the setup picture's ({{picture_style}} on its img)")
    in_tools = "{{#tools}}" in text and "picture_style" in text.split("{{#tools}}", 1)[1]
    if "image_style" not in text and "tool_style" not in text and not in_tools:
        missing.append("the tool pictures' ({{image_style}} on a table cell's img)")
    return missing


def make(job, settings, job_values=None, pictures=None, tr=None):
    """The sheet for job, as HTML text (and its data). tr: the job's Trace, if made already."""
    pictures = dict(pictures or {})
    logo = settings["shop"].get("logo", "")
    if logo and "logo" not in pictures:
        pictures["logo"] = data_uri(logo)
    sheet = data.collect(job, settings, job_values, pictures, tr)
    text, path = template_text(settings)
    missing = missing_sizes(text) if path != TEMPLATE else []
    if missing:
        try:
            import FreeCAD

            FreeCAD.Console.PrintWarning(
                "Shop Floor Setup Sheet: the template %s does not use %s size, so the size set in "
                "the preferences does nothing. Save a new copy of the built-in template to start "
                "from, or add it to yours.\n" % (path, " or ".join(missing))
            )
        except ImportError:
            pass
    return render.render(text, sheet), sheet


def _safe(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(" .")
    return name or "setup sheet"


def output_path(job, settings, program):
    """Where the sheet goes, from the settings: next to the job's G-code, next to the
    document, or in a folder of its own; named from the name pattern."""
    out = settings["output"]
    doc_dir = os.path.dirname(job.Document.FileName) if job.Document.FileName else os.path.expanduser("~")
    gcode = getattr(job, "LastPostProcessOutput", "") or ""
    if out.get("folder") == "fixed" and out.get("path"):
        folder = os.path.expanduser(out["path"])
    elif out.get("folder") == "gcode" and gcode and os.path.isdir(os.path.dirname(gcode)):
        folder = os.path.dirname(gcode)
    else:
        folder = doc_dir
    doc_name = os.path.splitext(os.path.basename(job.Document.FileName))[0] if job.Document.FileName else job.Document.Label
    tokens = {
        "program": program,
        "job": job.Label,
        "document": doc_name,
        "date": datetime.date.today().isoformat(),
    }
    pattern = out.get("name") or "{program} setup sheet"
    try:
        name = pattern.format(**tokens)
    except (AttributeError, KeyError, IndexError, TypeError, ValueError):
        name = "{program} setup sheet".format(**tokens)
    return os.path.join(folder, _safe(name) + ".html")


def write(path, text):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path

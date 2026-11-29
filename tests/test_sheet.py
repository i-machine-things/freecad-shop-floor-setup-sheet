# SPDX-License-Identifier: LGPL-2.1-or-later
"""Headless tests for Shop Floor Setup Sheet, on a job posted by FreeCAD 26.3's own Fanuc post.
Run with tests/run_tests.sh, which installs the add-on in a throwaway profile."""

import copy
import html.parser
import math
import os
import re
import sys
import traceback

import FreeCAD

REPO = os.environ["SFSS_REPO"]
OUT = os.environ["OUT"]
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tests"))

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print("%s %s %s" % ("PASS" if ok else "FAIL", name, detail), flush=True)


def wellformed(text):
    class P(html.parser.HTMLParser):
        pass

    P().feed(text)
    return text.lstrip().lower().startswith("<!doctype html") and "</html>" in text


def section_order(text):
    return re.findall(r'<section class="(?:table )?(\w+)', text)


def pure():
    from shop_floor_sheet import config, render, trace

    d = {"a": "x<y", "list": [{"n": 1}, {"n": 2}], "empty": [], "g": {"b": "B"}}
    check(
        "the template language: escaping, raw, lists, groups, empty and dotted names",
        render.render("{{a}}|{{{a}}}|{{#list}}{{n}},{{/list}}|{{^empty}}none{{/empty}}|{{#g}}{{b}}{{/g}}|{{g.b}}|{{! c }}{{missing}}", d)
        == "x&lt;y|x<y|1,2,|none|B|B|",
    )
    try:
        render.check("{{#a}}open")
        ok = False
    except render.TemplateError as e:
        ok = "never closed" in str(e)
    check("a block left open is an error that names it", ok)

    r = {"X": 10.0, "Y": 10.0, "Z": 5.0}
    cmds = [("G0", {"Z": 5.0}), ("G0", {"X": 0.0, "Y": 0.0}), ("G1", {"Z": -1.0, "F": 1.0}), ("G1", {"X": 10.0, "F": 2.0}), ("", {"Y": 10.0}), ("G1", {"X": 0.0}), ("G1", {"Y": 0.0}), ("G0", {"Z": 5.0})]
    st, _ = trace.path_stats(cmds, r)
    check(
        "moves: a 10 mm square at 2 mm/s after a 6 mm plunge at 1 mm/s: 46 mm cut in 26 s, the rapid up 6 mm in 1.2 s",
        abs(st.cut - 46) < 1e-9 and abs(st.cut_time - 26) < 1e-9 and abs(st.rapid - 6) < 1e-9 and abs(st.rapid_time - 1.2) < 1e-9 and st.zmin == -1 and st.zmax == 5,
        "%s %s %s %s" % (st.cut, st.cut_time, st.rapid, st.rapid_time),
    )
    st, _ = trace.path_stats([("G0", {"X": 10.0, "Y": 0.0, "Z": 0.0}), ("G2", {"X": 10.0, "Y": 0.0, "I": -10.0, "J": 0.0, "Z": -3.0, "F": 1.0})], r)
    check("moves: a full helix of radius 10 down 3", abs(st.cut - math.hypot(20 * math.pi, 3)) < 1e-9, st.cut)
    st, end = trace.path_stats(
        [("G0", {"X": 0.0, "Y": 0.0, "Z": 10.0}), ("G98", {}), ("G81", {"X": 5.0, "Y": 0.0, "Z": -5.0, "R": 2.0, "F": 1.0}), ("G81", {"X": 15.0, "Y": 0.0, "Z": -5.0, "R": 2.0, "F": 1.0}), ("G80", {})], r
    )
    check(
        "moves: two drilled holes (G81 R2 Z-5 from Z10, G98): 14 mm drilled, back to Z10",
        abs(st.cut - 14) < 1e-9 and abs(st.rapid - 61) < 1e-9 and end == (15.0, 0.0, 10.0) and st.zmin == -5,
        "%s %s %s" % (st.cut, st.rapid, end),
    )

    import FreeCAD as App

    rot = App.Rotation(App.Vector(1, 2, 3), 37)
    move = App.Vector(5, -7, 11)
    prog = [("G0", {"X": 0.0, "Y": 0.0, "Z": 5.0}), ("G1", {"Z": -1.0}), ("G1", {"X": 10.0}), ("G1", {"Y": 4.0}), ("G2", {"X": 0.0, "Y": 4.0, "I": -5.0, "J": 0.0})]

    def moved(cmds):
        out, pos = [], [None, None, None]
        for name, p in cmds:
            for i, k in enumerate("XYZ"):
                if k in p:
                    pos[i] = p[k]
            v = rot.multVec(App.Vector(*pos)) + move
            out.append((name, {"X": v.x, "Y": v.y, "Z": v.z}))
        return out

    fit = trace.fit_frame(prog, moved(prog))
    ok = fit is not None
    if ok:
        r, t = fit
        m = App.Matrix(r[0][0], r[0][1], r[0][2], 0, r[1][0], r[1][1], r[1][2], 0, r[2][0], r[2][1], r[2][2], 0)
        ok = App.Rotation(m).isSame(rot, 1e-9) and (App.Vector(*t) - move).Length < 1e-9
    check("a work offset's frame on the part: a known turn and shift are found from the moves", ok)
    line = [("G0", {"X": float(i), "Y": 0.0, "Z": 0.0}) for i in range(5)]
    from shop_floor_sheet import pictures as pics

    same = pics._same_frames(
        [
            {"label": "G54", "origin": App.Vector(1, 2, 3), "rotation": App.Rotation()},
            {"label": "G55", "origin": App.Vector(1, 2, 3), "rotation": App.Rotation()},
            {"label": "G56", "origin": App.Vector(1, 2, 3), "rotation": App.Rotation(App.Vector(0, 1, 0), 90)},
        ]
    )
    check(
        "work offsets at the same zero, turned the same way, get one label (G54, G55); one turned another way its own",
        [f["label"] for f in same] == ["G54, G55", "G56"],
        [f["label"] for f in same],
    )
    check(
        "points all on one line, or moves that are not the same ones, pin no frame",
        trace.fit_frame(line, moved(line)) is None and trace.fit_frame(prog, moved(prog)[:-1]) is None
        and trace.fit_frame(prog, [(n, dict(p, X=p["X"] * 2)) for n, p in moved(prog)]) is None,
    )

    s = config.defaults()
    old = copy.deepcopy(s)
    old["sections"] = [x for x in old["sections"] if x["key"] != "checks"]
    config.section(old, "tools")["fields"] = [f for f in config.section(old, "tools")["fields"] if f["key"] != "shank"][::-1]
    m = config.merged(old)
    tools = [f["key"] for f in config.section(m, "tools")["fields"]]
    check(
        "settings from an older version keep their order and choices, and get what is new at the end",
        tools[: len(tools) - 1] == [f["key"] for f in config.section(old, "tools")["fields"]] and tools[-1] == "shank"
        and [x["key"] for x in m["sections"]][-1] == "checks",
        tools[-3:],
    )
    s["job_fields"].append({"key": "heat", "label": "Heat lot", "kind": "line", "default": ""})
    s["job_fields"] = [f for f in s["job_fields"] if f["key"] != "customer"]
    config.sync_job_fields(s)
    keys = [f["key"] for f in config.section(s, "job")["fields"]]
    check("a job field added is listed in the Job section, one removed is gone", "jf:heat" in keys and "jf:customer" not in keys, keys)


def job_tests():
    import Path.Base.Util as PathUtil

    import common
    from shop_floor_sheet import config, data, sheet, trace

    doc = FreeCAD.newDocument("SheetTest")
    job, model, ops, plane = common.build(doc)
    check("the test job's operations have toolpaths", all(len(o.Path.Commands) > 5 for o in ops.values()), {k: len(o.Path.Commands) for k, o in ops.items()})
    s = config.defaults()
    text, d = sheet.make(job, s, {"part_number": "PN-77", "notes": "Deburr.\nNo coolant on the side pocket."})
    open(os.path.join(OUT, "sheet.html"), "w").write(text)

    names = [o["name"] for o in d["operations"]]
    check("the operations, in program order", names == [ops["top"].Label, ops["holes"].Label, ops["side"].Label], names)
    w = {o["name"]: (o["work_offset"], o["rotary"]) for o in d["operations"]}
    check(
        "each operation's work offset and the rotary position it is cut at, as FreeCAD posts it (DWO): "
        "the top ones under G54 at B0, the side pocket under its plane's G55, turned a quarter",
        w[ops["top"].Label] == ("G54", "B0°") and w[ops["holes"].Label] == ("G54", "B0°")
        and w[ops["side"].Label][0] == "G55" and w[ops["side"].Label][1] in ("B90°", "B-90°"),
        w,
    )
    check("the program is in inches, as the machine posts (G20)", d["units"] == "inch" and d["job"]["units"] == "Inch (G20)", d["job"]["units"])
    top = next(o for o in d["operations"] if o["name"] == ops["top"].Label)
    check(
        "the top pocket's lowest Z is its floor, 15 mm up in the document (0.5906 in)",
        top["z_min"] == "0.5906 in",
        top["z_min"],
    )
    check("its fastest feed is the tool controller's 10 mm/s: 23.62 in/min", top["feed"] == "23.62 in/min", top["feed"])
    holes = next(o for o in d["operations"] if o["name"] == ops["holes"].Label)
    want = 0.0
    for c in ops["holes"].Path.Commands:
        if c.Name in trace.CYCLES:
            want += abs(c.Parameters["R"] - c.Parameters["Z"])
    check(
        "the holes' cutting distance is their canned cycles' depths, R down to Z",
        holes["cutting_distance"] == data.Units(True, s["decimals"], True).length(want) and want > 0,
        "%s / %s" % (holes["cutting_distance"], want),
    )
    st_doc, _ = trace.path_stats(ops["top"].Path.Commands, {"X": 100.0, "Y": 100.0, "Z": 100.0})
    check(
        "the top pocket's time is its own toolpath's, at its feeds and the machine's 100 mm/s rapids",
        top["cycle_time"] == data.duration(st_doc.time),
        "%s / %s" % (top["cycle_time"], data.duration(st_doc.time)),
    )
    check("feeds and rapid rates set: no time is marked as incomplete", not any("*" in o["cycle_time"] for o in d["operations"]) and "*" not in d["totals"]["cycle_time"], d["totals"]["cycle_time"])
    tools = {t["number"]: t for t in d["tools"]}
    check(
        "the tools the program uses: T1 the 5 mm end mill, T2 the 5 mm drill, with their spindle speeds",
        set(tools) == {"T1", "T2"} and tools["T1"]["diameter"] == "0.1969 in" and tools["T1"]["spindle"] == "8000 rpm CW"
        and tools["T2"]["type"] == "Drill" and tools["T2"]["angle"].endswith("°"),
        {k: (v["diameter"], v["type"], v["angle"], v["spindle"]) for k, v in tools.items()},
    )
    wp = [(r["offset"], r["plane"]) for r in d["work_offsets"]]
    check("the work offsets: G54, then G55 for the Side plane", wp == [("G54", ""), ("G55", plane.Label)], wp)
    bb = job.Stock.Shape.BoundBox
    u = data.Units(True, s["decimals"], True)
    check(
        "the stock's size and corners, in inches",
        d["setup"]["stock_size"] == u.size((bb.XLength, bb.YLength, bb.ZLength)) and d["setup"]["stock_min"] == u.point((bb.XMin, bb.YMin, bb.ZMin)),
        d["setup"]["stock_size"],
    )
    check("the sheet is a well-formed web page", wellformed(text))
    frames = {f["label"]: f for f in data.work_offset_frames(data.trace_job(job))}
    z = FreeCAD.Vector(0, 0, 1)
    check(
        "each work offset's frame on the part: G54 at the document's origin, square to it; G55's Z "
        "pointing out of the side face its pocket is cut in (+X)",
        set(frames) == {"G54", "G55"} and frames["G54"]["origin"].Length < 1e-6 and abs(frames["G54"]["rotation"].Angle) < 1e-9
        and (frames["G55"]["rotation"].multVec(z) - FreeCAD.Vector(1, 0, 0)).Length < 1e-6,
        {k: (tuple(round(c, 4) for c in f["origin"]), tuple(round(c, 4) for c in f["rotation"].multVec(z))) for k, f in frames.items()},
    )
    check(
        "it shows the job's own fields: the part number in the Job section, the notes as a paragraph",
        "PN-77" in text and "No coolant on the side pocket." in text,
    )
    check("no checks to report for this job", "<section class=\"checks\"" not in text)

    # --- the settings change the sheet ---
    s2 = config.defaults()
    ops_fields = config.section(s2, "operations")["fields"]
    next(f for f in ops_fields if f["key"] == "type")["show"] = False
    next(f for f in ops_fields if f["key"] == "name")["label"] = "Op name"
    ops_fields.append({"key": config.PROP + "StepDown", "label": "Step down", "show": True})
    tools_sec = config.section(s2, "tools")
    s2["sections"].remove(tools_sec)
    s2["sections"].insert(0, tools_sec)
    tools_sec["title"] = "Tool list"
    s2["signoff"] = ["Inspected by"]
    s2["title"] = "Operator Sheet"
    text2, d2 = sheet.make(job, s2, {})
    heads = re.findall(r"<th>([^<]*)</th>", text2.split('class="table operations"')[1].split("</table>")[0])
    check("an unticked field is left out, a renamed one has its new label", "Type" not in heads and "Op name" in heads, heads)
    step = data.Units(True, s2["decimals"], True).length(ops["top"].StepDown.Value)
    check(
        "a property added as a field (StepDown) shows each operation's value",
        "Step down" in heads and step in text2.split('class="table operations"')[1],
        step,
    )
    order = section_order(text2)
    check("sections in the order chosen, with their own titles", order[0] == "tools" and "Tool list" in text2 and "Operator Sheet" in text2, order)
    check("the sign-off boxes as set", "Inspected by" in text2 and "First part checked by" not in text2)
    s3 = config.defaults()
    s3["hide_empty"] = False
    text3, _ = sheet.make(job, s3, {})
    heads3 = re.findall(r"<th>([^<]*)</th>", text3.split('class="table tools"')[1].split("</table>")[0])
    check("with empty columns kept, the tools table has Corner radius though no tool has one", "Corner radius" in heads3, heads3)
    png = sheet.data_uri(b"\x89PNG\r\n\x1a\n" + b"\0" * 16)
    s7 = config.defaults()
    s7["pictures"].update(width=300, height=200, tool_width=40, tool_height=90, tool_lock=True)
    text7, _ = sheet.make(job, s7, {}, {"setup": png, "tools": {1: png, 2: png}})
    tool_imgs = re.findall(r'<img src="data:[^"]*" style="([^"]*)"', text7.split('class="table tools"')[1].split("</table>")[0])
    check(
        "the tool pictures at the size set, keeping their proportions in that box while locked",
        tool_imgs == ["width:40px;height:90px;object-fit:contain"] * 2,
        tool_imgs,
    )
    check(
        "the setup picture shown at the width set (it is made at that width and height)",
        'style="width:300px;max-width:100%;height:auto" alt="The setup"' in text7,
    )
    s7["pictures"]["tool_lock"] = False
    text7, _ = sheet.make(job, s7, {}, {"tools": {1: png}})
    check("unlocked, a tool picture is stretched to the box", "width:40px;height:90px;object-fit:fill" in text7)
    old_pictures = config.defaults()
    old_pictures["pictures"] = {"setup": False, "tools": True, "width": 900, "height": 600}
    m = config.merged(old_pictures)
    check(
        "settings saved before the tool picture size get it, and keep their own setup picture size",
        m["pictures"]["tool_width"] == 64 and m["pictures"]["tool_lock"] is True and m["pictures"]["width"] == 900 and m["pictures"]["setup"] is False,
        m["pictures"],
    )
    from shop_floor_sheet import TEMPLATE

    builtin = open(TEMPLATE, encoding="utf-8").read()
    old = builtin.replace(' style="{{picture_style}}"', "").replace(' style="{{image_style}}"', "")
    check(
        "a template that sizes its pictures itself (like a copy of the first built-in one) is found out, "
        "both pictures; the built-in one uses both sizes",
        len(sheet.missing_sizes(old)) == 2 and sheet.missing_sizes(builtin) == [],
        sheet.missing_sizes(old),
    )
    check(
        "a template sizing the tool pictures per tool ({{#tools}}…{{picture_style}}) uses the tool size",
        len(sheet.missing_sizes('{{#is_setup}}<img style="{{picture_style}}">{{/is_setup}}{{#tools}}<img style="{{picture_style}}">{{/tools}}')) == 0,
    )
    s4 = config.defaults()
    s4["units"] = "mm"
    _, d4 = sheet.make(job, s4, {})
    check("units set to millimetres", next(o for o in d4["operations"] if o["name"] == ops["top"].Label)["z_min"] == "15 mm")

    # --- a template of one's own ---
    tpl = os.path.join(OUT, "mine.html")
    open(tpl, "w").write("{{program}}|{{#operations}}{{name}}@{{work_offset}};{{/operations}}|{{job.jf:part_number}}")
    s5 = config.defaults()
    s5["template"] = tpl
    text5, _ = sheet.make(job, s5, {"part_number": "PN-9"})
    check(
        "a template of one's own is used, with any value by its name",
        text5 == "%s|%s@G54;%s@G54;%s@G55;|PN-9" % (job.Label, ops["top"].Label, ops["holes"].Label, ops["side"].Label),
        text5,
    )

    # --- the job's own fields are saved on the job ---
    doc.openTransaction("fields")
    changed = data.store_job_fields(job, {"part_number": "PN-77", "revision": "C"})
    doc.commitTransaction()
    path = os.path.join(OUT, "sheet_test.FCStd")
    doc.saveAs(path)
    FreeCAD.closeDocument(doc.Name)
    doc = FreeCAD.openDocument(path)
    job = next(o for o in doc.Objects if hasattr(o, "Operations") and hasattr(o, "Stock"))
    values = data.job_field_values(job, config.defaults())
    check(
        "the job's own fields are saved with the job, and are there when the document is opened again",
        changed and values["part_number"] == "PN-77" and values["revision"] == "C" and values["material"] == "",
        values,
    )
    check("storing the same values again changes nothing", not data.store_job_fields(job, {"part_number": "PN-77"}))

    # --- where the sheet goes ---
    s6 = config.defaults()
    s6["output"]["name"] = "{program}-{job}"
    p = sheet.output_path(job, s6, "O1001")
    check("the file is named from the pattern, next to the document", p == os.path.join(OUT, "O1001-%s.html" % job.Label), p)
    s6["output"].update(folder="fixed", path=os.path.join(OUT, "sheets"), name="{document} {program}")
    p = sheet.output_path(job, s6, "O/1")
    check("in a folder of its own; a name unsafe for a file is made safe", p == os.path.join(OUT, "sheets", "sheet_test O_1.html"), p)
    FreeCAD.closeDocument(doc.Name)

    # --- a program number from the machine ---
    doc = FreeCAD.newDocument("Numbered")
    job, _, _, _ = common.build(doc, program_number=1001)
    text, d = sheet.make(job, config.defaults(), {})
    check("the program number set for the machine's post heads the sheet: O1001", d["program"] == "O1001" and ">O1001<" in text, d["program"])
    FreeCAD.closeDocument(doc.Name)

    # --- a job that cannot be posted ---
    doc = FreeCAD.newDocument("NoMachine")
    job, _, ops, _ = common.build(doc, with_machine=False)
    job.PostProcessor = ""
    text, d = sheet.make(job, config.defaults(), {})
    check(
        "a job with no machine and no post still gets a sheet, from its toolpaths, and says so",
        len(d["operations"]) == 3 and "could not be read from the post-processor" in text and wellformed(text),
        [c["text"][:90] for c in d["checks"]],
    )
    FreeCAD.closeDocument(doc.Name)
    _ = PathUtil


try:
    pure()
    job_tests()
except Exception:
    traceback.print_exc()
    RESULTS.append(("exception", False))
failed = [n for n, ok in RESULTS if not ok]
print("%d pass, %d fail" % (len(RESULTS) - len(failed), len(failed)), flush=True)
os._exit(1 if failed else 0)

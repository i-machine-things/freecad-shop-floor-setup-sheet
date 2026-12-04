# SPDX-License-Identifier: LGPL-2.1-or-later
"""What the job's program does, from FreeCAD's own post-processor.

The job is posted as the Post command posts it (for a job with a machine, the machine's post),
and its items are read just before the post drops repeated words: each operation's moves in the
coordinates the program is written in (in mm and mm/s, as FreeCAD keeps them), the work offset
it is cut under, where the rotaries are, the tool. So the sheet tells what the program does,
with whatever add-ons change the posting (CAM WCS's frames and index lines, say).
"""

import math
import re

RAPID = ("G0", "G00")
LINE = ("G1", "G01")
ARC_CW = ("G2", "G02")
ARC_CCW = ("G3", "G03")
CYCLES = ("G73", "G81", "G82", "G83", "G84", "G85", "G86", "G89")
FEED_OUT = ("G84", "G85", "G89")  # cycles that feed back out of the hole
FIXTURE = re.compile(r"^G5[4-9](\.\d)?$|^G54\.1$")
ROTARY = ("A", "B", "C")


class Trace:
    """The program, item by item."""

    def __init__(self):
        self.units = None  # "G20" or "G21" as the program writes, None if not known
        self.operations = []  # dicts, in program order (see Walker.operation)
        self.sections = []  # the program files (FreeCAD's output sections)
        self.note = ""  # why the program could not be read, if it could not
        self.posted = False  # read from the post-processor (False: from the document only)
        self.post = ""
        self.machine = None
        self.tool_changes = 0  # M6 tool-change events in the posted program
        self.dwell = 0.0  # G4 dwell outside operations (spindle wait, coolant delay)
        self.untimed_dwell = False  # a G4 in a post's literal text block: not timed

    @property
    def time(self):
        return sum(e["stats"].time for e in self.operations) + self.dwell


MAX_PECKS = 1000  # a G83 with more pecks is timed as one plunge and marked incomplete
# whole G-code words, spaces between words optional (N10G4P10): not part of a longer number
M6_WORD = re.compile(r"(?<![A-Z])M0*6(?:\.0*)?(?![0-9.])")  # M6, M06, M6.0, M06T1, N10M6; not M60, M16
G4_WORD = re.compile(r"(?<![A-Z])G0*4(?:\.0*)?(?![0-9.])")  # G4, G04, G4.0, N10G4P10; not G40, G43, G4.1


def _suppressed(command):
    """A tool change the machine's tool-change format leaves out (written as a comment)."""
    annotations = getattr(command, "Annotations", None) or {}
    return annotations.get("tool_change_format") == "no_tool_change"


def fixture_word(command):
    """G55, or G54.1 P3."""
    name = command.Name.upper()
    p = command.Parameters.get("P")
    return "%s P%d" % (name, int(p)) if p is not None and name == "G54.1" else name


# --- the moves of one operation ------------------------------------------------------------


def _arc_length(start, end, params, clockwise):
    cx, cy = start[0] + params.get("I", 0.0), start[1] + params.get("J", 0.0)
    r = math.hypot(start[0] - cx, start[1] - cy)
    a0 = math.atan2(start[1] - cy, start[0] - cx)
    a1 = math.atan2(end[1] - cy, end[0] - cx)
    sweep = (a0 - a1) if clockwise else (a1 - a0)
    sweep %= 2 * math.pi
    if sweep < 1e-9:
        sweep = 2 * math.pi  # a full circle
    return math.hypot(r * sweep, end[2] - start[2])


class Stats:
    """Distances in mm, times in s, feeds in mm/s, as FreeCAD keeps them."""

    def __init__(self):
        self.cut = 0.0
        self.rapid = 0.0
        self.cut_time = 0.0
        self.rapid_time = 0.0
        self.dwell = 0.0
        self.feed_max = 0.0
        self.zmin = None
        self.zmax = None
        self.no_feed = 0.0  # distance cut with no feed rate (feed 0): time unknown
        self.no_rapid_rate = False  # rapids with no rate to time them by
        self.untracked_peck = False  # native peck cycle whose intermediate retracts were not timed

    def add(self, other):
        self.cut += other.cut
        self.rapid += other.rapid
        self.cut_time += other.cut_time
        self.rapid_time += other.rapid_time
        self.dwell += other.dwell
        self.feed_max = max(self.feed_max, other.feed_max)
        for z in (other.zmin, other.zmax):
            self._z(z)
        self.no_feed += other.no_feed
        self.no_rapid_rate = self.no_rapid_rate or other.no_rapid_rate
        self.untracked_peck = self.untracked_peck or other.untracked_peck

    def _z(self, z):
        if z is None:
            return
        self.zmin = z if self.zmin is None else min(self.zmin, z)
        self.zmax = z if self.zmax is None else max(self.zmax, z)

    @property
    def time(self):
        return self.cut_time + self.rapid_time + self.dwell


def _dist(a, b, axes="XYZ"):
    """Distance between a and b over the axes both know."""
    s = 0.0
    for i, axis in enumerate("XYZ"):
        if axis in axes and a[i] is not None and b[i] is not None:
            s += (b[i] - a[i]) ** 2
    return math.sqrt(s)


def _rapid_time(a, b, rates):
    """Each axis at its own rapid rate (mm/s), together: the slowest decides. None: no rate."""
    t = 0.0
    for i, axis in enumerate("XYZ"):
        if a[i] is None or b[i] is None or abs(b[i] - a[i]) < 1e-12:
            continue
        rate = rates.get(axis) if rates else None
        if not rate:
            return None
        t = max(t, abs(b[i] - a[i]) / rate)
    return t


def path_stats(commands, rates=None, start=(None, None, None)):
    """(Stats, end position) of commands: (name, params) pairs or Path commands, moves in mm
    with feeds in mm/s. rates: {"X": mm/s, "Y": ..., "Z": ...} for the rapids."""
    st = Stats()
    pos = list(start)
    feed = 0.0
    motion = None  # the modal motion: a move name with no name repeats it
    cycle_z0 = None  # the height a canned cycle started from (G98 returns there)
    retract = "G98"
    for c in commands:
        name, params = (c.Name, c.Parameters) if hasattr(c, "Name") else c
        name = name.upper()
        if name.startswith("(") or name.startswith(";"):
            continue
        if name in ("G98", "G99"):
            retract = name
            continue
        if name == "G80":
            motion, cycle_z0 = None, None
            continue
        if name in ("G4", "G04"):
            st.dwell += float(params.get("P", 0.0))
            continue
        if "F" in params and params["F"] is not None:
            f = float(params["F"])
            if name not in RAPID:
                feed = f
        if name == "" and any(k in params for k in "XYZ"):
            name = motion or ""
        if name in RAPID + LINE + ARC_CW + ARC_CCW:
            motion = name
        elif name in CYCLES:
            if motion not in CYCLES:
                cycle_z0 = pos[2]
            motion = name
        else:
            continue
        if name in CYCLES:
            _cycle(st, pos, params, name, feed, rates, retract, cycle_z0)
            continue
        end = [float(params[k]) if k in params else pos[i] for i, k in enumerate("XYZ")]
        if name in RAPID:
            d = _dist(pos, end)
            st.rapid += d
            t = _rapid_time(pos, end, rates)
            if t is None and d > 1e-9:
                st.no_rapid_rate = True
            else:
                st.rapid_time += t or 0.0
        else:
            if name in LINE:
                d = _dist(pos, end)
            elif None in pos[:2]:
                d = _dist(pos, end)
            else:
                z0 = pos[2] if pos[2] is not None else (end[2] if end[2] is not None else 0.0)
                z1 = end[2] if end[2] is not None else z0
                d = _arc_length((pos[0], pos[1], z0), (end[0], end[1], z1), params, name in ARC_CW)
            st.cut += d
            if feed > 0:
                st.cut_time += d / feed
                st.feed_max = max(st.feed_max, feed)
            elif d > 1e-9:
                st.no_feed += d
        pos = end
        st._z(pos[2])
    return st, tuple(pos)


def _cycle(st, pos, params, name, feed, rates, retract, z0):
    """A canned cycle at one hole: over to it, down to R, feed to Z, back up."""
    x = float(params.get("X", pos[0])) if params.get("X", pos[0]) is not None else None
    y = float(params.get("Y", pos[1])) if params.get("Y", pos[1]) is not None else None
    r = float(params["R"]) if "R" in params else pos[2]
    z = float(params["Z"]) if "Z" in params else None
    over = [x, y, pos[2]]
    d = _dist(pos, over)
    st.rapid += d
    t = _rapid_time(pos, over, rates)
    st.rapid_time += t or 0.0
    st.no_rapid_rate = st.no_rapid_rate or (t is None and d > 1e-9)
    top = pos[2]
    if r is not None and top is not None and top > r:
        down = [x, y, r]
        st.rapid += top - r
        t = _rapid_time(over, down, rates)
        st.rapid_time += t or 0.0
        st.no_rapid_rate = st.no_rapid_rate or t is None
    if r is not None and z is not None:
        depth = abs(r - z)
        q = float(params["Q"]) if params.get("Q") is not None else 0.0
        ratio = (r - z) / q if q > 0 and r > z else 0.0  # inf for a Q next to nothing
        pecks = math.ceil(ratio) if ratio <= MAX_PECKS else 0  # ceil(inf) would raise
        if name == "G83" and pecks > 0:
            # each peck: feed down Q, rapid out to R, rapid back to the last depth. The control's
            # small back-off above that depth (a parameter of its own) is left out.
            cur = r
            for i in range(pecks):
                nxt = z if i == pecks - 1 else max(r - q * (i + 1), z)
                if i:
                    d_app = abs(r - cur)
                    st.rapid += d_app
                    t = _rapid_time([x, y, r], [x, y, cur], rates)
                    st.rapid_time += t or 0.0
                    st.no_rapid_rate = st.no_rapid_rate or (t is None and d_app > 1e-9)
                plunge = cur - nxt
                st.cut += plunge
                if feed > 0:
                    st.cut_time += plunge / feed
                    st.feed_max = max(st.feed_max, feed)
                else:
                    st.no_feed += plunge
                d_ret = abs(r - nxt)
                st.rapid += d_ret
                t = _rapid_time([x, y, nxt], [x, y, r], rates)
                st.rapid_time += t or 0.0
                st.no_rapid_rate = st.no_rapid_rate or (t is None and d_ret > 1e-9)
                cur = nxt
        else:
            if name == "G83" and r > z:  # no Q, or more pecks than are worth timing one by one
                st.untracked_peck = True
            out = depth if name in FEED_OUT else 0.0
            st.cut += depth + out
            if feed > 0:
                st.cut_time += (depth + out) / feed
                st.feed_max = max(st.feed_max, feed)
            else:
                st.no_feed += depth + out
            if name not in FEED_OUT:
                st.rapid += depth
                t = _rapid_time([x, y, z], [x, y, r], rates)
                st.rapid_time += t or 0.0
                st.no_rapid_rate = st.no_rapid_rate or (t is None and depth > 1e-9)
        st._z(z)
        st._z(r)
    if name in ("G82", "G89"):
        st.dwell += float(params.get("P", 0.0))
    back = z0 if retract == "G98" and z0 is not None else r
    if back is not None and r is not None and back > r:
        st.rapid += back - r
        t = _rapid_time([x, y, r], [x, y, back], rates)
        st.rapid_time += t or 0.0
        st.no_rapid_rate = st.no_rapid_rate or t is None
    pos[0], pos[1], pos[2] = x, y, back if back is not None else pos[2]
    st._z(pos[2])


# --- where a work offset is on the part --------------------------------------------------


def _end_points(commands):
    """Where each command leaves the tool, once X, Y and Z are all known (None before)."""
    pos = [None, None, None]
    out = []
    for c in commands:
        params = c.Parameters if hasattr(c, "Parameters") else c[1]
        for i, k in enumerate("XYZ"):
            if k in params:
                pos[i] = float(params[k])
        out.append(tuple(pos) if None not in pos else None)
    return out


def fit_frame(program, document, tolerance=1e-3):
    """(R, t), 3×3 and 3 nested lists, with document = R · program + t, the rigid move that
    takes the program's numbers for a toolpath to the same toolpath on the part: R's columns are
    the program's X, Y and Z on the part, t is where its X0 Y0 Z0 is. program and document are
    the same moves (Path commands, one for one). None if they are not (not as many, or not one
    rigid move to tolerance mm) or if their points are all on one line, which leaves a turn
    about it open."""
    import numpy

    if len(program) != len(document):
        return None
    pairs = [(a, b) for a, b in zip(_end_points(program), _end_points(document)) if a is not None and b is not None]
    if len(pairs) < 3:
        return None
    p = numpy.array([a for a, _ in pairs], dtype=float)
    d = numpy.array([b for _, b in pairs], dtype=float)
    pc, dc = p.mean(axis=0), d.mean(axis=0)
    p0, d0 = p - pc, d - dc
    s = numpy.linalg.svd(p0, compute_uv=False)
    if s[0] < 1e-9 or s[1] < 1e-6 * max(1.0, s[0]):
        return None  # on one line
    u, _, vt = numpy.linalg.svd(p0.T @ d0)
    sign = numpy.sign(numpy.linalg.det(vt.T @ u.T)) or 1.0
    r = vt.T @ numpy.diag([1.0, 1.0, sign]) @ u.T
    t = dc - r @ pc
    if numpy.sqrt(numpy.mean(numpy.sum((p @ r.T + t - d) ** 2, axis=1))) > tolerance:
        return None
    return r.tolist(), t.tolist()


# --- the program, from the post-processor ---------------------------------------------------


def _words(text):
    """(fixture word or None, {rotary letter: angle}) named in a block of G-code text."""
    fixture, rotary = None, {}
    for line in text.splitlines():
        line = re.sub(r"\(.*?\)|;.*$", "", line).upper()
        for g, p in re.findall(r"G\s*(5[4-9](?:\.\d)?)(?:\s*P\s*(\d+))?", line):
            if g == "54.1":
                if not p and not re.search(r"\bG\s*0?4\b", line):
                    m = re.search(r"\bP\s*(\d+)", line)
                    p = m.group(1) if m else ""
                fixture = "G54.1 P%d" % int(p) if p else "G54.1"
            else:
                fixture = "G" + g
        for letter, value in re.findall(r"(?<![A-Z])([ABC])\s*([-+]?\d*\.?\d+)", line):  # G0B90. too
            rotary[letter] = float(value)
    return fixture, rotary


def _snapshot(postables):
    items = []
    for index, (section, sublist) in enumerate(postables):
        for item in sublist:
            commands = list(item.path.Commands) if getattr(item, "path", None) else []
            items.append(
                {
                    "section": section,
                    "section_index": index,  # a split program's file: T1, T2, T1 is three
                    "type": item.item_type,
                    "label": item.label,
                    "source": item.source,
                    "data": dict(item.data),
                    "commands": commands,
                    "text": item.data.get("str", "") if item.item_type == "str" else "",
                }
            )
    return items


def post_items(job):
    """(items, post name, note): the job's program as the post-processor sees it just before it
    drops repeated words. items is None (with a note saying why) when it cannot be posted."""
    import Path.Post.Processor as Processor

    machine = None
    if getattr(job, "Machine", ""):
        from Machine.models.machine import MachineFactory

        try:
            machine = MachineFactory.get_machine(job.Machine)
        except Exception as e:
            return None, "", "its machine %r could not be loaded (%s)" % (job.Machine, e)
        name = machine.postprocessor_file_name
        if not name:
            return None, "", "its machine %r names no post-processor" % job.Machine
    else:
        name = getattr(job, "PostProcessor", "") or ""
        if not name:
            return None, "", "the job has no machine and no post-processor"
    try:
        p = Processor.PostProcessorFactory.get_post_processor(job, name)
    except Exception as e:
        return None, name, "its post-processor %r could not be loaded (%s)" % (name, e)
    if p is None or isinstance(p, Exception):
        detail = " (%s)" % p if isinstance(p, Exception) else ""
        return None, name, "its post-processor %r could not be loaded%s" % (name, detail)
    snap = []
    captured = []
    framed = []  # (operation, its moves) just after they are framed: still one for one with the
    # operation's own (the post's later steps may merge, split or add moves)
    if machine is not None:
        class _Captured(Exception):
            pass

        p._dialog_handled = True  # as the Post dialog runs it: no questions
        original_frames = p._expand_workplane_frames

        def capture(postables):
            snap.extend(_snapshot(postables))
            captured.append(True)
            raise _Captured()

        def frames(postables):
            result = original_frames(postables)
            for _, items in result:
                for item in items:
                    if item.item_type == "operation":
                        framed.append((item.source, list(item.path.Commands) if item.path else []))
            return result

        p._optimize_duplicates_doubles = capture
        p._expand_workplane_frames = frames
        try:
            p.export2()
        except _Captured:
            pass
        except Exception as e:
            if not snap:
                return None, name, "posting it failed: %s" % e
        if not captured:  # export2() returned early: the post's own dialog was cancelled, say
            return None, name, "its post-processor %r stopped before writing the program" % name
    else:
        try:
            if isinstance(p, Processor.WrapperPost):
                p._refuse_tilted_operations()
                postables = p._buildPostList()
                p._place_operations(postables)
            else:  # as export() posts it: the list as built, nothing placed
                flag, _ = p.process_arguments()
                if not flag:
                    return None, name, "posting it failed: invalid post-processor arguments"
                postables = p._buildPostList()
            snap.extend(_snapshot(postables))
        except Exception as e:
            return None, name, "posting it failed: %s" % e
        framed.extend((it["source"], it["commands"]) for it in snap if it["type"] == "operation")
    pair_frames(snap, framed)
    return snap, name, ""


def pair_frames(snap, framed):
    """Give each operation item in snap its own frame sample from framed, (operation, moves) in
    the order the post framed them. Matched by operation, not position: an operation the post
    later splits into other items (a rotary move inside it) leaves its sample unused."""
    samples = {}
    for source, commands in framed:
        samples.setdefault(id(source), []).append(commands)
    for it in snap:
        if it["type"] == "operation":
            mine = samples.get(id(it["source"]))
            it["framed"] = mine.pop(0) if mine else None


def rapid_rates(tc, machine=None):
    """{"X", "Y", "Z": mm/s}: the tool controller's rapid rates, or else the machine's axis
    speeds; {} when neither is set."""
    rates = {}
    h = float(getattr(getattr(tc, "HorizRapid", None), "Value", 0.0) or 0.0)
    v = float(getattr(getattr(tc, "VertRapid", None), "Value", 0.0) or 0.0)
    if h > 0:
        rates["X"] = rates["Y"] = h
    if v > 0:
        rates["Z"] = v
    if machine is not None:
        for axis in "XYZ":
            speed = getattr(getattr(machine, "linear_axes", {}).get(axis), "max_velocity", None)
            if axis not in rates and speed:
                rates[axis] = float(speed) / 60.0  # the machine keeps mm/min
    return rates


def walk(items, machine=None, base_op=None):
    """Trace of items (from post_items): each operation with the tool, work offset and rotary
    position it runs under, and the Stats of its moves."""
    tr = Trace()
    tr.posted = True
    tool = None
    fixture = None
    rotary = {}
    pos = (None, None, None)
    sections = []
    seen_sections = set()
    for it in items:
        occurrence = it.get("section_index", it["section"])
        if occurrence not in seen_sections:  # each section as often as the program has it
            seen_sections.add(occurrence)
            sections.append(it["section"])
        kind = it["type"]
        if kind == "tool_controller":
            tool = it["source"]
            pos = (None, None, None)
        if it["text"]:
            f, r = _words(it["text"])
            fixture = f or fixture
            rotary.update(r)
            if f or r:
                pos = (None, None, None)
        if kind != "operation":
            if it["text"]:
                stripped = re.sub(r"\(.*?\)|;.*$", "", it["text"], flags=re.MULTILINE).upper()
                tr.tool_changes += len(M6_WORD.findall(stripped))
                if G4_WORD.search(stripped):
                    tr.untimed_dwell = True  # P is seconds or milliseconds, as the control has it
            for c in it["commands"]:
                name = c.Name.upper()
                if name in ("G20", "G21"):
                    tr.units = name
                if name in ("M6", "M06") and not _suppressed(c):
                    tr.tool_changes += 1
                if name in ("G4", "G04"):
                    tr.dwell += float(c.Parameters.get("P", 0.0))
                if FIXTURE.match(name):
                    fixture = fixture_word(c)
                    pos = (None, None, None)
                moved = {k: float(v) for k, v in c.Parameters.items() if k in ROTARY}
                if moved:
                    rotary.update(moved)
                    pos = (None, None, None)
            continue
        op = it["source"]
        tc = it["data"].get("tool_controller")
        tc = getattr(tc, "source", tc)  # the post's tool controller item, or the object
        tc = tc or getattr(base_op(op) if base_op else op, "ToolController", None) or tool
        st, pos = path_stats(it["commands"], rapid_rates(tc, machine), pos)
        tr.operations.append(
            {
                "op": op,
                "section": it["section"],
                "tool": tc,
                "fixture": fixture,
                "rotary": dict(rotary),
                "stats": st,
                "framed": it.get("framed"),
            }
        )
    tr.sections = sections
    return tr

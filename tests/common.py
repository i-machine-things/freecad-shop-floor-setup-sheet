# SPDX-License-Identifier: LGPL-2.1-or-later
"""The test job: a block with a pocket and two holes on top and a pocket in its +X side, on a
work plane of its own (G55), posted by FreeCAD's Fanuc post for a mill with a B axis (DWO), in
inches."""

import os

import FreeCAD
import Part
from FreeCAD import Vector

import Path.Main.Job as PathJob
import Path.Main.Workplane as PathWorkplane
import Path.Op.Drilling as PathDrilling
import Path.Op.PocketShape as PathPocketShape
import Path.Tool.Controller as PathToolController
from Path.Tool.toolbit import ToolBit

BITS = os.path.join(os.path.dirname(PathJob.__file__), "..", "..", "Tools", "Bit")
MACHINE = "Sheet test mill (B axis)"


def part_shape():
    block = Part.makeBox(60, 40, 20)
    top = Part.makeBox(20, 10, 5, Vector(10, 15, 15))
    side = Part.makeBox(4, 10, 8, Vector(56, 15, 6))
    holes = [Part.makeCylinder(3, 20, Vector(x, 30, 0)) for x in (40, 50)]
    return block.cut(top).cut(side).cut(Part.makeCompound(holes)).removeSplitter()


def machine(program_number=0):
    """The test machine, saved where FreeCAD finds machines."""
    from Machine.models.machine import (
        AxisRole,
        Machine,
        MachineFactory,
        OutputUnits,
        RotaryAxis,
        RotationStrategy,
    )

    m = Machine(name=MACHINE)
    for axis, d in (("X", Vector(1, 0, 0)), ("Y", Vector(0, 1, 0)), ("Z", Vector(0, 0, 1))):
        m.add_linear_axis(axis, d, -1000, 1000, 6000)  # mm/min: 100 mm/s rapids
    m.rotary_axes["B"] = RotaryAxis(
        name="B", rotation_vector=Vector(0, 1, 0), min_limit=-360, max_limit=360, role=AxisRole.TABLE_ROTARY, parent=None, sequence=0
    )
    m.kinematics.rotation_strategy = RotationStrategy.DWO
    m.output.units = OutputUnits.IMPERIAL
    m.output.output_header = False
    m.postprocessor_file_name = "fanuc"
    if program_number:
        m.postprocessor_properties["program_number"] = program_number
    MachineFactory.save_configuration(m)
    return m


def tc(doc, job, bit, number, feed, plunge, rpm):
    tool = ToolBit.from_file(os.path.join(BITS, bit + ".fctb")).attach_to_doc(doc)
    c = PathToolController.Create("TC: " + bit, tool=tool, toolNumber=number)
    c.HorizFeed, c.VertFeed, c.SpindleSpeed = feed, plunge, rpm
    job.Proxy.addToolController(c)
    return c


def face_at(obj, normal, axis, at):
    """The planar face of obj facing normal whose centre is at `at` along axis (0 X, 2 Z)."""
    for i, f in enumerate(obj.Shape.Faces):
        if isinstance(f.Surface, Part.Plane):
            u0, u1, v0, v1 = f.ParameterRange
            if f.normalAt((u0 + u1) / 2, (v0 + v1) / 2).isEqual(normal, 1e-6) and abs(f.CenterOfMass[axis] - at) < 1e-6:
                return "Face%d" % (i + 1)
    raise ValueError("no face facing %s at %s" % (normal, at))


def _viewed(op, gui_module):
    if FreeCAD.GuiUp:
        import importlib

        import Path.Op.Gui.Base as PathOpGui

        res = importlib.import_module(gui_module).Command.res
        op.ViewObject.Proxy = PathOpGui.ViewProvider(op.ViewObject, res)
        op.ViewObject.Visibility = True
    return op


def build(doc, with_machine=True, program_number=0):
    """(job, model, {"top", "holes", "side"}, side plane)."""
    part = doc.addObject("Part::Feature", "Block")
    part.Shape = part_shape()
    doc.recompute()
    if FreeCAD.GuiUp:
        import Path.Main.Gui.Job as PathJobGui

        job = PathJobGui.Create([part], openTaskPanel=False)
        for c in list(job.Tools.Group):  # the default tool controller: the test makes its own
            job.Tools.removeObject(c)
            doc.removeObject(c.Name)
    else:
        job = PathJob.Create("Job", [part], None)
    model = job.Model.Group[0]
    if with_machine:
        job.Machine = machine(program_number).name
    doc.recompute()
    # one tool controller while the operations are made: with two, CAM's GUI asks which one
    # a new operation gets. The drill's comes after.
    mill = tc(doc, job, "5mm_Endmill", 1, 10.0, 5.0, 8000)
    ops = {}
    top = PathPocketShape.Create("Top Pocket", parentJob=job)
    top.Base = [(model, [face_at(model, Vector(0, 0, 1), 2, 15.0)])]  # the top pocket's floor
    top.ToolController = mill
    ops["top"] = _viewed(top, "Path.Op.Gui.PocketShape")
    holes = PathDrilling.Create("Holes", parentJob=job)
    cyl = [("Face%d" % (i + 1)) for i, f in enumerate(model.Shape.Faces) if isinstance(f.Surface, Part.Cylinder)]
    holes.Base = [(model, cyl)]
    ops["holes"] = _viewed(holes, "Path.Op.Gui.Drilling")
    side_face = face_at(model, Vector(1, 0, 0), 0, 56.0)  # the side pocket's floor
    plane = PathWorkplane.createWorkplane(job, base=model, sub=side_face, label="Side")
    plane.Fixture = "G55"
    side = PathPocketShape.Create("Side Pocket", parentJob=job)
    side.Base = [(model, [side_face])]
    side.ToolController = mill
    side.Workplane = plane
    ops["side"] = _viewed(side, "Path.Op.Gui.PocketShape")
    holes.ToolController = tc(doc, job, "5mm_Drill", 2, 2.0, 2.0, 3000)
    doc.recompute()
    return job, model, ops, plane

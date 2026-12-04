# SPDX-License-Identifier: LGPL-2.1-or-later
"""The sheet's pictures, made in FreeCAD's window: the setup (the part, its stock and the job's
work planes, seen from the isometric view of the work plane the program starts on, its Z up) and
each tool's own picture."""

import os
import tempfile

import FreeCAD

from . import sheet


def _view(gdoc):
    view = gdoc.activeView()
    if view is not None and hasattr(view, "saveImage") and hasattr(view, "getCamera"):
        return view
    views = gdoc.mdiViewsOfType("Gui::View3DInventor") if hasattr(gdoc, "mdiViewsOfType") else []
    return views[0] if views else None


def _setup_objects(job, planes=True):
    """The objects the setup picture shows: the job's models, its stock and, with planes, its
    WCS and the work planes its operations are on."""
    import Path.Dressup.Utils as PathDressup

    shown = list(getattr(getattr(job, "Model", None), "Group", []) or [])
    if getattr(job, "Stock", None) is not None:
        shown.append(job.Stock)
    if not planes:
        return shown
    if getattr(job, "WorkCoordinateSystem", None) is not None:
        shown.append(job.WorkCoordinateSystem)
    for op in job.Operations.Group:
        try:
            plane = getattr(PathDressup.baseOp(op), "Workplane", None)
        except Exception:
            plane = None
        if plane is not None and plane not in shown:
            shown.append(plane)
    return shown


AXIS_COLORS = ((0.85, 0.1, 0.1), (0.1, 0.6, 0.1), (0.1, 0.3, 0.9))  # X red, Y green, Z blue


def _same_frames(frames):
    """frames with those at the same zero and turned the same way made one, their labels
    joined: "G54, G55"."""
    out = []
    for f in frames:
        for g in out:
            if (g["origin"] - f["origin"]).Length < 1e-6 and g["rotation"].isSame(f["rotation"], 1e-9):
                g["label"] += ", " + f["label"]
                break
        else:
            out.append(dict(f))
    return out


def _gnomons(frames, length, scale=1):
    """A scene of each work offset's axes, at its X0 Y0 Z0 on the part, labelled with its number
    past the tip of its Z axis (so work offsets that share a zero but point their Z different
    ways keep their labels apart); drawn over the part, so a zero inside the stock still shows.
    scale: how many times bigger the picture is made than it is shown (lines and labels grow
    with it, so they are the same size on the sheet)."""
    from pivy import coin

    frames = _same_frames(frames)

    root = coin.SoAnnotation()
    light = coin.SoLightModel()
    light.model = coin.SoLightModel.BASE_COLOR
    root.addChild(light)
    style = coin.SoDrawStyle()
    style.lineWidth = 2 * scale
    root.addChild(style)
    head, radius = length * 0.2, length * 0.07
    up = FreeCAD.Vector(0, 1, 0)  # a cone points along its +Y
    for f in frames:
        sep = coin.SoSeparator()
        place = coin.SoTransform()
        place.translation.setValue(f["origin"].x, f["origin"].y, f["origin"].z)
        q = f["rotation"].Q
        place.rotation.setValue(q[0], q[1], q[2], q[3])
        sep.addChild(place)
        for i, color in enumerate(AXIS_COLORS):
            axis = FreeCAD.Vector(*[length if j == i else 0.0 for j in range(3)])
            a = coin.SoSeparator()
            c = coin.SoBaseColor()
            c.rgb.setValue(*color)
            a.addChild(c)
            line = coin.SoCoordinate3()
            line.point.setValues(0, 2, [[0.0, 0.0, 0.0], [axis.x, axis.y, axis.z]])
            a.addChild(line)
            a.addChild(coin.SoLineSet())
            tip = coin.SoTransform()
            tip.translation.setValue(axis.x, axis.y, axis.z)
            r = FreeCAD.Rotation(up, axis).Q
            tip.rotation.setValue(r[0], r[1], r[2], r[3])
            a.addChild(tip)
            back = coin.SoTranslation()
            back.translation.setValue(0, -head / 2, 0)
            a.addChild(back)
            cone = coin.SoCone()
            cone.height = head
            cone.bottomRadius = radius
            a.addChild(cone)
            sep.addChild(a)
        label = coin.SoSeparator()
        at = coin.SoTranslation()
        at.translation.setValue(0, 0, length * 1.35)  # past the tip of its Z
        label.addChild(at)
        kind = coin.SoType.fromName("SoFrameLabel")
        text = kind.createInstance() if not kind.isBad() else coin.SoText2()
        text.string.setValue(f["label"])
        if not kind.isBad():
            text.textColor.setValue(0.0, 0.0, 0.0)
            text.backgroundColor.setValue(1.0, 1.0, 0.85)
            text.frame = True
            text.border = True
            text.size = int(13 * scale)
        label.addChild(text)
        sep.addChild(label)
        root.addChild(sep)
    return root


def objects_root(view):
    """The root of the document's objects in view's scene: what a saved picture draws (the
    view's own scene graph above it is not)."""
    top = view.getSceneGraph()
    for i in range(top.getNumChildren()):
        child = top.getChild(i)
        if child.getTypeId().getName().getString() == "SoFCUnifiedSelection":
            return child
    return top


def _gnomon_length(job):
    shapes = [m.Shape for m in getattr(getattr(job, "Model", None), "Group", []) if hasattr(m, "Shape") and not m.Shape.isNull()]
    if not shapes:
        return 10.0
    import Part

    return max(5.0, Part.makeCompound(shapes).BoundBox.DiagonalLength * 0.15)


def setup_rotation(job):
    """Which way the setup sits on the machine: the rotation of the work plane the program
    starts on, FreeCAD's frame of the job's first active operation (its Placement, which
    follows its Workplane); none for an operation on no plane."""
    import Path.Dressup.Utils as PathDressup

    for op in job.Operations.Group:
        if not getattr(op, "Active", True) or not hasattr(op, "Path"):
            continue
        placement = getattr(PathDressup.baseOp(op), "Placement", None)
        return FreeCAD.Rotation(placement.Rotation) if placement is not None else FreeCAD.Rotation()
    return FreeCAD.Rotation()


def setup_picture(job, width=900, height=600, frames=None, scale=1):
    """The setup as a data: URI; "" if there is no 3D view to make it in. frames: the work
    offsets to show (data.work_offset_frames), with their axes and numbers, instead of the work
    planes. scale: how many times bigger it is made than it is shown on the sheet. The view's camera, its scene and every object's visibility are put back as they
    were."""
    if not FreeCAD.GuiUp:
        return ""
    import FreeCADGui

    gdoc = FreeCADGui.getDocument(job.Document.Name)
    view = _view(gdoc) if gdoc is not None else None
    if view is None:
        return ""
    keep = {o.Name for o in _setup_objects(job, planes=not frames)}
    saved = {}
    for o in job.Document.Objects:
        vo = getattr(o, "ViewObject", None)
        if vo is not None:
            saved[o.Name] = vo.Visibility
    camera = view.getCamera()
    viewer = view.getViewer() if hasattr(view, "getViewer") else None
    cube = viewer.isEnabledNaviCube() if viewer is not None and hasattr(viewer, "isEnabledNaviCube") else None
    # an animated turn to the isometric view would finish after the camera is put back
    animated = view.isAnimationEnabled() if hasattr(view, "isAnimationEnabled") else False
    fd, path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    scene = None
    overlay = None
    try:
        scene = objects_root(view) if frames else None
        if scene is not None:
            overlay = _gnomons(frames, _gnomon_length(job), scale)
            scene.addChild(overlay)
        for o in job.Document.Objects:
            vo = getattr(o, "ViewObject", None)
            if vo is not None and o.Name not in keep and vo.Visibility:
                vo.Visibility = False
        for name in keep:
            vo = getattr(job.Document.getObject(name), "ViewObject", None)
            if vo is not None:
                vo.Visibility = True
        if cube:
            viewer.setEnabledNaviCube(False)  # not on a printout
        if animated:
            view.setAnimationEnabled(False)
        view.viewIsometric()
        turn = setup_rotation(job)
        if not turn.isIdentity():  # FreeCAD's isometric view, of the work plane: its Z up
            view.setCameraOrientation(turn.multiply(FreeCAD.Rotation(view.getCameraOrientation())))
        view.fitAll()
        FreeCADGui.updateGui()
        view.saveImage(path, int(width), int(height), "White")
        return sheet.data_uri(path)
    except Exception as e:
        FreeCAD.Console.PrintWarning("Shop Floor Setup Sheet: no setup picture (%s)\n" % e)
        return ""
    finally:
        if overlay is not None:
            scene.removeChild(overlay)
        # Re-apply until fixed point because showing a group also shows its children in FreeCAD.
        for _ in range(len(saved) + 1):
            changed = False
            for name, visible in saved.items():
                o = job.Document.getObject(name)
                vo = getattr(o, "ViewObject", None) if o is not None else None
                if vo is not None and vo.Visibility != visible:
                    vo.Visibility = visible
                    changed = True
            if not changed:
                break
        try:
            view.setCamera(camera)
            if cube:
                viewer.setEnabledNaviCube(True)
            if animated:
                view.setAnimationEnabled(True)
        except Exception:
            pass
        FreeCADGui.updateGui()
        try:
            os.remove(path)
        except OSError:
            pass


def tool_pictures(job):
    """{controller name: data: URI} of each tool bit's own picture (FreeCAD's tool library
    thumbnail), for the tools that have one."""
    out = {}
    for tc in job.Tools.Group:
        tool = getattr(tc, "Tool", None)
        proxy = getattr(tool, "Proxy", None)
        try:
            raw = proxy.get_thumbnail() if proxy is not None and hasattr(proxy, "get_thumbnail") else None
        except Exception:
            raw = None
        if raw:
            out[tc.Name] = sheet.data_uri(raw)
    return out

# SPDX-License-Identifier: LGPL-2.1-or-later
"""The sheet's pictures, made in FreeCAD's window: the setup (the part, its stock and the job's
work planes, seen from the isometric view) and each tool's own picture."""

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


def _setup_objects(job):
    """The objects the setup picture shows: the job's models, its stock, its WCS and the work
    planes its operations are on."""
    import Path.Dressup.Utils as PathDressup

    shown = list(getattr(getattr(job, "Model", None), "Group", []) or [])
    for name in ("Stock", "WorkCoordinateSystem"):
        obj = getattr(job, name, None)
        if obj is not None:
            shown.append(obj)
    for op in job.Operations.Group:
        try:
            plane = getattr(PathDressup.baseOp(op), "Workplane", None)
        except Exception:
            plane = None
        if plane is not None and plane not in shown:
            shown.append(plane)
    return shown


def setup_picture(job, width=900, height=600):
    """The setup as a data: URI; "" if there is no 3D view to make it in. The view's camera and
    every object's visibility are put back as they were."""
    if not FreeCAD.GuiUp:
        return ""
    import FreeCADGui

    gdoc = FreeCADGui.getDocument(job.Document.Name)
    view = _view(gdoc) if gdoc is not None else None
    if view is None:
        return ""
    keep = {o.Name for o in _setup_objects(job)}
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
    try:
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
        view.fitAll()
        FreeCADGui.updateGui()
        view.saveImage(path, int(width), int(height), "White")
        return sheet.data_uri(path)
    except Exception as e:
        FreeCAD.Console.PrintWarning("Shop Floor Setup Sheet: no setup picture (%s)\n" % e)
        return ""
    finally:
        for name, visible in saved.items():
            o = job.Document.getObject(name)
            vo = getattr(o, "ViewObject", None) if o is not None else None
            if vo is not None and vo.Visibility != visible:
                vo.Visibility = visible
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
    """{tool number: data: URI} of each tool bit's own picture (FreeCAD's tool library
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
            out[tc.ToolNumber] = sheet.data_uri(raw)
    return out

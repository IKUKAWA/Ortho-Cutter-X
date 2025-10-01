from __future__ import annotations

from pathlib import Path
from typing import Optional

import ezdxf
from shapely.geometry import Polygon


def export_polygon_dxf(path: Path, polygon: Polygon) -> None:
    doc = ezdxf.new(dxfversion="R2010")
    msp = doc.modelspace()
    pts = list(polygon.exterior.coords)
    msp.add_lwpolyline(pts, format="xy", close=True)
    doc.saveas(path)


def import_polygon_dxf(path: Path) -> Optional[Polygon]:
    doc = ezdxf.readfile(path)
    msp = doc.modelspace()
    # Prefer LWPOLYLINE, fallback to POLYLINE
    for e in msp.query("LWPOLYLINE"):
        pts = [(p[0], p[1]) for p in e.get_points('xy')]
        if len(pts) >= 3:
            return Polygon(pts)
    for e in msp.query("POLYLINE"):
        pts = [(v.dxf.location.x, v.dxf.location.y) for v in e.vertices]
        if len(pts) >= 3:
            return Polygon(pts)
    return None


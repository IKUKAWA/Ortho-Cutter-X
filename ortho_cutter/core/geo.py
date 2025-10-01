from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Tuple, List, Sequence, Tuple as Tup

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import Affine
from pyproj import CRS, Transformer
from PySide6.QtGui import QImage, QPixmap


@dataclass
class RasterInfo:
    path: Path
    width: int
    height: int
    crs: CRS
    transform: Affine
    preview_pixmap: QPixmap
    preview_scale: float  # preview_px = src_px * preview_scale


def _approx_preview_shape_for_30dpi(width: int, height: int, transform: Affine, crs: CRS) -> Tuple[int, int, float]:
    # Estimate physical size in inches. If projected in meters, use meters per pixel; else fallback to fit by max size.
    try:
        axis_unit = crs.axis_info[0].unit_name.lower() if crs and crs.axis_info else "unknown"
    except Exception:
        axis_unit = "unknown"

    if axis_unit in ("metre", "meter", "m"):
        px_size_x = abs(transform.a)
        px_size_y = abs(transform.e)
        width_m = width * px_size_x
        height_m = height * px_size_y
        inch_per_m = 39.37007874
        width_in = max(width_m * inch_per_m, 1e-6)
        height_in = max(height_m * inch_per_m, 1e-6)
        preview_w = int(width_in * 30)
        preview_h = int(height_in * 30)
    else:
        # degrees or unknown: fit to a reasonable preview (long edge ~ 2000px)
        long_edge = max(width, height)
        target = 2000
        scale = target / long_edge if long_edge > 0 else 1.0
        preview_w = max(1, int(width * scale))
        preview_h = max(1, int(height * scale))

    # compute scale factor
    scale_x = preview_w / width
    scale_y = preview_h / height
    scale = min(scale_x, scale_y)
    # clamp to [0.01, 1]
    scale = max(min(scale, 1.0), 0.01)
    return int(width * scale), int(height * scale), float(scale)


def load_preview(path: Path, forced_crs: CRS | None = None) -> RasterInfo:
    with rasterio.open(path) as ds:
        width, height = ds.width, ds.height
        if forced_crs is not None:
            crs = forced_crs
        else:
            crs = CRS.from_wkt(ds.crs.to_wkt()) if ds.crs else CRS.from_epsg(4326)
        transform = ds.transform

        out_w, out_h, scale = _approx_preview_shape_for_30dpi(width, height, transform, crs)
        count = min(ds.count, 3)

        # Read and resample down to preview
        data = ds.read(indexes=list(range(1, count + 1)), out_shape=(count, out_h, out_w), resampling=Resampling.bilinear)
        data = np.clip(data, 0, 255).astype(np.uint8)

        # Build RGBA image (H, W, 4)
        if count == 1:
            rgb = np.repeat(data, 3, axis=0)
        else:
            rgb = data[:3]
        alpha = np.full((1, out_h, out_w), 255, dtype=np.uint8)
        rgba = np.concatenate([rgb, alpha], axis=0)  # 4 x H x W
        rgba_hw = np.transpose(rgba, (1, 2, 0)).copy()  # H x W x 4 (RGBA)
        qimg = QImage(rgba_hw.data, out_w, out_h, QImage.Format.Format_RGBA8888)
        pix = QPixmap.fromImage(qimg)

    return RasterInfo(
        path=path,
        width=width,
        height=height,
        crs=crs,
        transform=transform,
        preview_pixmap=pix,
        preview_scale=scale,
    )


def reproject_polygon(polygon, src_crs: CRS, dst_crs: CRS):
    if src_crs == dst_crs:
        return polygon
    transformer = Transformer.from_crs(src_crs, dst_crs, always_xy=True)
    xys = list(polygon.exterior.coords)
    xs, ys = zip(*xys)
    tx, ty = transformer.transform(xs, ys)
    return type(polygon)(list(zip(tx, ty)))


def reproject_points(points: Sequence[Tup[float, float]], src_crs: CRS, dst_crs: CRS) -> List[Tup[float, float]]:
    if not points:
        return []
    if src_crs == dst_crs:
        return list(points)
    transformer = Transformer.from_crs(src_crs, dst_crs, always_xy=True)
    xs, ys = zip(*points)
    tx, ty = transformer.transform(xs, ys)
    return list(zip(tx, ty))

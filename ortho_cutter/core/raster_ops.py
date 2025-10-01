from __future__ import annotations

from pathlib import Path
from typing import Optional

import rasterio
from rasterio.mask import mask
from shapely.geometry import Polygon, mapping


def clip_raster_with_polygon(tif_path: Path, polygon_geo: Polygon, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    name = tif_path.stem
    out_path = out_dir / f"cut_{name}.tif"

    with rasterio.open(tif_path) as src:
        geoms = [mapping(polygon_geo)]
        out_image, out_transform = mask(src, geoms, crop=True)
        out_meta = src.meta.copy()
        out_meta.update({
            "height": out_image.shape[1],
            "width": out_image.shape[2],
            "transform": out_transform,
        })
        with rasterio.open(out_path, "w", **out_meta) as dst:
            dst.write(out_image)
    return out_path


from __future__ import annotations

from pathlib import Path
from typing import Optional

import rasterio
from rasterio.mask import mask
from rasterio.warp import calculate_default_transform, reproject, Resampling
from rasterio.transform import array_bounds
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


def clip_and_reproject_to_epsg(tif_path: Path, polygon_geo: Polygon, out_dir: Path, epsg: int) -> Path:
    """Clip in source CRS using polygon, then reproject the result to EPSG and write.

    Uses source raster's own coordinates for masking; only the output CRS is forced.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    name = tif_path.stem
    out_path = out_dir / f"cut_{name}.tif"

    with rasterio.open(tif_path) as src:
        geoms = [mapping(polygon_geo)]
        clipped, clip_transform = mask(src, geoms, crop=True)
        src_meta = src.meta.copy()
        src_crs = src.crs
        dst_crs = rasterio.crs.CRS.from_epsg(epsg)

        # Compute destination transform/size based on clipped bounds
        height, width = clipped.shape[1], clipped.shape[2]
        left, bottom, right, top = array_bounds(height, width, clip_transform)
        dst_transform, dst_width, dst_height = calculate_default_transform(
            src_crs, dst_crs, width, height, left=left, bottom=bottom, right=right, top=top
        )

        # Prepare destination array
        dst = rasterio.io.MemoryFile().open(
            driver='GTiff',
            height=dst_height,
            width=dst_width,
            count=clipped.shape[0],
            dtype=clipped.dtype,
            crs=dst_crs,
            transform=dst_transform,
        )

        src_nodata = src_meta.get('nodata', None)
        dst_nodata = src_nodata

        for i in range(1, clipped.shape[0] + 1):
            reproject(
                source=clipped[i - 1],
                destination=rasterio.band(dst, i),
                src_transform=clip_transform,
                src_crs=src_crs,
                dst_transform=dst_transform,
                dst_crs=dst_crs,
                resampling=Resampling.bilinear,
                src_nodata=src_nodata,
                dst_nodata=dst_nodata,
            )

        # Write to final path
        meta = dst.meta.copy()
        with rasterio.open(out_path, 'w', **meta) as final_dst:
            for i in range(1, dst.count + 1):
                final_dst.write(dst.read(i), i)
        dst.close()

    return out_path

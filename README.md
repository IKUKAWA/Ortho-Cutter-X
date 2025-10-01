# Ortho Cutter X

Windows desktop app for interactively cutting orthomosaic GeoTIFFs with a polygon and exporting clipped GeoTIFF and DXF, following the design in 設計図.md.

## Features

- Load GeoTIFF (orthomosaic) and render a preview canvas with pan/zoom.
- Draw/edit a polygon: left-click add, right-click remove nearest, Enter finalize, drag to pan, wheel to zoom, Esc reset.
- Convert polygon between screen pixels and geospatial coordinates.
- Export clipped GeoTIFF preserving CRS and resolution; filename `cut_{original}.tif`.
- Import/export polygon as DXF (`polygon.dxf`) in the GeoTIFF CRS.

## Tech Stack

- Python 3.11+
- PySide6 (Qt for Python)
- rasterio, numpy
- shapely, pyproj
- ezdxf

## Development

1. Create a venv and install deps:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. Run the app:

   ```powershell
   python -m ortho_cutter.main
   ```

## Build (Single EXE)

Use PyInstaller. Building rasterio-based apps can be heavy; ensure GDAL is available.

```powershell
pip install pyinstaller
pyinstaller --noconfirm --windowed --name OrthoCutterX --add-data "ortho_cutter/ui/styles.qss;ortho_cutter/ui" --add-data "ortho_cutter/Loading.png;ortho_cutter" ortho_cutter/main.py
```

The `dist/OrthoCutterX/OrthoCutterX.exe` should run on Windows 11.

## Notes

- The preview downsampling targets ~30 dpi based on the GeoTIFF transform. For geographic (degrees) CRS, an approximate scale is used.
- DXF import expects LWPOLYLINE or POLYLINE; others are ignored.

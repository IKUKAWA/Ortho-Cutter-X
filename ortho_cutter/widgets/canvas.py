from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from PySide6.QtCore import Qt, QPointF, QRectF, Signal
from PySide6.QtGui import QPen, QBrush, QColor, QPainterPath, QPolygonF, QTransform, QPainter
from PySide6.QtWidgets import QGraphicsView, QGraphicsScene, QGraphicsPixmapItem, QGraphicsPathItem

from shapely.geometry import Polygon, LinearRing

from ortho_cutter.core.geo import RasterInfo


class RasterCanvas(QGraphicsView):
    pathChanged = Signal()
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRenderHints(self.renderHints() | QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)

        self._pix_item: Optional[QGraphicsPixmapItem] = None
        self._path_item: Optional[QGraphicsPathItem] = None
        self._points: List[QPointF] = []  # in preview pixel coordinates
        self._panning = False
        self._last_pos: Optional[QPointF] = None

        self._build_overlay()

    def _build_overlay(self):
        self._path_item = QGraphicsPathItem()
        self._path_item.setZValue(10)
        # 赤ベースのスタイル
        pen = QPen(QColor('#FF4D4F'))  # 明るめの赤
        pen.setWidthF(2.0)
        self._path_item.setPen(pen)
        self._path_item.setBrush(QBrush(QColor(255, 77, 79, 60)))  # 半透明の赤塗り
        self._scene.addItem(self._path_item)

    def set_raster(self, raster: RasterInfo):
        self._scene.clear()
        self._pix_item = QGraphicsPixmapItem(raster.preview_pixmap)
        self._scene.addItem(self._pix_item)
        self._build_overlay()
        self.fitInView(self._pix_item, Qt.AspectRatioMode.KeepAspectRatio)

    def clear_all(self):
        self._scene.clear()
        self._points.clear()
        self._pix_item = None
        self._build_overlay()

    def reset_view(self):
        if self._pix_item:
            self.fitInView(self._pix_item, Qt.AspectRatioMode.KeepAspectRatio)
        # Keep drawn polygon; do not clear on reset

    def clear_polygon(self):
        self._points.clear()
        self._update_path()
        self.pathChanged.emit()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            scene_pt = self.mapToScene(event.pos())
            self._points.append(scene_pt)
            self._update_path()
            self.pathChanged.emit()
        elif event.button() == Qt.MouseButton.RightButton:
            if self._points:
                scene_pt = self.mapToScene(event.pos())
                # remove nearest
                nearest_i = min(range(len(self._points)), key=lambda i: (self._points[i] - scene_pt).manhattanLength())
                self._points.pop(nearest_i)
                self._update_path()
                self.pathChanged.emit()
        elif event.button() == Qt.MouseButton.MiddleButton:
            self._panning = True
            self._last_pos = event.pos()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._panning and self._last_pos is not None:
            delta = event.pos() - self._last_pos
            self._last_pos = event.pos()
            h = self.horizontalScrollBar()
            v = self.verticalScrollBar()
            h.setValue(h.value() - delta.x())
            v.setValue(v.value() - delta.y())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self._panning = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event):
        factor = 1.15 if event.angleDelta().y() > 0 else 1/1.15
        self.scale(factor, factor)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Return or event.key() == Qt.Key.Key_Enter:
            # finalize: close polygon path visually
            self._update_path(close=True)
            self.pathChanged.emit()
        elif event.key() == Qt.Key.Key_Escape:
            self.reset_view()
        else:
            super().keyPressEvent(event)

    def _update_path(self, close: bool = False):
        path = QPainterPath()
        if self._points:
            path.moveTo(self._points[0])
            for p in self._points[1:]:
                path.lineTo(p)
            if close and len(self._points) >= 3:
                path.closeSubpath()
        self._path_item.setPath(path)

    # Geo conversion
    def get_polygon_geo(self, raster: RasterInfo) -> Optional[Polygon]:
        if len(self._points) < 3:
            return None
        # points are in preview pixel coords -> upsample to source pixel coords -> affine to geo
        pts_src = []
        for p in self._points:
            x_prev, y_prev = p.x(), p.y()
            x_src = x_prev / raster.preview_scale
            y_src = y_prev / raster.preview_scale
            # affine from pixel to geo
            gx = raster.transform.a * x_src + raster.transform.b * y_src + raster.transform.c
            gy = raster.transform.d * x_src + raster.transform.e * y_src + raster.transform.f
            pts_src.append((gx, gy))
        # ensure ring is valid/closed
        ring = LinearRing(pts_src)
        if not ring.is_ccw:
            pts_src = list(reversed(pts_src))
        return Polygon(pts_src)

    def get_path_geo_points(self, raster: RasterInfo):
        pts = []
        for p in self._points:
            x_prev, y_prev = p.x(), p.y()
            x_src = x_prev / raster.preview_scale
            y_src = y_prev / raster.preview_scale
            gx = raster.transform.a * x_src + raster.transform.b * y_src + raster.transform.c
            gy = raster.transform.d * x_src + raster.transform.e * y_src + raster.transform.f
            pts.append((gx, gy))
        return pts

    def set_polygon_from_geo(self, polygon: Polygon, raster: RasterInfo) -> None:
        if polygon.is_empty:
            return
        coords = list(polygon.exterior.coords)
        self._points = []
        # geo -> src pixel -> preview pixel
        a, b, c, d, e, f = raster.transform.a, raster.transform.b, raster.transform.c, raster.transform.d, raster.transform.e, raster.transform.f
        # Invert 2x2 linear part [[a,b],[d,e]] for mapping geo->pix
        det = a * e - b * d
        if abs(det) < 1e-12:
            return
        ia = e / det
        ib = -b / det
        id_ = -d / det
        ie = a / det
        for gx, gy in coords:
            x_src = ia * (gx - c) + ib * (gy - f)
            y_src = id_ * (gx - c) + ie * (gy - f)
            x_prev = x_src * raster.preview_scale
            y_prev = y_src * raster.preview_scale
            self._points.append(QPointF(x_prev, y_prev))
        self._update_path(close=True)

    def set_path_from_geo_points(self, points_geo, raster: RasterInfo, close: bool = False) -> None:
        self._points = []
        a, b, c, d, e, f = raster.transform.a, raster.transform.b, raster.transform.c, raster.transform.d, raster.transform.e, raster.transform.f
        det = a * e - b * d
        if abs(det) < 1e-12:
            return
        ia = e / det
        ib = -b / det
        id_ = -d / det
        ie = a / det
        for gx, gy in points_geo:
            x_src = ia * (gx - c) + ib * (gy - f)
            y_src = id_ * (gx - c) + ie * (gy - f)
            x_prev = x_src * raster.preview_scale
            y_prev = y_src * raster.preview_scale
            self._points.append(QPointF(x_prev, y_prev))
        self._update_path(close=close and len(self._points) >= 3)

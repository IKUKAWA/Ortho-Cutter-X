from __future__ import annotations

from pathlib import Path
from typing import Optional, List, Tuple, Dict

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QSplitter, QListWidget, QVBoxLayout, QPushButton,
    QFileDialog, QLabel, QToolBar, QStatusBar, QMessageBox, QAbstractItemView, QInputDialog
)

from shapely.geometry import Polygon

from ortho_cutter.widgets.canvas import RasterCanvas
from ortho_cutter.core.geo import RasterInfo, load_preview, reproject_polygon, reproject_points
from ortho_cutter.core.raster_ops import clip_raster_with_polygon, clip_and_reproject_to_epsg
from ortho_cutter.core.dxf_io import export_polygon_dxf, import_polygon_dxf


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Ortho Cutter X")
        self.resize(1280, 720)

        try:
            qss = Path(__file__).with_name("styles.qss").read_text(encoding="utf-8")
            self.setStyleSheet(qss)
        except Exception:
            pass

        self._current_raster: Optional[RasterInfo] = None
        self._output_dir: Optional[Path] = None
        self._polygon_geo: Optional[Polygon] = None
        self._polygon_crs = None
        self._path_geo: Optional[List[Tuple[float, float]]] = None
        self._path_crs = None
        self._forced_crs_map: Dict[str, object] = {}

        self._build_ui()
        self._build_toolbar()
        self._build_statusbar()

    def _build_ui(self) -> None:
        central = QWidget(self)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal, central)
        self.splitter.setChildrenCollapsible(False)

        # Left panel
        self.list_images = QListWidget(self)
        self.list_images.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.btn_add_image = QPushButton("GeoTIFF を追加", self)
        self.btn_remove_image = QPushButton("削除")
        self.btn_load_dxf = QPushButton("DXF を読み込み")
        self.btn_save_dxf = QPushButton("DXF を保存")
        self.btn_reset_line = QPushButton("ラインをリセット")
        self.btn_select_out = QPushButton("出力フォルダを選択")
        self.btn_run = QPushButton("切り抜きを実行")

        left = QWidget(self)
        v = QVBoxLayout(left)
        v.setContentsMargins(10, 10, 10, 10)
        title = QLabel("Ortho Cutter X")
        title.setObjectName("Title")
        v.addWidget(title)
        v.addWidget(self.list_images)
        v.addWidget(self.btn_add_image)
        v.addWidget(self.btn_remove_image)
        v.addSpacing(10)
        v.addWidget(self.btn_load_dxf)
        v.addWidget(self.btn_save_dxf)
        v.addWidget(self.btn_reset_line)
        v.addSpacing(10)
        v.addWidget(self.btn_select_out)
        v.addWidget(self.btn_run)
        v.addStretch(1)

        # Canvas
        self.canvas = RasterCanvas(self)

        self.splitter.addWidget(left)
        self.splitter.addWidget(self.canvas)
        self.splitter.setSizes([300, 980])

        layout.addWidget(self.splitter)
        self.setCentralWidget(central)

        # Signals
        self.btn_add_image.clicked.connect(self._add_image)
        self.btn_remove_image.clicked.connect(self._remove_selected)
        self.btn_load_dxf.clicked.connect(self._load_dxf)
        self.btn_save_dxf.clicked.connect(self._save_dxf)
        self.btn_reset_line.clicked.connect(self._reset_line)
        self.btn_select_out.clicked.connect(self._select_output)
        self.btn_run.clicked.connect(self._run_clip)
        self.list_images.currentTextChanged.connect(self._on_image_selected)
        self.list_images.itemSelectionChanged.connect(self._on_selection_changed)
        self.canvas.pathChanged.connect(self._on_canvas_path_changed)

    def _build_toolbar(self) -> None:
        tb = QToolBar("Main", self)
        tb.setIconSize(QSize(16, 16))
        self.addToolBar(tb)

        act_open = QAction("GeoTIFF を開く", self)
        act_open.triggered.connect(self._add_image)
        tb.addAction(act_open)

        act_reset = QAction("キャンバスをリセット", self)
        act_reset.triggered.connect(self.canvas.reset_view)
        tb.addAction(act_reset)

    def _build_statusbar(self) -> None:
        sb = QStatusBar(self)
        self.setStatusBar(sb)
        self.lbl_status = QLabel("準備完了", self)
        sb.addWidget(self.lbl_status)

    # Actions
    def _add_image(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "GeoTIFF を選択", "", "GeoTIFF (*.tif *.tiff)")
        if not paths:
            return
        existing = {self.list_images.item(i).text() for i in range(self.list_images.count())}
        for p in paths:
            if p not in existing:
                self.list_images.addItem(p)
        if self.list_images.count() > 0:
            self.list_images.setCurrentRow(self.list_images.count() - 1)

    def _remove_selected(self) -> None:
        row = self.list_images.currentRow()
        if row >= 0:
            self.list_images.takeItem(row)

    def _on_image_selected(self, path: str) -> None:
        if not path:
            return
        p = Path(path)
        try:
            self.lbl_status.setText("プレビューを読み込み中...")
            # EPSG（座標系）を読み込み時に指定
            forced = self._forced_crs_map.get(str(p))
            if forced is None:
                from PySide6.QtWidgets import QInputDialog
                epsg_text, ok = QInputDialog.getText(self, "EPSG コードの指定", "この GeoTIFF の座標系 EPSG コード (例: 6677 または EPSG:6677):")
                if not ok or not epsg_text.strip():
                    return
                epsg_text = epsg_text.strip().upper()
                try:
                    if epsg_text.startswith("EPSG:"):
                        epsg_code = int(epsg_text.split(":", 1)[1])
                    else:
                        epsg_code = int(epsg_text)
                except Exception:
                    QMessageBox.warning(self, "入力エラー", "EPSG コードは数値または 'EPSG:XXXX' で入力してください。")
                    return
                from pyproj import CRS
                forced = CRS.from_epsg(epsg_code)
                self._forced_crs_map[str(p)] = forced

            raster = load_preview(p, forced_crs=forced)
            self._current_raster = raster
            self.canvas.set_raster(raster)
            # 復元（点列優先 → ポリゴン）
            restored = False
            if self._path_geo and self._path_crs:
                try:
                    pts = reproject_points(self._path_geo, self._path_crs, raster.crs)
                    self.canvas.set_path_from_geo_points(pts, raster, close=False)
                    restored = True
                except Exception:
                    pass
            if not restored and self._polygon_geo and self._polygon_crs:
                try:
                    poly_for_raster = reproject_polygon(self._polygon_geo, self._polygon_crs, raster.crs)
                    self.canvas.set_polygon_from_geo(poly_for_raster, raster)
                except Exception:
                    pass
            self.lbl_status.setText(f"読み込み完了: {p.name} | 座標系: {raster.crs.to_string()} | 縮尺: {raster.preview_scale:.3f}")
        except Exception as e:
            QMessageBox.critical(self, "エラー", f"GeoTIFF の読み込みに失敗しました:\n{e}")
            self.lbl_status.setText("GeoTIFF の読み込みエラー")

    def _on_selection_changed(self) -> None:
        items = self.list_images.selectedItems()
        if not items:
            return
        self._on_image_selected(items[-1].text())

    def _on_canvas_path_changed(self) -> None:
        if not self._current_raster:
            return
        # ライン（点列）を保存
        self._path_geo = self.canvas.get_path_geo_points(self._current_raster)
        self._path_crs = self._current_raster.crs
        # ポリゴンも成立時に保存
        poly = self.canvas.get_polygon_geo(self._current_raster)
        if poly is not None:
            self._polygon_geo = poly
            self._polygon_crs = self._current_raster.crs

    def _reset_line(self) -> None:
        self.canvas.clear_polygon()
        self._polygon_geo = None
        self._polygon_crs = None
        self._path_geo = None
        self._path_crs = None

    def _load_dxf(self) -> None:
        if not self._current_raster:
            QMessageBox.information(self, "情報", "先に GeoTIFF を読み込んでください。")
            return
        dxf_path, _ = QFileDialog.getOpenFileName(self, "DXF を選択", "", "DXF (*.dxf)")
        if not dxf_path:
            return
        try:
            poly_geo = import_polygon_dxf(Path(dxf_path))
            if not poly_geo:
                QMessageBox.warning(self, "DXF", "DXF にポリゴンが見つかりません。")
                return
            self.canvas.set_polygon_from_geo(poly_geo, self._current_raster)
            self.lbl_status.setText("DXF ポリゴンを読み込みました")
            # 状態保存
            self._polygon_geo = poly_geo
            self._polygon_crs = self._current_raster.crs
            self._path_geo = list(poly_geo.exterior.coords)
            self._path_crs = self._current_raster.crs
        except Exception as e:
            QMessageBox.critical(self, "エラー", f"DXF の読み込みに失敗しました:\n{e}")

    def _save_dxf(self) -> None:
        if not self._current_raster:
            QMessageBox.information(self, "情報", "先に GeoTIFF を読み込んでください。")
            return
        poly_geo = self.canvas.get_polygon_geo(self._current_raster)
        if poly_geo is None:
            QMessageBox.information(self, "情報", "保存するポリゴンがありません。")
            return
        dxf_path, _ = QFileDialog.getSaveFileName(self, "DXF を保存", "polygon.dxf", "DXF (*.dxf)")
        if not dxf_path:
            return
        try:
            export_polygon_dxf(Path(dxf_path), poly_geo)
            self.lbl_status.setText("DXF を保存しました")
            # 状態保存
            self._polygon_geo = poly_geo
            self._polygon_crs = self._current_raster.crs
            self._path_geo = list(poly_geo.exterior.coords)
            self._path_crs = self._current_raster.crs
        except Exception as e:
            QMessageBox.critical(self, "エラー", f"DXF の保存に失敗しました:\n{e}")

    def _select_output(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "出力フォルダを選択")
        if d:
            self._output_dir = Path(d)
            self.lbl_status.setText(f"出力先: {self._output_dir}")

    def _run_clip(self) -> None:
        if not self._current_raster:
            QMessageBox.information(self, "情報", "先に GeoTIFF を読み込んでください。")
            return
        if not self._output_dir:
            QMessageBox.information(self, "情報", "出力フォルダを選択してください。")
            return
        poly_geo = self.canvas.get_polygon_geo(self._current_raster)
        if poly_geo is None:
            QMessageBox.information(self, "情報", "ポリゴンを描画するか、DXF を読み込んでください。")
            return
        targets = [self.list_images.item(i).text() for i in range(self.list_images.count())]
        if not targets:
            QMessageBox.information(self, "情報", "GeoTIFF を追加してください。")
            return

        successes: List[Path] = []
        errors: List[str] = []
        for s in targets:
            try:
                tif = Path(s)
                # クリップは座標の数値（GeoTIFF 自体の X/Y）をそのまま使用
                # プレビューの CRS と対象の「強制 CRS」が異なる場合のみ再投影
                use_poly = poly_geo
                target_forced = self._forced_crs_map.get(str(tif))
                if target_forced is not None and self._current_raster.crs is not None:
                    if target_forced.to_wkt() != self._current_raster.crs.to_wkt():
                        use_poly = reproject_polygon(poly_geo, self._current_raster.crs, target_forced)
                out_path = clip_raster_with_polygon(tif_path=tif, polygon_geo=use_poly, out_dir=self._output_dir)
                successes.append(out_path)
            except Exception as e:
                errors.append(f"{s}: {e}")

        if successes:
            self.lbl_status.setText(f"保存しました: {successes[-1].name}")
            QMessageBox.information(self, "完了", f"{len(successes)} 件のファイルを出力しました:\n" + "\n".join(map(str, successes)))
        if errors:
            QMessageBox.warning(self, "一部失敗", "処理に失敗したファイル:\n" + "\n".join(errors))

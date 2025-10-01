from __future__ import annotations

from pathlib import Path
from typing import Optional, List

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QSplitter, QListWidget, QVBoxLayout, QPushButton,
    QFileDialog, QLabel, QToolBar, QStatusBar, QMessageBox
)

from ortho_cutter.widgets.canvas import RasterCanvas
from ortho_cutter.core.geo import RasterInfo, load_preview
from ortho_cutter.core.raster_ops import clip_raster_with_polygon
from ortho_cutter.core.dxf_io import export_polygon_dxf, import_polygon_dxf


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Ortho Cutter")
        self.resize(1280, 720)

        # Load stylesheet
        try:
            qss = Path(__file__).with_name("styles.qss").read_text(encoding="utf-8")
            self.setStyleSheet(qss)
        except Exception:
            pass

        self._current_raster: Optional[RasterInfo] = None
        self._output_dir: Optional[Path] = None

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
        self.btn_add_image = QPushButton("GeoTIFF を追加", self)
        self.btn_remove_image = QPushButton("削除")
        self.btn_load_dxf = QPushButton("DXF を読み込み")
        self.btn_save_dxf = QPushButton("DXF を保存")
        self.btn_select_out = QPushButton("出力フォルダを選択")
        self.btn_run = QPushButton("切り抜きを実行")

        left = QWidget(self)
        v = QVBoxLayout(left)
        v.setContentsMargins(10, 10, 10, 10)
        title = QLabel("Ortho Cutter")
        title.setObjectName("Title")
        v.addWidget(title)
        v.addWidget(self.list_images)
        v.addWidget(self.btn_add_image)
        v.addWidget(self.btn_remove_image)
        v.addSpacing(10)
        v.addWidget(self.btn_load_dxf)
        v.addWidget(self.btn_save_dxf)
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

        # Wire signals
        self.btn_add_image.clicked.connect(self._add_image)
        self.btn_remove_image.clicked.connect(self._remove_selected)
        self.btn_load_dxf.clicked.connect(self._load_dxf)
        self.btn_save_dxf.clicked.connect(self._save_dxf)
        self.btn_select_out.clicked.connect(self._select_output)
        self.btn_run.clicked.connect(self._run_clip)
        self.list_images.currentTextChanged.connect(self._on_image_selected)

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
        path, _ = QFileDialog.getOpenFileName(self, "GeoTIFF を選択", "", "GeoTIFF (*.tif *.tiff)")
        if not path:
            return
        self.list_images.addItem(path)
        self.list_images.setCurrentRow(self.list_images.count() - 1)

    def _remove_selected(self) -> None:
        row = self.list_images.currentRow()
        if row >= 0:
            self.list_images.takeItem(row)
            self._current_raster = None
            self.canvas.clear_all()

    def _on_image_selected(self, path: str) -> None:
        if not path:
            return
        p = Path(path)
        try:
            self.lbl_status.setText("プレビューを読み込み中...")
            raster = load_preview(p)
            self._current_raster = raster
            self.canvas.set_raster(raster)
            self.lbl_status.setText(f"読み込み完了: {p.name} | 座標系: {raster.crs.to_string()} | 縮尺: {raster.preview_scale:.3f}")
        except Exception as e:
            QMessageBox.critical(self, "エラー", f"GeoTIFF の読み込みに失敗しました:\n{e}")
            self.lbl_status.setText("GeoTIFF の読み込みエラー")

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
        try:
            out_path = clip_raster_with_polygon(
                tif_path=self._current_raster.path,
                polygon_geo=poly_geo,
                out_dir=self._output_dir,
            )
            self.lbl_status.setText(f"保存しました: {out_path.name}")
            QMessageBox.information(self, "完了", f"出力しました:\n{out_path}")
        except Exception as e:
            QMessageBox.critical(self, "エラー", f"クリップ処理に失敗しました:\n{e}")

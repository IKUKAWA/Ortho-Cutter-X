from PySide6.QtWidgets import QApplication, QSplashScreen
from PySide6.QtGui import QPixmap
from PySide6.QtCore import QTimer, Qt
import sys

from ortho_cutter.ui.main_window import MainWindow
from pathlib import Path


def main():
    app = QApplication(sys.argv)
    # Try to show splash screen for ~3 seconds
    splash = None
    splash_path = Path(__file__).with_name("Loading.png")
    if splash_path.exists():
        try:
            pix = QPixmap(str(splash_path))
            if not pix.isNull():
                # Scale to ~1/2 size with smooth transform
                w = max(1, pix.width() // 2)
                h = max(1, pix.height() // 2)
                spix = pix.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                splash = QSplashScreen(spix, Qt.WindowStaysOnTopHint)
                splash.show()
                app.processEvents()
        except Exception:
            splash = None

    w = MainWindow()
    if splash:
        def _finish():
            try:
                splash.finish(w)
            except Exception:
                pass
            w.show()
        QTimer.singleShot(3000, _finish)
        sys.exit(app.exec())
    else:
        w.show()
        sys.exit(app.exec())


if __name__ == "__main__":
    main()

"""Render Live slides in isolation with the supplied Calamares QML module."""

import argparse
import os
import shutil
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PyQt6 import QtCore as C
from PyQt6 import QtGui as G
from PyQt6 import QtQuick
from PyQt6.QtTest import QTest

ROOT = Path(__file__).resolve().parents[1]


def run(qml, destination):
    if not (qml / "calamares/slideshow/qmldir").is_file():
        raise SystemExit("Supply a path to the Calamares QML directory")
    with tempfile.TemporaryDirectory() as work:
        stage = Path(work) / "lumen"
        shutil.copytree(ROOT / "live/branding", stage)
        for source, target in (
            ("assets/lumen.png", "aurora.png"),
            ("assets/coast.png", "coast.png"),
            ("sddm/night.png", "tide.png"),
            ("assets/lumen.svg", "lumen.svg"),
        ):
            shutil.copyfile(ROOT / source, stage / target)
        app = G.QGuiApplication([])
        view = QtQuick.QQuickView()
        view.setResizeMode(QtQuick.QQuickView.ResizeMode.SizeRootObjectToView)
        view.resize(1280, 540)
        view.engine().addImportPath(str(qml.resolve()))
        view.setSource(C.QUrl.fromLocalFile(str(stage / "show.qml")))
        if view.errors():
            raise SystemExit("\n".join(err.toString() for err in view.errors()))
        view.show()
        app.processEvents()
        card = view.rootObject().findChild(QtQuick.QQuickItem, "lumen-guide")
        if not card or not card.isVisible():
            raise SystemExit("The guide was not displayed")
        for width, height in ((1280, 540), (1024, 315), (720, 228)):
            view.resize(width, height)
            for page in range(4):
                card.setProperty("page", page)
                QTest.qWait(350)
                shot = view.grabWindow()
                if card.width() < width * 0.90 or card.height() < height * 0.90:
                    raise SystemExit("Check the slideshow margins")
                if shot.isNull():
                    raise SystemExit("Cannot read the slideshow surface")
                if destination:
                    destination.mkdir(parents=True, exist_ok=True)
                    if not shot.save(str(destination / f"slide-{width}-{page}.png")):
                        raise SystemExit("Cannot save the slide")
        view.close()
        print("12 slides rendered")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qml", type=Path, default=Path("/usr/share/calamares/qml"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    run(args.qml, args.output)

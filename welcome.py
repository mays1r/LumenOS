"""A small, non-blocking introduction for the temporary Live session."""

import os
import subprocess
import sys
from pathlib import Path

from PyQt6 import QtCore as C
from PyQt6 import QtGui as G
from PyQt6 import QtWidgets as W

import engine as e
from bindings import hint
from settings import Qt, box, btn, icon, label


class Horizon(W.QWidget):
    def __init__(self):
        super().__init__()
        self.photo = G.QPixmap(str(e.ROOT / "assets/lumen.png"))
        self.small = W.QApplication.primaryScreen().geometry().height() < 715
        self.setFixedHeight(82 if self.small else 169)

    def paintEvent(self, _event):
        p = G.QPainter(self)
        p.setRenderHints(
            G.QPainter.RenderHint.Antialiasing
            | G.QPainter.RenderHint.SmoothPixmapTransform
        )
        clip = G.QPainterPath()
        clip.addRoundedRect(C.QRectF(0, 0, self.width(), self.height() + 17), 16, 16)
        p.setClipPath(clip)
        cover = self.photo.scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        p.drawPixmap(
            (self.width() - cover.width()) // 2,
            (self.height() - cover.height()) // 2,
            cover,
        )
        shade = G.QLinearGradient(0, 0, self.width(), 0)
        shade.setColorAt(0, G.QColor(9, 17, 36, 219))
        shade.setColorAt(1, G.QColor(12, 29, 50, 25))
        p.fillRect(self.rect(), shade)
        icon("logo", "#bfeaff").paint(
            p, 17 if self.small else 29, 11 if self.small else 30, 25, 25
        )
        p.setPen(G.QColor("#c6e6ff"))
        font = G.QFont("Inter")
        font.setWeight(G.QFont.Weight.DemiBold)
        font.setPixelSize(12)
        font.setLetterSpacing(G.QFont.SpacingType.AbsoluteSpacing, 2.0)
        p.setFont(font)
        p.drawText(
            52 if self.small else 65,
            28 if self.small else 47,
            "LIVE   /   CACHYOS + NIRI",
        )
        font.setPixelSize(30 if self.small else 51)
        font.setLetterSpacing(G.QFont.SpacingType.AbsoluteSpacing, -2)
        p.setFont(font)
        p.setPen(Qt.GlobalColor.white)
        p.drawText(17 if self.small else 29, 66 if self.small else 122, "LumenOS")
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.window().windowHandle().startSystemMove()


class Welcome(W.QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Знакомство с LumenOS")
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(
            min(620, W.QApplication.primaryScreen().availableGeometry().width() - 24)
        )
        root = W.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        glass, content = box(name="glass", gap=0)
        root.addWidget(glass)
        hero = Horizon()
        content.addWidget(hero)
        body, line = box(pad=15 if hero.small else 24, gap=8 if hero.small else 13)
        content.addWidget(body)
        self.head = label("Добро пожаловать", "subtitle")
        if not hero.small:
            line.addWidget(self.head)
        desc = label(
            "Ты в пробном сеансе. Здесь можно проверить Wi-Fi, звук и графику. Изменения в этом сеансе исчезнут после перезагрузки.",
            "hint",
        )
        desc.setWordWrap(True)
        line.addWidget(desc)
        shortcuts, items = box(True, "card", 13, 6)
        shortcuts.setMinimumHeight(72)
        profile = e.read()
        key_titles = [
            (hint(profile, k), title)
            for k, title in (
                ("Mod+Space", "Пуск"),
                ("Mod+A", "Управление"),
                ("Mod+N", "Нимб"),
            )
        ]
        for key, title in key_titles:
            section, labels = box(gap=4)
            labels.addWidget(label(key, "field"))
            labels.addWidget(label(title, "hint"))
            items.addWidget(section)
        if not hero.small:
            line.addWidget(shortcuts)
        else:
            line.addWidget(
                label(
                    "      ".join(key + "   " + title for key, title in key_titles),
                    "hint",
                )
            )
        links, buttons = box(True)
        for title, action in (
            ("Wi-Fi", ["wifi"]),
            ("Экраны", ["settings", "screen"]),
            ("Оформление", ["settings", "style"]),
        ):
            buttons.addWidget(
                btn(
                    title,
                    lambda args=action: subprocess.Popen(
                        [str(e.ROOT / "lumen"), *args]
                    ),
                )
            )
        line.addWidget(links)
        self.methods = W.QComboBox()
        self.methods.setAccessibleName("Способ установки")
        self.methods.addItem("С носителя    ·    без интернета", "local")
        self.methods.addItem("Из сети    ·    свежие пакеты CachyOS", "online")
        line.addWidget(self.methods)
        self.info = label(
            "",
            "hint",
        )
        self.info.setWordWrap(True)
        line.addWidget(self.info)
        self.methods.currentIndexChanged.connect(self.describe)
        self.describe()
        footer, controls = box(True)
        controls.addWidget(btn("Попробовать", self.close))
        controls.addStretch()
        self.go = btn("Установить LumenOS…", self.install, "primary")
        controls.addWidget(self.go)
        line.addWidget(footer)
        self.proc = C.QProcess(self)
        self.proc.setProcessChannelMode(
            C.QProcess.ProcessChannelMode.ForwardedErrorChannel
        )
        self.proc.readyReadStandardOutput.connect(self.read_progress)
        self.proc.finished.connect(self.finished)
        self.proc.errorOccurred.connect(self.failed)
        G.QShortcut(G.QKeySequence("Esc"), self, activated=self.close)
        self.setMinimumHeight(self.sizeHint().height())

    def describe(self):
        self.info.setText(
            "Niri, запасной сеанс Plasma, экран входа Lumen Tide и GRUB с флешки. Рекомендуется от 40 ГБ."
            if self.methods.currentData() == "local"
            else "Только Niri и выбранные программы. Нужен интернет. Загрузчик выбирается в мастере."
        )

    def ready(self, enabled):
        self.methods.setEnabled(enabled)
        self.go.setEnabled(enabled)

    def read_progress(self):
        # Only report verified byte counts from the local media verifier.
        # Other launcher output and installer diagnostics stay out of the UI.
        while self.proc.canReadLine():
            line = bytes(self.proc.readLine()).strip()
            key, _, value = line.partition(b" ")
            if (
                key != b"LUMEN-SHA512"
                or len(value) > 3
                or not value.isdigit()
                or int(value) > 100
            ):
                continue
            self.info.setText(
                "Проверка завершена. Открываю мастер установки…"
                if int(value) == 100
                else f"Проверяю файлы на носителе…   {int(value)} %"
            )

    def install(self):
        local = self.methods.currentData() == "local"
        path = "/usr/local/bin/lumen-install-" + ("local" if local else "online")
        if (
            os.getenv("LUMEN_LIVE") != "1"
            or not Path("/etc/lumen-live").exists()
            or not os.access(path, os.X_OK)
        ):
            self.info.setText(
                "Установщик доступен при загрузке с носителя LumenOS Live."
            )
            return
        prompt = W.QMessageBox(self)
        prompt.setWindowTitle("Перед установкой")
        prompt.setText("Установить с носителя?" if local else "Установить из сети?")
        prompt.setInformativeText(
            ("Система с носителя требует нового корневого раздела. " if local else "")
            + "Сохрани резервную копию важных файлов. Проверь диск и разметку в итоговом окне Calamares. Форматирование удаляет файлы на выбранных разделах."
        )
        launch = prompt.addButton("Открыть", W.QMessageBox.ButtonRole.AcceptRole)
        cancel = prompt.addButton("Отмена", W.QMessageBox.ButtonRole.RejectRole)
        prompt.setDefaultButton(cancel)
        prompt.exec()
        if prompt.clickedButton() is launch:
            self.ready(False)
            self.info.setText(
                "Проверяю файлы на носителе. Это может занять несколько минут."
                if local
                else "CachyOS готовит установщик. Загрузка ключей и пакетов может занять несколько минут."
            )
            self.proc.start(path, [])

    def failed(self, *_):
        self.info.setText("Установщик не запустился. Проверь файл ~/cachy-install.log.")
        self.ready(True)

    def finished(self, code, *_):
        self.ready(True)
        self.info.setText(
            {
                0: "Установщик закрылся.",
                65: "Изменилась структура Calamares. Диск не затронут. Для обычной установки CachyOS доступен запасной сеанс Plasma.",
                66: "В образе нет локальной копии системы. Проверь контрольную сумму ISO.",
                67: "Установщик уже запущен.",
                68: "Не удалось открыть окно Wayland. Вернись в пробный сеанс LumenOS.",
                69: "Не удалось обновить ключи или пакеты CachyOS. Проверь Wi-Fi, дату и доступность зеркал.",
                70: "Не удалось проверить носитель. Проверь SHA-256 образа и файл ~/cachy-install.log.",
                71: "В пробном сеансе обновился Calamares. Перезагрузись с флешки для установки без интернета.",
            }.get(
                code,
                "Установщик сообщил об ошибке. Проверь подключение и файл ~/cachy-install.log.",
            )
        )

    def closeEvent(self, event):
        if self.proc.state() != C.QProcess.ProcessState.NotRunning:
            event.ignore()
            self.info.setText("Сначала заверши или отмени установку в Calamares.")
        else:
            super().closeEvent(event)


def start():
    app = W.QApplication(sys.argv)
    app.setApplicationName("LumenOS")
    app.setDesktopFileName("lumen-welcome")
    app.setStyleSheet(
        (e.ROOT / "style.qss")
        .read_text()
        .replace("@ACCENT@", "#a8dcff")
        .replace("@ASSETS@", str(e.ROOT / "assets"))
    )
    window = Welcome()
    window.show()
    app.exec()

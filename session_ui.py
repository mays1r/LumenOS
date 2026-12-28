"""On-demand settings for session activities. No polling while the page is hidden."""

import os
import subprocess
from contextlib import suppress

from PyQt6 import QtCore as C
from PyQt6 import QtGui as G

import bindings
import engine as e
import session_state as session
from settings import box, btn, label, row


def note(layout, text):
    item = label(text, "hint")
    item.setWordWrap(True)
    layout.addWidget(item)
    return item


def status_card(layout, tag):
    card, content = box(False, "card", 18, 7)
    content.addWidget(label(tag, "eyebrow"))
    headline = label("", "subtitle")
    headline.setWordWrap(True)
    content.addWidget(headline)
    desc = note(content, "")
    action, buttons = box(True)
    content.addWidget(action)
    layout.addWidget(card)
    return headline, desc, buttons


def watch(host, callback):
    watcher = C.QFileSystemWatcher(host)
    with suppress(OSError):
        watcher.addPath(str(session.directory()))
    watcher.directoryChanged.connect(callback)
    host.pages.currentChanged.connect(callback)
    callback()
    return watcher


def open_page(host, page):
    host.select(host.ids[page])


class Recorder:
    def __init__(self, host, layout):
        self.host = host
        self.title, self.detail, buttons = status_card(
            layout, "ЗАПИСЬ ЭКРАНА    /    MKV"
        )
        self.area = btn("Выбрать область", lambda: self.start("region"), "primary")
        self.all = btn("Весь экран", lambda: self.start("screen"))
        self.stop = btn(
            "Остановить и сохранить", lambda: session.request_stop("record"), "primary"
        )
        for action in (self.area, self.all, self.stop):
            buttons.addWidget(action)
        buttons.addStretch()
        self.fps = host.option(
            layout,
            "Частота кадров",
            "record_fps",
            [(24, "24 кадра/с"), (30, "30 кадров/с"), (60, "60 кадров/с")],
            "Для Core i3 на каждый день подойдёт 30 кадров/с.",
        )
        self.audio = host.option(
            layout,
            "Источник звука",
            "record_audio",
            [("off", "Без звука"), ("mic", "Микрофон"), ("speaker", "Звук компьютера")],
            "При записи компьютера в файл попадут и звуки уведомлений.",
        )
        self.hw = host.switch(
            layout,
            "Кодирование на Intel",
            "record_hardware",
            "Использовать H.264 через VA-API при поддержке драйвером. Если он недоступен, попробовать процессор.",
        )
        row(
            layout,
            "Мои записи",
            btn("Открыть папку", lambda: host.safe(self.open_files)),
            "Подпапка LumenOS в каталоге видео. В Live скопируй файлы на внешний носитель до перезагрузки."
            if os.getenv("LUMEN_LIVE") == "1"
            else "Подпапка LumenOS в каталоге видео.",
        )
        note(
            layout,
            "Выбор области отменяется клавишей Esc. В правом углу появится таймер с кнопкой остановки. Блокировка завершает запись.",
        )
        self.watcher = watch(host, self.refresh)

    def open_files(self):
        from record_model import folder

        path = folder()
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not G.QDesktopServices.openUrl(C.QUrl.fromLocalFile(str(path))):
            subprocess.Popen(["thunar", str(path)])

    def start(self, mode):
        def launch():
            if session.state("record"):
                return
            if any(
                self.host.profile[k] != read()
                for k, read in self.host.controls["record"].items()
            ):
                self.host.save()
            # Closing the settings surface prevents a private settings page
            # from being accidentally present in the first frame.
            if self.host.close():
                subprocess.Popen([str(e.ROOT / "lumen"), "record", mode])

        self.host.safe(launch)

    def refresh(self, *_):
        if self.host.pages.currentIndex() != self.host.ids["record"]:
            return
        info = session.state("record")
        stage = info.get("stage")
        self.title.setText(
            {
                "select": "Выбери область мышью",
                "prepare": "Проверяем видеокодер…",
                "active": "Идёт запись",
                "save": "Сохраняем запись…",
            }.get(stage, "Что записать?")
        )
        key = bindings.hint(self.host.profile, "Mod+Shift+R")
        self.detail.setText(
            info.get("description", f"Начать или остановить запись области   ·   {key}")
        )
        for action in (self.all, self.area):
            action.setVisible(not stage)
        self.stop.setVisible(bool(stage) and stage != "save")
        for control in (self.fps, self.audio, self.hw):
            if control:
                control.setEnabled(not stage)


class Game:
    def __init__(self, host, layout):
        self.host = host
        self.title, self.desc, buttons = status_card(
            layout, "ИГРОВОЙ РЕЖИМ    /    ПИТАНИЕ"
        )
        self.button = btn("Включить", lambda: host.safe(self.toggle), "primary")
        buttons.addWidget(self.button)
        buttons.addWidget(btn("Оборудование", lambda: open_page(host, "chip")))
        buttons.addStretch()
        self.request = host.switch(
            layout,
            "Запрашивать производительность",
            "game_boost",
            "Пока режим активен, запросить профиль Performance у системной службы, если он доступен.",
        )
        self.battery = host.switch(
            layout,
            "Разрешить ускорение от батареи",
            "game_battery",
            "Может сократить время работы. По умолчанию запрос действует только с зарядкой.",
        )
        self.request.toggled.connect(self.battery.setEnabled)
        self.battery.setEnabled(self.request.isChecked())
        host.switch(
            layout,
            "Скрыть обычные уведомления",
            "game_quiet",
            "Критические сообщения остаются видимыми. Личный режим «Не беспокоить» сохраняется.",
        )
        self.key = note(layout, "")
        row(
            layout,
            "Во время игры",
            btn("Живые обои", lambda: open_page(host, "livewall")),
            "Живой фон и сбор статистики для виджетов приостанавливаются. Размытие, анимации, блокировка и защита от перегрева остаются включёнными согласно настройкам системы.",
        )
        self.watcher = watch(host, self.refresh)

    def toggle(self):
        if session.state("game"):
            session.request_stop("game")
        else:
            if any(
                self.host.profile[k] != read()
                for k, read in self.host.controls["game"].items()
            ):
                self.host.save()
            subprocess.Popen([str(e.ROOT / "lumen"), "game", "on"])

    def refresh(self, *_):
        if self.host.pages.currentIndex() != self.host.ids["game"]:
            return
        from game import NAMES

        info = session.state("game")
        self.button.setText("Выключить" if info else "Включить")
        self.title.setText("Игровой режим включён" if info else "Готов к игре")
        text = "Параметры действуют до выключения режима или выхода из сеанса."
        if info:
            text = info.get("message", "")
            status = []
            if info.get("active") in NAMES:
                status.append("Сейчас   ·   " + NAMES[info["active"]])
            status.append("Фон на паузе")
            if info.get("quiet"):
                status.append("Без уведомлений")
            text += "\n" + "    /    ".join(status)
        self.desc.setText(text)
        self.key.setText(
            "Включить или выключить    ·    "
            + bindings.hint(self.host.profile, "Mod+G")
        )

"""Session-only notification inbox for the settings window."""

import html
import json
import re
import unicodedata

from PyQt6 import QtCore as C
from PyQt6 import QtDBus as DB
from PyQt6 import QtWidgets as W

from qt_jobs import Jobs

Qt = C.Qt
ROLE = Qt.ItemDataRole.UserRole
SERVICE = "org.freedesktop.Notifications"
PATH = "/fr/emersion/Mako"
PROPS = "org.freedesktop.DBus.Properties"


def text(value, limit, markup=False):
    """Convert an application-supplied field into a short plain string."""
    if not isinstance(value, str):
        return ""
    value = value[:4096]
    if markup:
        value = html.unescape(re.sub(r"<[^<>]{1,400}>", " ", value))
    value = "".join(c for c in value if unicodedata.category(c) not in ("Cf", "Cs"))
    value = " ".join(value.split())
    return value if len(value) <= limit else value[: limit - 1] + "…"


def decode(raw):
    if raw is None:
        return None
    try:
        data = json.loads(raw)
    except (TypeError, ValueError, RecursionError):
        return None
    if not isinstance(data, list):
        return None
    result = []
    for entry in data[:100]:
        if not isinstance(entry, dict):
            continue
        number = entry.get("id")
        if type(number) is not int or not 0 < number < 2**32:
            continue
        result.append(
            (
                number,
                text(entry.get("app_name"), 50) or "Приложение",
                text(entry.get("summary"), 140) or "Уведомление",
                text(entry.get("body"), 500, True),
            )
        )
    return result


class Inbox(W.QFrame):
    """Listen to mako while open, discarding all messages when leaving."""

    def __init__(self):
        super().__init__(objectName="card")
        self.jobs = Jobs(self)
        self.connected = False
        self.active = False
        self.loading = self.dirty = False
        self.pending = False
        self.refresh = C.QTimer(self, singleShot=True, interval=150)
        self.refresh.timeout.connect(self.read)
        body = W.QVBoxLayout(self)
        body.setContentsMargins(12, 12, 12, 12)
        body.setSpacing(8)
        toolbar = W.QHBoxLayout()
        body.addLayout(toolbar)

        def button(row, caption, fn):
            item = W.QPushButton(caption)
            item.clicked.connect(lambda: fn())
            item.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(item)
            return item

        self.quiet = button(
            toolbar,
            "Не беспокоить",
            lambda: self.act(["makoctl", "mode", "-t", "do-not-disturb"]),
        )
        self.quiet.setCheckable(True)
        self.quiet.setToolTip("Скрывать всплывающие уведомления до повторного нажатия")
        toolbar.addStretch()
        button(
            toolbar,
            "Проверить",
            lambda: self.act(
                ["notify-send", "-a", "LumenOS", "LumenOS", "Уведомления работают"]
            ),
        )
        button(toolbar, "Обновить", self.read)
        self.status = W.QLabel("", objectName="hint")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        body.addWidget(self.status)
        self.items = W.QListWidget(objectName="messages")
        self.items.setAccessibleName("Уведомления этого сеанса")
        self.items.setFixedHeight(164)
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.items.setVerticalScrollMode(W.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.items.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.items.currentRowChanged.connect(self.buttons)
        self.items.itemActivated.connect(self.detail)
        body.addWidget(self.items)
        footer = W.QHBoxLayout()
        body.addLayout(footer)
        self.dismiss = button(footer, "Закрыть", self.dismiss_one)
        self.dismiss_all = button(
            footer, "Закрыть все", lambda: self.act(["makoctl", "dismiss", "-a"])
        )
        footer.addStretch()
        self.restore = button(
            footer, "Вернуть последнее", lambda: self.act(["makoctl", "restore"])
        )
        self.restore.setToolTip("Снова показать последнее закрытое уведомление")
        self.reset()

    def detail(self, item):
        description = item.data(ROLE + 1)
        if not description:
            return
        # Always render application-supplied text literally, including links.
        dialog = W.QMessageBox(self)
        dialog.setWindowTitle("Уведомление · LumenOS")
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        dialog.setText(description)
        dialog.exec()

    def reset(self):
        self.has_live = self.has_history = self.available = False
        self.items.clear()
        self.quiet.setChecked(False)
        self.status.setText("Подключение к службе уведомлений…")
        self.buttons()

    def buttons(self):
        enabled = self.active and not self.pending and self.available
        selected = self.items.currentItem()
        self.dismiss.setEnabled(enabled and bool(selected and selected.data(ROLE)))
        self.dismiss_all.setEnabled(enabled and self.has_live)
        self.restore.setEnabled(enabled and self.has_history)
        self.quiet.setEnabled(enabled)

    def dismiss_one(self):
        selected = self.items.currentItem()
        if selected and selected.data(ROLE):
            self.act(["makoctl", "dismiss", "-n", str(selected.data(ROLE))])

    def showEvent(self, event):
        super().showEvent(event)
        self.active = True
        if not self.connected:
            self.connected = DB.QDBusConnection.sessionBus().connect(
                SERVICE, PATH, PROPS, "PropertiesChanged", self.changed
            )
        self.read()

    def hideEvent(self, event):
        self.active = False
        if self.connected:
            DB.QDBusConnection.sessionBus().disconnect(
                SERVICE, PATH, PROPS, "PropertiesChanged", self.changed
            )
            self.connected = False
        self.refresh.stop()
        self.jobs.stop()
        self.loading = self.dirty = self.pending = False
        self.reset()
        super().hideEvent(event)

    @C.pyqtSlot(str, "QVariantMap", "QStringList")
    def changed(self, name, fields, invalid):
        if self.active and name == "fr.emersion.Mako":
            if self.loading or self.pending:
                self.dirty = True
            elif not self.refresh.isActive():
                self.refresh.start()

    def act(self, command):
        if self.pending or not self.active:
            return
        self.pending = True
        self.buttons()

        def finish(reply):
            self.pending = False
            self.buttons()
            if reply is None:
                self.status.setText(
                    "Действие недоступно. Обнови список и попробуй ещё раз."
                )
            else:
                self.read()

        self.jobs.run(command, finish, timeout=3000)

    def read(self):
        if not self.active:
            return
        if self.pending or self.loading:
            self.dirty = True
            return
        self.refresh.stop()
        self.loading = True
        self.dirty = False
        result = {}

        def receive(key, output):
            result[key] = output
            if len(result) < 3:
                return
            self.loading = False
            self.populate(
                decode(result["list"]), decode(result["history"]), result["mode"]
            )
            if self.dirty:
                self.refresh.start()

        for key in ("list", "history", "mode"):
            command = ["makoctl", key] + ([] if key == "mode" else ["-j"])
            self.jobs.run(command, lambda out, key=key: receive(key, out), timeout=3000)

    def populate(self, live, history, mode):
        selected = self.items.currentItem()
        old = selected.data(ROLE) if selected else None
        self.items.clear()
        if live is None or history is None or mode is None:
            self.reset()
            self.status.setText(
                "Служба уведомлений недоступна. Открой этот раздел в сеансе LumenOS."
            )
            return
        silent = "do-not-disturb" in mode.split()
        self.quiet.setChecked(silent)
        self.available = True
        self.has_live = bool(live)
        self.has_history = bool(history)
        state = "Показы приостановлены" if silent else "Показы включены"
        counts = f"Текущие · {len(live)}     История · {len(history)}"
        self.status.setText(f"{state}     {counts}")
        current = 0
        for group, records in (("Сейчас", live), ("История", history)):
            for num, app, title, body in records:
                caption = f"{group}   ·   {app}\n{title}"
                if body:
                    caption += "   —   " + body
                item = W.QListWidgetItem(caption)
                item.setData(ROLE + 1, "\n\n".join(x for x in (app, title, body) if x))
                item.setToolTip("Двойной щелчок или Enter открывает текст")
                if group == "Сейчас":
                    item.setData(ROLE, num)
                    if old == num:
                        current = self.items.count()
                self.items.addItem(item)
        if self.items.count():
            self.items.setCurrentRow(current)
        else:
            hint = W.QListWidgetItem("Здесь появятся уведомления этого сеанса")
            hint.setFlags(Qt.ItemFlag.NoItemFlags)
            self.items.addItem(hint)
        self.buttons()

"""Editor for Niri shortcuts, including mouse-only input for already grabbed chords."""

from PyQt6 import QtCore as C
from PyQt6 import QtGui as G
from PyQt6 import QtWidgets as W

import bindings as b
from settings import Qt, box, btn, label


def key_name(event):
    key = event.key()
    special = {
        "Escape": "Escape",
        "Enter": "Return",
        "Return": "Return",
        "Backspace": "BackSpace",
        "PageUp": "Page_Up",
        "PageDown": "Page_Down",
        "Backtab": "Tab",
        "Print": "Print",
        "QuoteLeft": "Grave",
    }
    for name, xkb in special.items():
        if key == getattr(Qt.Key, "Key_" + name):
            return xkb
    # On Wayland the native scan code is XKB (evdev + 8). This also handles
    # punctuation, shifted numbers and non-Latin input groups.
    code = event.nativeScanCode()
    for first, row in (
        (10, list("1234567890") + ["Minus", "Equal"]),
        (24, list("QWERTYUIOP") + ["BracketLeft", "BracketRight"]),
        (38, list("ASDFGHJKL") + ["Semicolon", "Apostrophe", "Grave"]),
        (51, ["Backslash"] + list("ZXCVBNM") + ["Comma", "Period", "Slash"]),
    ):
        if first <= code < first + len(row):
            return row[code - first]
    return next(
        (name for name in b.KEYS if key == getattr(Qt.Key, "Key_" + name, None)), ""
    )


class Capture(W.QPushButton):
    captured = C.pyqtSignal(str)

    def event(self, event):
        if event.type() == C.QEvent.Type.ShortcutOverride:
            event.accept()
            return True
        if event.type() == C.QEvent.Type.KeyPress:
            key = key_name(event)
            if key and not event.isAutoRepeat():
                mods = event.modifiers()
                chord = [
                    name
                    for name, bit in (
                        ("Mod", Qt.KeyboardModifier.MetaModifier),
                        ("Ctrl", Qt.KeyboardModifier.ControlModifier),
                        ("Alt", Qt.KeyboardModifier.AltModifier),
                        ("Shift", Qt.KeyboardModifier.ShiftModifier),
                    )
                    if mods & bit
                ]
                self.captured.emit("+".join(chord + [key]))
            return True
        return super().event(event)


class Change(W.QDialog):
    def __init__(self, owner, stock, changes):
        super().__init__(owner)
        self.stock, self.changes = stock, changes
        self.setWindowTitle("Новое сочетание")
        self.setMinimumWidth(402)
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(13)
        layout.addWidget(label(b.actions()[stock], "subtitle"))
        layout.addWidget(label("По умолчанию    " + b.display(stock), "hint"))
        self.capture = Capture("Нажми клавиши", objectName="capture")
        self.capture.setAutoDefault(False)
        self.capture.captured.connect(self.set_chord)
        layout.addWidget(self.capture)
        hint = label(
            "Введи сочетание сверху или собери мышкой ниже. Уже занятые клавиши может перехватить Niri.",
            "hint",
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)
        bar, line = box(True, "card", 8, 4)
        self.mods = {}
        for name in b.MODIFIERS:
            button = W.QPushButton(b.DISPLAY.get(name, name))
            button.setCheckable(True)
            button.toggled.connect(self.check)
            self.mods[name] = button
            line.addWidget(button)
        self.key = W.QComboBox()
        for key in b.KEYS:
            self.key.addItem(b.display(key), key)
        self.key.setMaxVisibleItems(10)
        self.key.currentIndexChanged.connect(self.check)
        line.addWidget(self.key)
        layout.addWidget(bar)
        self.note = label("", "hint")
        self.note.setMinimumHeight(38)
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        panel, actions = box(True, gap=6)
        self.ok = btn("Назначить", self.accept, "primary")
        for action in (
            btn("Сброс", lambda: self.set_chord(stock)),
            btn("Отключить", self.disable),
            btn("Отмена", self.reject),
            self.ok,
        ):
            action.setAutoDefault(False)
            actions.addWidget(action)
        layout.addWidget(panel)
        self.set_chord(changes.get(stock) or stock)
        self.capture.setFocus()

    def set_chord(self, chord):
        *mods, key = chord.split("+")
        for name, button in self.mods.items():
            button.setChecked(name in mods)
        self.key.setCurrentIndex(self.key.findData(key))
        self.check()

    def disable(self):
        self.result_map = b.assign(self.changes, self.stock, "")[0]
        self.accept()

    def check(self):
        mods = [name for name, button in self.mods.items() if button.isChecked()]
        chord = "+".join(mods + [self.key.currentData()])
        self.capture.setText(b.display(chord))
        self.ok.setText("Назначить")
        try:
            self.result_map, other = b.assign(self.changes, self.stock, chord)
        except ValueError as err:
            self.note.setText(str(err))
            self.ok.setEnabled(False)
            return
        self.ok.setEnabled(True)
        if other:
            self.note.setText(
                f"Занято. «{b.actions()[other]}» получит прежнее сочетание или отключится, если оно пустое."
            )
            self.ok.setText("Обменять")
        else:
            self.note.setText(
                "Сочетание свободно. Нажми «Применить» на странице, чтобы сохранить изменения."
            )


class Editor:
    def __init__(self, host, layout):
        self.host = host
        self.changes = dict(host.profile["keybindings"])
        toolbar, line = box(True)
        self.query = W.QLineEdit()
        self.query.setPlaceholderText("Найти действие или сочетание")
        self.query.setClearButtonEnabled(True)
        self.only = W.QCheckBox("Мои")
        line.addWidget(self.query, 1)
        line.addWidget(self.only)
        line.addWidget(btn("Сбросить всё", self.reset))
        layout.addWidget(toolbar)
        self.table = W.QTreeWidget()
        self.table.setColumnCount(2)
        self.table.setHeaderLabels(["Действие", "Сочетание"])
        self.table.setRootIsDecorated(False)
        self.table.setIndentation(0)
        self.table.setUniformRowHeights(True)
        self.table.setObjectName("hotkeys")
        self.table.header().setStretchLastSection(False)
        self.table.header().setSectionResizeMode(0, W.QHeaderView.ResizeMode.Stretch)
        self.table.header().setSectionResizeMode(
            1, W.QHeaderView.ResizeMode.ResizeToContents
        )
        self.table.setFixedHeight(min(396, max(190, host.height() - 260)))
        self.items = {}
        for stock, name in b.actions().items():
            item = W.QTreeWidgetItem(self.table, [name, ""])
            item.setData(0, Qt.ItemDataRole.UserRole, stock)
            item.setToolTip(0, name)
            if stock in b.PROTECTED:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                item.setToolTip(1, "Для доступа к настройкам и возврата управления")
            self.items[stock] = item
        self.table.itemClicked.connect(self.edit)
        shortcut = G.QShortcut(G.QKeySequence("Return"), self.table)
        shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
        shortcut.activated.connect(lambda: self.edit(self.table.currentItem()))
        layout.addWidget(self.table)
        self.summary = label("", "hint")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.query.textChanged.connect(self.refresh)
        self.only.toggled.connect(self.refresh)
        self.refresh()
        host.register(keybindings=lambda: dict(self.changes))

    def refresh(self):
        q = self.query.text().casefold().replace(" ", "")
        count = 0
        for stock, item in self.items.items():
            key = b.display(self.changes.get(stock, stock))
            item.setText(1, key)
            changed = stock in self.changes
            item.setForeground(
                1, G.QColor(self.host.profile["accent"] if changed else "#d3e8ff")
            )
            if stock not in b.PROTECTED:
                item.setToolTip(1, "Изначально    " + b.display(stock))
            text = (
                (item.text(0) + key + stock + b.display(stock))
                .casefold()
                .replace(" ", "")
            )
            show = q in text and (not self.only.isChecked() or changed)
            item.setHidden(not show)
            count += int(show)
        self.summary.setText(
            f"Найдено {count}   ·   Изменено {len(self.changes)}    /    Выбери строку для настройки. Win + I и Win + Esc защищены."
        )

    def edit(self, item, *_):
        if not item:
            return
        stock = item.data(0, Qt.ItemDataRole.UserRole)
        if stock in b.PROTECTED:
            return
        dialog = Change(self.host, stock, self.changes)
        if dialog.exec():
            self.changes = dialog.result_map
            self.refresh()
            self.host.message.setText("Для сохранения нажми «Применить»")
        dialog.deleteLater()

    def reset(self):
        self.changes.clear()
        self.only.setChecked(False)
        self.refresh()
        self.host.message.setText("Нажми «Применить», чтобы вернуть все сочетания")

"""A native task monitor. It subscribes to Niri while its window is open."""

import html
import json
import sys
from collections import deque

from PyQt6 import QtCore as C
from PyQt6 import QtGui as G
from PyQt6 import QtWidgets as W

import activity_model as model
import engine as e
from qt_jobs import Jobs
from settings import Qt, box, btn, icon, label


class Graph(W.QWidget):
    def __init__(self, title, color, compact):
        super().__init__()
        self.setMinimumHeight(76 if compact else 116)
        self.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed)
        self.values = deque(maxlen=31)
        self.title = title
        self.color = G.QColor(color)
        self.value = "—"
        self.compact = compact

    def record(self, value):
        self.value = model.percent(value)
        self.setAccessibleName(f"{self.title}  {self.value}")
        if value is not None:
            self.values.append(value)
        self.update()

    def paintEvent(self, _event):
        p = G.QPainter(self)
        p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()
        card = G.QPainterPath()
        card.addRoundedRect(C.QRectF(0, 0, width, height), 14, 14)
        p.fillPath(card, G.QColor(176, 204, 255, 19))
        p.setClipPath(card)
        p.setPen(G.QColor("#c9d8ed"))
        font = G.QFont("Inter")
        font.setPixelSize(12 if self.compact else 14)
        p.setFont(font)
        p.drawText(14, 19 if self.compact else 25, self.title)
        font.setPixelSize(19 if self.compact else 26)
        font.setWeight(G.QFont.Weight.DemiBold)
        p.setFont(font)
        p.setPen(self.color)
        p.drawText(14, 43 if self.compact else 57, self.value)
        if self.values:
            top = 50 if self.compact else 68
            graph = G.QPainterPath()
            points = list(self.values)
            # Do not invent a history before the first sample.
            for i, value in enumerate(points):
                x = width - (len(points) - i - 1) * width / (self.values.maxlen - 1)
                y = height - 5 - (height - 5 - top) * value
                if not i:
                    graph.moveTo(x, y)
                    start = x
                else:
                    graph.lineTo(x, y)
            fill = G.QPainterPath(graph)
            fill.lineTo(width, height)
            fill.lineTo(start, height)
            gradient = G.QLinearGradient(0, top, 0, height)
            tint = G.QColor(self.color)
            tint.setAlpha(90)
            gradient.setColorAt(0, tint)
            tint.setAlpha(20)
            gradient.setColorAt(1, tint)
            p.fillPath(fill, gradient)
            p.setPen(G.QPen(self.color, 2))
            p.drawPath(graph)
            p.setBrush(self.color)
            p.drawEllipse(C.QPointF(width - 3, y), 2.6, 2.6)
        p.end()


class Tasks(C.QAbstractTableModel):
    headers = ("Название", "Процессор", "Память", "PID")

    def __init__(self, parent):
        super().__init__(parent)
        self.rows = []

    def rowCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self.rows)

    def columnCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self.headers)

    def headerData(self, index, orientation, role):
        if (
            orientation == Qt.Orientation.Horizontal
            and role == Qt.ItemDataRole.DisplayRole
        ):
            return self.headers[index]
        return None

    def data(self, index, role):
        if not index.isValid():
            return None
        col = index.column()
        entry = self.rows[index.row()]
        value = entry[col]
        if role == Qt.ItemDataRole.DisplayRole:
            if col == 1:
                return model.percent(value)
            if col == 2:
                return model.size(value)
            return str(value) if value is not None else "—"
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return Qt.AlignmentFlag.AlignVCenter | (
                Qt.AlignmentFlag.AlignRight if col else Qt.AlignmentFlag.AlignLeft
            )
        if (
            role == Qt.ItemDataRole.ForegroundRole
            and col == 1
            and value
            and value > 0.4
        ):
            return G.QColor("#ffd094")
        if role == Qt.ItemDataRole.ToolTipRole:
            # Force plain text even for titles which contain HTML.
            return "<qt>" + html.escape(entry[0]) + "</qt>"
        return None


class Activity(W.QWidget):
    def __init__(self, profile):
        super().__init__()
        self.setWindowTitle("Диспетчер задач · LumenOS")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.jobs = Jobs(self)
        self.windows = {}
        self.sample = model.Sample()
        self.closed = False
        self.order = (0, False)
        self.live = False
        screen = W.QApplication.primaryScreen().availableGeometry()
        compact = screen.height() < 650 or screen.width() < 750
        self.resize(min(905, screen.width() - 52), min(636, screen.height() - 108))
        root = W.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        frame, body = box(
            name="glass", pad=15 if compact else 23, gap=9 if compact else 15
        )
        root.addWidget(frame)
        heading, line = box(True)
        line.addWidget(label("Диспетчер задач", "subtitle" if compact else "title"), 1)
        self.toggle = btn("Пауза", self.pause)
        self.toggle.setCheckable(True)
        self.toggle.setToolTip("Приостановить замеры процессора, памяти и диска")
        line.addWidget(self.toggle)
        close = btn("", self.close, "close")
        close.setIcon(icon("close"))
        close.setAccessibleName("Закрыть диспетчер задач")
        line.addWidget(close)
        body.addWidget(heading)

        self.graphs = []
        metrics, graphs = box(True)
        for title, color in (
            ("Процессор", profile["accent"]),
            ("Память", "#8aebd1"),
            ("Системный диск", "#cbbaff"),
        ):
            item = Graph(title, color, compact)
            self.graphs.append(item)
            graphs.addWidget(item, 1)
        body.addWidget(metrics)
        tools, actions = box(True)
        self.mode = W.QButtonGroup(self)
        for i, text in enumerate(("Приложения", "Процессы")):
            tab = btn(text, self.change_mode, "switch")
            self.mode.addButton(tab, i)
            tab.setCheckable(True)
            tab.setChecked(i == 0)
            actions.addWidget(tab)
        actions.addStretch()
        self.search = W.QLineEdit()
        self.search.setPlaceholderText("Название или PID    Ctrl + F")
        self.search.setMinimumWidth(160)
        self.search.setClearButtonEnabled(True)
        actions.addWidget(self.search, 1)
        body.addWidget(tools)

        self.table = W.QTableView()
        self.model = Tasks(self)
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(
            W.QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.table.setSelectionMode(W.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(False)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setAccessibleName("Приложения и процессы")
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(34 if compact else 40)
        self.header = self.table.horizontalHeader()
        self.header.setSectionResizeMode(0, W.QHeaderView.ResizeMode.Stretch)
        self.header.setSectionsClickable(True)
        self.header.setHighlightSections(False)
        self.header.setSortIndicatorShown(True)
        self.header.setSortIndicator(0, Qt.SortOrder.AscendingOrder)
        for i, width in enumerate((122, 106, 84), 1):
            self.table.setColumnWidth(i, width if not compact else width - 8)
        body.addWidget(self.table, 1)

        footer, actions = box(True)
        self.status = label("", "hint")
        self.status.setWordWrap(True)
        actions.addWidget(self.status, 1)
        self.request_close = btn("Закрыть окно", self.confirm_close)
        self.go = btn("Перейти", self.focus_window, "primary")
        actions.addWidget(self.request_close)
        actions.addWidget(self.go)
        body.addWidget(footer)

        self.search.textChanged.connect(self.render)
        self.table.selectionModel().selectionChanged.connect(self.buttons)
        self.table.selectionModel().currentChanged.connect(self.buttons)
        self.table.doubleClicked.connect(self.focus_window)
        self.header.sectionClicked.connect(self.sort_by)
        G.QShortcut(G.QKeySequence("Ctrl+F"), self, activated=self.search.setFocus)
        G.QShortcut(G.QKeySequence("Esc"), self, activated=self.escape)
        G.QShortcut(G.QKeySequence("Return"), self, activated=self.focus_window)
        self.timer = C.QTimer(self, interval=2500 if profile["intel"] else 2000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()
        self.stream = C.QProcess(self)
        self.stream.setStandardErrorFile(C.QProcess.nullDevice())
        self.stream.readyReadStandardOutput.connect(self.events)
        self.stream.finished.connect(self.disconnected)
        self.stream.errorOccurred.connect(self.disconnected)
        self.stream.start("niri", ["msg", "-j", "event-stream"])

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() < 66:
            self.windowHandle().startSystemMove()

    def escape(self):
        if self.search.text():
            self.search.clear()
        else:
            self.close()

    def pause(self):
        if self.toggle.isChecked():
            self.timer.stop()
            self.toggle.setText("Продолжить")
        else:
            self.toggle.setText("Пауза")
            self.refresh()
            self.timer.start()

    def disconnected(self, *_):
        if not self.closed:
            self.live = False
            self.windows.clear()
            self.render()

    def events(self):
        changed = False
        while self.stream.canReadLine():
            try:
                msg = json.loads(bytes(self.stream.readLine()))
            except ValueError:
                continue
            changed = model.update(self.windows, msg) or changed
        if changed:
            self.live = True
            self.render()

    def change_mode(self):
        self.order = (2, True) if self.mode.checkedId() else (0, False)
        self.render()

    def sort_by(self, column):
        self.order = (
            column,
            not self.order[1] if column == self.order[0] else column in (1, 2),
        )
        self.render()

    def refresh(self):
        self.sample.update()
        for g, value in zip(
            self.graphs,
            (self.sample.cpu, self.sample.memory, self.sample.disk),
            strict=True,
        ):
            g.record(value)
        self.render()

    def current_key(self):
        current = self.table.currentIndex()
        return (
            self.model.rows[current.row()][4]
            if current.isValid() and current.row() < len(self.model.rows)
            else None
        )

    def buttons(self):
        enabled = not self.mode.checkedId() and self.current_key() in self.windows
        self.go.setEnabled(enabled)
        self.request_close.setEnabled(enabled)

    def render(self):
        tasks = self.sample.tasks
        old = self.current_key()
        processes = self.mode.checkedId() == 1
        query = self.search.text().strip().casefold()
        rows = []
        for item in tasks.values() if processes else self.windows.values():
            name = item.name if processes else item.title
            app = "" if processes else item.app
            if query not in f"{name} {app} {item.pid or ''}".casefold():
                continue
            task = tasks.get(item.pid)
            rows.append(
                (
                    name,
                    self.sample.shares.get(item.pid),
                    task.memory if task else None,
                    item.pid,
                    (item.pid, item.started) if processes else item.id,
                )
            )
        column, descending = self.order
        self.header.setSortIndicator(
            column,
            Qt.SortOrder.DescendingOrder if descending else Qt.SortOrder.AscendingOrder,
        )
        if not column:
            rows.sort(key=lambda x: x[0].casefold(), reverse=descending)
        else:
            rows.sort(
                key=lambda x: (
                    x[column]
                    if x[column] is not None
                    else (-1 if descending else float("inf"))
                ),
                reverse=descending,
            )
        scroll = self.table.verticalScrollBar().value()
        self.model.beginResetModel()
        self.model.rows = rows
        self.model.endResetModel()
        for index, row in enumerate(rows):
            if row[4] == old:
                self.table.selectRow(index)
                break
        self.table.verticalScrollBar().setValue(scroll)
        for button in self.go, self.request_close:
            button.setVisible(not processes)
        self.buttons()
        if processes:
            message = f"Мои процессы  ·  {len(rows)}     Память указана по RSS."
        elif not self.live:
            message = "Ожидаю список окон от Niri"
        elif rows:
            message = f"Окна  ·  {len(rows)}     Нагрузка указана для PID окна."
        else:
            message = "Ничего не найдено" if query else "Других открытых окон нет"
        self.status.setText(message)

    def focus_window(self):
        window = self.windows.get(self.current_key())
        if self.go.isEnabled() and window:
            self.send(window, "focus-window")

    def confirm_close(self):
        if not self.request_close.isEnabled():
            return
        selected = self.windows.get(self.current_key())
        if not selected:
            return
        popup = W.QMessageBox(self)
        popup.setWindowTitle("Закрыть окно")
        popup.setTextFormat(Qt.TextFormat.PlainText)
        popup.setText(f"Закрыть «{selected.title[:120]}»?")
        popup.setInformativeText(
            "Приложение получит обычный запрос на закрытие. Сохрани изменения."
        )
        accept = popup.addButton("Закрыть окно", W.QMessageBox.ButtonRole.AcceptRole)
        popup.setDefaultButton(
            popup.addButton("Отмена", W.QMessageBox.ButtonRole.RejectRole)
        )
        popup.exec()
        if popup.clickedButton() is accept and selected == self.windows.get(
            selected.id
        ):
            self.send(selected, "close-window")

    def send(self, window, action):
        def done(reply):
            if self.closed:
                return
            if reply is None:
                self.status.setText("Не удалось обратиться к окну")
            elif action == "focus-window":
                self.close()

        self.jobs.run(model.command(window, action), done)

    def closeEvent(self, event):
        self.closed = True
        self.timer.stop()
        self.jobs.stop()
        self.stream.terminate()
        if not self.stream.waitForFinished(200):
            self.stream.kill()
            self.stream.waitForFinished(200)
        super().closeEvent(event)


def start():
    app = W.QApplication(sys.argv[:1])
    app.setDesktopFileName("lumen-monitor")
    app.setApplicationName("lumen-monitor")
    profile = e.read()
    extra = """
    QTableView {border-radius:11px; padding:5px 10px; border:1px solid #344358;
                background:rgba(12,20,37,140); alternate-background-color:rgba(119,159,211,10);}
    QTableView::item {padding:0px 7px;}
    QTableView::item:selected {background:#334a65; color:#ffffff; border-radius:5px;}
    QHeaderView {background:transparent;}
    QHeaderView::section {background:#182338; color:#b6cde9; padding:8px 6px; border:0; font-weight:500;}
    QPushButton#switch:checked {background:@ACCENT@;color:#0e1c31;border:0;}
    QPushButton#primary:disabled {color:#8399b2;background:#233349;}
    """
    app.setStyleSheet(
        ((e.ROOT / "style.qss").read_text() + extra)
        .replace("@ACCENT@", profile["accent"])
        .replace("@ASSETS@", str(e.ROOT / "assets"))
    )
    window = Activity(profile)
    window.show()
    app.exec()

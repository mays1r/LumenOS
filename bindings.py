"""Map stable stock shortcuts to other safe XKB chords. Commands stay in desktop.kdl."""

import re
from functools import lru_cache
from pathlib import Path
from string import ascii_uppercase, digits

MODIFIERS = ("Mod", "Ctrl", "Alt", "Shift")
PROTECTED = {"Mod+I", "Mod+Escape"}
SPECIAL = {
    "Space": "Пробел",
    "Return": "Enter",
    "Tab": "Tab",
    "Escape": "Esc",
    "BackSpace": "Backspace",
    "Delete": "Del",
    "Insert": "Ins",
    "Page_Up": "PgUp",
    "Page_Down": "PgDn",
    "Home": "Home",
    "End": "End",
    "Left": "←",
    "Right": "→",
    "Up": "↑",
    "Down": "↓",
    "Print": "PrtSc",
    "Minus": "−",
    "Equal": "=",
    "Comma": ",",
    "Period": ".",
    "Slash": "/",
    "BracketLeft": "[",
    "BracketRight": "]",
    "Semicolon": ";",
    "Apostrophe": "'",
    "Grave": "\x60",
    "Backslash": "\\",
}
KEYS = (*ascii_uppercase, *digits, *SPECIAL, *(f"F{i}" for i in range(1, 13)))
DISPLAY = {**SPECIAL, "Mod": "Win"}
STOCK = Path(__file__).with_name("desktop.kdl")
NAMES = {
    "show-hotkey-overlay": "Подсказка Niri",
    "toggle-keyboard-shortcuts-inhibit": "Разрешить или запретить захват клавиш",
    "quit": "Выйти из сеанса",
    "power-off-monitors": "Выключить экраны",
    "fullscreen-window": "Полноэкранный режим",
    "maximize-column": "Колонка во всю ширину",
    "maximize-window-to-edges": "Развернуть до краёв",
    "toggle-window-floating": "Плавающее окно",
    "switch-focus-between-floating-and-tiling": "Перейти между окнами и плитками",
    "toggle-column-tabbed-display": "Вкладки колонки",
    "expand-column-to-available-width": "Занять свободное место",
    "consume-window-into-column": "Вложить окно в колонку",
    "expel-window-from-column": "Вывести окно из колонки",
    "consume-or-expel-window-left": "Присоединить или отделить слева",
    "consume-or-expel-window-right": "Присоединить или отделить справа",
    "switch-preset-column-width": "Следующая ширина колонки",
    "switch-preset-column-width-back": "Предыдущая ширина колонки",
    "switch-preset-window-height": "Сменить высоту окна",
    "reset-window-height": "Сбросить высоту окна",
    "center-column": "Центрировать колонку",
    "center-visible-columns": "Центрировать все колонки",
    'set-column-width "-10%"': "Сузить колонку",
    'set-column-width "+10%"': "Расширить колонку",
    'set-window-height "-10%"': "Уменьшить высоту",
    'set-window-height "+10%"': "Увеличить высоту",
    "focus-column-first": "Первая колонка",
    "focus-column-last": "Последняя колонка",
    "move-column-to-first": "Переместить в начало",
    "move-column-to-last": "Переместить в конец",
    "screenshot": "Снимок области",
    "screenshot-screen": "Снимок экрана",
    "screenshot-window": "Снимок окна",
}
for suffix, arrow in zip(("left", "right", "up", "down"), "←→↑↓"):
    for base, title in (
        ("focus-column", "К колонке"),
        ("move-column", "Переместить колонку"),
        ("focus-window", "К окну"),
        ("move-window", "Переместить окно"),
        ("focus-workspace", "К рабочему столу"),
        ("focus-monitor", "К экрану"),
        ("move-column-to-monitor", "Перенести на экран"),
    ):
        NAMES[f"{base}-{suffix}"] = f"{title}  {arrow}"


@lru_cache(maxsize=1)
def actions():
    items = {}
    for line in STOCK.read_text().split("binds {\n", 1)[1].splitlines():
        if not line.startswith("    ") or " { " not in line:
            continue
        chord, rest = line.strip().split(" ", 1)
        if "Wheel" in chord or chord.startswith("XF86"):
            continue
        match = re.search(r'hotkey-overlay-title="([^"]+)"', rest)
        command = rest.split("{ ", 1)[1].split(";", 1)[0]
        if match:
            title = match[1]
        elif command.startswith("focus-workspace "):
            title = "Рабочий стол " + command.split()[-1]
        elif command.startswith("move-column-to-workspace "):
            title = "Перенести на стол " + command.split()[-1]
        else:
            title = NAMES[command]
        items[chord] = title
    for i in range(1, 10):
        items[f"Mod+Alt+{i}"] = f"Приложение {i} на панели"
    return items


def display(chord):
    if not chord:
        return "Отключено"
    return " + ".join(DISPLAY.get(part, part) for part in chord.split("+"))


def hint(profile, stock):
    return display(profile.get("keybindings", {}).get(stock, stock))


def canonical(value):
    if not isinstance(value, str) or len(value) > 42:
        raise ValueError("Неверное сочетание")
    if not value:
        return ""
    *mods, key = value.split("+")
    if (
        key not in KEYS
        or len(set(mods)) != len(mods)
        or not set(mods) <= set(MODIFIERS)
    ):
        raise ValueError("Выбери клавишу из списка")
    if not set(mods) & {"Mod", "Ctrl", "Alt"} and key != "Print":
        raise ValueError("Добавь Win, Ctrl или Alt")
    if "Ctrl" in mods and "Alt" in mods and re.fullmatch("F[0-9]+", key):
        raise ValueError("Сочетание зарезервировано для системной консоли")
    return "+".join([mod for mod in MODIFIERS if mod in mods] + [key])


def validate(changes):
    all_keys = actions()
    if (
        not isinstance(changes, dict)
        or not changes.keys() <= all_keys.keys() - PROTECTED
    ):
        raise ValueError("Проверь список действий и защищённые клавиши")
    result = {}
    used = {}
    for stock, name in all_keys.items():
        chord = canonical(changes.get(stock, stock))
        if chord and chord in used:
            raise ValueError(f"{display(chord)} уже занято действием «{used[chord]}»")
        used[chord] = name
        if chord != stock:
            result[stock] = chord
    return result


def assign(changes, stock, value):
    """Return proposed permutation and owner, so a swap never silently loses a shortcut."""
    chord = canonical(value)
    old = changes.get(stock, stock)
    other = next(
        (
            key
            for key in actions()
            if chord and key != stock and changes.get(key, key) == chord
        ),
        None,
    )
    if other in PROTECTED or stock in PROTECTED:
        raise ValueError("Win + I и Win + Esc оставлены для восстановления управления")
    pending = changes | {stock: chord}
    if other:
        pending[other] = old
    return validate(pending), other


def render(content, changes):
    if not changes:
        return content
    head, body = content.split("binds {\n", 1)
    result = []
    for line in body.splitlines(keepends=True):
        stock = line.strip().partition(" ")[0]
        if stock not in changes:
            result.append(line)
        elif changes[stock]:
            result.append(line.replace(stock, changes[stock], 1))
    return head + "binds {\n" + "".join(result)

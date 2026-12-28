"""Session-only game mode. Leave governors, thermals and graphics effects alone."""

import subprocess as sp
import sys
from contextlib import suppress
from pathlib import Path

import engine as e
import session_state as session

POWER = "org.freedesktop.UPower.PowerProfiles"
BATTERY = "org.freedesktop.UPower"
INTERFACES = {
    POWER: "/org/freedesktop/UPower/PowerProfiles",
    BATTERY: "/org/freedesktop/UPower",
}
NAMES = {
    "performance": "Производительность",
    "balanced": "Баланс",
    "power-saver": "Экономия",
}


def plugged_out(root=Path("/sys/class/power_supply")):
    """Fallback for sessions with no UPower."""
    for source in root.glob("*"):
        with suppress(OSError, ValueError):
            if (source / "type").read_text().strip() == "Battery" and (
                source / "status"
            ).read_text().strip() in ("Discharging", "Unknown"):
                return True
    return False


def should_boost(profile, on_battery):
    return profile["game_boost"] and (not on_battery or profile["game_battery"])


def quiet(enabled):
    try:
        return (
            sp.run(
                ["makoctl", "mode", "-a" if enabled else "-r", "lumen-game"],
                timeout=2,
                capture_output=True,
                check=False,
            ).returncode
            == 0
        )
    except (OSError, sp.SubprocessError):
        return False


def property_value(proxy, name, fallback):
    value = proxy.get_cached_property(name) if proxy else None
    return value.unpack() if value is not None else fallback


class Lease:
    """Use PPD's hold API. Never set ActiveProfile, even if acquiring a hold fails."""

    def __init__(self, proxy):
        self.proxy = proxy
        self.cookie = None
        self.cancelled = False

    def update(self, wanted):
        from gi.repository import GLib

        active = property_value(self.proxy, "ActiveProfile", "")
        if not wanted:
            self.release()
            self.cancelled = False
            return "Профиль питания не запрашивается"
        if self.cancelled:
            return "Ручной выбор питания сохранён"
        profiles = property_value(self.proxy, "Profiles", [])
        if not any(item.get("Profile") == "performance" for item in profiles):
            return "Системный профиль производительности недоступен"
        if self.cookie is None:
            try:
                self.cookie = self.proxy.HoldProfile(
                    "(sss)", "performance", "Игровой режим LumenOS", "lumen-settings"
                )
            except GLib.Error:
                return "Система отклонила запрос производительности"
        if property_value(self.proxy, "PerformanceDegraded", ""):
            return "Система временно ограничила мощность"
        if active and active != "performance":
            return (
                "Запрошена производительность. Сейчас действует «"
                + NAMES.get(active, active)
                + "»"
            )
        return "Профиль производительности запрошен"

    def release(self):
        if self.cookie is not None:
            from gi.repository import GLib

            cookie, self.cookie = self.cookie, None
            with suppress(GLib.Error):
                self.proxy.ReleaseProfile("(u)", cookie)

    def changed(self, signal, data):
        if (
            signal == "ProfileReleased"
            and self.cookie is not None
            and data[0] == self.cookie
        ):
            self.cookie = None
            self.cancelled = True


class Game:
    def __init__(self, slot):
        from gi.repository import Gio, GLib

        self.slot = slot
        self.loop = GLib.MainLoop()
        self.quiet = False
        self.last = None
        self.queued = False
        self.profile = e.read()
        self.leader = None
        self.power = None
        self.battery = None
        for name in (POWER, BATTERY):
            try:
                proxy = Gio.DBusProxy.new_for_bus_sync(
                    Gio.BusType.SYSTEM,
                    Gio.DBusProxyFlags.NONE,
                    None,
                    name,
                    INTERFACES[name],
                    name,
                    None,
                )
            except GLib.Error:
                continue
            proxy.set_default_timeout(2000)
            if name == POWER:
                self.power = proxy
                self.leader = proxy.get_name_owner()
                proxy.connect("g-signal", self.signal)
            else:
                self.battery = proxy
            proxy.connect("g-properties-changed", self.schedule)
            proxy.connect("notify::g-name-owner", self.schedule)
        self.lease = Lease(self.power)
        self.watch = Gio.File.new_for_path(str(e.HOME)).monitor_directory(
            Gio.FileMonitorFlags.WATCH_MOVES, None
        )
        self.watch.connect("changed", self.changed)
        self.slot.watch(self.loop.quit)

    def changed(self, _monitor, file, other, _kind):
        if (other or file).get_basename() == "profile.json":
            self.profile = e.read()
            self.schedule()

    def signal(self, _proxy, _sender, name, data):
        if name == "ProfileReleased":
            self.lease.changed(name, data.unpack())
            self.schedule()

    def schedule(self, *_):
        from gi.repository import GLib

        if not self.queued:
            self.queued = True
            GLib.timeout_add(100, self.refresh)

    def refresh(self):
        self.queued = False
        if self.power and self.leader != self.power.get_name_owner():
            self.leader = self.power.get_name_owner()
            self.lease = Lease(self.power)
        p = self.profile
        battery = property_value(self.battery, "OnBattery", None)
        if battery is None:
            battery = plugged_out()
        text = self.lease.update(should_boost(p, battery))
        if battery and not p["game_battery"] and p["game_boost"]:
            text = "Питание от батареи. Подключи зарядку для ускорения."
        if p["game_quiet"] != self.quiet and quiet(p["game_quiet"]):
            self.quiet = p["game_quiet"]
        info = {
            "quiet": self.quiet,
            "on_battery": battery,
            "hold": self.lease.cookie is not None,
            "active": property_value(self.power, "ActiveProfile", ""),
            "message": text,
        }
        if info != self.last:
            self.slot.publish(**info)
            self.last = info
        return False

    def run(self):
        try:
            self.refresh()
            session.notify("Игровой режим включён", self.last["message"])
            self.loop.run()
        finally:
            self.watch.cancel()
            self.lease.release()
            if self.quiet:
                quiet(False)
            session.notify(
                "Игровой режим выключен", "Фоновые виджеты и живые обои снова доступны"
            )


def main(mode):
    if mode not in ("toggle", "on", "off"):
        raise ValueError("Неизвестный игровой режим")
    if mode == "off":
        if not session.request_stop("game"):
            quiet(False)
        return
    with session.Slot("game") as slot:
        if slot.owner:
            Game(slot).run()
        elif mode == "toggle":
            session.request_stop("game")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "toggle")

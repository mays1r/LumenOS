"""Run the real game controller against an isolated D-Bus power service."""

import json
import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

from gi.repository import Gio, GLib

PP = "org.freedesktop.UPower.PowerProfiles"
UP = "org.freedesktop.UPower"
POWER_XML = f"""<node><interface name="{PP}">
 <method name="HoldProfile"><arg type="s" direction="in"/><arg type="s" direction="in"/>
 <arg type="s" direction="in"/><arg type="u" direction="out"/></method>
 <method name="ReleaseProfile"><arg type="u" direction="in"/></method>
 <property name="Profiles" type="aa{{sv}}" access="read"/>
 <property name="ActiveProfile" type="s" access="read"/>
 <property name="PerformanceDegraded" type="s" access="read"/>
 </interface></node>"""
UP_XML = f"""<node><interface name="{UP}"><property name="OnBattery" type="b" access="read"/></interface></node>"""


def check():
    root = Path(__file__).resolve().parents[1]
    calls = []
    battery = False
    profile = "balanced"
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    loop = GLib.MainLoop()

    def get(_conn, _sender, _path, _iface, prop):
        return {
            "OnBattery": GLib.Variant("b", battery),
            "Profiles": GLib.Variant(
                "aa{sv}",
                [
                    {"Profile": GLib.Variant("s", item)}
                    for item in ("balanced", "performance")
                ],
            ),
            "ActiveProfile": GLib.Variant("s", profile),
            "PerformanceDegraded": GLib.Variant("s", ""),
        }[prop]

    def emit(name, key):
        bus.emit_signal(
            None,
            "/" + name.replace(".", "/"),
            "org.freedesktop.DBus.Properties",
            "PropertiesChanged",
            GLib.Variant(
                "(sa{sv}as)", (name, {key: get(None, None, None, None, key)}, [])
            ),
        )

    def method(_conn, _sender, _path, _interface, command, args, reply):
        nonlocal profile
        value = args.unpack()[0]
        calls.append((command, value))
        if command == "HoldProfile":
            profile = value
            reply.return_value(GLib.Variant("(u)", (42,)))
        else:
            profile = "balanced"
            reply.return_value(GLib.Variant("()", ()))
        emit(PP, "ActiveProfile")

    for name, definition in [(UP, UP_XML), (PP, POWER_XML)]:
        bus.register_object(
            "/" + name.replace(".", "/"),
            Gio.DBusNodeInfo.new_for_xml(definition).interfaces[0],
            method,
            get,
            None,
        )
        Gio.bus_own_name_on_connection(
            bus, name, Gio.BusNameOwnerFlags.NONE, None, None
        )
    with tempfile.TemporaryDirectory() as td, socket.socket(socket.AF_UNIX) as niri:
        base = Path(td)
        niri.bind(str(base / "niri"))
        niri.listen()
        env = dict(
            os.environ,
            DBUS_SYSTEM_BUS_ADDRESS=os.environ["DBUS_SESSION_BUS_ADDRESS"],
            NIRI_SOCKET=str(base / "niri"),
            HOME=td,
            PATH=td,
            XDG_CONFIG_HOME=td,
            XDG_RUNTIME_DIR=td,
        )
        phases = []
        child = subprocess.Popen([sys.executable, str(root / "game.py"), "on"], env=env)

        def step():
            nonlocal battery
            if child.poll() is not None:
                loop.quit()
                return False
            path = next(base.glob("lumen-*/game.json"), None)
            if not path:
                return True
            info = json.loads(path.read_text())
            if (
                not info["on_battery"]
                and info["hold"]
                and info["active"] == "performance"
                and len(phases) == 0
            ):
                phases.append("charging")
                battery = True
                emit(UP, "OnBattery")
            elif (
                info["on_battery"]
                and not info["hold"]
                and info["active"] == "balanced"
                and len(phases) == 1
            ):
                phases.append("battery")
                battery = False
                emit(UP, "OnBattery")
            elif (
                not info["on_battery"]
                and info["hold"]
                and info["active"] == "performance"
                and len(phases) == 2
            ):
                phases.append("charging")
                child.terminate()
            return True

        GLib.timeout_add(60, step)
        GLib.timeout_add_seconds(9, loop.quit)
        try:
            loop.run()
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
        assert child.returncode == 0 and phases == [
            "charging",
            "battery",
            "charging",
        ], (child.returncode, phases, calls)
        assert calls == [("HoldProfile", "performance"), ("ReleaseProfile", 42)] * 2, (
            calls
        )
        assert profile == "balanced"
        assert not list(base.glob("lumen-*/game.json"))
        print("OK · AC → battery → AC → logout, balanced restored", calls)


if __name__ == "__main__":
    if sys.argv[1:] != ["--private-bus"]:
        os.execlp(
            "dbus-run-session",
            "dbus-run-session",
            "--",
            sys.executable,
            __file__,
            "--private-bus",
        )
    check()

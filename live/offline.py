#!/usr/bin/python3 -I
"""Build a separate Calamares profile using the immutable ISO as the source.

Never copy the running Live overlay. In particular, the new installation must
not inherit its users, autologin, administrator policy, or temporary files.
"""

import hashlib
import os
import subprocess
import tempfile
from pathlib import Path

import yaml

MOUNT = Path("/run/archiso/bootmnt")
ROOTFS = MOUNT / "arch/x86_64/airootfs.sfs"
CONF = Path("/etc/calamares")
LIB = Path("/usr/local/lib/lumen-live")
ACCOUNT_DIR = Path("/run/lumen-local/accounts")
EXCLUDES = (
    "/home/*",
    "/root/*",
    "/opt/lumenos*",
    "/usr/local/*",
    "/usr/lib/calamares/modules/lumenboot",
    "/usr/share/calamares/branding/lumen",
    "/usr/share/applications/lumen-welcome.desktop",
    "/usr/share/wayland-sessions/lumenos.desktop",
    "/etc/lumen-live",
    "/etc/edition-tag",
    "/etc/version-tag",
    "/etc/hostname",
    "/etc/motd",
    "/etc/localtime",
    "/etc/machine-id",
    "/etc/brlapi.key",
    "/etc/nvme/hostid",
    "/etc/nvme/hostnqn",
    "/etc/ssh/ssh_host_*",
    "/etc/ssh/sshd_config.d/10-archiso.conf",
    "/etc/pacman.d/gnupg",
    "/etc/passwd*",
    "/etc/shadow*",
    "/etc/group*",
    "/etc/gshadow*",
    "/etc/subuid*",
    "/etc/subgid*",
    "/etc/sudoers.d/*",
    "/etc/polkit-1/rules.d/*",
    "/etc/plasmalogin.conf*",
    "/etc/skel/.config/autostart/cachyos-hello.desktop",
    "/etc/systemd/system/*",
    "/etc/systemd/system-generators/systemd-gpt-auto-generator",
    "/etc/systemd/logind.conf.d/do-not-suspend.conf",
    "/etc/systemd/journald.conf.d/volatile-storage.conf",
    "/etc/mkinitcpio.conf.d/archiso.conf",
    "/etc/mkinitcpio.d/linux.preset",
    "/etc/modules-load.d/zfs.conf",
    "/etc/sysctl.d/99-local.conf",
    "/var/lib/dbus/machine-id",
    "/var/lib/systemd/random-seed",
    "/var/cache/pacman/pkg/*",
    "/var/log/*",
    "/tmp/*",
    "/run/*",
)


def accounts(passwd, group):
    """Preserve package UIDs. Only Calamares may set the actual passwords."""
    result = {name: [] for name in ("passwd", "shadow", "group", "gshadow")}
    for name, data, columns in (("passwd", passwd, 7), ("group", group, 4)):
        seen = set()
        for line in data.splitlines():
            fields = line.split(":")
            user = fields[0]
            if not user or len(fields) != columns or user in seen:
                raise ValueError("Неизвестный формат системных учётных записей")
            seen.add(user)
            if user == "liveuser":
                continue
            number = int(fields[2])
            if (user == "root") != (number == 0):
                raise ValueError("Неверный идентификатор root")
            fields[1] = "x"
            if name == "passwd":
                if not (0 <= number < 1000 or (number == 65534 and user == "nobody")):
                    raise ValueError("Обнаружена другая личная учётная запись")
                result["shadow"].append(f"{user}:!:::::::")
            else:
                members = ",".join(
                    item for item in fields[3].split(",") if item and item != "liveuser"
                )
                fields[3] = members
                result["gshadow"].append(f"{user}:!::{members}")
            result[name].append(":".join(fields))
        if not {"root", "liveuser"} <= seen or (
            name == "group" and "wheel" not in seen
        ):
            raise ValueError("Неизвестный набор системных учётных записей")
    return {name: "\n".join(lines) + "\n" for name, lines in result.items()}


def compose(modules):
    """Return only local, named instances. The distribution's files stay intact."""
    result = {}
    instances = []

    def add(module, payload, key="local"):
        fn = f"lumen-{module}-{key}.conf"
        instances.append({"module": module, "id": key, "config": fn})
        result["modules/" + fn] = payload

    welcome = modules["welcome"]
    welcome.pop("geoip", None)
    welcome.update(showSupportUrl=False, showKnownIssuesUrl=False)
    welcome["requirements"] = {
        "requiredStorage": 30.0,
        "requiredRam": 2.0,
        "check": ["storage", "ram", "power", "root", "screen"],
        "required": ["storage", "ram", "root"],
    }
    add("welcome", welcome)
    add("locale", {"region": "Europe", "zone": "Moscow"})
    partition = modules["partition"]
    partition.pop("bootloaderOverrides", None)
    partition.update(
        efiSystemPartition="/boot",
        efiSystemPartitionSize="2048M",
        initialPartitioningChoice="none",
        availableFileSystemTypes=["btrfs", "ext4", "xfs"],
        defaultFileSystemType="btrfs",
        allowZfsEncryption=False,
    )
    add("partition", partition)
    users = modules["users"]
    users["doAutologin"] = False
    users["defaultGroups"] = [
        entry
        for entry in users["defaultGroups"]
        if (entry.get("name") if isinstance(entry, dict) else entry) != "nopasswdlogin"
    ]
    users["user"]["forbidden_names"].extend(["liveuser", "sddm"])
    add("users", users)
    add(
        "unpackfs",
        {
            "unpack": [
                {
                    "source": str(ROOTFS),
                    "sourcefs": "squashfs",
                    "destination": "",
                    "exclude": list(EXCLUDES),
                }
            ]
        },
    )
    dm = modules["displaymanager"]
    dm["displaymanagers"] = ["sddm"]
    add("displaymanager", dm)
    boot = modules["bootloader"]
    boot.pop("efiBootLoaderVar", None)
    boot.update(
        efiBootLoader="grub", efiBootloaderId="LumenOS", installEFIFallback=False
    )
    add("bootloader", boot)
    grub = modules["grubcfg"]
    grub.update(always_use_defaults=True, keep_distributor=False)
    grub["defaults"].update(
        GRUB_THEME="/boot/grub/themes/lumen/theme.txt",
        GRUB_TIMEOUT=6,
        GRUB_TOP_LEVEL="/boot/vmlinuz-linux-cachyos",
        GRUB_SAVEDEFAULT=False,
    )
    add("grubcfg", grub)
    for key, title, seconds in (
        ("empty", "Проверка целевой системы", 60),
        ("seed", "Подготовка локальных пакетов и ключей CachyOS", 1800),
        ("desktop", "Настройка рабочего стола LumenOS и экрана входа", 300),
        ("check", "Проверка установленных файлов", 120),
    ):
        add(
            "shellprocess",
            {
                "dontChroot": True,
                "timeout": seconds,
                "script": [f'{LIB}/local-target {key} "${{ROOT}}"'],
                "i18n": {"name": title},
            },
            key,
        )

    # The stock partitioner and summary handle every disk choice. No direct
    # device operations, scripted confirmation, or auto-selected disk.
    result["settings.conf"] = {
        "modules-search": ["local"],
        "instances": instances,
        "sequence": [
            {
                "show": [
                    "welcome@local",
                    "locale@local",
                    "keyboard",
                    "partition@local",
                    "users@local",
                    "summary",
                ]
            },
            {
                "exec": [
                    "partition@local",
                    "mount",
                    "shellprocess@empty",
                    "unpackfs@local",
                    "shellprocess@seed",
                    "machineid",
                    "users@local",
                    "locale@local",
                    "keyboard",
                    "localecfg",
                    "luksbootkeyfile",
                    "luksopenswaphookcfg",
                    "fstab",
                    "initcpiocfg",
                    "initcpio",
                    "networkcfg",
                    "displaymanager@local",
                    "hwclock",
                    "lumenboot",
                    "grubcfg@local",
                    "shellprocess@desktop",
                    "bootloader@local",
                    "shellprocess@check",
                    "umount",
                ]
            },
            {"show": ["finished"]},
        ],
        "branding": "lumen",
        "prompt-install": True,
        "dont-chroot": False,
        "oem-setup": False,
        "disable-cancel": False,
        "disable-cancel-during-exec": False,
        "hide-back-and-next-during-exec": True,
        "quit-at-end": False,
    }
    return result


def verify(rootfs, progress=None):
    expected = rootfs.with_suffix(".sha512").read_text().split()[0]
    digest = hashlib.sha512()
    last = -1
    with rootfs.open("rb") as f:
        total = os.fstat(f.fileno()).st_size
        if total == 0:
            raise ValueError("Образ системы пуст")
        while block := f.read(2**20):
            digest.update(block)
            value = min(99, 100 * f.tell() // total)
            if progress is not None and value != last:
                progress(value)
                last = value
    if digest.hexdigest() != expected:
        raise ValueError("Файл системы на носителе повреждён")
    if progress is not None:
        progress(100)


def write_file(path, data, mode):
    with tempfile.NamedTemporaryFile(mode="w", delete=False, dir=path.parent) as f:
        f.write(data)
        f.flush()
        os.fchmod(f.fileno(), mode)
    os.replace(f.name, path)


def main():
    if os.geteuid() or not Path("/etc/lumen-live").is_file():
        raise SystemExit("Только для LumenOS Live")
    if not ROOTFS.is_file() or not Path("/opt/lumenos.bundle").is_file():
        raise SystemExit(66)
    # The setup is coupled to the pinned installer and base image. After a
    # networked installer update, a new boot restores the signed offline version.
    version = subprocess.check_output(["pacman", "-Q", "cachyos-calamares"], text=True)
    if version.strip() != "cachyos-calamares 3.4.2-8":
        raise SystemExit(71)
    verify(ROOTFS, lambda percent: print(f"LUMEN-SHA512 {percent}", flush=True))
    layout = compose(
        {
            key: yaml.safe_load((CONF / f"modules/{key}.conf").read_text())
            for key in (
                "welcome",
                "partition",
                "users",
                "displaymanager",
                "bootloader",
                "grubcfg",
            )
        }
    )
    for group in layout["settings.conf"]["sequence"]:
        for step in next(iter(group.values())):
            module = step.split("@")[0]
            if not Path(f"/usr/lib/calamares/modules/{module}/module.desc").is_file():
                raise ValueError(f"Нет модуля Calamares — {module}")
    source = [
        subprocess.check_output(
            ["unsquashfs", "-cat", str(ROOTFS), "etc/" + name], text=True
        )
        for name in ("passwd", "group")
    ]
    ACCOUNT_DIR.mkdir(parents=True, mode=0o700, exist_ok=True)
    for name, content in accounts(*source).items():
        write_file(ACCOUNT_DIR / name, content, 0o600)
    for key, entry in layout.items():
        write_file(
            CONF / key,
            yaml.safe_dump(entry, allow_unicode=True, sort_keys=False),
            0o644,
        )


if __name__ == "__main__":
    main()

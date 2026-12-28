"""Provide the fixed offline choice to CachyOS's stock grubcfg job."""


def pretty_name():
    return "Подготовка загрузчика LumenOS"


def run():
    import libcalamares

    # On network installs the package chooser sets this key. The offline
    # profile has exactly one bootloader and never opens the package chooser.
    libcalamares.globalstorage.insert("packagechooser_bootloader", "grub")

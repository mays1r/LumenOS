"""Small, local wallpaper samples. There is no background polling or web service."""

import colorsys
import re


def luminance(rgb):
    def channel(value):
        c = value / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return sum(
        weight * channel(n)
        for weight, n in zip((0.2126, 0.7152, 0.0722), rgb, strict=True)
    )


def readable(value):
    """Retain the hue and choose the smallest white blend above the contrast floor."""
    if not isinstance(value, str) or not re.fullmatch(r"#[a-fA-F0-9]{6}", value):
        raise ValueError("Цвет должен быть в формате #RRGGBB")
    rgb = bytes.fromhex(value[1:])
    for step in range(101):
        candidate = tuple(c + round((255 - c) * step / 100) for c in rgb)
        if luminance(candidate) >= 0.39:
            return "#" + bytes(candidate).hex()
    return "#ffffff"


def dominant(samples):
    """Estimate the most prominent colourful hue, skipping transparency and shadows."""
    bins = {}
    for red, green, blue, alpha in samples:
        if alpha < 128:
            continue
        h, s, v = colorsys.rgb_to_hsv(red / 255, green / 255, blue / 255)
        if s < 0.12 or v < 0.16:
            continue
        key = round(h * 24) % 24
        weight = s * v * v
        box = bins.setdefault(key, [0.0, 0.0, 0.0, 0.0])
        box[0] += weight
        for channel, val in enumerate((red, green, blue), 1):
            box[channel] += val * weight
    if not bins:
        return "#f1f4ff"
    count, *channels = max(bins.values(), key=lambda x: x[0])
    # Sample the hue, not the darkness of a night scene. Keep a little of
    # the natural saturation while matching the light palette of the shell.
    hue, _, saturation = colorsys.rgb_to_hls(*(c / (count * 255) for c in channels))
    rgb = colorsys.hls_to_rgb(hue, 0.79, min(0.96, 0.58 + saturation * 0.51))
    return readable("#" + bytes(round(c * 255) for c in rgb).hex())


def wallpaper(path):
    from PyQt6 import QtCore as C
    from PyQt6 import QtGui as G

    reader = G.QImageReader(str(path))
    reader.setAutoTransform(True)
    reader.setScaledSize(C.QSize(72, 48))
    image = reader.read()
    if image.isNull():
        raise ValueError("Не удалось открыть обои")
    if image.width() > 72 or image.height() > 48:
        image = image.scaled(72, 48)
    return dominant(
        image.pixelColor(x, y).getRgb()
        for y in range(image.height())
        for x in range(image.width())
    )

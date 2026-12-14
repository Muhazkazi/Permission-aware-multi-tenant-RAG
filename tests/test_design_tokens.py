"""Check opaque theme pairs, including ones axe may skip over gradients."""

import re
from pathlib import Path

import pytest

STYLES = Path(__file__).parents[1] / "frontend" / "src" / "index.css"


def luminance(hex_color: str) -> float:
    rgb = hex_color.removeprefix("#")
    if len(rgb) == 3:
        rgb = "".join(channel * 2 for channel in rgb)
    assert len(rgb) == 6
    channels = [byte / 255 for byte in bytes.fromhex(rgb)]
    r, g, b = [
        v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
        for v in channels
    ]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_console_contrast(theme):
    css = STYLES.read_text(encoding="utf-8")
    palette = css.split(":root {", 1)[1].split("}", 1)[0]
    overrides = css.split(f'[data-theme="{theme}"] {{', 1)[1].split("}", 1)[0]
    tokens = dict(re.findall(r"--([\w-]+):\s*([^;]+);", palette + overrides))

    def color(key):
        value = tokens[key]
        if value.startswith("var("):
            value = tokens[value.removeprefix("var(--").removesuffix(")")]
        return luminance(value)

    def check(foreground, background, minimum):
        a, b = sorted([color(foreground), color(background)])
        assert (b + 0.05) / (a + 0.05) >= minimum, (foreground, background)

    for surface in ("background", "surface", "raised", "chrome"):
        for label in ("text", "muted", "accent", "success", "warning", "danger"):
            check(label, surface, 4.5)
        check("control", surface, 3)
    check("on-accent", "accent", 4.5)
    for action in ("action", "red-700"):
        assert 1.05 / (color(action) + 0.05) >= 4.5, action

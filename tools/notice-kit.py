"""Makes the notice icons and sounds the three apps carry. Run from the repository root; needs Pillow and numpy.

Android draws a notice icon from its see-through parts only, in one colour, so the green of the logo is solid and its dark
half is fainter. Every sound shares one bell and one opening note, so they are heard as a set. A family that wants its own can
change the logo or the notes and run this again (a changed sound needs a new id in lib/noticeKinds.ts)."""

import math
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

RATE = 44100
SIZE = 96
APPS = Path("apps")


def mark(source: Path, target: Path) -> None:
    im = np.asarray(Image.open(source).convert("RGBA")).astype(float)
    r, g, a = im[..., 0], im[..., 1], im[..., 3] / 255
    green = np.clip((g - r - 12) / 30, 0, 1)
    alpha = a * (0.45 + 0.55 * green) * 255
    out = np.zeros(im.shape, np.uint8)
    out[..., :3], out[..., 3] = 255, alpha.astype(np.uint8)
    small = Image.fromarray(out).resize((SIZE - 12, SIZE - 12), Image.LANCZOS)
    canvas = Image.new("RGBA", (SIZE, SIZE), (255, 255, 255, 0))
    canvas.paste(small, (6, 6))
    canvas.save(target)


def spark(target: Path) -> None:
    big = 8 * SIZE
    im = Image.new("L", (big, big), 0)
    d = ImageDraw.Draw(im)
    c, edge = big / 2, big * 0.07
    d.arc([edge, edge, big - edge, big - edge], 42, 318, fill=255, width=int(big * 0.15))
    arm, waist, x = big * 0.21, big * 0.045, c + big * 0.04
    points = []
    for i in range(8):
        reach = arm if i % 2 == 0 else waist * math.sqrt(2)
        points.append((x + reach * math.cos(i * math.pi / 4), c + reach * math.sin(i * math.pi / 4)))
    d.polygon(points, fill=255)
    out = Image.new("RGBA", (SIZE, SIZE), (255, 255, 255, 0))
    out.putalpha(im.resize((SIZE, SIZE), Image.LANCZOS))
    out.save(target)


def bell(freq: float, seconds: float) -> np.ndarray:
    t = np.arange(int(RATE * seconds)) / RATE
    parts = ((1, 1.0, 5), (2.0, 0.35, 8), (2.76, 0.18, 12), (5.4, 0.06, 20))
    tone = sum(level * np.sin(2 * np.pi * freq * ratio * t) * np.exp(-fall * t) for ratio, level, fall in parts)
    return tone * np.minimum(1, t / 0.004)


def tune(notes: list[tuple[float, float]], target: Path, length: float = 0.9) -> None:
    out = np.zeros(int(RATE * (max(at for _, at in notes) + length)))
    for freq, at in notes:
        one, start = bell(freq, length), int(RATE * at)
        out[start:start + len(one)] += one
    out *= np.minimum(1, np.arange(len(out))[::-1] / (RATE * 0.05))  # no click at the end
    out = out / np.abs(out).max() * 0.6
    with wave.open(str(target), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes((out * 32767).astype("<i2").tobytes())


E5, G5, A5, B5, CS6, E6 = 659.25, 783.99, 880.0, 987.77, 1108.73, 1318.51
SOUNDS = {
    "familyos_message": [(A5, 0), (E6, 0.1)],
    "familyos_task": [(A5, 0), (B5, 0.11), (A5, 0.22)],
    "familyos_calendar": [(A5, 0), (CS6, 0.15), (E5, 0.3)],
    "familyos_security": [(A5, 0), (A5, 0.14), (G5, 0.28), (G5, 0.42)],
    "familyos_notice": [(A5, 0), (CS6, 0.14)],
    "familyos_answer": [(A5, 0), (CS6, 0.1), (E6, 0.2)],
}
CARRIES = {
    "family": ["familyos_message", "familyos_task", "familyos_calendar", "familyos_security", "familyos_notice"],
    "outsider": ["familyos_message", "familyos_task", "familyos_calendar", "familyos_security", "familyos_notice"],
    "familyai": ["familyos_answer", "familyos_notice"],
}

if __name__ == "__main__":
    for app, names in CARRIES.items():
        folder = APPS / app / "assets" / "notices"
        folder.mkdir(parents=True, exist_ok=True)
        if app == "familyai":
            spark(folder / "notice_icon.png")
        else:
            mark(APPS / app / "assets" / "brand" / "logo-mark.png", folder / "notice_icon.png")
        for name in names:
            tune(SOUNDS[name], folder / f"{name}.wav")

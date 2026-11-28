"""Rasterize the existing LuminaDub mark for Windows icon sizes."""
from pathlib import Path
from PIL import Image, ImageDraw

root = Path(__file__).resolve().parent.parent
size = 1024
scale = size / 40
background = Image.new("RGBA", (size, size))
draw = ImageDraw.Draw(background)
draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=12 * scale, fill="#141a23")
mask = Image.new("L", (size, size))
draw = ImageDraw.Draw(mask)
radius = 1.4 * scale
for x, y1, y2 in [(9, 18, 22), (14.5, 12, 28), (20, 8, 32), (25.5, 14, 26), (31, 18, 22)]:
    x, y1, y2 = x * scale, y1 * scale, y2 * scale
    draw.rectangle((x - radius, y1, x + radius, y2), fill=255)
    for y in [y1, y2]:
        draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=255)
gradient = Image.new("RGBA", (size, size))
pixels = gradient.load()
stops = [(127, 182, 255), (95, 212, 232), (127, 224, 181)]
for y in range(size):
    for x in range(size):
        t = max(0, min(1, (((x / scale) - 5) * 31 + ((y / scale) - 8) * 24) / (31**2 + 24**2)))
        first, second = (stops[0], stops[1]) if t <= .5 else (stops[1], stops[2])
        amount = t * 2 if t <= .5 else (t - .5) * 2
        pixels[x, y] = tuple(round(a + (b - a) * amount) for a, b in zip(first, second)) + (255,)
background.paste(gradient, (0, 0), mask)
icon = background.resize((256, 256), Image.Resampling.LANCZOS)
icon.save(root / "app" / "icon.png")
icon.save(root / "app" / "icon.ico", sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
print("Windows icons generated from LuminaDub mark.")

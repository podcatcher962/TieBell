# -*- coding: utf-8 -*-
"""生成 TieBell 应用图标（assets/app.ico + assets/icon-256.png）。"""
from PIL import Image, ImageDraw, ImageFilter
import os, math

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "assets")
os.makedirs(OUT, exist_ok=True)

S = 1024  # 4x supersample of 256


def lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def make_master():
    # 渐变底：左上亮蓝 → 右下青蓝
    c1 = (47, 123, 255)   # #2F7BFF
    c2 = (14, 176, 226)   # #0EB0E2
    grad = Image.new("RGB", (S, S))
    px = grad.load()
    for y in range(S):
        for x in range(S):
            t = (x + y) / (2 * (S - 1))
            px[x, y] = lerp(c1, c2, t)

    mask = Image.new("L", (S, S), 0)
    md = ImageDraw.Draw(mask)
    r = int(58 / 256 * S)
    md.rounded_rectangle([0, 0, S - 1, S - 1], radius=r, fill=255)

    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    img.paste(grad, (0, 0), mask)

    # 顶部内高光 + 底部压暗，做出一点玻璃质感
    shade = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    for i in range(S // 2):
        a = int(46 * (1 - i / (S / 2)) ** 2)
        sd.line([(0, i), (S, i)], fill=(255, 255, 255, a))
    shade.putalpha(Image.composite(shade.getchannel("A"), Image.new("L", (S, S), 0), mask))
    img = Image.alpha_composite(img, shade)

    # 蓝牙符文（Feather bluetooth 几何，24 网格 → 居中放大）
    k = S / 256.0 * (136 / 24.0)
    cx, cy = S / 2, S / 2
    pts24 = [(6.5, 6.5), (17.5, 17.5), (12, 23), (12, 1), (17.5, 6.5), (6.5, 17.5)]
    pts = [(cx + (x - 12) * k, cy + (y - 12) * k) for x, y in pts24]
    lw = int(round(S / 256.0 * 11.5))

    # 阴影
    sh = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ssh = ImageDraw.Draw(sh)
    off = int(S / 256.0 * 4)
    shp = [(x, y + off) for x, y in pts]
    ssh.line(shp, fill=(6, 40, 92, 110), width=lw, joint="curve")
    for p in shp:
        ssh.ellipse([p[0] - lw / 2, p[1] - lw / 2, p[0] + lw / 2, p[1] + lw / 2], fill=(6, 40, 92, 110))
    sh = sh.filter(ImageFilter.GaussianBlur(int(S / 256.0 * 7)))
    sh.putalpha(Image.composite(sh.getchannel("A"), Image.new("L", (S, S), 0), mask))
    img = Image.alpha_composite(img, sh)

    # 符文
    rune = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rune)
    rd.line(pts, fill=(255, 255, 255, 255), width=lw, joint="curve")
    for p in pts[:5]:
        rd.ellipse([p[0] - lw / 2 + 1, p[1] - lw / 2 + 1, p[0] + lw / 2 - 1, p[1] + lw / 2 - 1], fill=(255, 255, 255, 255))
    img = Image.alpha_composite(img, rune)

    return img.resize((256, 256), Image.LANCZOS)


if __name__ == "__main__":
    master = make_master()
    master.save(os.path.join(OUT, "icon-256.png"))
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    master.save(os.path.join(OUT, "app.ico"), format="ICO", sizes=[(s, s) for s in sizes])
    print("saved", OUT)

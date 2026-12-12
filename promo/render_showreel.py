"""Render a 1080x1920 vertical showreel ad: several site recordings in a
rotating phone carousel, ending on a CTA card with all phones lined up.

Usage: python3 render_showreel.py <out.mp4> [--cta "..."] [--src-dir DIR]
Site list, footage ranges and captions live in SITES below.
"""
import argparse
import glob
import math
import os
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
FONT_DIR = "/usr/share/fonts/opentype/inter/"
BG = (22, 20, 18)
CREAM = (243, 234, 220)
ORANGE = (214, 92, 40)
MUTED = (170, 160, 148)

SRC_CROP_Y, SRC_W, SRC_H = 204, 1170, 2328
SPEED = 2.2

SCR_W = 600
STATUS_H = 52
CONTENT_H = round(SCR_W * SRC_H / SRC_W)
SCR_H = STATUS_H + CONTENT_H
BEZEL = 18
PH_W, PH_H = SCR_W + 2 * BEZEL, SCR_H + 2 * BEZEL
PH_CY = 430 + PH_H / 2  # centre-phone vertical centre

SWAP = 0.75      # seconds for a carousel rotation
INTRO = 2.4      # headline time before the first feature captions

# file prefix, label, source ranges (seconds, allergen and QR sections skipped), two captions
SITES = [
    ("432ad85c", "Evoden · Chorlton, Manchester", [(1.0, 16.3)],
     ["Moody, premium,\nunmistakably theirs", "Book a table\nfrom any screen"]),
    ("9a70d506", "Buzzrocks · Hulme, Manchester", [(0.0, 16.6)],
     ["Bold enough to\nstop the scroll", "Menu, deals and\n4.6★ reviews up front"]),
    ("9335599f", "Jerky John’s · Witton, Birmingham", [(0.0, 15.5), (18.0, 22.5)],
     ["Best dishes,\nfront and centre", "Full menu,\none tap away"]),
    ("693b36a5", "Pull Up · Swan Street, Manchester", [(0.0, 12.5), (13.0, 18.5)],
     ["Tells the story\nbehind the food", "Events, bookings\n& menu in one place"]),
]


def font(name, size):
    return ImageFont.truetype(FONT_DIR + name, size)


def clamp01(x):
    return min(max(x, 0.0), 1.0)


def ease_out(x):
    x = clamp01(x)
    return 1 - (1 - x) ** 3


def ease_in_out(x):
    x = clamp01(x)
    return 4 * x**3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def lerp(a, b, p):
    return a + (b - a) * p


def text_img(text, fnt, fill, spacing=1.0, tracking=0):
    lines = text.split("\n")
    asc, desc = fnt.getmetrics()
    lh = int((asc + desc) * spacing)
    widths = [(sum(fnt.getlength(c) + tracking for c in ln) - tracking) if tracking
              else fnt.getlength(ln) for ln in lines]
    w = int(max(widths)) + 8
    h = lh * (len(lines) - 1) + asc + desc + 8
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, ln in enumerate(lines):
        x, y = (w - widths[i]) / 2, 4 + i * lh
        if tracking:
            for c in ln:
                d.text((x, y), c, font=fnt, fill=fill)
                x += fnt.getlength(c) + tracking
        else:
            d.text((x, y), ln, font=fnt, fill=fill)
    return img


def with_alpha(img, a):
    if a >= 0.999:
        return img
    out = img.copy()
    out.putalpha(out.getchannel("A").point(lambda v: int(v * a)))
    return out


def put(canvas, img, cx, y, alpha=1.0):
    if alpha > 0.001:
        canvas.alpha_composite(with_alpha(img, alpha), (int(cx - img.width / 2), int(y)))


def make_background():
    bg = Image.new("RGBA", (W, H), BG + (255,))
    glow = Image.new("L", (W, H), 0)
    ImageDraw.Draw(glow).ellipse((W / 2 - 560, 720, W / 2 + 560, 1720), fill=70)
    glow = glow.filter(ImageFilter.GaussianBlur(180))
    color = Image.new("RGBA", (W, H), ORANGE + (255,))
    color.putalpha(glow)
    bg.alpha_composite(color)
    rng = np.random.default_rng(7)
    arr = np.asarray(bg).astype(np.int16)
    arr[..., :3] = np.clip(arr[..., :3] + rng.normal(0, 4, (H, W, 1)).astype(np.int16), 0, 255)
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


class Phone:
    def __init__(self):
        frame = Image.new("RGBA", (PH_W, PH_H), (0, 0, 0, 0))
        d = ImageDraw.Draw(frame)
        d.rounded_rectangle((0, 0, PH_W - 1, PH_H - 1), radius=92, fill=(58, 56, 54, 255))
        d.rounded_rectangle((3, 3, PH_W - 4, PH_H - 4), radius=89, fill=(12, 12, 12, 255))
        hole = Image.new("L", (PH_W, PH_H), 0)
        ImageDraw.Draw(hole).rounded_rectangle(
            (BEZEL, BEZEL, BEZEL + SCR_W - 1, BEZEL + SCR_H - 1), radius=74, fill=255)
        fa = np.asarray(frame.getchannel("A")).copy()
        fa[np.asarray(hole) > 0] = 0
        frame.putalpha(Image.fromarray(fa))
        self.frame = frame
        self.mask = Image.new("L", (SCR_W, SCR_H), 0)
        ImageDraw.Draw(self.mask).rounded_rectangle((0, 0, SCR_W - 1, SCR_H - 1), radius=74, fill=255)
        sh = Image.new("RGBA", (PH_W + 200, PH_H + 200), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle((100, 130, 100 + PH_W, 130 + PH_H), radius=92,
                                             fill=(0, 0, 0, 180))
        self.shadow = sh.filter(ImageFilter.GaussianBlur(40))
        self.f_time = font("Inter-SemiBold.otf", 22)

    def status_bar(self, color):
        bar = Image.new("RGBA", (SCR_W, STATUS_H), tuple(color) + (255,))
        ink = (20, 20, 20) if sum(color) > 380 else (245, 245, 245)
        d = ImageDraw.Draw(bar)
        d.text((70, 13), "9:41", font=self.f_time, fill=ink)
        d.rounded_rectangle((SCR_W / 2 - 62, 10, SCR_W / 2 + 62, 44), radius=17, fill=(0, 0, 0))
        bx = SCR_W - 150
        for i in range(4):
            h = 6 + i * 3
            d.rounded_rectangle((bx + i * 7, 34 - h, bx + i * 7 + 4, 34), radius=1, fill=ink)
        d.rounded_rectangle((SCR_W - 100, 20, SCR_W - 64, 36), radius=4, outline=ink, width=2)
        d.rounded_rectangle((SCR_W - 97, 23, SCR_W - 72, 33), radius=2, fill=ink)
        d.rectangle((SCR_W - 62, 25, SCR_W - 60, 31), fill=ink)
        return bar

    def build(self, content):
        top = np.asarray(content.crop((0, 0, SCR_W, 3))).reshape(-1, 3)
        color = np.median(top, axis=0).astype(int)
        screen = Image.new("RGBA", (SCR_W, SCR_H))
        screen.paste(self.status_bar(color), (0, 0))
        screen.paste(content, (0, STATUS_H))
        phone = Image.new("RGBA", (PH_W, PH_H), (0, 0, 0, 0))
        phone.paste(screen, (BEZEL, BEZEL), self.mask)
        phone.alpha_composite(self.frame)
        return phone


class Source:
    """Streams cropped, sped-up frames of one recording."""

    def __init__(self, path, ranges):
        parts, labels = [], []
        for i, (a, b) in enumerate(ranges):
            parts.append(f"[0:v]trim={a}:{b},setpts=PTS-STARTPTS[s{i}]")
            labels.append(f"[s{i}]")
        chain = ";".join(parts) + ";" + "".join(labels) + f"concat=n={len(ranges)}:v=1:a=0," \
            f"crop={SRC_W}:{SRC_H}:0:{SRC_CROP_Y},setpts=PTS/{SPEED},fps={FPS}," \
            f"scale={SCR_W}:{CONTENT_H}:flags=lanczos[v]"
        self.proc = subprocess.Popen(
            ["ffmpeg", "-v", "error", "-i", path, "-filter_complex", chain, "-map", "[v]",
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
        self.n = SCR_W * CONTENT_H * 3
        self.duration = sum(b - a for a, b in ranges) / SPEED
        self.current = self._read()
        self.first = self.current
        self.version = 0

    def _read(self):
        buf = self.proc.stdout.read(self.n)
        return Image.frombuffer("RGB", (SCR_W, CONTENT_H), buf) if len(buf) == self.n else None

    def advance(self):
        nxt = self._read()
        if nxt is not None:
            self.current = nxt
            self.version += 1


# Carousel slots: (centre x, centre y, scale, dim, z)
SLOT_CENTER = (W / 2, PH_CY, 1.0, 0.0, 3)
SLOT_RIGHT = (W - 70, PH_CY + 40, 0.66, 0.45, 2)
SLOT_LEFT = (70, PH_CY + 40, 0.66, 0.45, 2)
SLOT_BACK = (W / 2, PH_CY + 60, 0.5, 0.8, 1)


def slot_for(offset, n):
    """offset 0 = centre, 1 = next (right), n-1 = previous (left), others hidden."""
    if offset == 0:
        return SLOT_CENTER, 1.0
    if offset == 1:
        return SLOT_RIGHT, 1.0
    if offset == n - 1:
        return SLOT_LEFT, 1.0
    return SLOT_BACK, 0.0


def end_slot(i, n):
    sc = 0.355
    gap = 18
    w = PH_W * sc
    total = n * w + (n - 1) * gap
    x = (W - total) / 2 + w / 2 + i * (w + gap)
    return (x, 980, sc, 0.0, 2), 1.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--src-dir", default="/root/.claude/uploads/a2d4c728-bb41-5a08-b775-0277595401d9")
    ap.add_argument("--cta", default="DM me “WEBSITE”")
    ap.add_argument("--name", default="Marvellous Uyom")
    ap.add_argument("--role", default="Web Designer")
    args = ap.parse_args()

    n = len(SITES)
    srcs = []
    for prefix, _, ranges, _ in SITES:
        path = glob.glob(os.path.join(args.src_dir, prefix + "*.mp4"))[0]
        srcs.append(Source(path, ranges))

    # timeline: site k is centred and plays during [start_k, start_k + dur_k]
    starts, t = [], 0.0
    for k, s in enumerate(srcs):
        starts.append(t)
        t += s.duration + SWAP
    t_end_layout = starts[-1] + srcs[-1].duration  # final rotation into the row begins
    T_END = t_end_layout + 1.0 + 4.6

    bg = make_background()
    ph = Phone()
    f_cap = font("InterDisplay-ExtraBold.otf", 72)
    f_head = font("InterDisplay-ExtraBold.otf", 88)
    f_kick = font("Inter-SemiBold.otf", 26)
    f_label = font("InterDisplay-SemiBold.otf", 30)
    f_end = font("InterDisplay-Black.otf", 120)
    f_sub = font("InterDisplay-Medium.otf", 38)
    f_cta = font("InterDisplay-Bold.otf", 44)
    f_name = font("InterDisplay-SemiBold.otf", 34)

    kicker = text_img("WEBSITES BY " + args.name.upper(), f_kick, ORANGE, tracking=4)
    # caption schedule: (start, end, image)
    caps = []
    head = text_img("I build websites\nlike these.", f_head, CREAM, spacing=1.02)
    caps.append((0.0, INTRO, head))
    for k, (_, _, _, lines) in enumerate(SITES):
        a = starts[k] + (INTRO if k == 0 else 0.0)
        e = starts[k] + srcs[k].duration
        mid = (a + e) / 2
        caps.append((a, mid, text_img(lines[0], f_cap, CREAM, spacing=1.02)))
        caps.append((mid, e + SWAP * 0.5, text_img(lines[1], f_cap, CREAM, spacing=1.02)))
    labels = []
    for k, (_, label, _, _) in enumerate(SITES):
        img = text_img(f"{k + 1:02d}/{n:02d}   {label}", f_label, MUTED)
        labels.append((starts[k] - (0 if k == 0 else SWAP * 0.4), starts[k] + srcs[k].duration, img))

    end_l1 = text_img("Let’s build", f_end, CREAM)
    end_l2 = text_img("yours next.", f_end, ORANGE)
    end_sub = text_img("Websites for restaurants, shops,\nsalons & local businesses", f_sub, MUTED, spacing=1.15)
    cta_txt = text_img(args.cta, f_cta, (255, 255, 255))
    cta = Image.new("RGBA", (cta_txt.width + 120, 116), (0, 0, 0, 0))
    ImageDraw.Draw(cta).rounded_rectangle((0, 0, cta.width - 1, 115), radius=58, fill=ORANGE + (255,))
    cta.alpha_composite(cta_txt, (60, (116 - cta_txt.height) // 2 - 2))
    name = text_img(f"{args.name}  ·  {args.role}", f_name, CREAM)

    enc = subprocess.Popen([
        "ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-f", "lavfi", "-t", f"{T_END:.3f}", "-i", "anullsrc=r=48000:cl=stereo",
        "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", args.out],
        stdin=subprocess.PIPE)

    cache = {}

    def phone_img(k, scale, dim, hero):
        key = (k, -1 if hero else srcs[k].version, round(scale, 3), round(dim, 2))
        if key in cache:
            return cache[key]
        img = ph.build(srcs[k].first if hero else srcs[k].current)
        if dim > 0.01:
            shade = Image.new("RGBA", img.size, (10, 8, 6, int(255 * dim)))
            shade.putalpha(Image.fromarray(
                (np.asarray(img.getchannel("A")).astype(np.float32) * dim).astype(np.uint8)))
            img.alpha_composite(shade)
        sh = ph.shadow
        if abs(scale - 1) > 0.002:
            img = img.resize((max(1, int(PH_W * scale)), max(1, int(PH_H * scale))), Image.BICUBIC)
            sh = sh.resize((max(1, int(sh.width * scale)), max(1, int(sh.height * scale))), Image.BILINEAR)
        if len(cache) > 64:
            cache.clear()
        cache[key] = (img, sh)
        return img, sh

    for fi in range(int(T_END * FPS)):
        t = fi / FPS
        canvas = bg.copy()

        # which site is centred, and rotation progress
        active = 0
        for k in range(n):
            if t >= starts[k]:
                active = k
        play_end = starts[active] + srcs[active].duration
        if starts[active] < t <= play_end:
            srcs[active].advance()

        rot = ease_in_out((t - play_end) / SWAP) if active < n - 1 else 0.0
        to_row = ease_in_out((t - t_end_layout) / 1.0)

        # intro settle: phones ease in from slightly larger, no blank start
        intro = 1 - ease_out(t / 0.9)

        items = []
        for k in range(n):
            off_now = (k - active) % n
            (x0, y0, s0, d0, z0), a0 = slot_for(off_now, n)
            (x1, y1, s1, d1, z1), a1 = slot_for((off_now - 1) % n, n)
            x, y, s = lerp(x0, x1, rot), lerp(y0, y1, rot), lerp(s0, s1, rot)
            dm, al, z = lerp(d0, d1, rot), lerp(a0, a1, rot), lerp(z0, z1, rot)
            if to_row > 0:
                (xe, ye, se, de, ze), ae = end_slot(k, n)
                x, y, s = lerp(x, xe, to_row), lerp(y, ye, to_row), lerp(s, se, to_row)
                dm, al = lerp(dm, de, to_row), lerp(al, ae, to_row)
            s *= 1 + 0.06 * intro
            y += intro * 60 + math.sin(t * 1.4 + k) * 4
            if off_now == 0 and to_row == 0:
                z = 3 if rot < 0.5 else 1.5
            items.append((z, k, x, y, s, dm, al))
        for z, k, x, y, s, dm, al in sorted(items):
            if al <= 0.01:
                continue
            # a site that has played and since passed behind the carousel shows its hero again
            hero = k < active - 1 or (k == active - 1 and rot > 0.5 and n > 3)
            hero = hero or to_row > 0.5  # final line-up shows every site's hero
            img, sh = phone_img(k, s, dm, hero)
            put(canvas, sh, x, y - img.height / 2 - 100 * s, al * 0.9)
            put(canvas, img, x, y - img.height / 2, al)

        # top text
        fade_top = 1 - ease_in_out((t - t_end_layout) / 0.45)
        if fade_top > 0:
            put(canvas, kicker, W / 2, 150, fade_top)
            for a, e, img in caps:
                if not (a - 0.01 <= t < e + 0.22):
                    continue
                pin = ease_out((t - a) / 0.35) if a > 0 else 1.0
                pout = ease_in_out((t - e) / 0.2) if t >= e else 0
                put(canvas, img, W / 2, 205 + (1 - pin) * 36 - pout * 30,
                    pin * (1 - pout) * fade_top)
            for a, e, img in labels:
                if a <= t < e + 0.3:
                    p = ease_out((t - a) / 0.4) * (1 - ease_in_out((t - e) / 0.3))
                    put(canvas, img, W / 2, 430 + PH_H + 24, p * fade_top)

        # end card
        te = t - t_end_layout - 0.35
        if te >= 0:
            def ent(delay, dur=0.5):
                return ease_out((te - delay) / dur)
            p = ent(0.0); put(canvas, end_l1, W / 2, 190 + (1 - p) * 50, p)
            p = ent(0.15); put(canvas, end_l2, W / 2, 330 + (1 - p) * 50, p)
            p = ent(0.4); put(canvas, end_sub, W / 2, 520 + (1 - p) * 30, p)
            p = ent(0.9)
            pulse = 1 + 0.025 * math.sin((te - 1.5) * 5) if te > 1.5 else 1
            c = cta if pulse == 1 else cta.resize((int(cta.width * pulse), int(cta.height * pulse)), Image.LANCZOS)
            put(canvas, c, W / 2, 1290 - (c.height - cta.height) / 2 + (1 - p) * 40, p)
            p = ent(1.15); put(canvas, name, W / 2, 1450 + (1 - p) * 20, p)
        fade = ease_in_out((t - (T_END - 0.35)) / 0.35)
        if fade > 0:
            canvas.alpha_composite(Image.new("RGBA", (W, H), (0, 0, 0, int(255 * fade))))

        enc.stdin.write(canvas.convert("RGB").tobytes())

    enc.stdin.close()
    enc.wait()
    for s in srcs:
        s.proc.kill()
    print(f"duration {T_END:.2f}s")


if __name__ == "__main__":
    main()

"""Render a 1080x1920 vertical ad from a phone screen recording.

Usage: python3 render_ad.py <screen_recording.mp4> <out.mp4> [--cta "DM me WEBSITE"]

Pipeline: ffmpeg decodes the cropped, sped-up recording to raw frames ->
PIL composites canvas, phone mockup, captions and end card -> ffmpeg encodes.
"""
import argparse
import math
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
FONT_DIR = "/usr/share/fonts/opentype/inter/"

# Palette lifted from the site itself
BG = (22, 20, 18)
CREAM = (243, 234, 220)
ORANGE = (214, 92, 40)
MUTED = (170, 160, 148)

# Source recording: crop off iOS status bar + URL bar, stop before Safari toolbar
SRC_CROP_Y, SRC_W, SRC_H = 204, 1170, 2328
SRC_END = 34.5
SPEED = 1.5

# Phone geometry
SCR_W = 600
STATUS_H = 52
CONTENT_H = round(SCR_W * SRC_H / SRC_W)  # 1194
SCR_H = STATUS_H + CONTENT_H
BEZEL = 18
PH_W, PH_H = SCR_W + 2 * BEZEL, SCR_H + 2 * BEZEL
PH_X, PH_Y = (W - PH_W) // 2, 430

# Timeline (output seconds)
T_PHONE_IN = 2.7
T_PLAY = 3.6
T_PLAY_END = T_PLAY + SRC_END / SPEED
T_OUT = T_PLAY_END
T_END = T_OUT + 5.0

CAPTIONS = [  # (source-second start, text)
    (0.0, "A first impression\nthat sells"),
    (4.5, "Your story,\ntold beautifully"),
    (9.5, "Best-sellers\nfront and centre"),
    (16.0, "Full menu,\nprices included"),
    (24.0, "Allergen info,\none scan away"),
    (27.0, "Answers questions\nbefore they call"),
    (31.5, "Calls, directions\n& delivery links"),
]


def font(name, size):
    return ImageFont.truetype(FONT_DIR + name, size)


def ease_out(x):
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def ease_in_out(x):
    x = min(max(x, 0.0), 1.0)
    return 4 * x**3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def text_img(text, fnt, fill, spacing=1.0, tracking=0, align="center"):
    """Render (multi-line) text to a tight RGBA image."""
    lines = text.split("\n")
    asc, desc = fnt.getmetrics()
    lh = int((asc + desc) * spacing)
    widths = []
    for ln in lines:
        if tracking:
            widths.append(sum(fnt.getlength(c) + tracking for c in ln) - tracking)
        else:
            widths.append(fnt.getlength(ln))
    w = int(max(widths)) + 8
    h = lh * (len(lines) - 1) + asc + desc + 8
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, ln in enumerate(lines):
        x = {"center": (w - widths[i]) / 2, "left": 4}[align]
        y = 4 + i * lh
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
    alpha = out.getchannel("A").point(lambda v: int(v * a))
    out.putalpha(alpha)
    return out


def put(canvas, img, cx, y, alpha=1.0, anchor="center"):
    if alpha <= 0.001:
        return
    x = int(cx - img.width / 2) if anchor == "center" else int(cx)
    canvas.alpha_composite(with_alpha(img, alpha), (x, int(y)))


def make_background():
    bg = Image.new("RGBA", (W, H), BG + (255,))
    glow = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(glow)
    d.ellipse((W / 2 - 520, 760, W / 2 + 520, 1700), fill=70)
    glow = glow.filter(ImageFilter.GaussianBlur(180))
    color = Image.new("RGBA", (W, H), ORANGE + (255,))
    color.putalpha(glow)
    bg.alpha_composite(color)
    # subtle film grain so the dark canvas doesn't band
    rng = np.random.default_rng(7)
    noise = (rng.normal(0, 4, (H, W, 1))).astype(np.int16)
    arr = np.asarray(bg).astype(np.int16)
    arr[..., :3] = np.clip(arr[..., :3] + noise, 0, 255)
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


def make_phone_parts():
    """Return (frame_overlay RGBA, screen_mask L, shadow RGBA, status_bar RGBA)."""
    frame = Image.new("RGBA", (PH_W, PH_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(frame)
    d.rounded_rectangle((0, 0, PH_W - 1, PH_H - 1), radius=92, fill=(58, 56, 54, 255))
    d.rounded_rectangle((3, 3, PH_W - 4, PH_H - 4), radius=89, fill=(12, 12, 12, 255))
    # punch screen hole
    hole = Image.new("L", (PH_W, PH_H), 0)
    ImageDraw.Draw(hole).rounded_rectangle(
        (BEZEL, BEZEL, BEZEL + SCR_W - 1, BEZEL + SCR_H - 1), radius=74, fill=255)
    fa = np.asarray(frame.getchannel("A")).copy()
    fa[np.asarray(hole) > 0] = 0
    frame.putalpha(Image.fromarray(fa))
    # side buttons
    for y0, y1, side in [(260, 330, 0), (370, 470, 0), (490, 590, 0), (390, 540, 1)]:
        x0 = -5 if side == 0 else PH_W - 1
        d.rounded_rectangle((x0, y0, x0 + 6, y1), radius=3, fill=(58, 56, 54, 255))

    mask = Image.new("L", (SCR_W, SCR_H), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, SCR_W - 1, SCR_H - 1), radius=74, fill=255)

    shadow = Image.new("RGBA", (PH_W + 200, PH_H + 200), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (100, 130, 100 + PH_W, 130 + PH_H), radius=92, fill=(0, 0, 0, 170))
    shadow = shadow.filter(ImageFilter.GaussianBlur(40))

    status = Image.new("RGBA", (SCR_W, STATUS_H), CREAM + (255,))
    sd = ImageDraw.Draw(status)
    sd.text((70, 13), "9:41", font=font("Inter-SemiBold.otf", 22), fill=(20, 20, 20))
    # dynamic island
    sd.rounded_rectangle((SCR_W / 2 - 62, 10, SCR_W / 2 + 62, 44), radius=17, fill=(0, 0, 0))
    # signal bars
    bx = SCR_W - 150
    for i in range(4):
        h = 6 + i * 3
        sd.rounded_rectangle((bx + i * 7, 34 - h, bx + i * 7 + 4, 34), radius=1, fill=(20, 20, 20))
    # battery
    sd.rounded_rectangle((SCR_W - 100, 20, SCR_W - 64, 36), radius=4, outline=(20, 20, 20), width=2)
    sd.rounded_rectangle((SCR_W - 97, 23, SCR_W - 72, 33), radius=2, fill=(20, 20, 20))
    sd.rectangle((SCR_W - 62, 25, SCR_W - 60, 31), fill=(20, 20, 20))
    return frame, mask, shadow, status


def build_phone(content, parts):
    frame, mask, _, status = parts
    screen = Image.new("RGBA", (SCR_W, SCR_H))
    screen.paste(status, (0, 0))
    screen.paste(content, (0, STATUS_H))
    phone = Image.new("RGBA", (PH_W, PH_H), (0, 0, 0, 0))
    phone.paste(screen, (BEZEL, BEZEL), mask)
    phone.alpha_composite(frame)
    return phone


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--cta", default="DM me “WEBSITE”")
    ap.add_argument("--name", default="Marvellous Uyom")
    ap.add_argument("--handle", default="Web Designer")
    args = ap.parse_args()

    bg = make_background()
    parts = make_phone_parts()
    shadow = parts[2]

    f_hook = font("InterDisplay-ExtraBold.otf", 104)
    f_cap = font("InterDisplay-ExtraBold.otf", 72)
    f_kick = font("Inter-SemiBold.otf", 26)
    f_end = font("InterDisplay-Black.otf", 136)
    f_sub = font("InterDisplay-Medium.otf", 40)
    f_cta = font("InterDisplay-Bold.otf", 44)
    f_name = font("InterDisplay-SemiBold.otf", 34)

    hook = [
        (0.15, text_img("Your customers", f_hook, CREAM)),
        (0.55, text_img("are searching.", f_hook, CREAM)),
        (1.25, text_img("Can they", f_hook, ORANGE)),
        (1.55, text_img("find you?", f_hook, ORANGE)),
    ]
    kicker = text_img("WEBSITES THAT BRING CUSTOMERS IN", f_kick, ORANGE, tracking=4)
    caps = [(s, text_img(t, f_cap, CREAM, spacing=1.02)) for s, t in CAPTIONS]

    end_l1 = text_img("Let’s build", f_end, CREAM)
    end_l2 = text_img("yours.", f_end, ORANGE)
    end_sub = text_img("Websites for restaurants, shops,\nsalons & local businesses",
                       f_sub, MUTED, spacing=1.15)
    cta_txt = text_img(args.cta, f_cta, (255, 255, 255))
    cta = Image.new("RGBA", (cta_txt.width + 120, 116), (0, 0, 0, 0))
    ImageDraw.Draw(cta).rounded_rectangle((0, 0, cta.width - 1, 115), radius=58, fill=ORANGE + (255,))
    cta.alpha_composite(cta_txt, (60, (116 - cta_txt.height) // 2 - 2))
    name = text_img(f"{args.name}  ·  {args.handle}", f_name, CREAM)

    # decode source: crop, speed up, resample to 30fps, scale to screen width
    dec = subprocess.Popen([
        "ffmpeg", "-v", "error", "-t", str(SRC_END), "-i", args.src,
        "-vf", f"crop={SRC_W}:{SRC_H}:0:{SRC_CROP_Y},setpts=PTS/{SPEED},fps={FPS},"
               f"scale={SCR_W}:{CONTENT_H}:flags=lanczos",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    frame_bytes = SCR_W * CONTENT_H * 3

    def read_src():
        buf = dec.stdout.read(frame_bytes)
        if len(buf) < frame_bytes:
            return None
        return Image.frombuffer("RGB", (SCR_W, CONTENT_H), buf)

    enc = subprocess.Popen([
        "ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-f", "lavfi", "-t", f"{T_END:.3f}", "-i", "anullsrc=r=48000:cl=stereo",
        "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
        "-profile:v", "high", "-c:a", "aac", "-b:a", "128k", "-shortest",
        "-movflags", "+faststart", args.out], stdin=subprocess.PIPE)

    content = read_src()
    first = content
    n_frames = int(T_END * FPS)
    for fi in range(n_frames):
        t = fi / FPS
        canvas = bg.copy()

        # advance source while playing
        if T_PLAY <= t < T_PLAY_END and fi > int(T_PLAY * FPS):
            nxt = read_src()
            if nxt is not None:
                content = nxt

        # ---- hook ----
        if t < T_PHONE_IN + 0.8:
            out_p = ease_in_out((t - T_PHONE_IN + 0.3) / 0.7)
            y0 = 640 - out_p * 380
            for i, (ts, img) in enumerate(hook):
                p = ease_out((t - ts) / 0.45)
                y = y0 + i * 132 + (1 - p) * 40 + (60 if i >= 2 else 0)
                put(canvas, img, W / 2, y, alpha=p * (1 - out_p))

        # ---- phone ----
        if t >= T_PHONE_IN:
            p_in = ease_out((t - T_PHONE_IN) / 0.9)
            p_out = ease_in_out((t - T_OUT) / 0.8)
            phone = build_phone(content if t >= T_PLAY else first, parts)
            scale = 1.0 - 0.06 * (1 - p_in) - 0.45 * p_out
            float_y = math.sin(t * 1.4) * 5
            y = PH_Y + (1 - p_in) * (H - PH_Y + 80) + float_y + p_out * 520
            alpha = 1 - ease_in_out((t - T_OUT - 0.3) / 0.5)
            if alpha > 0:
                if abs(scale - 1) > 0.001:
                    ph = phone.resize((int(PH_W * scale), int(PH_H * scale)), Image.LANCZOS)
                    sh = shadow.resize((int(shadow.width * scale), int(shadow.height * scale)))
                else:
                    ph, sh = phone, shadow
                cx = W / 2
                put(canvas, sh, cx, y - 100 * scale, alpha=alpha * 0.9)
                put(canvas, ph, cx, y, alpha=alpha)

        # ---- kicker + captions ----
        if T_PHONE_IN + 0.4 <= t < T_OUT + 0.5:
            ka = ease_out((t - T_PHONE_IN - 0.4) / 0.5) * (1 - ease_in_out((t - T_OUT) / 0.4))
            put(canvas, kicker, W / 2, 150, alpha=ka)
            for ci, (s, img) in enumerate(caps):
                e = caps[ci + 1][0] if ci + 1 < len(caps) else 1e9
                start_out = T_PLAY + s / SPEED
                end_out = T_PLAY + e / SPEED
                if ci == 0:
                    start_out = T_PHONE_IN + 0.6
                else:
                    start_out += 0.22  # let the previous caption clear first
                if not (start_out - 0.01 <= t < end_out + 0.22):
                    continue
                pin = ease_out((t - start_out) / 0.35)
                pout = ease_in_out((t - end_out) / 0.2) if t >= end_out else 0
                if t >= T_OUT:
                    pout = max(pout, ease_in_out((t - T_OUT) / 0.4))
                y = 205 + (1 - pin) * 36 - pout * 30
                put(canvas, img, W / 2, y, alpha=pin * (1 - pout))

        # ---- end card ----
        te = t - (T_OUT + 0.75)
        if te >= 0:
            def ent(delay, dur=0.5):
                return ease_out((te - delay) / dur)
            p = ent(0.0); put(canvas, end_l1, W / 2, 560 + (1 - p) * 50, p)
            p = ent(0.15); put(canvas, end_l2, W / 2, 720 + (1 - p) * 50, p)
            p = ent(0.45); put(canvas, end_sub, W / 2, 930 + (1 - p) * 30, p)
            p = ent(0.75)
            pulse = 1 + 0.025 * math.sin(max(0, te - 1.3) * 5) if te > 1.3 else 1
            c = cta if pulse == 1 else cta.resize((int(cta.width * pulse), int(cta.height * pulse)), Image.LANCZOS)
            put(canvas, c, W / 2, 1130 - (c.height - cta.height) / 2 + (1 - p) * 40, p)
            p = ent(1.0); put(canvas, name, W / 2, 1320 + (1 - p) * 20, p)
            # fade to black on the last 0.3s
        fade = ease_in_out((t - (T_END - 0.35)) / 0.35)
        if fade > 0:
            canvas.alpha_composite(Image.new("RGBA", (W, H), (0, 0, 0, int(255 * fade))))

        enc.stdin.write(canvas.convert("RGB").tobytes())

    enc.stdin.close()
    enc.wait()
    dec.stdout.close()
    dec.wait()


if __name__ == "__main__":
    main()

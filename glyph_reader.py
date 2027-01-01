"""Our own reader for the numbers in a mobiGlas contract, learned from the player's own readings.

Windows' text recognition reads the words of a contract well but often misreads the game's digits (the reward
"¤ 76,750" becomes "78.750" or "56.0m"). The game always draws them in the same font, so a small reader that
compares each digit with digits it has already seen does better, and gets better with every confirmed number:

- when a number is known for sure (the player typed or kept the reward and added the contract, or the game paid
  the contract in full) the cut-out digits are saved with their true values;
- reading cuts the number into digits and gives each the value of the most similar saved digit.

The game's digits are slanted and often touch, so the strip is first straightened, and a piece as wide as two or
three digits is split at its thinnest columns. The saved digits are small grey pictures (16 x 24) in glyphs.json
in the app folder. They come from the player's own screen only and are never shared.
"""
import json
import os
import re

try:
    from PIL import Image
except ImportError:      # the reader is optional; without Pillow the app falls back to Windows' reading
    Image = None

GW, GH = 16, 24              # size every digit is scaled to before comparing
SLANT = 0.2                  # the game's digits lean right by about this much (x per y)
INK = 0.65                   # ink: brighter than Otsu's threshold + this share of the way to white
ADVANCE = 0.66               # a digit's width relative to the text height
MAX_PER_CHAR = 12            # saved examples per character
MATCH_LIMIT = 0.16           # a larger difference than this to the nearest saved digit: not sure
MARGIN = 0.02                # the nearest other character must be at least this much further away
DIGITS = set("0123456789")
NUMBER = re.compile(r"^\d{1,3}(?:,\d{3})*$")


def available():
    return Image is not None


class GlyphReader:
    def __init__(self, path):
        self.path = path
        self.glyphs = []          # {"c": "5", "g": "0f3a..." (4-bit grey), "rw": 0.66, "n": 7, "tag": "..."}
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if data.get("version") == 2:
                self.glyphs = data.get("glyphs", [])
        except (OSError, ValueError):
            pass

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": 2, "glyphs": self.glyphs}, f, separators=(",", ":"))
        os.replace(tmp, self.path)

    def known(self):
        return sorted({g["c"] for g in self.glyphs})

    # ------------------------------------------------------------ finding and cutting the number
    @staticmethod
    def reward_box(words, size):
        """The strip to the right of the word "Reward", where the reward stands. None if "Reward" wasn't read."""
        for x, y, w, h, text in words:
            if re.fullmatch(r"reward", text.strip(), re.I):
                pad = int(h * 0.45)
                return (x + w + h, max(0, y - pad), size[0], min(size[1], y + h + pad))
        return None

    @staticmethod
    def cut(img, box):
        """The glyphs of the right-most group of characters in box: a list of {"g", "rw"}."""
        strip = img.crop(box).convert("L")
        w, h = strip.size
        if w < 8 or h < 8:
            return []
        px = strip.load()
        values = sorted(px[x, y] for x in range(w) for y in range(h))
        low = _otsu(values)
        high = values[-max(1, len(values) // 200)]
        thr = low + (255 - low) * INK
        straight = strip.transform((w, h), Image.AFFINE, (1, -SLANT, SLANT * h / 2, 0, 1, 0), Image.BILINEAR)
        sp = straight.load()
        ink = [[sp[x, y] > thr for y in range(h)] for x in range(w)]
        cols = [sum(c) for c in ink]

        runs, start = [], None
        for x, n in enumerate(cols + [0]):
            if n and start is None:
                start = x
            elif not n and start is not None:
                runs.append((start, x))
                start = None

        def tall(r):           # the panel's edge: ink running (nearly) the whole height
            ys = [y for x in range(*r) for y in range(h) if ink[x][y]]
            return max(ys) - min(ys) + 1 >= h * 0.9
        runs = [r for r in runs if sum(cols[r[0]:r[1]]) >= 3 and r[1] < w - 3 and not tall(r)]
        if not runs:
            return []
        rows = [y for a, b in runs for x in range(a, b) for y in range(h) if ink[x][y]]
        top, bottom = min(rows), max(rows) + 1
        text_h = bottom - top
        # characters of the number are close; the gap after ¤ is wider
        groups = [[runs[0]]]
        for prev, r in zip(runs, runs[1:]):
            if r[0] - prev[1] > text_h * 0.35:
                groups.append([])
            groups[-1].append(r)

        pieces = []
        for a, b in groups[-1]:                       # split touching digits at their thinnest columns
            n = max(1, round((b - a) / (ADVANCE * text_h)))
            cuts = [a]
            for i in range(1, n):
                at = a + (b - a) * i / n
                near = range(max(a + 1, int(at - 3)), min(b - 1, int(at + 3)) + 1)
                cuts.append(min(near, key=lambda x: (cols[x], abs(x - at))))
            cuts.append(b)
            pieces += list(zip(cuts, cuts[1:]))

        span = max(1, high - low)
        grey = straight.point(lambda v: 0 if v <= low else min(255, (v - low) * 255 // span))
        out = []
        for x0, x1 in pieces:
            small = grey.crop((x0 - 1, top - 1, x1 + 1, bottom + 1)).resize((GW, GH), Image.BILINEAR)
            out.append({"g": "".join("%x" % (v >> 4) for v in small.getdata()),
                        "rw": round((x1 - x0) / text_h, 3)})
        return out

    # ------------------------------------------------------------ reading
    def classify(self, g):
        """(character, distance, distance to the nearest other character)."""
        best = {}
        for t in self.glyphs:
            d = _distance(g, t)
            if d < best.get(t["c"], 9.0):
                best[t["c"]] = d
        if not best:
            return None, 9.0, 9.0
        ranked = sorted(best.items(), key=lambda kv: kv[1])
        return ranked[0][0], ranked[0][1], ranked[1][1] if len(ranked) > 1 else 9.0

    def read(self, glyphs, step=None):
        """(text, value, sure) for cut glyphs. Sure: every digit 0-9 has been seen, each glyph is close to a saved
        one and clearly closer than to any other character, the text looks like a number (and is a multiple of
        step, when given)."""
        if not glyphs or not self.glyphs:
            return "", None, False
        chars, sure = [], DIGITS <= set(self.known())
        for g in glyphs:
            c, d, other = self.classify(g)
            chars.append(c or "?")
            sure = sure and c is not None and d <= MATCH_LIMIT and other - d >= MARGIN
        text = "".join(chars)
        value = int(text.replace(",", "")) if NUMBER.match(text) else None
        sure = sure and value is not None and (not step or value % step == 0)
        return text, value, sure

    # ------------------------------------------------------------ learning
    def learn(self, glyphs, value, tag=""):
        """Save the cut glyphs of a number known for sure (an int, shown by the game as 1,234,567). tag names where
        it came from (a contract), so it can be taken back with forget(). Returns True when the glyphs matched the
        digits one by one."""
        if not glyphs or value is None:
            return False
        text = f"{int(value):,}"
        if len(text) != len(glyphs):
            return False             # cut into a different number of pieces: don't guess
        n = max((t.get("n", 0) for t in self.glyphs), default=0)
        for c, g in zip(text, glyphs):
            same = [t for t in self.glyphs if t["c"] == c]
            if any(_distance(g, t) < 0.02 for t in same):
                continue             # already have one just like it
            if len(same) >= MAX_PER_CHAR:
                self.glyphs.remove(min(same, key=lambda t: t.get("n", 0)))     # the oldest goes
            n += 1
            self.glyphs.append({"c": c, "g": g["g"], "rw": g["rw"], "n": n, "tag": tag})
        return True

    def forget(self, tag):
        """Take back what was learned under tag (e.g. a reward the player typed that the payout showed was wrong)."""
        before = len(self.glyphs)
        self.glyphs = [t for t in self.glyphs if not tag or t.get("tag") != tag]
        return before - len(self.glyphs)


def _distance(a, b):
    ga, gb = a["g"], b["g"]
    grey = sum(abs(int(x, 16) - int(y, 16)) for x, y in zip(ga, gb)) / (15 * GW * GH)
    return grey + 0.5 * abs(a["rw"] - b["rw"])


def _otsu(values):
    hist = [0] * 256
    for v in values:
        hist[v] += 1
    total, sum_all = len(values), sum(i * h for i, h in enumerate(hist))
    best, best_t, w0, s0 = -1.0, 127, 0, 0.0
    for t in range(256):
        w0 += hist[t]
        if w0 == 0:
            continue
        w1 = total - w0
        if w1 == 0:
            break
        s0 += t * hist[t]
        m0, m1 = s0 / w0, (sum_all - s0) / w1
        between = w0 * w1 * (m0 - m1) ** 2
        if between > best:
            best, best_t = between, t
    return max(best_t, 90)

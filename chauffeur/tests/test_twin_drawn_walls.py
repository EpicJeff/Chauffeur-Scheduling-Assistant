"""Invented plan sheets scored by centreline length. Run from chauffeur/."""

import math
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.twin_drawn_walls import _Lines, _Wall, _choose, _confidence, _select, find


SCALES = (15, 24, 36)


class Plan:
    def __init__(self, scale, size=(49, 37), paper=255, ink=20):
        self.scale = scale
        self.ink = ink
        self.image = Image.new("L", self.point(size), paper)
        self.draw = ImageDraw.Draw(self.image)
        self.walls = []

    def point(self, point):
        return tuple(round(value * self.scale) for value in point)

    def line(self, first, last, *, ink=None, width=1):
        self.draw.line((self.point(first), self.point(last)),
                       fill=self.ink if ink is None else ink, width=width)

    def wall(self, axis, position, start, end, *, inches=6, style="pair", fill=None):
        def xy(along, across):
            return (along, across) if axis == 0 else (across, along)

        half = max(2, round(inches * self.scale / 24))
        centre = round(position * self.scale)
        p0, p1 = (centre - half) / self.scale, (centre + half) / self.scale
        if style == "solid":
            self.draw.rectangle((self.point(xy(start, p0)), self.point(xy(end, p1))),
                                fill=self.ink if fill is None else fill)
        else:
            for face in (p0, p1):
                self.line(xy(start, face), xy(end, face))
            if style == "hatched":
                for step in range(1, int((end - start) * 3)):
                    x = start + step / 3
                    self.line(xy(x - 0.2, p0), xy(x + 0.2, p1), ink=135)
        self.walls.append({"from": self.point(xy(start, position)),
                           "to": self.point(xy(end, position))})

    def rooms(self, styles=("pair",), fill=None):
        for index, (axis, position, start, end) in enumerate([
            (0, 7, 8, 39), (0, 29, 8, 39), (1, 8, 7, 29), (1, 39, 7, 29),
            (0, 17, 8, 39), (1, 23, 7, 29), (1, 31, 17, 29),
        ]):
            self.wall(axis, position, start, end, style=styles[index % len(styles)],
                      fill=fill)


def length(row):
    return math.dist(row["from"], row["to"])


def coverage(rows, targets, scale):
    matched = 0
    for row in rows:
        x, y = row["from"]
        dx, dy = np.subtract(row["to"], row["from"]) / length(row)
        tolerance = scale / 6
        spans = []
        for target in targets:
            offsets = [((tx - x) * dx + (ty - y) * dy, (ty - y) * dx - (tx - x) * dy)
                       for tx, ty in (target["from"], target["to"])]
            if max(abs(p[1]) for p in offsets) > tolerance:
                continue
            start, end = sorted(p[0] for p in offsets)
            start, end = max(0, start), min(length(row), end)
            if start < end:
                spans.append((start, end))
        previous = 0
        for start, end in sorted(spans):
            matched += max(0, end - max(previous, start))
            previous = max(end, previous)
    total = sum(map(length, rows))
    return matched / total if total else float(not targets)


def naive_pairs(image, scale):
    """Baseline pairs every long parallel ink run after bridging typical dashes."""
    result = []
    ink = np.asarray(image) < 140
    for axis, mask in enumerate((ink, ink.T)):
        runs = []
        for at, line in enumerate(mask):
            occupied = np.flatnonzero(line)
            for segment in np.split(occupied, np.where(np.diff(occupied) > .9 * scale)[0] + 1):
                if len(segment) and segment[-1] - segment[0] >= 1.5 * scale:
                    runs.append((at, segment[0], segment[-1]))
        for index, (at, start, end) in enumerate(runs):
            for other, other_start, other_end in runs[index + 1:]:
                if other - at > 14 * scale / 12:
                    break
                first, last = max(start, other_start), min(end, other_end)
                if other - at < 3.5 * scale / 12 or last - first < 1.5 * scale:
                    continue
                mid = (at + other) / 2
                points = [(first, mid), (last, mid)]
                if axis:
                    points = [p[::-1] for p in points]
                result.append(dict(zip(("from", "to"), points)))
    return result


def check(name, plan, *, degraded=False, naive=False, box=None, image=None):
    image = plan.image if image is None else image
    got = find(image, plan.scale, box=box)
    precision = coverage(got, plan.walls, plan.scale)
    recall = coverage(plan.walls, got, plan.scale)
    baseline = ""
    if naive:
        guesses = naive_pairs(image, plan.scale)
        p = coverage(guesses, plan.walls, plan.scale)
        r = coverage(plan.walls, guesses, plan.scale)
        baseline = f"  naive={p:.4f}/{r:.4f}"
        assert p < .95 or r < .95, (name, p, r)
    print(f"{name} @ {plan.scale} px/ft  precision={precision:.4f} recall={recall:.4f}{baseline}")
    min_p, min_r = (.90, .85) if degraded else (.95, .95)
    assert precision >= min_p and recall >= min_r, (name, got)
    for row in got:
        assert set(row) == {"from", "to", "thickness", "style", "confidence"}
        assert all(isinstance(v, float) for key in ("from", "to") for v in row[key])
        assert 0 <= row["confidence"] <= 1
    return got


def test_styles():
    for scale in SCALES:
        for styles, expected in [
            (("pair",), {"pair"}), (("solid",), {"solid"}),
            (("hatched",), {"pair"}), (("pair", "solid"), {"pair", "solid"}),
        ]:
            plan = Plan(scale)
            plan.rooms(styles, fill=150)
            got = check("+".join(styles), plan)
            assert {row["style"] for row in got} == expected


def test_skew():
    for scale in SCALES:
        for degrees in (.7, -2.5, 3):
            plan = Plan(scale)
            plan.rooms(("pair", "solid"), fill=150)
            centre = (np.asarray(plan.image.size) - 1) / 2
            a = math.radians(degrees)
            rotation = np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])
            for wall in plan.walls:
                for key in ("from", "to"):
                    wall[key] = centre + rotation @ (wall[key] - centre)
            rotated = plan.image.rotate(degrees, resample=Image.Resampling.BILINEAR, fillcolor=255)
            check(f"skew {degrees:+g}", plan, image=rotated, degraded=True)


def test_faint_scan():
    for scale in SCALES:
        plan = Plan(scale, paper=235, ink=170)
        plan.rooms()
        width, height = plan.image.size
        rng = np.random.default_rng(19)
        pixels = np.asarray(plan.image).astype(np.float32)
        pixels += np.linspace(-21, 15, width)
        pixels += np.linspace(4, -8, height)[:, None]
        pixels += rng.normal(0, 5, pixels.shape)
        pixels[rng.random(pixels.shape) < .006] -= 70
        noisy = Image.fromarray(pixels.clip(0, 255).astype(np.uint8))
        check("faint 1 px", plan, image=noisy, degraded=True)


def test_dashes():
    for scale in SCALES:
        plan = Plan(scale)
        plan.rooms()
        for at in (12, 12.5, 22):
            for x in np.arange(4, 45, 1.45):
                plan.line((x, at), (x + .98, at))
        for y in np.arange(4, 33, .95):
            for x in (28, 28.5):
                plan.line((x, y), (x, y + .74))
        got = check("roof dashes", plan, naive=True)
        assert len(got) == len(plan.walls), got


def test_dimensions():
    for scale in SCALES:
        plan = Plan(scale)
        plan.rooms()
        at = 7 - .25 - 5 / 12
        plan.line((6, at), (41, at))
        for x in (8, 15, 23, 31, 39):
            plan.line((x - .16, at + .16), (x + .16, at - .16))
            plan.line((x, at - .24), (x, 6.65))
            plan.draw.text(plan.point((x + .2, at - .9)), "12'-3\"", fill=plan.ink)
        got = check("dimension string", plan, naive=True)
        assert len(got) == len(plan.walls), got


def test_stairs():
    for scale in SCALES:
        for stringers in (False, True):
            plan = Plan(scale)
            plan.rooms()
            plan.wall(1, 14, 14, 27)
            for y in np.arange(15, 25.5, .75):
                plan.line((14.25, y), (18.25, y))
            if stringers:
                plan.line((14.25, 15), (14.25, 24.75))
                plan.line((18.25, 15), (18.25, 24.75))
            got = check(f"stairs stringers={stringers}", plan, naive=True)
            assert len(got) == len(plan.walls), got


def test_wall_in_repeat():
    for scale in SCALES:
        plan = Plan(scale)
        plan.wall(0, 8, 9, 14)
        plan.wall(1, 9, 4, 8)
        plan.wall(1, 14, 4, 8)
        # In this detail the two faces and the treads share the same extent
        # and pitch. Only the wall meets perpendicular walls from outside.
        for step in range(14):
            plan.line((9, 8.75 + step * .5), (14, 8.75 + step * .5))
        got = check("wall within stair repeat", plan)
        assert len(got) == len(plan.walls), got
        assert next(row for row in got if row["from"][1] == row["to"][1])["confidence"] < .8


def test_tile_shelf_counter():
    for scale in SCALES:
        plan = Plan(scale)
        plan.rooms()
        for x in np.arange(26, 30.51, .5):
            plan.line((x, 19), (x, 24))
        for y in np.arange(19, 24.01, .5):
            plan.line((26, y), (30.5, y))
        plan.line((8.25, 17.7), (22.75, 17.7))
        plan.draw.rectangle((plan.point((8.25, 9)), plan.point((10.25, 15))),
                            outline=plan.ink)
        plan.line((10.75, 8), (10.75, 16))
        got = check("tile, shelf and counter", plan, naive=True)
        assert len(got) == len(plan.walls), got


def test_openings_and_junctions():
    for scale in SCALES:
        plan = Plan(scale)
        for start, end in ((6, 17), (20, 32), (35, 42)):
            plan.wall(0, 17, start, end)
        plan.wall(1, 26, 8, 26)
        plan.wall(1, 10, 17, 26)
        plan.wall(0, 25, 6, 42)
        plan.draw.arc((*plan.point((14, 14)), *plan.point((20, 20))), 270, 360,
                      fill=plan.ink)
        for y in (25 - .09, 25 + .09):
            plan.line((31, y), (34, y))
        # A short scanning dropout in both wall faces and a slanted non-wall.
        plan.draw.rectangle((plan.point((37, 16.6)), plan.point((37.19, 17.4))),
                            fill=255)
        plan.line((32, 5), (41, 14))
        plan.line((32.35, 4.65), (41.35, 13.65))
        got = check("openings, dropout, T and X", plan)
        horizontal = [row for row in got if abs(row["from"][1] - 17 * scale) < scale / 6
                      and abs(row["to"][1] - row["from"][1]) < 1]
        assert len(horizontal) == 3, horizontal
        for row in horizontal:
            assert all(not (row["from"][0] < gap * scale < row["to"][0]) for gap in (18.5, 33.5))


def test_border_and_title():
    for scale in SCALES:
        for attached in (True, False):
            plan = Plan(scale)
            plan.rooms()
            for start, end in [((.8, .8), (48.2, 36.2)), ((1.4, 1.4), (47.6, 35.6))]:
                plan.draw.rectangle((plan.point(start), plan.point(end)), outline=plan.ink)
            right, bottom = (47.6, 35.6) if attached else (46, 34.8)
            for y in (31, 32.2, 32.7, 33.4, bottom):
                plan.line((33, y), (right, y))
            for x in (33, 39, 42, 42.6, 45, right):
                plan.line((x, 31), (x, bottom))
            plan.draw.text(plan.point((34, 31.1)), "SECTION A", fill=plan.ink)
            got = check(f"border and title attached={attached}", plan)
            assert len(got) == len(plan.walls), got


def test_box_modes_and_invalid():
    plan = Plan(24)
    plan.wall(0, 10, 3, 26)
    plan.wall(1, 37, 6, 28)
    plan.walls.pop()
    plan.walls[0]["from"] = plan.point((5, 10))
    box = (*plan.point((5, 6)), *plan.point((31, 15)))
    transparent = Image.new("RGBA", plan.image.size, (0, 0, 0, 0))
    transparent.putalpha(plan.image.point(lambda grey: 255 - grey))
    got = check("crop RGBA", plan, box=box, image=transparent)
    assert got == find(transparent, 24, box=box)
    for mode in ("1", "P", "RGB", "CMYK"):
        assert find(plan.image.convert(mode), 24, box=box) == got, mode
    for mode, pixels in (("I;16", np.asarray(plan.image, dtype=np.uint16) * 257),
                         ("F", np.asarray(plan.image, dtype=np.float32) / 255)):
        grayscale = Image.fromarray(pixels)
        assert grayscale.mode == mode
        assert find(grayscale, 24, box=box) == got
    for mode in ("LA", "La", "RGBa"):
        assert find(transparent.convert("LA" if mode == "La" else "RGBA").convert(mode),
                    24, box=box) == got
    for bad_scale in (None, 0, -1, math.inf, math.nan):
        assert find(plan.image, bad_scale) == []
    for bad_box in ((-1, 0, 9, 9), (0, 0, 9999, 20), (0, 0, 1, 0), (0, 0, 20)):
        assert find(plan.image, 24, box=bad_box) == []
    assert find(Image.new("L", (0, 0)), 24) == []
    assert find(Image.new("L", (50, 50), 0), 24) == []


def test_confidence():
    plan = Plan(24)
    for at in (7, 13, 19):
        plan.wall(0, at, 6, 22)
    plan.wall(0, 25, 6, 22)
    plan.draw.rectangle((plan.point((14, 24.6)), plan.point((14.19, 25.4))), fill=255)
    plan.wall(0, 31, 6, 8, inches=12)
    got = check("confidence and thickness", plan)
    assert len(got) == 5
    assert got[0]["confidence"] > got[3]["confidence"] > got[4]["confidence"]
    assert got[0]["thickness"] == 12 and got[4]["thickness"] == 24


def crowded_plan(scale, degrees):
    plan = Plan(scale, size=(66, 55))
    for axis, at, start, end in (
        (0, 8, 8, 48), (0, 38, 8, 48), (1, 8, 8, 38), (1, 48, 8, 38),
        (1, 22, 8, 19), (1, 36, 23, 38), (1, 31, 8, 19),
        (0, 28, 8, 26), (0, 28, 29, 48), (0, 15, 36, 48),
        (0, 21, 10, 24), (0, 21, 27, 27 + 8 / 12), (0, 21, 31, 47),
    ):
        plan.wall(axis, at, start, end, inches=4)

    # Cabinet runs and appliance lines, the closet shelf and its front lip.
    for start, end, at in ((10, 19, 8), (37, 44, 15), (37, 46, 28)):
        back, front = at + 2 / 12, at + 2.15
        plan.draw.rectangle((plan.point((start, back)), plan.point((end, front))), outline=plan.ink)
        plan.line((start + .55, front + .55), (end - .55, front + .55))
        plan.line((start + 1.1, front - .7), (end - 1.2, front - .7))
    plan.line((35, 22.75), (44, 22.75))
    plan.line((35, 23.2), (44, 23.2))
    # Two opening ends without perpendicular walls. Dimension strings end at
    # extension lines and cross nearby ink where they compete with a true face.
    for at, start, end, offset in ((21, 20, 25, 9), (21, 31, 38, 11), (38, 24, 36, 13)):
        y = at + (2 + offset) / 12
        plan.line((start, y), (end, y))
        for x in (start, (start + end) / 2, end):
            plan.line((x - .15, y + .15), (x + .15, y - .15))
            plan.line((x, y - .65), (x, y + .25))
        plan.draw.text(plan.point((start + .8, y + .16)), '8\'-6"', fill=plan.ink)

    # One flight has a break and an arrow over it; several treads are clipped.
    for i in range(11):
        y = 24 + i * 11 / 12
        left = 14 if i not in (3, 4, 7) else 15.1 + .2 * (i % 3)
        right = 19.5 if i not in (2, 5, 8) else 18.4 - .25 * (i % 3)
        plan.line((left, y), (right, y))
    for x in (14, 19.5):
        plan.line((x, 24), (x, 24 + 10 * 11 / 12))
    plan.line((13.8, 27.2), (19.7, 30.1))
    plan.line((16.8, 24.4), (16.8, 32.8))
    plan.line((16.8, 32.8), (16.5, 32.2))
    plan.line((16.8, 32.8), (17.1, 32.2))
    for y in (39.16, 40.16, 41.16):
        plan.line((11, y), (18, y))
    for x in (11, 18):
        plan.line((x, 38.16), (x, 41.16))

    # Open leaf outlines, nearby casing, and arcs. The eight-inch pier above
    # is genuine wall ink. An equally short loose pair has no wall to support it.
    for x, width in ((24, 3), (27 + 8 / 12, 3 + 4 / 12)):
        plan.draw.rectangle((plan.point((x, 21)), plan.point((x + .15, 21 + width))),
                            outline=plan.ink)
        plan.line((x - .34, 21.15), (x - .34, 21 + width - .12))
        plan.draw.arc((*plan.point((x - width, 21 - width)),
                       *plan.point((x + width, 21 + width))), 0, 90, fill=plan.ink)
    plan.wall(0, 46, 11, 11 + 8 / 12, inches=4)
    plan.walls.pop()

    # Thick grey strokes of a large E, L, I, H in the sheet's title.
    for x, y, dx, dy in ((35, 46, .36, 2.6), (35, 46, 1.4, .36), (35, 47.1, 1.3, .36),
                         (35, 48.24, 1.4, .36), (37, 46, .36, 2.6), (37, 48.24, 1.45, .36),
                         (39.2, 46, .36, 2.6), (40.6, 46, .36, 2.6), (42, 46, .36, 2.6),
                         (40.6, 47.1, 1.76, .36)):
        plan.draw.rectangle((plan.point((x, y)), plan.point((x + dx, y + dy))), fill=145)

    if degrees:
        centre = (np.asarray(plan.image.size) - 1) / 2
        a = math.radians(degrees)
        rotation = np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])
        for wall in plan.walls:
            for key in ("from", "to"):
                wall[key] = centre + rotation @ (wall[key] - centre)
        plan.image = plan.image.rotate(degrees, resample=Image.Resampling.BILINEAR, fillcolor=255)
    return plan


def crowded_scores(scale, degrees):
    plan = crowded_plan(scale, degrees)
    started = perf_counter()
    rows = find(plan.image, scale)
    duration = perf_counter() - started
    confident = [row for row in rows if row["confidence"] >= .6]
    scores = (coverage(rows, plan.walls, scale), coverage(plan.walls, rows, scale),
              coverage(confident, plan.walls, scale), coverage(plan.walls, confident, scale))
    print(f"crowded {degrees:+g} @ {scale} px/ft  {duration:.3f} s  "
          f"precision={scores[0]:.4f} recall={scores[1]:.4f}  "
          f"confidence >= .6 precision={scores[2]:.4f} recall={scores[3]:.4f}")
    return scores, rows, plan


def test_crowded_plan():
    for scale in (24, 33):
        for degrees in (0, .15, -.3):
            scores, rows, plan = crowded_scores(scale, degrees)
            assert all(actual >= minimum for actual, minimum in zip(scores, (.85, .93, .95, .88))), scores
            long_wall, pier = plan.walls[0], plan.walls[11]
            high = [row for row in rows if row["confidence"] >= .8]
            assert coverage([long_wall], high, scale) >= .95
            short = [row for row in rows if length(row) < 1.5 * scale]
            assert len(short) == 1 and coverage([pier], short, scale) >= .75, short
            assert sum(coverage([row], [long_wall], scale) >= .9 for row in rows) == 1


def test_long_wall_beats_contacted_pair():
    for scale in (24, 33):
        plan = Plan(scale)
        plan.wall(0, 10, 7, 28, inches=4)
        plan.wall(0, 20, 7, 28, inches=4)
        plan.wall(1, 16, 11.08, 17, inches=4)
        plan.wall(1, 20, 11.08, 17, inches=4)
        plan.line((16, 11.08), (20, 11.08))
        rows = check("long wall beside a line with contacts", plan)
        assert coverage(plan.walls[:1], [row for row in rows if row["confidence"] >= .8], scale) >= .95


def test_selection_keeps_both_remainders():
    scale = 24
    # Two better-supported candidates overlap the long pair at different spots.
    # The narrowest uncovered gap is below the normal minimum for a remainder.
    pair = _Wall(100, 112, 100, 600, 1, "pair")
    solid = [_Wall(108, 120, start, end, 1, "solid") for start, end in ((200, 300), (325, 400))]
    rows, _ = _choose([[pair, *solid], []], [_Lines([]), _Lines([])], scale)
    assert [(row.start, row.end) for row in rows if row.style == "pair"] == [(100, 200), (400, 600)]


def test_clipped_shared_face_confidence():
    scale = 24
    better = _Wall(100, 108, 130, 545, 1, "pair", contacts=(1, 1), faces=(0, 1), common=1)
    weaker = _Wall(108, 117, 100, 650, .86, "pair", faces=(1, 2), common=.95)
    accepted = _select([better, weaker], scale)
    assert [(wall.start, wall.end) for wall in accepted] == [(130, 545), (545, 650)]
    assert _confidence(accepted[0], scale) >= .8
    assert _confidence(accepted[1], scale) < .6


def test_touching_tracks_merge_without_filling_gaps():
    tracks = [_Wall(low, low + 8, start, end, 1, "pair") for low, start, end in (
        (100, 100, 220), (102, 200, 340), (101, 341, 450), (101, 500, 630),
    )]
    rows = sorted(_select(tracks, 24), key=lambda wall: wall.start)
    assert [(wall.start, wall.end) for wall in rows] == [(100, 450), (500, 630)]


def test_long_rare_thickness_stays_below_cutoff():
    plan = Plan(24)
    for at in (6, 10, 14, 18, 22):
        plan.wall(0, at, 6, 28, inches=4)
    plan.wall(0, 28, 6, 22, inches=13)
    rows = check("long wall of rare thickness", plan)
    assert len(rows) == 6 and all(row["confidence"] >= .8 for row in rows[:5])
    assert rows[-1]["confidence"] < .6


def test_short_pieces_use_only_long_carriers():
    for scale in (24, 33):
        plan = Plan(scale)
        plan.wall(0, 12, 3, 18, inches=4)
        plan.wall(0, 12, 21.2, 21.66, inches=4)
        for at, start, end, inches in ((12, 23, 23.8, 7), (12.22, 24, 24.8, 4), (12, 27, 28.46, 4)):
            plan.wall(0, at, start, end, inches=inches)
            plan.walls.pop()
        got = check("short pairs beside a carrier", plan)
        assert len(got) == 2 and length(got[1]) < 1.5 * scale, got


def _memory():
    if sys.platform != "win32":
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        peak *= 1 if sys.platform == "darwin" else 1024
        return peak, peak

    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (field, ctypes.c_size_t) for field in (
                "peak", "current", "quota_peak_paged", "quota_paged",
                "quota_peak_non_paged", "quota_non_paged", "pagefile", "peak_pagefile")
        ]

    current_process = ctypes.windll.kernel32.GetCurrentProcess
    current_process.restype = wintypes.HANDLE
    process_memory = ctypes.windll.psapi.GetProcessMemoryInfo
    process_memory.argtypes = (wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD)
    counters = Counters()
    counters.size = ctypes.sizeof(counters)
    assert process_memory(current_process(), ctypes.byref(counters), counters.size)
    return counters.current, counters.peak


def _large_page():
    plan = Plan(36, size=(200, 4800 / 36))
    for offset_y in (0, 36, 72, 104):
        for offset_x in (0, 48, 96, 144):
            for axis, at, start, end in [
                (0, 4, 4, 39), (0, 25, 4, 39), (0, 15, 4, 39),
                (1, 4, 4, 25), (1, 39, 4, 25), (1, 19, 4, 25),
            ]:
                cross, along = (offset_x, offset_y) if axis else (offset_y, offset_x)
                plan.wall(axis, at + cross, start + along, end + along,
                          style="solid" if at == 19 else "pair")
    # A skewed master includes the cost of rectifying all 34.56 million pixels.
    degrees = -1.4
    origin = (np.asarray(plan.image.size) - 1) / 2
    a = math.radians(degrees)
    rotation = np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])
    for wall in plan.walls:
        for key in ("from", "to"):
            wall[key] = origin + rotation @ (wall[key] - origin)
    plan.image = plan.image.rotate(degrees, resample=Image.Resampling.BILINEAR, fillcolor=255)
    before, _ = _memory()
    start = perf_counter()
    got = find(plan.image, 36)
    duration = perf_counter() - start
    _, peak = _memory()
    extra = max(0, peak - before) / 1_000_000
    precision = coverage(got, plan.walls, 36)
    recall = coverage(plan.walls, got, 36)
    print(f"7200x4800  {duration:.3f} s  {extra:.1f} MB extra peak RSS  "
          f"precision={precision:.4f} recall={recall:.4f}")
    # About 3 s on an idle PC; the room above that is for a busy one.
    assert duration < 12 and extra < 600, (duration, extra)
    assert precision >= .95 and recall >= .95, (precision, recall)


def test_large_page():
    subprocess.run([sys.executable, "-B", __file__, "--large"], check=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--large"]:
        _large_page()
    else:
        for test in [
            test_styles, test_skew, test_faint_scan, test_dashes, test_dimensions,
            test_stairs, test_wall_in_repeat, test_tile_shelf_counter, test_openings_and_junctions,
            test_border_and_title, test_box_modes_and_invalid, test_confidence,
            test_long_wall_beats_contacted_pair, test_selection_keeps_both_remainders,
            test_clipped_shared_face_confidence, test_touching_tracks_merge_without_filling_gaps,
            test_long_rare_thickness_stays_below_cutoff, test_short_pieces_use_only_long_carriers,
            test_crowded_plan, test_large_page,
        ]:
            test()
        print("All drawn wall checks passed.")

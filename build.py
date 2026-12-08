#!/usr/bin/env python3
"""build.py: make FiraGO Biscop, the fork of FiraGO for the Biscop.org library, from an upstream FiraGO TTF.

    python build.py FiraGO-Regular.ttf out/FiraGOBiscop-Regular.ttf [--fea out/x.fea]

FiraGO 1.001 (bBox Type, SIL OFL 1.1) has a glyph for every Hebrew point and
accent but positions them one at a time. This script keeps every outline and
every non-Hebrew feature, and gives the script `hebr` a new layout:

  GSUB (ccmp)  medial meteg (hataf + ZWJ + meteg), the orphan hiriq/sheva of
               Yerushalaim, furtive patah, stress-helper forms of the
               postpositive accents and of telisha gedola, the masora circle
               between letters (CGJ + circle), holam floating onto a quiescent
               alef.
  GPOS (mark, mkmk)  every mark attached to its letter by FiraGO's own anchors;
               marks below (and marks above) chained right to left in the order
               of the text; the group centred; narrow letters widened; holam,
               the prepositive and postpositive accents kept clear of the rest.

Besides the Hebrew: the critical signs of the Greek New Testament (apparatus) and the letters and
signs of transliteration (transliteration), drawn or composed from FiraGO's own outlines.

Everything is computed from the font's own outlines and anchors, so the same
script serves every weight. See README.md for the encoding it expects.
"""
import sys, io, argparse, math, re
from collections import defaultdict
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otTables as ot
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.reverseContourPen import ReverseContourPen
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.basePen import decomposeQuadraticSegment
from fontTools.pens.boundsPen import BoundsPen
from fontTools.misc.transform import Transform
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString

FAMILY_OLD = "FiraGO"
FAMILY_NEW = "FiraGO Biscop"
VERSION_NOTE = "Biscop 0.6"

G = 30          # gap between neighbouring marks
TOL = 12        # shifts and widenings smaller than this are not made
OVER = 20       # how far a group of accents may overhang its letter's edge
Q = 20          # quantum for the solver's shifts and widenings

u = lambda cp: "uni%04X" % cp
VOWELS = [u(c) for c in (0x5B0, 0x5B1, 0x5B2, 0x5B3, 0x5B4, 0x5B5, 0x5B6, 0x5B7, 0x5B8, 0x5BB, 0x5C7)]
BELOW_ACC = [u(c) for c in (0x591, 0x596, 0x59B, 0x5A2, 0x5A3, 0x5A4, 0x5A5, 0x5A6, 0x5A7, 0x5AA)]
METEG, LOWDOT, UPDOT, RAFE = u(0x5BD), u(0x5C5), u(0x5C4), u(0x5BF)
PRE_BELOW = [u(0x59A), u(0x5AD)]
ABOVE_ACC = [u(c) for c in (0x593, 0x594, 0x595, 0x597, 0x598, 0x59C, 0x59E, 0x59F, 0x5A1, 0x5A8, 0x5AB, 0x5AC, 0x5AF,
                            0x307, 0x308, 0x30A, 0xFB1E)]
POST = [u(c) for c in (0x592, 0x599, 0x5A9, 0x5AE)]
TG, MUQDAM = u(0x5A0), u(0x59D)
HOLAM, HHASER, DAGESH, SHIN, SIN = u(0x5B9), u(0x5BA), u(0x5BC), u(0x5C1), u(0x5C2)
STRIKE = u(0x336)
CGJ, ZWJ = u(0x34F), u(0x200D)
HATAFS = [u(0x5B1), u(0x5B2), u(0x5B3)]
VAVS = [u(0x5D5), u(0xFB35)]
ALEFS = [u(0x5D0)]
LAMEDS = [u(0x5DC), u(0xFB3C)]
GUTT = [u(0x5D7), u(0x5E2), u(0x5D4), u(0xFB34)]


# ---------------------------------------------------------------- outlines

def bounds(font, name):
    bp = BoundsPen(font.getGlyphSet())
    font.getGlyphSet()[name].draw(bp)
    return bp.bounds  # None for an empty glyph


def contours(font, name):
    """The glyph as a list of contours, each a list of pen operations."""
    rp = DecomposingRecordingPen(font.getGlyphSet())
    font.getGlyphSet()[name].draw(rp)
    out, cur = [], []
    for op, args in rp.value:
        cur.append((op, args))
        if op in ("closePath", "endPath"):
            out.append(cur)
            cur = []
    return out


def contour_bounds(c):
    xs, ys = [], []
    for op, args in c:
        for p in args:
            xs.append(p[0]); ys.append(p[1])
    return min(xs), min(ys), max(xs), max(ys)


def replay(c, pen):
    for op, args in c:
        getattr(pen, op)(*args)


def reach_below(font, name, thr):
    """The x-range of the glyph's ink at or below y = thr (curves sampled), or None."""
    xs = []
    def seg(p, q):
        for i in range(11):
            t = i / 10
            x, y = p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t
            if y <= thr:
                xs.append(x)
    for c in contours(font, name):
        cur = start = None
        for op, args in c:
            if op == "moveTo":
                cur = start = args[0]
            elif op == "lineTo":
                seg(cur, args[0]); cur = args[0]
            elif op == "qCurveTo":
                for c1, p2 in decomposeQuadraticSegment(args):
                    prev = cur
                    for i in range(1, 11):
                        t = i / 10
                        pt = ((1 - t) ** 2 * cur[0] + 2 * t * (1 - t) * c1[0] + t * t * p2[0],
                              (1 - t) ** 2 * cur[1] + 2 * t * (1 - t) * c1[1] + t * t * p2[1])
                        seg(prev, pt); prev = pt
                    cur = p2
            elif op == "closePath" and cur is not None and start is not None:
                seg(cur, start)
    return (min(xs), max(xs)) if xs else None


def add_glyph(font, name, glyph, adv):
    order = font.getGlyphOrder()
    if name not in order:
        order = order + [name]
        font.setGlyphOrder(order)
        font["glyf"].glyphOrder = order
    font["glyf"].glyphs[name] = glyph
    glyph.recalcBounds(font["glyf"])
    font["hmtx"][name] = (adv, getattr(glyph, "xMin", 0) if glyph.numberOfContours else 0)


def copy_glyph(font, src, name, t=Transform(), adv=None):
    pen = TTGlyphPen(None)
    for c in contours(font, src):
        replay(c, TransformPen(pen, t))
    add_glyph(font, name, pen.glyph(), font["hmtx"][src][0] if adv is None else adv)


def scaled_about_centre(font, src, name, k):
    x0, y0, x1, y1 = bounds(font, src)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    copy_glyph(font, src, name, Transform().translate(cx, cy).scale(k).translate(-cx, -cy))


def medial_meteg(font, hataf, name):
    """hataf vowel with the meteg between its two parts."""
    cs = sorted(contours(font, hataf), key=lambda c: contour_bounds(c)[0])
    reach, best, cut = contour_bounds(cs[0])[2], -1, 1
    for i in range(1, len(cs)):
        b = contour_bounds(cs[i])
        if b[0] - reach > best:
            best, cut = b[0] - reach, i
        reach = max(reach, b[2])
    left, right = cs[:cut], cs[cut:]
    lmax = max(contour_bounds(c)[2] for c in left)
    rmin = min(contour_bounds(c)[0] for c in right)
    m = bounds(font, METEG)
    gap = G * 0.8
    pen = TTGlyphPen(None)
    for c in left:
        replay(c, pen)
    for c in contours(font, METEG):
        replay(c, TransformPen(pen, Transform().translate(lmax + gap - m[0], 0)))
    shift = lmax + gap + (m[2] - m[0]) + gap - rmin
    for c in right:
        replay(c, TransformPen(pen, Transform().translate(shift, 0)))
    add_glyph(font, name, pen.glyph(), 0)


def yerah_ben_yomo(font):
    """FiraGO draws U+05AA like U+05A2 (atnah hafukh, an etnahta upside down: a cup on a stem).
    Yerah ben yomo is redrawn as a U, the new moon: two arms and a round bowl, in the stem's weight."""
    src, name = u(0x5A2), u(0x5AA)
    x0, y0, x1, y1 = bounds(font, src)
    pts = [p for c in contours(font, src) for op, args in c for p in args]
    foot = [p[0] for p in pts if p[1] == y0]
    t = max(foot) - min(foot)                     # the stem's thickness
    k = 0.5523
    cx, ro = (x0 + x1) / 2, (x1 - x0) / 2
    ri, cy = ro - t, y0 + ro
    pen = TTGlyphPen(None)
    slant = math.tan(math.radians(-font["post"].italicAngle))       # the Italics lean
    shear = Transform(1, 0, slant, 1, -slant * (y0 + y1) / 2, 0)
    qp = Cu2QuPen(ReverseContourPen(TransformPen(pen, shear)), 0.5)
    qp.moveTo((x0, y1))
    qp.lineTo((x0, cy))
    qp.curveTo((x0, cy - k * ro), (cx - k * ro, y0), (cx, y0))
    qp.curveTo((cx + k * ro, y0), (x1, cy - k * ro), (x1, cy))
    qp.lineTo((x1, y1))
    qp.lineTo((x1 - t, y1))
    qp.lineTo((x1 - t, cy))
    qp.curveTo((x1 - t, cy - k * ri), (cx + k * ri, y0 + t), (cx, y0 + t))
    qp.curveTo((cx - k * ri, y0 + t), (x0 + t, cy - k * ri), (x0 + t, cy))
    qp.lineTo((x0 + t, y1))
    qp.closePath()
    add_glyph(font, name, pen.glyph(), font["hmtx"][name][0])


# ---------------------------------------------------------------- critical signs

def _area(p):
    return sum(p[i][0] * p[(i + 1) % len(p)][1] - p[(i + 1) % len(p)][0] * p[i][1] for i in range(len(p))) / 2


def _stroke(pts, w):
    """A polyline of width w, mitred at its joints and cut square at its ends, as one polygon."""
    h, n = w / 2, len(pts)
    nrm = []
    for i in range(n - 1):
        dx, dy = pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]
        L = math.hypot(dx, dy)
        nrm.append((-dy / L, dx / L))
    left, right = [], []
    for i, (x, y) in enumerate(pts):
        if i == 0:
            mx, my = nrm[0]
        elif i == n - 1:
            mx, my = nrm[-1]
        else:
            (ax, ay), (bx, by) = nrm[i - 1], nrm[i]
            k = 1 / (1 + ax * bx + ay * by)
            mx, my = (ax + bx) * k, (ay + by) * k
        left.append((x + mx * h, y + my * h))
        right.append((x - mx * h, y - my * h))
    return left + right[::-1]


def _dot(cx, cy, r, n=16):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def _poly_glyph(font, name, outer, holes, adv):
    """Polygons in upright coordinates; the Italics shear them as FiraGO shears its own."""
    slant = math.tan(math.radians(-font["post"].italicAngle))
    pen = TTGlyphPen(None)
    for polys, sign in ((outer, -1), (holes, 1)):       # TrueType: outside clockwise
        for p in polys:
            if _area(p) * sign < 0:
                p = p[::-1]
            p = [(round(x + slant * y), round(y)) for x, y in p]
            pen.moveTo(p[0])
            for q in p[1:]:
                pen.lineTo(q)
            pen.closePath()
    add_glyph(font, name, pen.glyph(), int(round(adv)))


def apparatus(font, cmap_new):
    """The critical signs of the Nestle-Aland and SBL Greek New Testaments, U+2E00-2E0D, and the
    double square brackets U+27E6, 27E7 (also at U+301A, 301B). FiraGO has none of them. Drawn here
    from FiraGO's own measures: the square bracket gives the strokes, the cap height the size."""
    cm = font.getBestCmap()
    if 0x2E00 in cm or "bracketleft" not in font.getGlyphOrder():
        return
    slant = math.tan(math.radians(-font["post"].italicAngle))
    pts = [(x - slant * y, y) for c in contours(font, "bracketleft") for op, args in c for (x, y) in args]
    xs, ys = sorted(p[0] for p in pts), sorted(p[1] for p in pts)
    x0, x1, y0, y1 = xs[0], xs[-1], ys[0], ys[-1]
    t = min(x for x in xs if x > x0 + 4) - x0                 # the bracket's stem
    th = y1 - max(y for y in ys if y < y1 - 4)                # and its arm
    adv = font["hmtx"]["bracketleft"][0]

    # double brackets: the stem twice, a stem's width apart
    gap = max(t * 0.75, 10)
    d = t + gap
    outer = [(x1 + d, y1), (x0, y1), (x0, y0), (x1 + d, y0), (x1 + d, y0 + th), (x0 + 2 * t + gap, y0 + th),
             (x0 + 2 * t + gap, y1 - th), (x1 + d, y1 - th)]
    hole = [(x0 + t, y0 + th), (x0 + t + gap, y0 + th), (x0 + t + gap, y1 - th), (x0 + t, y1 - th)]
    A = adv + d
    mir = lambda p: [(A - x, y) for x, y in p]
    _poly_glyph(font, u(0x27E6), [outer], [hole], A)
    _poly_glyph(font, u(0x27E7), [mir(outer)], [mir(hole)], A)
    cmap_new.update({0x27E6: u(0x27E6), 0x27E7: u(0x27E7), 0x301A: u(0x27E6), 0x301B: u(0x27E7)})

    # raised signs
    cap = font["OS/2"].sCapHeight
    H = round(cap * 0.48)
    T, B = cap + 12, cap + 12 - H
    w = max(min(th * 0.64, H * 0.2), 8)
    r = max(w * 0.62, 7)
    sb = max(34, w * 0.6)                                        # side bearing
    W = round(H * 0.62)
    mid = (T + B) / 2

    def put(cp, outer, holes=()):
        lo = min(x for p in outer for x, y in p)
        hi = max(x for p in outer for x, y in p)
        sh = lambda p: [(x - lo + sb, y) for x, y in p]
        _poly_glyph(font, u(cp), [sh(p) for p in outer], [sh(p) for p in holes], hi - lo + 2 * sb)
        cmap_new[cp] = u(cp)

    flip = lambda polys: [[(-x, y) for x, y in p] for p in polys]
    corner = [(0, B), (0, T), (W, T), (W, T - w), (w, T - w), (w, B)]
    put(0x2E00, [corner])
    dx = w + 0.75 * w + r
    cw = max(W, dx + r)
    put(0x2E01, [[(0, B), (0, T), (cw, T), (cw, T - w), (w, T - w), (w, B)], _dot(dx, B + (T - w - B) * 0.45, r)])
    # the rounded bracket: a stem and an arm rising to the right
    ex = W * 0.92
    L = math.hypot(ex - w / 2, 0.42 * H)
    top = T - (w / 2) * (ex - w / 2) / L
    bend = [_stroke([(w / 2, B), (w / 2, top - 0.42 * H), (ex, top)], w)]
    put(0x2E02, bend)
    put(0x2E03, flip(bend))
    bd = bend + [_dot(w + 0.75 * w + r, B + r + H * 0.08, r)]
    put(0x2E04, bd)
    put(0x2E05, flip(bd))
    # the raised T
    Wt = H * 0.8
    tee = [(0, T), (Wt, T), (Wt, T - w), (Wt / 2 + w / 2, T - w), (Wt / 2 + w / 2, B), (Wt / 2 - w / 2, B),
           (Wt / 2 - w / 2, T - w), (0, T - w)]
    put(0x2E06, [tee])
    put(0x2E07, [tee, _dot(Wt / 2 + w / 2 + 0.75 * w + r, B + (T - w - B) * 0.45, r)])
    # the raised S and its mirror
    R = (H - w) / 4
    cu, cl = T - w / 2 - R, T - w / 2 - 3 * R
    arc = lambda cy, a0, a1, n=14: [(R * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
                                     cy + R * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]
    ess = [_stroke(arc(cu, 25, 270) + arc(cl, 90, -155)[1:], w)]
    put(0x2E09, ess)
    put(0x2E0A, flip(ess))
    ddx = R + w / 2 + 0.5 * w + r
    put(0x2E08, ess + [_dot(ddx, cu - R * 0.75, r), _dot(-ddx, cl + R * 0.75, r)])
    # the raised square
    q = H * 0.86
    put(0x2E0B, [[(0, T - q), (0, T), (q, T), (q, T - q)]], [[(w, T - q + w), (w, T - w), (q - w, T - w), (q - w, T - q + w)]])
    # the raised strokes
    k = (w / 2) * 0.55
    bar = [_stroke([(0, T - k), (H * 0.55, B + k)], w)]
    put(0x2E0C, bar)
    put(0x2E0D, flip(bar))


# ---------------------------------------------------------------- transliteration

def _markbase(font):
    for lk in font["GPOS"].table.LookupList.Lookup:
        for st in lk.SubTable:
            st = st.ExtSubTable if lk.LookupType == 9 else st
            if type(st).__name__ == "MarkBasePos":
                yield st


def latin_attach(font, base, mark):
    """Where FiraGO's own anchors put `mark` on `base`: the mark's offset as a component."""
    for st in _markbase(font):
        mk, bs = st.MarkCoverage.glyphs, st.BaseCoverage.glyphs
        if mark in mk and base in bs:
            r = st.MarkArray.MarkRecord[mk.index(mark)]
            a = st.BaseArray.BaseRecord[bs.index(base)].BaseAnchor[r.Class]
            if a is not None:
                return a.XCoordinate - r.MarkAnchor.XCoordinate, a.YCoordinate - r.MarkAnchor.YCoordinate
    return None


def compose(font, name, parts):
    pen = TTGlyphPen(None)
    for g, dx, dy in parts:
        for c in contours(font, g):
            replay(c, TransformPen(pen, Transform().translate(dx, dy)))
    add_glyph(font, name, pen.glyph(), font["hmtx"][parts[0][0]][0])


def mirrored(font, src, name, dx=0, dy=0, adv=None):
    """src mirrored left to right about the middle of its ink (the Italics keep their lean), then moved."""
    slant = math.tan(math.radians(-font["post"].italicAngle))
    pts = [(x - slant * y) for c in contours(font, src) for op, args in c for (x, y) in args]
    c2 = min(pts) + max(pts)
    t = Transform(1, 0, slant, 1, 0, 0).translate(dx + c2, dy).scale(-1, 1).transform(Transform(1, 0, -slant, 1, 0, 0))
    pen = TTGlyphPen(None)
    for c in contours(font, src):
        replay(c, ReverseContourPen(TransformPen(pen, t)))
    add_glyph(font, name, pen.glyph(), font["hmtx"][src][0] if adv is None else adv)


def transliteration(font, cmap_new):
    """Letters and signs of the transliteration of Hebrew, Arabic and Assyrian that FiraGO lacks, all
    made from its own outlines and set by its own anchors: prime and double prime; k, h, b, a, m and
    e with marks; the right half ring, the reversed comma, the centred half rings; four combining
    marks (U+0314, 032E, 0351, 0357), which attach as their nearest kin in FiraGO do."""
    cm, order = font.getBestCmap(), set(font.getGlyphOrder())
    slant = math.tan(math.radians(-font["post"].italicAngle))
    made_marks, made_bases = {}, {}                  # new glyph -> its kin (mark) or its letter (base)

    def new(cp):
        return cp not in cm and cp not in cmap_new

    for cp, src in ((0x2032, u(0x2B9)), (0x2033, u(0x2BA))):
        if new(cp) and src in order:
            copy_glyph(font, src, u(cp)); cmap_new[cp] = u(cp)
    # spacing signs
    if new(0x2BE) and u(0x2BF) in order:
        mirrored(font, u(0x2BF), u(0x2BE)); cmap_new[0x2BE] = u(0x2BE)
        x0, y0, x1, y1 = bounds(font, u(0x2BF))
        dy = font["OS/2"].sxHeight / 2 - (y0 + y1) / 2
        copy_glyph(font, u(0x2BF), u(0x2D3), Transform().translate(slant * dy, dy)); cmap_new[0x2D3] = u(0x2D3)
        mirrored(font, u(0x2BF), u(0x2D2), 0, dy); cmap_new[0x2D2] = u(0x2D2)
    if new(0x2BD) and "quoteright" in order:
        mirrored(font, "quoteright", u(0x2BD)); cmap_new[0x2BD] = u(0x2BD)
        cmap_new.setdefault(0x201B, u(0x2BD)) if new(0x201B) else None
    # combining marks, each with the middle of its ink where its kin's is
    def mid(g):
        b = bounds(font, g)
        return (b[0] + b[2]) / 2 - slant * (b[1] + b[3]) / 2
    def mark(cp, src, kin, flip=False, top=False):
        if not new(cp) or src not in order or kin not in order:
            return
        dy = bounds(font, kin)[3] - bounds(font, src)[3] if top else 0
        dx = mid(kin) - mid(src)                   # in upright measure
        if flip:
            mirrored(font, src, u(cp), dx, dy, adv=0)
        else:
            copy_glyph(font, src, u(cp), Transform().translate(dx + slant * dy, dy), adv=0)
        cmap_new[cp] = u(cp); made_marks[u(cp)] = kin
    mark(0x351, u(0x2BF), u(0x304))
    mark(0x357, u(0x2BF), u(0x304), flip=True)
    mark(0x314, u(0x313), u(0x313), flip=True)
    mark(0x32E, u(0x306), u(0x331), top=True)
    # the new marks join their kin's classes
    import copy
    for st in _markbase(font):
        mk = st.MarkCoverage.glyphs
        for g, kin in made_marks.items():
            if kin in mk and g not in mk:
                st.MarkArray.MarkRecord.append(copy.deepcopy(st.MarkArray.MarkRecord[mk.index(kin)]))
                mk.append(g)
        st.MarkArray.MarkCount = len(mk)
    # letters with marks
    todo = [(0x1E32, "K", "dotbelowcomb"), (0x1E33, "k", "dotbelowcomb"), (0x1E42, "M", "dotbelowcomb"),
            (0x1E43, "m", "dotbelowcomb"), (0x1E2A, "H", u(0x32E)), (0x1E2B, "h", u(0x32E)),
            (0x1E06, "B", u(0x331)), (0x1E07, "b", u(0x331)), (0x1E34, "K", u(0x331)), (0x1E35, "k", u(0x331)),
            (0x1E96, "h", u(0x331)), (0x1E28, "H", u(0x327)), (0x1E29, "h", u(0x327)),
            (0x1E00, "A", u(0x325)), (0x1E01, "a", u(0x325))]
    order = set(font.getGlyphOrder())
    for cp, base, mk in todo:
        if not new(cp) or base not in order or mk not in order:
            continue
        off = latin_attach(font, base, mk)
        if off is None:
            continue
        compose(font, u(cp), [(base, 0, 0), (mk, off[0], off[1])])
        cmap_new[cp] = u(cp); made_bases[u(cp)] = base
    for cp, base, ref, stack in ((0x1E17, "e", "o", "macronacutesingle"), (0x1E16, "E", "O", "macronacutesingle.case")):
        src = {0x1E17: u(0x1E53), 0x1E16: u(0x1E52)}[cp]
        if new(cp) and src in order and stack in order and font["glyf"][src].isComposite():
            a, b = latin_attach(font, base, u(0x304)), latin_attach(font, ref, u(0x304))
            if a and b:
                c = font["glyf"][src].components[1]
                compose(font, u(cp), [(base, 0, 0), (stack, c.x + a[0] - b[0], c.y + a[1] - b[1])])
                cmap_new[cp] = u(cp); made_bases[u(cp)] = base
    inherit(font, made_bases)
    cd = font["GDEF"].table.GlyphClassDef.classDefs
    for g in made_marks:
        cd[g] = 3
    for g in list(made_bases) + [u(c) for c in (0x2032, 0x2033, 0x2BE, 0x2BD, 0x2D2, 0x2D3)]:
        if g in font.getGlyphOrder():
            cd.setdefault(g, 1)


def inherit(font, made, shift=None):
    """New letters take the mark anchors and the class kerning of the letters they were made from.
    made: new glyph -> its letter; shift: new glyph -> how far its anchors move sideways."""
    import copy
    shift = shift or {}
    for st in _markbase(font):
        bs = st.BaseCoverage.glyphs
        for g, base in made.items():
            if base in bs and g not in bs:
                r = copy.deepcopy(st.BaseArray.BaseRecord[bs.index(base)])
                for an in r.BaseAnchor:
                    if an is not None and shift.get(g):
                        an.XCoordinate = int(round(an.XCoordinate + shift[g]))
                st.BaseArray.BaseRecord.append(r)
                bs.append(g)
        st.BaseArray.BaseCount = len(bs)
    for lk in font["GPOS"].table.LookupList.Lookup:
        for st in lk.SubTable:
            st = st.ExtSubTable if lk.LookupType == 9 else st
            if type(st).__name__ == "PairPos" and st.Format == 2:
                for g, base in made.items():
                    if base in st.Coverage.glyphs and g not in st.Coverage.glyphs:
                        st.Coverage.glyphs.append(g)
                        c1 = st.ClassDef1.classDefs.get(base)
                        if c1:
                            st.ClassDef1.classDefs[g] = c1
                    c2 = st.ClassDef2.classDefs.get(base)
                    if c2:
                        st.ClassDef2.classDefs[g] = c2


# ---------------------------------------------------------------- Coptic

def _bez(p0, c1, c2, p3, n=18):
    out = []
    for i in range(n + 1):
        t = i / n
        a, b, c, d = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3
        out.append((a * p0[0] + b * c1[0] + c * c2[0] + d * p3[0], a * p0[1] + b * c1[1] + c * c2[1] + d * p3[1]))
    return out


def coptic(font, cmap_new):
    """The Coptic alphabet, U+2C80-2CB1 and U+03E2-03EF, and the kai sign U+2CE4. Coptic is written
    in Greek uncials with seven letters from Demotic, and its small letters are small capitals; so
    most letters are FiraGO's own Greek and Cyrillic capitals and small capitals, some with a stem
    lengthened, and alfa, laula, mi, shei, khei, gangia and dei are drawn in their strokes."""
    import pathops
    cm, order = font.getBestCmap(), set(font.getGlyphOrder())
    if 0x2C80 in cm or 0x2C80 in cmap_new:
        return
    slant = math.tan(math.radians(-font["post"].italicAngle))
    shear = Transform(1, 0, slant, 1, 0, 0)
    gn = lambda cp: cm.get(cp)
    sc = lambda cp: (cm.get(cp) or "") + ".sc"
    made, shift = {}, {}

    def upr(g):                                   # the glyph's points, upright
        return [(x - slant * y, y) for c in contours(font, g) for op, args in c for (x, y) in args if args]

    def box(g):
        p = upr(g)
        return min(x for x, y in p), min(y for x, y in p), max(x for x, y in p), max(y for x, y in p)

    def stems(g):                                 # vertical and horizontal stroke of a T-shaped glyph
        p = upr(g)
        x0, y0, x1, y1 = box(g)
        foot = [x for x, y in p if abs(y - y0) < 2]
        ys = sorted({round(y) for x, y in p})
        return max(foot) - min(foot), y1 - max(y for y in ys if y < y1 - 3)

    def one(p):
        path = pathops.Path()
        pen = path.getPen()
        if _area(p) < 0:
            p = p[::-1]
        pen.moveTo(p[0])
        for q in p[1:]:
            pen.lineTo(q)
        pen.closePath()
        return pathops.simplify(path, fix_winding=True)

    def join(paths):
        out = paths[0]
        for p in paths[1:]:
            out = pathops.op(out, p, pathops.PathOp.UNION, fix_winding=True)
        return out

    def poly_path(polys, clip=None):
        path = join([one(p) for p in polys])
        if clip:
            path = pathops.op(path, one([(-3000, clip[0]), (3000, clip[0]), (3000, clip[1]), (-3000, clip[1])]),
                              pathops.PathOp.INTERSECTION, fix_winding=True)
        return path

    def make(cp, parts=(), paths=(), adv=None, ref=None, dx=0):
        """parts: FiraGO glyphs (already leaning in the Italics); paths: upright drawings."""
        todo = []
        for g in parts:
            gp = pathops.Path()
            pen = gp.getPen()
            for c in contours(font, g):
                replay(c, pen)
            todo.append(pathops.simplify(gp, fix_winding=True))
        for p in paths:
            sp = pathops.Path()
            p.draw(TransformPen(sp.getPen(), shear))
            todo.append(pathops.simplify(sp, fix_winding=True))
        path = pathops.simplify(join(todo), fix_winding=True, clockwise=True)
        tp = TTGlyphPen(None)
        path.draw(Cu2QuPen(tp, 0.7))
        name = u(cp)
        add_glyph(font, name, tp.glyph(), int(round(adv if adv is not None else font["hmtx"][parts[0]][0])))
        cmap_new[cp] = name
        r = ref or (parts[0] if parts else None)
        if r:
            made[name] = r
            if dx:
                shift[name] = dx

    def lengthen(g, to, top=False):               # the stem under (or over) a glyph, carried on to y = `to`
        p = upr(g)
        x0, y0, x1, y1 = box(g)
        edge = y1 if top else y0
        xs = [x for x, y in p if abs(y - edge) < 2]
        if top:
            return poly_path([[(min(xs), edge - 5), (max(xs), edge - 5), (max(xs), to), (min(xs), to)]])
        return poly_path([[(min(xs), edge + 5), (max(xs), edge + 5), (max(xs), to), (min(xs), to)]])

    need = [gn(c) for c in (0x391, 0x399, 0x3A4, 0x39B, 0x39C, 0x3A7, 0x460, 0x68, 0x70)] + [sc(c) for c in (0x3B9, 0x3C4, 0x3BB, 0x3BC, 0x3C7, 0x461, 0x4BB)]
    if any(g is None or g not in order for g in need):
        return
    desc = box("p")[1]

    # 1. letters that FiraGO has in another script
    plain = {0x2C82: gn(0x392), 0x2C84: gn(0x393), 0x2C86: gn(0x394), 0x2C88: gn(0x404), 0x2C8A: gn(0x3DA),
             0x2C8C: gn(0x396), 0x2C8E: gn(0x397), 0x2C90: gn(0x398), 0x2C92: gn(0x399), 0x2C94: gn(0x39A),
             0x2C9A: gn(0x39D), 0x2C9C: gn(0x1B7), 0x2C9E: gn(0x39F), 0x2CA0: gn(0x3A0), 0x2CA2: gn(0x3A1),
             0x2CA4: gn(0x3F9), 0x2CA6: gn(0x3A4), 0x2CA8: gn(0x3A5), 0x2CAA: gn(0x3A6), 0x2CAC: gn(0x3A7),
             0x2CAE: gn(0x3A8), 0x2CB0: gn(0x460),
             0x2C83: sc(0x3B2), 0x2C85: sc(0x3B3), 0x2C87: sc(0x3B4), 0x2C89: sc(0x454), 0x2C8B: sc(0x3DB),
             0x2C8D: sc(0x3B6), 0x2C8F: sc(0x3B7), 0x2C91: sc(0x3B8), 0x2C93: sc(0x3B9), 0x2C95: sc(0x3BA),
             0x2C9B: sc(0x3BD), 0x2C9D: sc(0x292), 0x2C9F: sc(0x3BF), 0x2CA1: sc(0x3C0), 0x2CA5: sc(0x3F2),
             0x2CA7: sc(0x3C4), 0x2CAB: gn(0x3D5), 0x2CAD: sc(0x3C7), 0x2CB1: sc(0x461),
             0x3E8: "two", 0x3E9: "two.osf", 0x3EC: gn(0x431), 0x3ED: gn(0x3C3), 0x3E4: gn(0x427), 0x2CE4: gn(0x3D7)}
    for cp, g in plain.items():
        if g and g in order:
            make(cp, [g])
    # 2. small letters whose stem goes below the line
    for cp, g, k in ((0x2CA3, sc(0x3C1), 1.0), (0x2CA9, sc(0x3C5), 0.75), (0x2CAF, sc(0x3C8), 0.75), (0x3E5, sc(0x447), 1.0)):
        if g in order:
            make(cp, [g], [lengthen(g, desc * k)])

    # 3. drawn letters, capital and small
    for small in (False, True):
        I, T, L, M, X, W, Hh = ((sc(0x3B9), sc(0x3C4), sc(0x3BB), sc(0x3BC), sc(0x3C7), sc(0x461), sc(0x4BB)) if small
                                else (gn(0x399), gn(0x3A4), gn(0x39B), gn(0x39C), gn(0x3A7), gn(0x460), gn(0x68)))
        o = 1 if small else 0
        sv, sh = stems(T)
        H = box(I)[3]
        w = sv * 0.94                                              # a slanting stroke
        # laula and alfa: the long stroke falls from the upper left to the lower right
        x0, _, x1, _ = box(L)
        Wd = x1 - x0
        k = (Wd * 0.80 - w * 0.6) / H                              # its run for a unit of fall
        top, bot = (x0 + Wd * 0.14 + w * 0.6, H), (x1 - w * 0.6, 0)
        at = lambda y: (top[0] + (bot[0] - top[0]) * (H - y) / H, y)          # a point on its middle line
        long_ = _stroke([at(H + 60), at(-60)], w)
        j = at(H * 0.56)
        foot = (x0 + w * 0.55, 0)
        leg = _stroke([(j[0] + (j[0] - foot[0]) * 0.02, j[1]), (foot[0] - (j[0] - foot[0]) * 60 / j[1], -60)], w)
        make(0x2C96 + o, [], [poly_path([long_, leg], (0, H))], adv=font["hmtx"][L][0], ref=L)
        ja, jb = at(H * 0.56), at(H * 0.25)
        cnr = (x0 + w * 0.7, H * 0.27)
        low = (x0 + Wd * 0.36, w * 0.5)
        loop = ([ja, cnr] + _bez(cnr, (cnr[0], cnr[1] - H * 0.19), (x0 + Wd * 0.17, low[1]), low, 10)[1:]
                + _bez(low, (x0 + Wd * 0.56, low[1]), (jb[0] - Wd * 0.07, jb[1] - H * 0.12), jb, 10)[1:])
        make(0x2C80 + o, [], [poly_path([long_, _stroke(loop, min(w * 0.92, H * 0.17))], (0, H))], adv=font["hmtx"][L][0], ref=L)
        # mi: two stems and a bow hung between their heads
        x0, _, x1, _ = box(M)
        Wd, cx = x1 - x0, (x0 + x1) / 2
        bw = min(w * 0.92, Wd * 0.19)
        dip = H * 0.24 + bw / 2
        bow = (_bez((x0 + sv * 0.5, H + 30), (x0 + sv * 0.5 + Wd * 0.03, H * 0.30), (cx - Wd * 0.13, dip), (cx, dip), 14)
               + _bez((cx, dip), (cx + Wd * 0.13, dip), (x1 - sv * 0.5 - Wd * 0.03, H * 0.30), (x1 - sv * 0.5, H + 30), 14)[1:])
        mi = [[(x0, 0), (x0 + sv, 0), (x0 + sv, H), (x0, H)], [(x1 - sv, 0), (x1, 0), (x1, H), (x1 - sv, H)], _stroke(bow, bw)]
        make(0x2C98 + o, [], [poly_path(mi, (0, H))], adv=font["hmtx"][M][0], ref=M)
        # shei: the round omega with a tail swept back under it
        x0, _, x1, _ = box(W)
        Wd = x1 - x0
        d = desc * (0.95 if small else 1.0)
        tail = _bez((x1 - sv * 0.5, H * 0.40), (x1 - sv * 0.5, d * 0.70), (x1 - Wd * 0.22, d + w / 2), (x0 + Wd * 0.42, d + w / 2), 16)
        make(0x3E2 + o, [W], [poly_path([_stroke(tail, w * 0.92)])])
        # khei: h with its leg swept down to the left
        p = upr(Hh)
        hx0, hy0, hx1, hy1 = box(Hh)
        legx = [x for x, y in p if abs(y - hy0) < 2 and x > (hx0 + hx1) / 2]
        xr, lw = (min(legx) + max(legx)) / 2, max(legx) - min(legx)
        Wd = hx1 - hx0
        tail = _bez((xr, H * 0.06), (xr, d * 0.50), (xr - Wd * 0.50, d * 0.30), (xr - Wd * 0.52, d * 1.02), 16)
        make(0x3E6 + o, [Hh], [poly_path([_stroke(tail, lw)], (d, H))])
        # gangia: chi standing on a bar
        x0, _, x1, _ = box(X)
        make(0x3EA + o, [X], [poly_path([[(x0, 0), (x1, 0), (x1, sh), (x0, sh)]])])
        # dei: the cross
        x0, _, x1, _ = box(T)
        cx, half = (x0 + x1) / 2, (x1 - x0) * 0.46
        lo, hi, bar = (desc * 0.75, H + (box(gn(0x399))[3] - H) * 0.55, H - sh) if small else (0, H, H * 0.68)
        cross = [[(cx - sv / 2, lo), (cx + sv / 2, lo), (cx + sv / 2, hi), (cx - sv / 2, hi)],
                 [(cx - half, bar), (cx + half, bar), (cx + half, bar + sh), (cx - half, bar + sh)]]
        make(0x3EE + o, [], [poly_path(cross)], adv=font["hmtx"][T][0], ref=T)

    inherit(font, made, shift)
    cd = font["GDEF"].table.GlyphClassDef.classDefs
    for g in cmap_new.values():
        if re.fullmatch(r"uni(2C[89AB][0-9A-F]|2CE4|03E[2-9A-F])", g):
            cd.setdefault(g, 1)

# ---------------------------------------------------------------- Coptic marks

COPT_OVER = (0x305, 0x33F, 0xFE24, 0xFE25, 0xFE26)


def coptic_letters(font, cm):
    return [cm[c] for c in list(range(0x2C80, 0x2CB2)) + list(range(0x3E2, 0x3F0)) if c in cm]


def coptic_marks(font, cmap_new):
    """What the Antinoou font (M. Everson, IACS) gives Coptic through its 6,303 precomposed
    ligatures, done by rule: the overline U+0305, the double overline U+033F and the joining
    overlines U+FE24-FE26 are as wide as their letter, so that they meet over a word; the Coptic
    breathings U+2CF0, U+2CF1, the ni stroke U+2CEF and the double circumflex U+1DCD are drawn.
    Returns the feature code that chooses each letter's overline."""
    import copy
    cm = dict(font.getBestCmap()); cm.update(cmap_new)
    order = set(font.getGlyphOrder())
    if 0x2C81 not in cm or 0xFE24 in cm or u(0x305) not in order or u(0x304) not in order:
        return ""
    slant = math.tan(math.radians(-font["post"].italicAngle))
    cd = font["GDEF"].table.GlyphClassDef.classDefs
    b5 = bounds(font, u(0x305))
    th = b5[3] - b5[1]
    Hs, Hc = bounds(font, cm[0x2C93])[3], bounds(font, cm[0x2C92])[3]
    gap = Hs * 0.17
    # hori takes the marks where sima takes them
    made, shift = {}, {}
    for h, s_ in ((0x3E8, 0x2CA4), (0x3E9, 0x2CA5)):
        if h in cm and s_ in cm:
            made[cm[h]] = cm[s_]
            shift[cm[h]] = (font["hmtx"][cm[h]][0] - font["hmtx"][cm[s_]][0]) / 2
    inherit(font, made, shift)
    # default forms, for other letters
    made_marks = {}
    for cp in (0xFE24, 0xFE25, 0xFE26):
        copy_glyph(font, u(0x305), u(cp), adv=0); cmap_new[cp] = u(cp); made_marks[u(cp)] = u(0x305)
    pen = TTGlyphPen(None)
    for dy in (0, th * 2.2):
        for c in contours(font, u(0x305)):
            replay(c, TransformPen(pen, Transform().translate(slant * dy, dy)))
    add_glyph(font, u(0x33F), pen.glyph(), 0); cmap_new[0x33F] = u(0x33F); made_marks[u(0x33F)] = u(0x305)
    # the breathings: a short upright with an arm to the right (asper) or to the left (lenis)
    k4 = bounds(font, u(0x304))
    cx = (k4[0] + k4[2]) / 2 - slant * (k4[1] + k4[3]) / 2
    y0, hh, arm = k4[1], Hs * 0.30, Hs * 0.20
    for cp, sgn in ((0x2CF0, 1), (0x2CF1, -1)):
        x = cx - sgn * arm / 2
        _poly_glyph(font, u(cp), [[(x - th / 2, y0), (x + th / 2, y0), (x + th / 2, y0 + hh), (x - th / 2, y0 + hh)],
                                  sorted_rect(x, x + sgn * (arm + th / 2), y0 + hh / 2 - th / 2, y0 + hh / 2 + th / 2)], [], 0)
        _union(font, u(cp))
        cmap_new[cp] = u(cp); made_marks[u(cp)] = u(0x304)
    for st in _markbase(font):
        mk = st.MarkCoverage.glyphs
        for g, kin in made_marks.items():
            if kin in mk and g not in mk:
                st.MarkArray.MarkRecord.append(copy.deepcopy(st.MarkArray.MarkRecord[mk.index(kin)]))
                mk.append(g)
        st.MarkArray.MarkCount = len(mk)
    # the ni stroke, over the right shoulder of its letter, and the double circumflex over two letters
    yb = Hs + gap
    _poly_glyph(font, u(0x2CEF), [_stroke([(-Hs * 0.12, yb + th / 2), (Hs * 0.42, yb + th / 2), (Hs * 0.42, yb - th * 1.4)], th)], [], 0)
    cmap_new[0x2CEF] = u(0x2CEF)
    hw, rise = Hs * 0.62, Hs * 0.24
    arc = (_bez((-hw, yb), (-hw * 0.55, yb + rise * 1.25), (-hw * 0.2, yb + rise), (0, yb + rise), 10)
           + _bez((0, yb + rise), (hw * 0.2, yb + rise), (hw * 0.55, yb + rise * 1.25), (hw, yb), 10)[1:])
    _poly_glyph(font, u(0x1DCD), [_stroke(arc, th)], [], 0)
    cmap_new[0x1DCD] = u(0x1DCD)
    for g in list(made_marks) + [u(0x2CEF), u(0x1DCD)]:
        cd[g] = 3
    drawn = [u(0x2CEF), u(0x1DCD)]
    # overlines as wide as each letter
    groups = {}
    for cp in list(range(0x2C80, 0x2CB2)) + list(range(0x3E2, 0x3F0)):
        if cp not in cm:
            continue
        g = cm[cp]
        y = (Hs if cp & 1 else Hc) + gap
        top = bounds(font, g)[3]
        if top > y - gap * 0.5:
            y = top + gap * 0.6
        groups.setdefault((font["hmtx"][g][0], int(round(y))), []).append(g)
    L = ["languagesystem DFLT dflt;", "languagesystem copt dflt;",
         "@COPTOVER = [%s];" % " ".join(u(c) for c in COPT_OVER)]
    ctx = []
    for (adv, y), gs in sorted(groups.items()):
        tag = "c%d_%d" % (adv, y)
        spans = {0x305: [(-adv - 1, 1, 0)], 0xFE25: [(-adv - 1, 1, 0)], 0xFE24: [(-adv / 2, 1, 0)],
                 0xFE26: [(-adv - 1, -adv / 2, 0)], 0x33F: [(-adv - 1, 1, 0), (-adv - 1, 1, th * 2.2)]}
        subs = []
        for cp, bars in spans.items():
            name = "%s.%s" % (u(cp), tag)
            _poly_glyph(font, name, [sorted_rect(a, b_, y + dy, y + dy + th) for a, b_, dy in bars], [], 0)
            cd[name] = 3
            drawn.append(name)
            subs.append("sub %s by %s;" % (u(cp), name))
        L.append("lookup %s { %s } %s;" % (tag, " ".join(subs), tag))
        ctx.append("    sub [%s] @COPTOVER' lookup %s;" % (" ".join(gs), tag))
    attach_at_advance(font, coptic_letters(font, cm), drawn)
    L.append("feature ccmp {\n  lookup COPTOVER {\n    lookupflag UseMarkFilteringSet @COPTOVER;\n%s\n  } COPTOVER;\n} ccmp;" % "\n".join(ctx))
    return "\n".join(L) + "\n"


def attach_at_advance(font, bases, marks):
    """Marks drawn in the letter's own measure (from its left side to its right) are tied to the
    end of the letter's advance by an anchor, so that no engine places them by guesswork."""
    todo = set(bases)
    for st in _markbase(font):
        bs = st.BaseCoverage.glyphs
        here = [b for b in bs if b in todo]
        if not here:
            continue
        todo -= set(here)
        k = st.ClassCount
        st.ClassCount = k + 1
        for b, r in zip(bs, st.BaseArray.BaseRecord):
            an = None
            if b in here:
                an = ot.Anchor()
                an.Format, an.XCoordinate, an.YCoordinate = 1, font["hmtx"][b][0], 0
            r.BaseAnchor.append(an)
        mk = st.MarkCoverage.glyphs
        for m in marks:
            if m not in mk:
                r = ot.MarkRecord()
                r.Class = k
                r.MarkAnchor = ot.Anchor()
                r.MarkAnchor.Format, r.MarkAnchor.XCoordinate, r.MarkAnchor.YCoordinate = 1, 0, 0
                st.MarkArray.MarkRecord.append(r)
                mk.append(m)
        st.MarkArray.MarkCount = len(mk)


def sort_coverages(font):
    """Coverage tables must run in glyph order; the records that go with them are moved too."""
    gid = font.getReverseGlyphMap()
    for lk in font["GPOS"].table.LookupList.Lookup:
        for st in lk.SubTable:
            st = st.ExtSubTable if lk.LookupType == 9 else st
            t = type(st).__name__
            if t == "MarkBasePos":
                for cov, arr, rec in ((st.BaseCoverage, st.BaseArray, "BaseRecord"), (st.MarkCoverage, st.MarkArray, "MarkRecord")):
                    z = sorted(zip(cov.glyphs, getattr(arr, rec)), key=lambda x: gid[x[0]])
                    cov.glyphs = [a for a, b in z]
                    setattr(arr, rec, [b for a, b in z])
            elif t == "PairPos" and st.Format == 2:
                st.Coverage.glyphs.sort(key=lambda g: gid[g])


def sorted_rect(xa, xb, ya, yb):
    xa, xb = min(xa, xb), max(xa, xb)
    return [(xa, ya), (xb, ya), (xb, yb), (xa, yb)]


def _union(font, name):
    """Overlapping contours of a drawn glyph made one outline."""
    import pathops
    path = pathops.Path()
    pen = path.getPen()
    for c in contours(font, name):
        sub = pathops.Path()
        replay(c, sub.getPen())
        sub = pathops.simplify(sub, fix_winding=True)
        path = pathops.op(path, sub, pathops.PathOp.UNION, fix_winding=True) if len(list(path.segments)) else sub
    path = pathops.simplify(path, fix_winding=True, clockwise=True)
    tp = TTGlyphPen(None)
    path.draw(Cu2QuPen(tp, 0.7))
    font["glyf"][name] = tp.glyph()


def merge_coptic(font, tmp):
    """The Coptic `ccmp` of the feature file into GSUB, for DFLT and a new script `copt`
    (in GPOS `copt` gets what DFLT has)."""
    import copy
    gd, ngd = font["GDEF"].table, tmp["GDEF"].table
    nsets = getattr(ngd, "MarkGlyphSetsDef", None)
    setoff = 0
    if nsets is not None:
        if getattr(gd, "MarkGlyphSetsDef", None) is None:
            gd.MarkGlyphSetsDef = nsets
            gd.Version = max(gd.Version, 0x00010002)
        else:
            setoff = len(gd.MarkGlyphSetsDef.Coverage)
            gd.MarkGlyphSetsDef.Coverage.extend(nsets.Coverage)
            gd.MarkGlyphSetsDef.MarkSetCount = len(gd.MarkGlyphSetsDef.Coverage)
    T, N = font["GSUB"].table, tmp["GSUB"].table
    off = len(T.LookupList.Lookup)

    def fix(o):
        if type(o).__name__ == "SubstLookupRecord":
            o.LookupListIndex += off
    for lk in N.LookupList.Lookup:
        walk(lk.SubTable, fix)
        if lk.LookupFlag & 0x10:
            lk.MarkFilteringSet += setoff
        T.LookupList.Lookup.append(lk)
    T.LookupList.LookupCount = len(T.LookupList.Lookup)
    fr = [f for f in N.FeatureList.FeatureRecord if f.FeatureTag == "ccmp"][0]
    rec = ot.FeatureRecord()
    rec.FeatureTag = "ccmp"
    rec.Feature = ot.Feature()
    rec.Feature.FeatureParams = None
    rec.Feature.LookupListIndex = [i + off for i in fr.Feature.LookupListIndex]
    rec.Feature.LookupCount = len(rec.Feature.LookupListIndex)
    T.FeatureList.FeatureRecord.append(rec)
    T.FeatureList.FeatureCount = len(T.FeatureList.FeatureRecord)
    new = len(T.FeatureList.FeatureRecord) - 1
    for tag in ("GSUB", "GPOS"):
        X = font[tag].table
        dflt = [s for s in X.ScriptList.ScriptRecord if s.ScriptTag == "DFLT"][0]
        if tag == "GSUB":
            dflt.Script.DefaultLangSys.FeatureIndex.append(new)
            dflt.Script.DefaultLangSys.FeatureCount += 1
        if not [s for s in X.ScriptList.ScriptRecord if s.ScriptTag == "copt"]:
            sr = ot.ScriptRecord()
            sr.ScriptTag = "copt"
            sr.Script = ot.Script()
            sr.Script.DefaultLangSys = copy.deepcopy(dflt.Script.DefaultLangSys)
            sr.Script.LangSysRecord = []
            sr.Script.LangSysCount = 0
            X.ScriptList.ScriptRecord.append(sr)
            X.ScriptList.ScriptRecord.sort(key=lambda s: s.ScriptTag)
            X.ScriptList.ScriptCount = len(X.ScriptList.ScriptRecord)
    _resort_features(T)


def _resort_features(T):
    recs = T.FeatureList.FeatureRecord
    perm = sorted(range(len(recs)), key=lambda i: (recs[i].FeatureTag, i))
    newpos = {old: new for new, old in enumerate(perm)}
    T.FeatureList.FeatureRecord = [recs[i] for i in perm]
    for s in T.ScriptList.ScriptRecord:
        for ls in ([s.Script.DefaultLangSys] if s.Script.DefaultLangSys else []) + [l.LangSys for l in s.Script.LangSysRecord]:
            ls.FeatureIndex = sorted(newpos[i] for i in ls.FeatureIndex)
            if ls.ReqFeatureIndex != 0xFFFF:
                ls.ReqFeatureIndex = newpos[ls.ReqFeatureIndex]
    fv = getattr(T, "FeatureVariations", None)
    if fv is not None:
        for r in fv.FeatureVariationRecord:
            for sub in r.FeatureTableSubstitution.SubstitutionRecord:
                sub.FeatureIndex = newpos[sub.FeatureIndex]


def add_glyphs(font):
    cmap_new = {}
    empty = TTGlyphPen(None).glyph()
    if CGJ not in font.getGlyphOrder():
        add_glyph(font, CGJ, empty, 0)
        cmap_new[0x34F] = CGJ
    for h in HATAFS:
        medial_meteg(font, h, h + "_" + METEG)
    for g in POST + [TG]:
        copy_glyph(font, g, g + ".med")
    copy_glyph(font, u(0x5AF), u(0x5AF) + ".btw")
    copy_glyph(font, u(0x5B7), u(0x5B7) + ".furtive")
    copy_glyph(font, u(0x5B4), u(0x5B4) + ".orphan")
    copy_glyph(font, u(0x5B0), u(0x5B0) + ".orphan")
    copy_glyph(font, HOLAM, HOLAM + ".float")
    yerah_ben_yomo(font)
    apparatus(font, cmap_new)
    transliteration(font, cmap_new)
    coptic(font, cmap_new)
    font._coptic_fea = coptic_marks(font, cmap_new)
    # Unicode 18 (per the Taamey D documentation): sheva na and dagesh hazaq, drawn heavier
    if 0x5C8 not in font.getBestCmap():
        scaled_about_centre(font, u(0x5B0), u(0x5C8), 1.3); cmap_new[0x5C8] = u(0x5C8)
        scaled_about_centre(font, DAGESH, u(0x5C9), 1.35); cmap_new[0x5C9] = u(0x5C9)
    # white bullet for Dead Sea Scrolls transcription
    if 0x25E6 not in font.getBestCmap() and "bullet" in font.getGlyphOrder():
        x0, y0, x1, y1 = bounds(font, "bullet")
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        pen = TTGlyphPen(None)
        for c in contours(font, "bullet"):
            replay(c, pen)
            replay(c, ReverseContourPen(TransformPen(pen, Transform().translate(cx, cy).scale(0.62).translate(-cx, -cy))))
        add_glyph(font, u(0x25E6), pen.glyph(), font["hmtx"]["bullet"][0]); cmap_new[0x25E6] = u(0x25E6)
    font.setGlyphOrder(font.getGlyphOrder())
    sort_coverages(font)
    for t in font["cmap"].tables:
        if t.isUnicode():
            for cp, g in cmap_new.items():
                if cp <= 0xFFFF or t.format in (12, 13):
                    t.cmap.setdefault(cp, g)


# ---------------------------------------------------------------- FiraGO's anchors

def firago_anchors(font):
    for lk in font["GPOS"].table.LookupList.Lookup:
        for st in lk.SubTable:
            st = st.ExtSubTable if lk.LookupType == 9 else st
            if type(st).__name__ == "MarkBasePos" and u(0x5D0) in st.BaseCoverage.glyphs:
                marks = {m: (r.Class, r.MarkAnchor.XCoordinate, r.MarkAnchor.YCoordinate)
                         for m, r in zip(st.MarkCoverage.glyphs, st.MarkArray.MarkRecord)}
                bases = {b: [(a.XCoordinate, a.YCoordinate) if a else (0, 0) for a in r.BaseAnchor]
                         for b, r in zip(st.BaseCoverage.glyphs, st.BaseArray.BaseRecord)}
                return marks, bases
    raise SystemExit("no Hebrew mark-to-base lookup found")


class Metrics:
    def __init__(self, font):
        self.font = font
        self.marks, bases = firago_anchors(font)
        cm = font.getBestCmap()
        order = set(font.getGlyphOrder())
        k = {n: self.marks[g][0] for n, g in (("below", u(0x5B8)), ("pre", u(0x59A)), ("dag", DAGESH),
                                              ("above", u(0x597)), ("left", HOLAM), ("right", SHIN), ("sin", SIN))}
        self.letters = [g for g in bases if g in order and
                        (0x5D0 <= int(g[3:7], 16) <= 0x5EA or 0xFB1D <= int(g[3:7], 16) <= 0xFB4F)]
        self.base = {}
        self.yabove = self.marks[u(0x597)][2]          # 527 in every weight
        vtop = max(bounds(font, v)[3] for v in VOWELS)
        for g in self.letters:
            a = bases[g]
            adv = font["hmtx"][g][0]
            x0, y0, x1, y1 = bounds(font, g)
            d = dict(adv=adv, x0=x0, x1=x1, y0=y0, y1=y1,
                     below=a[k["below"]], pre=a[k["pre"]][0], dag=a[k["dag"]], above=a[k["above"]][0],
                     left=a[k["left"]][0], right=a[k["right"]][0], sin=a[k["sin"]][0])
            pts = [p for c in contours(font, g) for op, args in c for p in args]
            low = [p[0] for p in pts if p[1] < -60]           # a descender
            high = [p[0] for p in pts if p[1] > y1 - 40] if g in LAMEDS else []   # lamed's ascender
            d["lo"] = d["hi"] = d["alo"] = None
            rb = reach_below(font, g, vtop + 12)
            d["tail"] = rb[0] if rb else None           # how far left the ink at the marks' height reaches
            if low:
                a_, b_ = reach_below(font, g, vtop) or (min(low), max(low))   # where marks below would meet it
                if d["below"] == (0, 0):      # final nun, pe, tsadi: FiraGO gives no place; left of the stem
                    d["below"] = (min((x0 + a_) / 2, a_ - G / 2 - 33), 0)
                if d["below"][0] > b_:
                    d["lo"] = b_ + G * 0.8
                elif d["below"][0] < a_:
                    d["hi"] = a_ - G * 0.8
                if d["hi"] is not None and d["below"][1] > 0:      # final kaf: dagesh above the vowel
                    stem = b_ - a_
                    dh = self.marks[DAGESH]
                    d["dag"] = (d["dag"][0], y1 - stem - 22 - 33 + (dh[2] - 279))
                    top = bounds(font, u(0x5B8))[3]            # the vowel inside keeps clear of the roof
                    d["below"] = (d["below"][0], min(d["below"][1], y1 - stem - 26 - top))
            if high:
                d["alo"] = max(high) + G * 0.8
            if d["dag"] == (0, 0):
                d["dag"] = ((x0 + x1) // 2, (y0 + y1) // 2 if y0 >= 0 else 282)
            if d["above"] == 0:
                d["above"] = (x0 + x1) // 2
            self.base[g] = d
        rw = None
        for g in self.letters:
            d = self.base[g]
            if d["alo"] is not None:          # room for a rafe beside the ascender
                if rw is None:
                    b = bounds(font, RAFE); rw = (b[2] - b[0]) / 2
                d["above"] = max(d["above"], d["alo"] + rw)
        for g in ("space", u(0xA0), u(0x5BE), u(0x25CC), u(0x5C6), u(0x5C0), u(0x5C3), u(0x25E6), "bullet"):
            if g in order and g not in self.base:
                adv = font["hmtx"][g][0]
                b = bounds(font, g) or (0, 0, adv, 0)
                self.base[g] = dict(adv=adv, x0=b[0], x1=b[2], y0=b[1], y1=b[3], below=(adv // 2, 0), pre=b[2] - 20,
                                    dag=(adv // 2, 282), above=adv // 2, left=b[0] + 10, right=b[2] - 20, sin=b[0] + 60,
                                    lo=None, hi=None, alo=None, tail=None)
        self.extra = [g for g in self.base if g not in self.letters]
        self.bb = {}

    def mb(self, g):
        if g not in self.bb:
            self.bb[g] = bounds(self.font, g)
        return self.bb[g]

    def w(self, g):
        b = self.mb(g)
        return b[2] - b[0]

    def cx(self, g):
        b = self.mb(g)
        return (b[0] + b[2]) / 2


# ---------------------------------------------------------------- the feature file

def qz(v):
    return int(round(v / Q)) * Q


def qup(v):
    """Quantised away from zero: a shift that must clear something never falls short."""
    n = -(-abs(v) // Q) * Q
    return int(n if v >= 0 else -n)


def width_classes(M, glyphs, edges):
    """Group marks by width (bin edges in units of the hiriq dot); a class is as wide as its widest member."""
    d = M.w(u(0x5B4))
    bins = defaultdict(list)
    for g in glyphs:
        bins[sum(1 for e in edges if M.w(g) > e * d)].append(g)
    return {max(M.w(g) for g in gs): gs for gs in bins.values()}


def make_fea(font, M):
    order = set(font.getGlyphOrder())
    has = lambda g: g in order
    r = lambda v: int(round(v))
    L = []
    emit = L.append
    cl = lambda gs: "[" + " ".join(gs) + "]"

    lig = [h + "_" + METEG for h in HATAFS]
    sheva_na = [u(0x5C8)] if has(u(0x5C8)) else []
    dag_h = [u(0x5C9)] if has(u(0x5C9)) else []
    furt, orph = u(0x5B7) + ".furtive", [u(0x5B4) + ".orphan", u(0x5B0) + ".orphan"]
    postm, tgm = [g + ".med" for g in POST], TG + ".med"
    btw, flo = u(0x5AF) + ".btw", HOLAM + ".float"

    bchain = VOWELS + sheva_na + [METEG] + BELOW_ACC + lig + [furt]          # marks below, in a row
    achain = [g for g in ABOVE_ACC if has(g)] + postm + [tgm]                   # accents above, in a row
    belowset = bchain + [LOWDOT]
    aboveset = achain + [MUQDAM, UPDOT]
    letters = M.letters
    anybase = letters + M.extra
    vowelish = VOWELS + sheva_na + lig + [furt] + orph + [HOLAM, HHASER, flo]

    emit("languagesystem DFLT dflt;\nlanguagesystem hebr dflt;\n")
    emit("@LET = %s;" % cl(letters))
    emit("@ANYBASE = %s;" % cl(anybase))
    emit("@BCHAIN = %s;" % cl(bchain))
    emit("@BELOWSET = %s;" % cl(belowset))
    emit("@BELOWPRE = %s;" % cl(bchain + PRE_BELOW))
    emit("@ACHAIN = %s;" % cl(achain))
    emit("@ABOVESET = %s;" % cl(aboveset))
    emit("@ABOVEALL = %s;" % cl(aboveset + [HOLAM, HHASER, TG] + POST))
    emit("@ABOVERAFE = %s;" % cl(aboveset + [RAFE]))
    emit("@POST = %s;\n@POSTMED = %s;" % (cl(POST), cl(postm)))

    # ---- GSUB
    emit("\nfeature ccmp {")
    emit(" lookup MedialMeteg {")
    for h, l in zip(HATAFS, lig):
        emit("  sub %s %s %s by %s;" % (h, ZWJ, METEG, l))
    emit(" } MedialMeteg;")
    emit(" lookup Orphan {\n  lookupflag UseMarkFilteringSet @BELOWSET;")
    av, ov = cl([u(0x5B7), u(0x5B8)]), cl([u(0x5B4), u(0x5B0)])
    for mid in ("", "@BCHAIN ", "@BCHAIN @BCHAIN "):
        emit("  sub %s %s %s%s' by %s;" % (cl(LAMEDS), av, mid, ov, cl(orph)))
    emit(" } Orphan;")
    emit(" lookup Furtive {\n  lookupflag UseMarkFilteringSet [%s];" % u(0x5B7))
    emit("  ignore sub %s %s' @LET;" % (cl(GUTT), u(0x5B7)))
    emit("  sub %s %s' by %s;\n } Furtive;" % (cl(GUTT), u(0x5B7), furt))
    emit(" lookup PostMedial {\n  lookupflag UseMarkFilteringSet @POST;")
    emit("  sub @POST' @LET by @POSTMED;\n } PostMedial;")
    emit(" lookup TelishaMedial {\n  lookupflag UseMarkFilteringSet [%s];" % TG)
    emit("  sub @LET [%s %s] @LET %s' by %s;" % (TG, tgm, TG, tgm))
    emit("  sub @LET @LET %s' by %s;\n } TelishaMedial;" % (TG, tgm))
    emit(" lookup CircleBetween {\n  lookupflag UseMarkFilteringSet [%s %s];" % (u(0x5AF), CGJ))
    emit("  sub %s %s' by %s;\n } CircleBetween;" % (CGJ, u(0x5AF), btw))
    emit(" lookup HolamFloat {\n  lookupflag UseMarkFilteringSet %s;" % cl(vowelish + [DAGESH] + dag_h))
    emit("  ignore sub %s' %s %s;" % (HOLAM, cl(ALEFS), cl(vowelish)))
    emit("  ignore sub %s' %s %s %s;" % (HOLAM, cl(ALEFS), cl(VAVS), cl([HOLAM, DAGESH])))
    emit("  ignore sub %s %s';" % (cl(VAVS), HOLAM))
    emit("  ignore sub %s %s %s';" % (cl(VAVS), DAGESH, HOLAM))
    emit("  sub %s' %s by %s;\n } HolamFloat;" % (HOLAM, cl(ALEFS), flo))
    emit("} ccmp;\n")

    # ---- mark classes
    def mk(g, x, y, c):
        emit("markClass %s <anchor %d %d> @%s;" % (g, r(x), r(y), c))

    ya = M.yabove
    for g in bchain + [LOWDOT]:
        x = M.cx(g) - (0.13 * M.base[u(0x5D7)]["adv"] if g == furt else 0)
        mk(g, x, 0, "mBELOW")
    for g in PRE_BELOW:
        mk(g, M.marks[g][1], 0, "mPRE")
    for g in [DAGESH] + dag_h:
        mk(g, M.cx(g), M.marks[DAGESH][2], "mDAG")
    for g in achain + [UPDOT, RAFE]:
        mk(g, M.cx(g), ya, "mABOVE")
    mk(HOLAM, M.cx(HOLAM), ya, "mHOLAM")
    mk(HHASER, M.cx(HHASER), ya, "mHHAS")
    for g in POST:
        mk(g, M.cx(g), ya, "mPOST")              # half over the letter's left edge, half beyond it
    mk(SHIN, M.cx(SHIN), ya, "mRIGHT")
    mk(MUQDAM, M.cx(MUQDAM), ya, "mMUQ")
    mk(SIN, M.cx(SIN), ya, "mSIN")
    mk(TG, M.cx(TG), ya, "mTG")
    for g in orph:
        mk(g, M.cx(g), 0, "mORPH")
    mk(btw, M.cx(btw), ya, "mBTW")
    mk(flo, M.cx(flo), ya, "mFLOAT")
    if has(STRIKE):
        b = M.mb(STRIKE)
        mk(STRIKE, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, "mMID")
    # chains
    for g in bchain:
        mk(g, M.mb(g)[2] + G / 2, 0, "mBCH")
    mk(LOWDOT, M.cx(LOWDOT), M.mb(LOWDOT)[3], "mLOW")
    for g in achain:
        mk(g, M.mb(g)[2] + G / 2, ya, "mACH")
    mk(UPDOT, M.cx(UPDOT), M.mb(UPDOT)[1], "mUP")

    def holx(b, hol):
        """Holam male stands over the vav; holam haser on a vav (vav haluma) at its left corner."""
        d = M.base[b]
        if b in VAVS:
            return d["above"] if hol == HOLAM else d["x0"] + 10
        return d["left"]

    alef = M.base[ALEFS[0]]
    shins = [b for b in anybase if b[:7] in ("uni05E9", "uniFB2A", "uniFB2B", "uniFB2C", "uniFB2D", "uniFB49")]
    hard = [b for b in anybase if M.base[b]["lo"] is not None or M.base[b]["hi"] is not None]
    soft = [b for b in anybase if b not in hard]
    tall = [b for b in anybase if M.base[b]["alo"] is not None]
    tgx, postx = {}, {}
    emit("\nfeature mark {")
    emit(" lookup MarkBase {\n  lookupflag 0;")
    for b in anybase:
        d = M.base[b]
        hol = d["left"]
        if b in VAVS:                                   # holam male stands over the vav
            hol = d["above"]
        tgx[b] = d["x1"] - 0.2 * M.w(TG)
        postx[b] = d["left"] + 8
        if d["alo"] is not None:                        # left of the ascender
            postx[b] = min(postx[b], d["x0"] - G / 2 - max(M.w(g) for g in POST) / 2)
        muq = d["right"]
        if b in shins:                                  # clear of the shin dot
            tgx[b] = max(tgx[b], d["right"] + M.w(SHIN) / 2 + G * 0.7 + M.w(TG) / 2)
            muq = d["right"] - M.w(SHIN) / 2 - G * 0.7 - M.w(MUQDAM) / 2
        parts = ["<anchor %d %d> mark @mBELOW" % (r(d["below"][0]), r(d["below"][1])),
                 "<anchor %d %d> mark @mPRE" % (r(d["pre"]), 0),
                 "<anchor %d %d> mark @mDAG" % (r(d["dag"][0]), r(d["dag"][1])),
                 "<anchor %d %d> mark @mABOVE" % (r(d["above"]), ya),
                 "<anchor %d %d> mark @mHOLAM" % (r(hol), ya),
                 "<anchor %d %d> mark @mHHAS" % (r(holx(b, HHASER)), ya),
                 "<anchor %d %d> mark @mPOST" % (r(postx[b]), ya),
                 "<anchor %d %d> mark @mRIGHT" % (r(d["right"]), ya),
                 "<anchor %d %d> mark @mMUQ" % (r(muq), ya),
                 "<anchor %d %d> mark @mSIN" % (r(d["sin"]), ya),
                 "<anchor %d %d> mark @mTG" % (r(tgx[b]), ya),
                 "<anchor %d %d> mark @mORPH" % (r(0.03 * d["adv"]), 0),
                 "<anchor %d %d> mark @mBTW" % (0, ya),
                 "<anchor %d %d> mark @mFLOAT" % (r(-(alef["adv"] - alef["right"] - 12)), ya)]
        if has(STRIKE):
            parts.append("<anchor %d %d> mark @mMID" % (r(d["adv"] / 2), r((max(d["y0"], 0) + d["y1"]) / 2)))
        emit("  pos base %s\n    %s;" % (b, "\n    ".join(parts)))
    emit(" } MarkBase;\n} mark;\n")

    emit("feature mkmk {")
    chain = []          # the chains are attached after every shift of a group's first mark: an engine
    cemit = chain.append  # (CoreText) that does not carry a parent's later shift to its followers agrees
    cemit(" lookup BelowChain {\n  lookupflag UseMarkFilteringSet @BELOWSET;")
    for g in bchain:
        b = M.mb(g)
        cemit("  pos mark %s <anchor %d 0> mark @mBCH <anchor %d %d> mark @mLOW;" %
             (g, r(b[0] - G / 2), r((b[0] + b[2]) / 2), r(b[1] - 25)))
    cemit(" } BelowChain;")
    cemit(" lookup AboveChain {\n  lookupflag UseMarkFilteringSet @ABOVERAFE;")
    for g in achain + [MUQDAM, RAFE]:
        b = M.mb(g)
        cemit("  pos mark %s <anchor %d %d> mark @mACH <anchor %d %d> mark @mUP;" %
             (g, r(b[0] - G / 2), ya, r((b[0] + b[2]) / 2), r(b[3] + 25)))
    cemit(" } AboveChain;")

    # single adjustments, made on demand
    singles = {}

    def shx(n):                       # move a mark n units to the right
        n = r(n)
        singles.setdefault("SHX_%s" % str(n).replace("-", "m"), "pos @ANYMARK <%d 0 0 0>;" % n)
        return "SHX_%s" % str(n).replace("-", "m")

    def wide(l, rt):                  # widen a letter: l units on its left, rt on its right
        l, rt = r(l), r(rt)
        singles.setdefault("WIDE_%d_%d" % (l, rt), "pos @ANYBASE <%d 0 %d 0>;" % (l, l + rt))
        return "WIDE_%d_%d" % (l, rt)

    body = []
    bemit = body.append

    # ---- centring: each further mark of a group moves the first one right by half its width
    def centring(tag, fset, first, chain, low):
        wcl = defaultdict(list)
        for g in chain:
            wcl[r((M.w(g) + G) / 2)].append(g)
        for pos in (1, 2, 3):
            bemit(" lookup %sCentre%d {\n  lookupflag UseMarkFilteringSet %s;" % (tag, pos, fset))
            mid = " ".join(["%s" % cl(chain + [low])] * (pos - 1))
            for sh, gs in sorted(wcl.items()):
                bemit("  pos @ANYBASE %s' lookup %s %s %s;" % (first, shx(sh), mid, cl(gs)))
            bemit(" } %sCentre%d;" % (tag, pos))

    centring("Below", "@BELOWSET", "@BCHAIN", bchain, LOWDOT)
    centring("Above", "@ABOVESET", "@ACHAIN", achain, UPDOT)

    # ---- marks below: room under the letter
    # A sequence of marks decides only the width W of its group; what each letter does about a
    # group of width W is one single-adjustment lookup with a value per letter.
    wq = width_classes(M, bchain, (0.7, 1.2, 1.55, 2.2, 3.3, 4.7))
    widths = sorted(wq)

    def seqs(k, ws):
        if k == 0:
            yield ()
            return
        for s in seqs(k - 1, ws):
            for w in ws:
                yield s + (w,)

    def room_lookup(W, sh=0):
        """Widening for a group of width W centred under the letter, moved sh units to the left."""
        W = qz(W)
        name = "ROOM_%d_%d" % (W, sh)
        if name not in singles:
            vals = []
            for b in soft:
                d = M.base[b]
                c, adv = d["below"][0], d["adv"]
                el = max(0, G / 2 - (c - W / 2 - sh))
                er = 0 if sh else max(0, (c + W / 2) - (adv - G / 2))
                el, er = (qz(el) if el >= TOL else 0), (qz(er) if er >= TOL else 0)
                if el or er:
                    vals.append("pos %s <%d 0 %d 0>;" % (b, el, el + er))
            singles[name] = " ".join(vals)
        return name if singles[name] else None

    pre_reach = max(M.marks[g][1] - M.mb(g)[0] for g in PRE_BELOW)     # anchor to left edge
    rho = defaultdict(list)            # room between the group's centre and a prepositive accent
    for b in soft:
        rho[qz(M.base[b]["pre"] - pre_reach - G - M.base[b]["below"][0])].append(b)
    nb = 0
    bemit(" lookup BelowRoom {\n  lookupflag UseMarkFilteringSet @BELOWPRE;")
    # letters with a descender: the group keeps to its side of the stem
    hrules = defaultdict(list)
    for b in hard:
        d = M.base[b]
        c, adv = d["below"][0], d["adv"]
        for pre in (1, 0):
            for k in ((3, 2, 1) if (not pre and d["below"][1] > 0) else (2, 1)):   # three only inside final kaf
                for s in seqs(k, widths):
                    W = sum(s) + (k - 1) * G
                    lft, rgt = c - W / 2, c + W / 2
                    sh = pp = 0
                    up = False
                    hi = d["hi"]
                    if pre:
                        ph = d["pre"] - pre_reach - G
                        hi = ph if hi is None else min(hi, ph)
                    if hi is not None and rgt > hi:
                        sh = hi - rgt
                    if d["lo"] is not None and lft + sh < d["lo"]:
                        need = d["lo"] - (lft + sh)
                        if pre:                       # nowhere to go: the prepositive accent moves out
                            pp = need
                        sh += need
                        up = True
                    el = max(0, G / 2 - (lft + sh)) if d["lo"] is None else 0
                    er = max(0, (rgt + sh) - (adv - G / 2)) if (d["hi"] is None and not pre) else pp
                    q = lambda v: (qz(v) if abs(v) >= TOL else 0)
                    qsh = 0 if abs(sh) < TOL else (-(-sh // Q) * Q if up else (sh // Q) * Q)   # toward the free side
                    key = (pre, k, s, int(qsh), q(el), q(er), (qup(pp) if pp >= TOL else 0))
                    if any(key[3:]):
                        hrules[key].append(b)
    for (pre, k, s, sh, el, er, pp), bs in sorted(hrules.items(), key=lambda kv: (-kv[0][0], -kv[0][1], kv[0][2:])):
        first = cl(wq[s[0]]) + "'" + (" lookup %s" % shx(sh) if sh else "")
        rest = " ".join(cl(wq[w]) + "'" for w in s[1:])
        tail = (cl(PRE_BELOW) + ("' lookup %s" % shx(pp) if pp else "")) if pre else ""
        bemit("  pos %s'%s %s %s %s;" % (cl(bs), " lookup %s" % wide(el, er) if (el or er) else "", first, rest, tail))
        nb += 1
    for k in (2, 1):                   # with yetiv or dehi at the letter's right foot
        for s in seqs(k, widths):
            W = sum(s) + (k - 1) * G
            for rv, bs in sorted(rho.items()):
                sh = max(0, W / 2 - rv)
                sh = qz(sh) if sh >= TOL else 0
                lk = room_lookup(W, sh) if sh else None
                if not sh:
                    lk = room_lookup(W)
                if sh or lk:
                    first = cl(wq[s[0]]) + "'" + (" lookup %s" % shx(-sh) if sh else "")
                    rest = " ".join(cl(wq[w]) + "'" for w in s[1:])
                    bemit("  pos %s'%s %s %s %s;" % (cl(bs), " lookup %s" % lk if lk else "", first, rest, cl(PRE_BELOW)))
                    nb += 1
    for k in (3, 2, 1):
        for s in seqs(k, widths):
            lk = room_lookup(sum(s) + (k - 1) * G)
            if lk:
                bemit("  pos @ANYBASE' lookup %s %s;" % (lk, " ".join(cl(wq[w]) + "'" for w in s)))
                nb += 1
    bemit(" } BelowRoom;")

    # ---- Yerushalaim: the orphan vowel keeps clear of the vowel and accent under the lamed
    ow = max(M.w(g) for g in orph)
    bemit(" lookup OrphanRoom {\n  lookupflag UseMarkFilteringSet %s;" % cl(belowset + orph))
    for k in (3, 2, 1):
        for s in seqs(k, widths):
            W = sum(s) + (k - 1) * G
            grp = defaultdict(list)
            for b in LAMEDS:
                if b in M.base:
                    d = M.base[b]
                    need = (0.03 * d["adv"] + ow / 2 + G) - (d["below"][0] - W / 2)
                    if need >= TOL:
                        grp[qup(need)].append(b)
            for need, bs in sorted(grp.items()):
                bemit("  pos %s' lookup %s %s %s' lookup %s;" % (cl(bs), wide(need, 0), " ".join(cl(wq[w]) + "'" for w in s),
                                                             cl(orph), shx(-need)))
    bemit(" } OrphanRoom;")

    # ---- accents above: holam, the postpositive accents, telisha gedola
    aq = width_classes(M, achain, (1.2, 2.2, 3.3, 4.2))
    awidths = sorted(aq)
    hr, ga = M.w(HOLAM) / 2, G * 0.8
    tg_half = M.w(TG) / 2
    na = 0

    def aseq(s, first_lookup):
        return " ".join(cl(aq[w]) + "'" + (" lookup %s" % first_lookup if (i == 0 and first_lookup) else "")
                        for i, w in enumerate(s))

    def solve(W, lam, rm):
        """Group of width W: lam is the free half-room on the crowded side, rm the room to give way."""
        dfc = max(0, W / 2 - lam)
        sh = min(dfc, max(0, rm - W / 2))
        rem = dfc - sh
        return (qup(sh) if sh >= TOL else 0), (qup(rem) if rem >= TOL else 0)

    bemit(" lookup AboveRoom {\n  lookupflag UseMarkFilteringSet @ABOVEALL;")
    for b in tall:
        d = M.base[b]
        for k in (2, 1):
            for s in seqs(k, awidths):
                W = sum(s) + (k - 1) * G
                sh = d["alo"] - (d["above"] - W / 2)
                if sh >= TOL:
                    bemit("  pos %s' %s;" % (b, aseq(s, shx(qup(sh)))))
                    bemit("  pos %s' %s' %s;" % (b, cl([HOLAM, HHASER]), aseq(s, shx(qup(sh)))))
                if k == 1:               # after geresh muqdam the accent is chained to its left and moves with it
                    left = d["right"] - M.w(MUQDAM) / 2 - G - W
                    if d["alo"] - left >= TOL:
                        m = shx(qup(d["alo"] - left))
                        bemit("  pos %s' %s' lookup %s %s';" % (b, MUQDAM, m, cl(aq[s[0]])))
                    na += 2
    for hol in (HOLAM, HHASER):        # holam at the letter's left shoulder: accents give way to the right
        grp = defaultdict(list)
        for b in anybase:
            d = M.base[b]
            grp[(qz(d["above"] - (holx(b, hol) + hr) - ga), qz(d["adv"] + OVER - d["above"]))].append(b)
        for k in ((2, 1) if hol == HOLAM else (1,)):
            for s in seqs(k, awidths):
                W = sum(s) + (k - 1) * G
                for (lam, rm), bs in sorted(grp.items()):
                    sh, rem = solve(W, lam, rm)
                    if sh or rem:
                        bemit("  pos %s'%s %s'%s %s;" % (cl(bs), " lookup %s" % wide(rem, 0) if rem else "", hol,
                                                         " lookup %s" % shx(-rem) if rem else "", aseq(s, shx(sh) if sh else None)))
                        na += 1
    pq = width_classes(M, POST, (2.2,))        # pashta and telisha qetana; segolta and zinor
    for pw, pgs in sorted(pq.items()):   # an accent and a postpositive accent on the last letter
        grp = defaultdict(list)
        for b in anybase:
            d = M.base[b]
            grp[(qz(d["above"] - (postx[b] + pw / 2) - ga), qz(d["adv"] + OVER - d["above"]))].append(b)
        for s in seqs(1, awidths):
            for (lam, rm), bs in sorted(grp.items()):
                sh, rem = solve(s[0], lam, rm)
                if sh or rem:
                    p = cl(pgs) + "'" + (" lookup %s" % shx(-rem) if rem else "")
                    a = aseq(s, shx(sh) if sh else None)
                    bemit("  pos %s' %s %s;" % (cl(bs), a, p))
                    bemit("  pos %s' %s %s;" % (cl(bs), p, a))
                    na += 2
    grp = defaultdict(list)            # an accent and telisha gedola on the first letter
    for b in anybase:
        d = M.base[b]
        grp[(qz(tgx[b] - tg_half - ga - d["above"]), qz(d["above"] + OVER))].append(b)
    for s in seqs(1, awidths):
        for (lam, rm), bs in sorted(grp.items()):
            sh, rem = solve(s[0], lam, rm)
            if sh or rem:
                t = TG + "'" + (" lookup %s" % shx(rem) if rem else "")
                a = aseq(s, shx(-sh) if sh else None)
                bemit("  pos %s' %s %s;" % (cl(bs), a, t))
                bemit("  pos %s' %s %s;" % (cl(bs), t, a))
                na += 2
    grp = defaultdict(list)            # holam and a postpositive accent
    for hol in (HOLAM, HHASER):
        for pw, pgs in sorted(pq.items()):
            for b in anybase:
                dfc = (postx[b] + pw / 2) - (holx(b, hol) - hr - ga)
                if dfc >= TOL:
                    grp[(hol, pw, qz(dfc))].append(b)
    for (hol, pw, dfc), bs in sorted(grp.items()):
        bemit("  pos %s' %s' %s' lookup %s;" % (cl(bs), hol, cl(pq[pw]), shx(-dfc)))
        na += 1
    bemit(" } AboveRoom;")
    body.extend(chain)

    # ---- rafe: the accents go above it
    rb = M.mb(RAFE)
    lift = r(rb[3] - M.mb(u(0x597))[1] + 25)
    singles["LIFT"] = "pos @ANYMARK <0 %d 0 0>;" % lift
    bemit(" lookup RafeLift {\n  lookupflag UseMarkFilteringSet @ABOVERAFE;")
    bemit("  pos %s %s' lookup LIFT;" % (RAFE, cl(aboveset)))
    bemit("  pos %s %s %s' lookup LIFT;" % (RAFE, cl(aboveset), cl(aboveset)))
    bemit("  pos %s %s %s %s' lookup LIFT;\n } RafeLift;" % (RAFE, cl(aboveset), cl(aboveset), cl(aboveset)))

    acc_h = M.mb(u(0x597))[3] - M.mb(u(0x597))[1]
    singles["DOTUP"] = "pos %s <0 %d 0 0>;" % (UPDOT, r(M.mb(u(0x594))[3] + 25 - M.mb(UPDOT)[1]))
    singles["DOTUP2"] = "pos %s <0 %d 0 0>;" % (UPDOT, r(M.w(HOLAM) + 25))
    singles["DOTDOWN"] = "pos %s <0 %d 0 0>;" % (LOWDOT, -r(M.mb(LOWDOT)[3] - M.mb(u(0x591))[1] + 25))
    bemit(" lookup Puncta {\n  lookupflag UseMarkFilteringSet %s;" % cl(aboveset + belowset + [HOLAM, HHASER]))
    bemit("  pos %s' lookup DOTUP @ACHAIN;" % UPDOT)
    bemit("  pos %s' lookup DOTDOWN %s;" % (LOWDOT, cl(BELOW_ACC)))
    bemit("  pos %s %s %s' lookup DOTUP2;" % (cl(VAVS), cl([HOLAM, HHASER]), UPDOT))
    bemit(" } Puncta;")
    if shins:                          # a postpositive accent on a sin: left of the sin dot
        shin = u(0x5E9)
        d = M.base[shin]
        bemit(" lookup SinPost {\n  lookupflag UseMarkFilteringSet %s;" % cl([SIN] + POST))
        for pw, pgs in sorted(pq.items()):
            need = (postx[shin] + pw / 2) - (d["sin"] - M.w(SIN) / 2 - ga)
            if need >= TOL:
                bemit("  pos %s %s' lookup %s;" % (SIN, cl(pgs), shx(-qz(need))))
        bemit(" } SinPost;")
    if shins:
        # holam and the sin dot on one letter: the holam stands clear of the dot, to its left
        dsh = M.base[u(0x5E9)]
        need = ga - ((dsh["sin"] - M.w(SIN) / 2) - (dsh["left"] + hr))
        if need > 0:
            n = qup(need)
            bemit(" lookup SinHolam {\n  lookupflag UseMarkFilteringSet %s;" % cl([SIN, HOLAM]))
            bemit("  pos %s' lookup %s %s' %s' lookup %s;\n } SinHolam;" % (cl(shins), wide(n, 0), SIN, HOLAM, shx(-n)))
        # holam at a letter's left shoulder and what stands at the right shoulder of the next letter:
        # the shin dot, or the accent beside lamed's ascender
        rules, srules = [], []
        for hol in (HOLAM, HHASER):
            grp = defaultdict(list)
            for b in anybase:
                edge = holx(b, hol) - hr
                for nx in shins:
                    dn = M.base[nx]
                    need = ga - (edge - (-dn["adv"] + dn["right"] + M.w(SHIN) / 2))
                    if need >= TOL / 2:
                        grp[(0, nx, qup(need))].append(b)
                for nx in tall:
                    dn = M.base[nx]
                    for aw in awidths:
                        need = ga - (edge - (-dn["adv"] + max(dn["alo"], dn["above"] - aw / 2) + aw))
                        if need >= TOL / 2:
                            grp[(aw, nx, qup(need))].append(b)
            for (aw, nx, n), bs in sorted(grp.items()):
                (rules if aw else srules).append("  pos %s' lookup %s %s %s %s;" %
                                                 (cl(bs), wide(n, 0), hol, nx, cl(aq[aw]) if aw else SHIN))
        if srules:
            bemit(" lookup HolamShin {\n  lookupflag UseMarkFilteringSet %s;" % cl([HOLAM, HHASER, SHIN]))
            for ln in srules:
                bemit(ln)
            bemit(" } HolamShin;")
        if rules:
            bemit(" lookup HolamNext {\n  lookupflag UseMarkFilteringSet %s;" % cl(aboveset + [HOLAM, HHASER, TG, SHIN] + POST))
            for ln in rules:
                bemit(ln)
            bemit(" } HolamNext;")
    # a tail that runs under the next letter (ayin, most of all in the Italics): room for that letter's marks
    rules = []
    for A in letters:
        t = M.base[A]["tail"]
        if t is None or t > G:
            continue
        for k in (2, 1):
            for sq in seqs(k, widths):
                W = sum(sq) + (k - 1) * G
                grp = defaultdict(list)
                for nx in letters:
                    dn = M.base[nx]
                    if dn["below"][1] > 0 or dn["hi"] is not None:
                        continue
                    right = min(dn["below"][0] + W / 2, dn["adv"] - G / 2) - dn["adv"]
                    need = G * 0.6 - (t - right)
                    if need >= TOL / 2:
                        grp[qup(need)].append(nx)
                for n, ns in sorted(grp.items()):
                    for own in ("", " @BELOWSET", " @BELOWSET @BELOWSET"):     # the letter's own marks
                        rules.append("  pos %s' lookup %s%s %s %s;" % (A, wide(n, 0), own, cl(ns), " ".join(cl(wq[w]) for w in sq)))
    if rules:
        bemit(" lookup TailRoom {\n  lookupflag UseMarkFilteringSet @BELOWSET;")
        for ln in rules:
            bemit(ln)
        bemit(" } TailRoom;")

    allmarks = sorted(set(belowset + aboveset + PRE_BELOW + POST + [TG, HOLAM, HHASER, RAFE, flo, btw] + orph))
    # A rule may widen its letter and shift marks. The widening is done before the marks are attached
    # (lookups "...Pre" at the head of `mark`), the shifts after: HarfBuzz carries a letter's later
    # movement to its marks, CoreText does not, and in this order the two agree.
    lines = "\n".join(body).split("\n")
    pre, post, name = [], [], None
    strip = lambda ln, pat: re.sub(r" lookup (?:%s)\w*" % pat, "", ln)
    act = lambda ln: ln if " lookup " in ln or not ln.lstrip().startswith("pos ") else ln.replace("pos ", "ignore pos ", 1)
    for ln in lines:
        m = re.match(r" lookup (\w+) \{", ln)
        if m:
            name = m.group(1) if m.group(1) in ("BelowRoom", "OrphanRoom", "AboveRoom", "SinHolam", "HolamShin", "HolamNext", "TailRoom") else None
        if name is None:
            post.append(ln)
            continue
        if ln.startswith(" lookup ") or ln.startswith(" } "):
            pre.append(ln.replace(name, name + "Pre"))
            post.append(ln)
        elif ln.lstrip().startswith("lookupflag"):
            pre.append(ln); post.append(ln)
        else:
            pre.append(act(strip(ln, "SHX_")))
            post.append(act(strip(ln, "WIDE_|ROOM_")))
        if ln.startswith(" } "):
            name = None
    def trim(lns):
        """Drop rules that can never act: a repeat of an earlier rule, and `ignore`s at a lookup's end."""
        out, seen = [], set()
        for ln in lns:
            if ln.startswith(" lookup "):
                seen = set()
            if ln.startswith(" } "):
                while out and out[-1].lstrip().startswith("ignore pos "):
                    out.pop()
            elif ln.lstrip().startswith(("pos ", "ignore pos ")):
                key = ln.replace("ignore pos ", "pos ", 1)
                key = re.sub(r" lookup \w+", "", key)
                if key in seen:
                    continue
                seen.add(key)
            out.append(ln)
        return out
    def no_empty(lns):
        out, i = [], 0
        while i < len(lns):
            if lns[i].startswith(" lookup "):
                j = next(k for k in range(i, len(lns)) if lns[k].startswith(" } "))
                if any(l.lstrip().startswith(("pos ", "ignore pos ")) for l in lns[i:j]):
                    out.extend(lns[i:j + 1])
                i = j + 1
            else:
                out.append(lns[i]); i += 1
        return out
    rule_re = re.compile(r"^(\s*(?:ignore )?pos )(\[[^\]]*\]|uni\w+)'((?: lookup \w+)?)(.*)$")

    def merge_runs(lns):
        """Neighbouring rules with the same marks after the letter, and the same actions, become one rule
        over the union of their letters (within such a run each letter stands in one rule only)."""
        out, run, ctx = [], {}, None

        def flush():
            for (head, lk, rest), bases in run.items():
                out.append("%s[%s]'%s%s" % (head, " ".join(bases), lk, rest))
            run.clear()
        for ln in lns:
            m = rule_re.match(ln)
            if not m:
                flush(); ctx = None
                out.append(ln)
                continue
            head, bases, lk, rest = m.groups()
            c = re.sub(r" lookup \w+", "", rest)
            if c != ctx:
                flush(); ctx = c
            got = run.setdefault((head, lk, rest), [])
            got.extend(g for g in bases.strip("[]").split() if g not in got)
        flush()
        return out
    pre, post = no_empty(trim(merge_runs(pre))), no_empty(trim(merge_runs(post)))
    at = L.index("\nfeature mark {")       # the single adjustments stand outside any feature
    L[at:at] = ["@ANYMARK = %s;" % cl(allmarks)] + \
               ["lookup %s { %s } %s;" % (name, rule, name) for name, rule in singles.items() if rule]
    at = L.index(" lookup MarkBase {\n  lookupflag 0;")
    L[at:at] = pre
    L.extend(post)
    emit("} mkmk;")
    stats = dict(below_rules=nb, above_rules=na, singles=len(singles))
    newmarks = lig + postm + [tgm, btw, furt, flo] + orph + sheva_na + dag_h + [CGJ]
    fea = "\n".join(L) + "\n"
    head, gpos = fea.split("} ccmp;", 1)       # the positioning lookups are many and large: extension lookups
    gpos = re.sub(r"(?m)^( ?lookup \w+) \{", r"\1 useExtension {", gpos)
    return head + "} ccmp;" + gpos, newmarks, stats


# ---------------------------------------------------------------- merging the new lookups in

def walk(obj, fn):
    if isinstance(obj, (list, tuple)):
        for o in obj:
            walk(o, fn)
    elif hasattr(obj, "__dict__"):
        fn(obj)
        for v in list(obj.__dict__.values()):
            if isinstance(v, (list, tuple)) or hasattr(v, "__dict__"):
                walk(v, fn)


def merge_layout(font, tmp, replace):
    gd, ngd = font["GDEF"].table, tmp["GDEF"].table
    nsets = getattr(ngd, "MarkGlyphSetsDef", None)
    setoff = 0
    if nsets is not None:
        if getattr(gd, "MarkGlyphSetsDef", None) is None:
            gd.MarkGlyphSetsDef = nsets
            gd.Version = max(gd.Version, 0x00010002)
        else:
            setoff = len(gd.MarkGlyphSetsDef.Coverage)
            gd.MarkGlyphSetsDef.Coverage.extend(nsets.Coverage)
            gd.MarkGlyphSetsDef.MarkSetCount = len(gd.MarkGlyphSetsDef.Coverage)
    for tag in ("GSUB", "GPOS"):
        if tag not in tmp:
            continue
        T, N = font[tag].table, tmp[tag].table
        off = len(T.LookupList.Lookup)

        def fix(o):
            if type(o).__name__ in ("SubstLookupRecord", "PosLookupRecord"):
                o.LookupListIndex += off
        for lk in N.LookupList.Lookup:
            walk(lk.SubTable, fix)
            if lk.LookupFlag & 0x10:
                lk.MarkFilteringSet += setoff
            T.LookupList.Lookup.append(lk)
        T.LookupList.LookupCount = len(T.LookupList.Lookup)
        # the new features, as the feature file gave them to hebr
        nheb = [s for s in N.ScriptList.ScriptRecord if s.ScriptTag == "hebr"][0].Script.DefaultLangSys
        new_idx = []
        for fi in nheb.FeatureIndex:
            fr = N.FeatureList.FeatureRecord[fi]
            rec = ot.FeatureRecord()
            rec.FeatureTag = fr.FeatureTag
            rec.Feature = ot.Feature()
            rec.Feature.FeatureParams = None
            rec.Feature.LookupListIndex = [i + off for i in fr.Feature.LookupListIndex]
            rec.Feature.LookupCount = len(rec.Feature.LookupListIndex)
            T.FeatureList.FeatureRecord.append(rec)
            new_idx.append(len(T.FeatureList.FeatureRecord) - 1)
        T.FeatureList.FeatureCount = len(T.FeatureList.FeatureRecord)
        heb = [s for s in T.ScriptList.ScriptRecord if s.ScriptTag == "hebr"][0].Script
        for ls in [heb.DefaultLangSys] + [l.LangSys for l in heb.LangSysRecord]:
            keep = [i for i in ls.FeatureIndex if T.FeatureList.FeatureRecord[i].FeatureTag not in replace[tag]]
            ls.FeatureIndex = keep + new_idx
            ls.FeatureCount = len(ls.FeatureIndex)
        # feature list back in alphabetical order
        recs = T.FeatureList.FeatureRecord
        perm = sorted(range(len(recs)), key=lambda i: (recs[i].FeatureTag, i))
        newpos = {old: new for new, old in enumerate(perm)}
        T.FeatureList.FeatureRecord = [recs[i] for i in perm]
        for s in T.ScriptList.ScriptRecord:
            for ls in ([s.Script.DefaultLangSys] if s.Script.DefaultLangSys else []) + [l.LangSys for l in s.Script.LangSysRecord]:
                ls.FeatureIndex = sorted(newpos[i] for i in ls.FeatureIndex)
                if ls.ReqFeatureIndex != 0xFFFF:
                    ls.ReqFeatureIndex = newpos[ls.ReqFeatureIndex]
        fv = getattr(T, "FeatureVariations", None)
        if fv is not None:
            for rec in fv.FeatureVariationRecord:
                for sub in rec.FeatureTableSubstitution.SubstitutionRecord:
                    sub.FeatureIndex = newpos[sub.FeatureIndex]


def rename(font, style_hint=None):
    name = font["name"]
    for n in name.names:
        s = n.toUnicode()
        if n.nameID in (1, 3, 4, 16, 18, 21):
            s = s.replace(FAMILY_OLD, FAMILY_NEW)
        elif n.nameID in (6, 20):
            s = s.replace(FAMILY_OLD, FAMILY_NEW.replace(" ", ""))
        elif n.nameID == 5:
            s = s + "; " + VERSION_NOTE
        elif n.nameID == 0:
            s = s + " Hebrew layout for the Masoretic text, critical signs and transliteration letters: Biscop.org, 2026."
        else:
            continue
        n.string = s


def build(src, dst, fea_out=None):
    font = TTFont(src)
    for t in ("hdmx", "LTSH", "VDMX", "DSIG"):
        if t in font:
            del font[t]
    font["glyf"].keys()                       # load
    add_glyphs(font)
    cfea = getattr(font, "_coptic_fea", "")
    M = Metrics(font)
    fea, newmarks, stats = make_fea(font, M)
    if fea_out:
        open(fea_out, "w").write(fea)
    cd = font["GDEF"].table.GlyphClassDef.classDefs
    for g in newmarks:
        cd[g] = 3
    for g in font.getGlyphOrder():
        if g == "uni25E6" or re.fullmatch(r"uni(2E0[0-9A-D]|27E[67])", g):
            cd.setdefault(g, 1)
    buf = io.BytesIO()
    font.save(buf)
    buf.seek(0)
    tmp = TTFont(buf)
    addOpenTypeFeaturesFromString(tmp, fea, tables=["GSUB", "GPOS", "GDEF"])
    buf.seek(0)
    font = TTFont(buf)
    merge_layout(font, tmp, {"GSUB": ("ccmp",), "GPOS": ("mark", "mkmk", "abvm", "blwm")})
    if cfea:
        buf = io.BytesIO()
        font.save(buf)
        buf.seek(0)
        tmp = TTFont(buf)
        addOpenTypeFeaturesFromString(tmp, cfea, tables=["GSUB", "GDEF"])
        buf.seek(0)
        font = TTFont(buf)
        merge_coptic(font, tmp)
    rename(font)
    font.save(dst)
    return stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("src"); ap.add_argument("dst"); ap.add_argument("--fea")
    a = ap.parse_args()
    print(a.dst, build(a.src, a.dst, a.fea))

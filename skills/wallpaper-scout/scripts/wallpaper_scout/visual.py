"""Appearance comparison on small cover frames. All matches remain reversible."""
from __future__ import annotations

from collections import namedtuple
from math import sqrt

from . import alignment

# 48 samples allow integral-image pooling at many small crops without dependencies.
SIDE = 48
GRID = 12
MIN_EDGES = 106
Signature = namedtuple("Signature", "full mirrored crops levels")
Reference = namedtuple("Reference", "signature aspect")
_popcount = getattr(int, "bit_count", lambda v: bin(v).count("1"))


def _extent(rgb, width, height):
    """Discard padding. Do not trim black art past the centre of the image."""
    def live(offset, stride, length):
        return sum(max(rgb[k:k+3]) > 12 for k in range(offset, offset + stride * length,
                                                        stride * max(1, length // 40))) >= 2

    def edges(count, stride, cross, length):
        left, right = 0, count
        while left < count // 3 and not live(left*stride, cross, length):
            left += 1
        while right > 2 * count // 3 and not live((right-1)*stride, cross, length):
            right -= 1
        return left, right

    x0, x1 = edges(width, 3, width*3, height)
    y0, y1 = edges(height, width*3, 3, width)
    return x0, y0, x1, y1


def _integral(rgb, width, height, bounds=None):
    x0, y0, x1, y1 = bounds or _extent(rgb, width, height)
    xs = [3 * (x0 + (i * 2 + 1) * (x1-x0) // (4*SIDE)) for i in range(2*SIDE)]
    ys = [3 * width * (y0 + (i * 2 + 1) * (y1-y0) // (4*SIDE)) for i in range(2*SIDE)]
    pixels = [[0] * (SIDE+1)]
    for y in range(0, len(ys), 2):
        line, prev, s = [0], pixels[-1], 0
        for x in range(0, len(xs), 2):
            for start in (ys[y], ys[y+1]):
                for dx in (xs[x], xs[x+1]):
                    k = start + dx
                    s += 3*rgb[k] + 6*rgb[k+1] + rgb[k+2]
            line.append(s+prev[x//2+1])
        pixels.append(line)
    return pixels


def _patch(matrix, x, y, w, h):
    def stops(start, span):
        return [max(0, min(SIDE, start + round(span*i/GRID))) for i in range(GRID+1)]
    xs, ys = stops(x, w), stops(y, h)
    values = []
    for top, bottom in zip(ys, ys[1:]):
        if top == bottom:
            top, bottom = (0, 1) if not top else (SIDE-1, SIDE)
        a, b = matrix[top], matrix[bottom]
        for l, r in zip(xs, xs[1:]):
            if l == r:
                l, r = (0, 1) if not l else (SIDE-1, SIDE)
            values.append((b[r]-a[r]-b[l]+a[l]) // (40*(bottom-top)*(r-l)))
    return values


def _encode(values):
    avg = sum(values) / len(values)
    contrast = sqrt(sum((v-avg)**2 for v in values) / len(values))
    if contrast < 5:
        return None
    # Ignore absolute brightness. A common sky or dark margin is weak evidence.
    threshold = max(3.0, contrast * .24)
    signs = strong = 0
    for index, value in enumerate(values):
        for delta in (value-values[index-1] if index % GRID else 0,
                      value-values[index-GRID] if index >= GRID else 0):
            signs = (signs << 1) | (delta > 0)
            strong = (strong << 1) | (abs(delta) > threshold)
    return signs, strong


def signature(rgb, width=320, height=180):
    if not rgb or len(rgb) != width*height*3:
        return None
    return _signature(_integral(rgb, width, height))


def _signature(pixels):
    values = _patch(pixels, 0, 0, SIDE, SIDE)
    full = _encode(values)
    if full is None:
        return None
    mirrored = _encode([values[i+GRID-1-j] for i in range(0, len(values), GRID)
                        for j in range(GRID)])
    crops = [full]
    # Also compare a recut of one cover against the other, in both directions.
    for w, h in ((48,48), (44,44), (40,40), (36,36), (32,32), (28,28),
                 (36,48), (48,36), (28,48), (48,28)):
        def offsets(span):
            if span == SIDE:
                return (-8, -4, -2, 0, 2, 4, 8) if w == h else (-4, 0, 4)
            return range(-4, SIDE-span+5, 2 if span >= 36 else 4)
        for x in offsets(w):
            for y in offsets(h):
                if not x and not y and w == h == SIDE:
                    continue
                code = _encode(_patch(pixels, x, y, w, h))
                if code:
                    crops.append(code)
    return Signature(full, mirrored, crops, alignment.levels(pixels))


def similarity(a, b):
    """Return a 0..100 visual score, never a probability or a semantic label."""
    if a is None or b is None:
        return None
    best = 0.0
    for target, source in ((a,b),(b,a)):
        for code, mask in (target.full, target.mirrored):
            for other, active in source.crops:
                common = mask & active
                total = _popcount(mask | active)
                if total < MIN_EDGES:
                    continue
                errors = _popcount((code ^ other) & common)
                same = _popcount(common) - 2 * errors
                best = max(best, same / total)
    # Only resolve borderline pairs. Broadly different compositions should
    # stay separate even if they share one detailed object or character.
    if .30 <= best < .42:
        best = max(best, alignment.score(a.levels, b.levels))
    return round(best*100, 1)


def close(score):
    return score is not None and score >= 42


def reference(rgb, width, height):
    """Prepare one screenshot for comparison, retaining no source bytes."""
    if min(width, height) < GRID or not rgb or len(rgb) != width*height*3:
        return None
    bounds = _extent(rgb, width, height)
    x0, y0, x1, y1 = bounds
    pixels = _integral(rgb, width, height, bounds)
    sig = _signature(pixels)
    if sig is None:
        return None
    # A gradient or a single hard edge can have high overall contrast.
    # Require local details and enough strong edges to cover at least half
    # the minimum comparison mask used in similarity().
    _, _, _, details, _ = sig.levels[0][0]
    if _popcount(details) < 5 or _popcount(sig.full[1]) < MIN_EDGES // 2:
        return None
    # Menus, docks and social-media captions can frame the actual wallpaper.
    for top, bottom in ((0, 3), (2, 4), (0, 6), (3, 0), (4, 4), (6, 6)):
        code = _encode(_patch(pixels, 0, top, SIDE, SIDE-top-bottom))
        if code:
            sig.crops.append(code)
    return Reference(sig, (x1-x0)/(y1-y0))


def _regions(aspect):
    """Slide a window with the screenshot's proportions over the cover."""
    # The integral image is square, so aspect is relative to the unpadded art.
    for span in range(SIDE, SIDE-17, -4):
        shorter = round(span * min(aspect, 1/aspect))
        if shorter < GRID:
            break
        w, h = (shorter, span) if aspect < 1 else (span, shorter)
        for y in range(0, SIDE-h+1, 1 if h < 32 else 2):
            for x in range(0, SIDE-w+1, 1 if w < 32 else 2):
                yield x, y, w, h


def match(ref, frame):
    """Compare a prepared screenshot with one 320×180 Workshop thumbnail."""
    if ref is None or not frame or len(frame) != 320*180*3:
        return None
    bounds = _extent(frame, 320, 180)
    x0, y0, x1, y1 = bounds
    pixels = _integral(frame, 320, 180, bounds)
    sig = _signature(pixels)
    if sig is None:
        return None
    # Sparse line art may not fill a full comparison mask. Test only the
    # original aligned views in that case, never a large pool of weak crops.
    sparse = 0.0
    for code, mask in (ref.signature.full, ref.signature.mirrored):
        other, active = sig.full
        n = _popcount(mask | active)
        if MIN_EDGES // 2 <= n < MIN_EDGES:
            shared = mask & active
            errors = _popcount((code ^ other) & shared)
            sparse = max(sparse, (_popcount(shared) - 2*errors) / n)
    ratio = ref.aspect * (y1-y0)/(x1-x0)
    for window in _regions(ratio):
        code = _encode(_patch(pixels, *window))
        if code:
            sig.crops.append(code)
    return max(round(100*sparse, 1), similarity(ref.signature, sig))


def annotate(items, signatures, seed=None, cache=None):
    """Keep every ID. Attach covers to a representative, avoiding transitive drift."""
    from urllib.parse import urlsplit

    memo = {} if cache is None else cache

    def compare(a, b):
        path = urlsplit(a["preview"]).path.rstrip("/")
        if path and path == urlsplit(b["preview"]).path.rstrip("/"):
            return 100.0
        key = (a["id"], b["id"])
        if key not in memo:
            memo[key] = similarity(signatures.get(a["id"]), signatures.get(b["id"]))
        return memo[key]

    representatives = []
    for i, row in enumerate(items, 1):
        for field in ("similar_to", "similarity", "reference_score"):
            row.pop(field, None)
        if seed:
            row["reference_score"] = compare(row, seed)
        best, index = 0, None
        for j in representatives:
            value = compare(row, items[j-1])
            if close(value) and value > best:
                best, index = value, j
        if index:
            row.update(similar_to=index, similarity=best)
        else:
            representatives.append(i)
    return representatives

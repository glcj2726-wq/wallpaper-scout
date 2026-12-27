"""A second test for covers with plausible global structure but a shifted crop."""
from __future__ import annotations

from functools import lru_cache
from math import sqrt

# At most 20 x 20 contrast samples. Leave a blank margin at every row boundary
# so a horizontal translation represented by a bit shift cannot wrap around.
SIDE = 20
STRIDE = SIDE * 2
SIZES = range(SIDE, 13, -1)
HORIZONTAL = (2 ** (2 * STRIDE * SIDE) - 1) // 3
_popcount = getattr(int, "bit_count", lambda v: bin(v).count("1"))


@lru_cache(maxsize=7)
def _offsets(size):
    steps = range(-(size // 4), SIDE - size + size // 4 + 1)
    overlap = {x: size - max(0, -x, x + size - SIDE) for x in steps}
    return [2 * (STRIDE*y + x) for x in steps for y in steps
            if overlap[x] * overlap[y] >= size * size * .70]


def _level(integral, size, flip=False):
    axis = [round(i*(len(integral)-1)/size) for i in range(size+1)]
    values = []
    for top, bottom in zip(axis, axis[1:]):
        a, b = integral[top], integral[bottom]
        line = [(b[r]-a[r]-b[l]+a[l]) // (40*(bottom-top)*(r-l))
                for l, r in zip(axis, axis[1:])]
        values.append(line[::-1] if flip else line)
    avg = sum(map(sum, values)) / (size*size)
    contrast = sqrt(sum((v-avg)**2 for row in values for v in row) / (size*size))
    threshold = max(contrast * .30, 9)
    signs = strong = valid = details = peaks = 0
    for y in range(1, size-1):
        for x in range(1, size-1):
            offset = 2 * (STRIDE*y + x)
            left, right = values[y][x-1], values[y][x+1]
            above, below = values[y-1][x], values[y+1][x]
            high = 4*values[y][x] - left - right - above - below
            if abs(high) > 2*threshold:
                details |= 1 << offset
                if high > 0:
                    peaks |= 1 << offset
            for delta in (right - left, below - above):
                if abs(delta) > threshold:
                    strong |= 1 << offset
                    if delta > 0:
                        signs |= 1 << offset
                valid |= 1 << offset
                offset += 1
    return signs, strong, valid, details, peaks


def levels(integral):
    scales = [_level(integral, width) for width in SIZES]
    return (scales[0], _level(integral, SIDE, flip=True)), scales


def _move(bits, offset):
    return bits >> -offset if offset < 0 else bits << offset


def score(a, b):
    """Align horizontal and vertical contours, then independently verify fine detail."""
    best = detail = 0.0
    for reverse, (target, source) in enumerate(((a,b), (b,a))):
        for size, (other, active, valid, features, peaks) in zip(SIZES, source[1]):
            if reverse and size == SIDE:
                continue
            for off in _offsets(size):
                moved = _move(active, off)
                for code, mask, cover, sharp, bright in target[0]:
                    shared = moved & mask
                    count = _popcount(shared)
                    if count < 150:
                        continue
                    area = _move(valid, off) & cover
                    union = (moved | mask) & area
                    wrong = shared & (code ^ _move(other, off))
                    size_all, errors = _popcount(union), _popcount(wrong)
                    if (count - 2*errors) / size_all < max(best, .30):
                        continue
                    xs, xu = _popcount(shared & HORIZONTAL), _popcount(union & HORIZONTAL)
                    if min(xs, count-xs) < 38:
                        continue
                    xe = _popcount(wrong & HORIZONTAL)
                    agreement = min((xs - 2*xe) / xu, (count-xs - 2*(errors-xe)) / (size_all-xu))
                    if agreement <= best or agreement < .32:
                        continue
                    best = agreement
                    moved_detail = _move(features, off)
                    both = moved_detail & sharp
                    misses = _popcount(both & (bright ^ _move(peaks, off)))
                    detail = (_popcount(both) - 2*misses) / max(1, _popcount((moved_detail | sharp) & area))
    # A shared silhouette or horizon alone is insufficient.
    return max(0.0, min(1.0, best + detail * .25, detail * 2))

"""In-memory reference matching. No Workshop requests or saved images."""
import sys
import unittest
from math import cos, sin
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "wallpaper-scout" / "scripts"))
from wallpaper_scout import visual


def pattern(luma):
    return b"".join(bytes([int(luma(x, y))])*3 for y in range(180) for x in range(320))


def region(frame, x, y, width, height, flip=False):
    xs = range(x, x+width)
    if flip:
        xs = xs[::-1]
    return b"".join(frame[k:k+3] for j in range(y, y+height)
                    for k in (3*(320*j+i) for i in xs))


class ScreenshotMatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cover = pattern(lambda x, y: 132 + 38*sin(x*.062+1)*cos(y*.13+1)
                            + 41*cos(y*.07-x*.03+1) + 34*sin(x*.00075*y+y*.04+1))
        cls.other = pattern(lambda x, y: 118 + 41*sin(x*.002*y+1)
                            + 25*cos(y*.2-x*.045) + 37*cos(x*.11+y*.05+2))

    def test_off_centre_portrait_and_wide_strip(self):
        for x, y, w, h in ((207, 15, 86, 152), (40, 42, 253, 63)):
            with self.subTest(aspect=w/h):
                pixels = region(self.cover, x, y, w, h)
                ref = visual.reference(pixels, w, h)
                self.assertGreater(visual.match(ref, self.cover), 60)
                self.assertLess(visual.match(ref, self.other), 42)

    def test_mirrored_crop_and_letterboxed_preview(self):
        pad = bytes(70*3)
        square = region(self.cover, 70, 0, 180, 180)
        framed = b"".join(pad + square[i:i+540] + pad for i in range(0, len(square), 540))
        ref = visual.reference(region(self.cover, 138, 10, 79, 161, flip=True), 79, 161)
        self.assertGreater(visual.match(ref, framed), 60)

    def test_taskbar_and_full_image(self):
        ref = visual.reference(self.cover, 320, 180)
        self.assertEqual(visual.match(ref, self.cover), 100)
        bar = bytes([50])*320*23*3
        with_bar = visual.reference(self.cover + bar, 320, 203)
        self.assertGreater(visual.match(with_bar, self.cover), 70)
        self.assertIsNone(visual.match(ref, bytes(len(self.cover))))
        self.assertIsNone(visual.match(ref, b"short"))

    def test_sparse_aligned_screenshot(self):
        sparse = pattern(lambda x, y: 126+55*sin(x*.1)+50*cos(y*.16*x*.02) if x<70 else 120)
        ref = visual.reference(sparse, 320, 180)
        self.assertIsNotNone(ref)
        self.assertLess(bin(ref.signature.full[1]).count("1"), visual.MIN_EDGES)
        self.assertEqual(visual.match(ref, sparse), 100)
        self.assertLess(visual.match(ref, self.other), 42)

    def test_insufficient_information(self):
        self.assertIsNone(visual.match(None, self.cover))
        self.assertIsNone(visual.reference(b"short", 320, 180))
        self.assertIsNone(visual.reference(b"", 0, 0))
        for pixels in (bytes(len(self.cover)), pattern(lambda x, y: x*.7),
                       pattern(lambda x, y: 60 if x < 230 else 200)):
            self.assertIsNone(visual.reference(pixels, 320, 180))


if __name__ == "__main__":
    unittest.main()

import json
import sys
import tempfile
import unittest
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageStat
except ImportError:  # pragma: no cover - depends on the environment
    Image = None

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

cc = None
if Image is not None:
    import code_cover as cc  # noqa: E402


def find_test_font():
    try:
        return cc.find_font(None)
    except SystemExit:
        return None


def make_person(path):
    """Synthetic cutout: head + shoulders on a transparent background, cut at the bottom and sides."""
    im = Image.new("RGBA", (600, 800), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([-80, 470, 680, 1100], fill=(236, 236, 230, 255))   # shoulders, run off the sides and bottom
    d.rectangle([255, 330, 345, 520], fill=(214, 170, 140, 255))  # neck
    d.ellipse([180, 90, 420, 390], fill=(222, 178, 146, 255))     # face
    d.ellipse([170, 60, 430, 230], fill=(30, 28, 26, 255))        # hair
    d.ellipse([240, 220, 270, 240], fill=(40, 30, 25, 255))       # eyes
    d.ellipse([330, 220, 360, 240], fill=(40, 30, 25, 255))
    im.save(path)


def make_hero(path):
    im = Image.new("RGB", (900, 420), (246, 247, 250))
    d = ImageDraw.Draw(im)
    for i in range(6):
        for j in range(4):
            shade = 200 - (i * 13 + j * 17) % 120
            d.rectangle([60 + i * 135, 60 + j * 85, 180 + i * 135, 130 + j * 85], fill=(shade, shade, shade + 20))
    im.save(path)


@unittest.skipIf(Image is None, "Pillow is not installed")
class CodeCoverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.font = find_test_font()
        if not cls.font:
            raise unittest.SkipTest("No CJK font found on this machine (set COVER_FONT to run these tests)")
        cls.temp = tempfile.TemporaryDirectory()
        root = Path(cls.temp.name)
        cls.person = str(root / "person.png")
        cls.hero = str(root / "hero.png")
        make_person(cls.person)
        make_hero(cls.hero)
        cls.root = root

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def options(self, **kw):
        base = dict(lines=["一堆资料", "一眼抓重点"], ratio="3:4", stamp="系列名", photo=self.person,
                    hero=self.hero, hero_mark=(0.4, 0.6, 0.15, 0.15), hero_note="看这里", font=self.font, seed=7)
        base.update(kw)
        return cc.CoverOptions(**base)

    def test_portrait_size_and_content(self):
        img = cc.build_cover(self.options(ratio="3:4"))
        self.assertEqual(img.size, (1536, 2048))
        self.assertGreater(max(ImageStat.Stat(img.convert("L")).stddev), 10)

    def test_landscape_size_both_layouts(self):
        for layout in ("person-right", "person-left"):
            with self.subTest(layout=layout):
                img = cc.build_cover(self.options(ratio="4:3", layout=layout))
                self.assertEqual(img.size, (2048, 1536))
                self.assertGreater(max(ImageStat.Stat(img.convert("L")).stddev), 10)

    def test_same_seed_is_identical(self):
        a = cc.build_cover(self.options(seed=3))
        b = cc.build_cover(self.options(seed=3))
        self.assertEqual(a.tobytes(), b.tobytes())

    def test_different_seed_changes_texture(self):
        a = cc.build_cover(self.options(photo=None, hero=None, hero_mark=None, hero_note="", seed=1))
        b = cc.build_cover(self.options(photo=None, hero=None, hero_mark=None, hero_note="", seed=2))
        self.assertNotEqual(a.tobytes(), b.tobytes())

    def test_title_only_and_hero_only(self):
        for ratio, size in (("3:4", (1536, 2048)), ("4:3", (2048, 1536))):
            with self.subTest(ratio=ratio):
                only_title = cc.build_cover(self.options(ratio=ratio, photo=None, hero=None, hero_mark=None, hero_note=""))
                only_hero = cc.build_cover(self.options(ratio=ratio, photo=None))
                self.assertEqual(only_title.size, size)
                self.assertEqual(only_hero.size, size)
                self.assertNotEqual(only_title.tobytes(), only_hero.tobytes())

    def test_missing_font_exits(self):
        with self.assertRaises(SystemExit):
            cc.build_cover(self.options(font=str(self.root / "missing-font.ttf")))

    def test_bad_inputs_exit(self):
        with self.assertRaises(SystemExit):
            cc.build_cover(self.options(lines=[]))
        with self.assertRaises(SystemExit):
            cc.build_cover(self.options(accent_line=5))
        with self.assertRaises(SystemExit):
            cc.parse_mark("0.5,0.5,0,0.2")

    def test_cli_writes_png_and_reads_series_palette(self):
        series = self.root / "series.json"
        series.write_text(json.dumps({"palette": {"accent": "#AA2200", "paper": "#F0F0F0"}, "stamp_text": "系列印章"},
                                     ensure_ascii=False), encoding="utf-8")
        out = self.root / "out" / "cover.png"
        argv = ["--ratio", "4:3", "--out", str(out), "--line", "第一行", "--line", "第二行",
                "--series-file", str(series), "--accent", "#123456", "--font", self.font, "--photo", self.person]
        opts, _ = cc.parse_args(argv)
        self.assertEqual(opts.accent, "#123456")   # flag wins over the series
        self.assertEqual(opts.paper, "#F0F0F0")    # series fills what the flags leave out
        self.assertEqual(opts.ink, cc.DEFAULT_PALETTE["ink"])
        self.assertEqual(opts.stamp, "系列印章")
        self.assertEqual(cc.main(argv), 0)
        with Image.open(out) as img:
            self.assertEqual(img.size, (2048, 1536))


if __name__ == "__main__":
    unittest.main()

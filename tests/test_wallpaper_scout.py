"""No account, network, external fixtures or installation needed for the test suite."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "wallpaper-scout" / "scripts"))
from wallpaper_scout import cli, gallery, previews, rank, steam, visual

TAGS = ["Everyone", "Wallpaper", "Scene", "Anime", "1920 x 1080"]
MEDIA = "https://images.steamusercontent.com/ugc/12345/ABCDE/"


def record(sid=10001, title="Aster — Blue Coast", **kw):
    d = dict(publishedfileid=str(sid), consumer_appid=431960, title=title,
             tags=[{"tag": v} for v in TAGS], preview_url=MEDIA + str(sid))
    return dict(d, **kw)


def row(sid=10001, title="Aster — Blue Coast", **kw):
    return steam.normalize(record(sid, title, **kw))


def page(data, modern=True):
    q = {"queries": [{"queryKey": ["workshop_browse", 0], "state": {"data": data}}]}
    context = {"queryData": json.dumps(q)}
    if modern:
        return ('<script id="valve-ssr-data">' + json.dumps({"renderContext": context}) + '</script>').encode()
    return ('<script>window.SSR.renderContext = JSON.parse(' +
            json.dumps(json.dumps(context)) + ');</script>').encode()


class Workshop(unittest.TestCase):
    def test_ids(self):
        self.assertEqual(steam.item_id(steam.item_link("123456") + "&l=schinese"), "123456")
        for wrong in ("-123456", "../123456", "https://invalid.example?id=123456",
                      "https://steamcommunity.com@invalid.example/sharedfiles/filedetails/?id=123456",
                      steam.item_link("123456") + "&id=45678"):
            with self.assertRaises(steam.Problem):
                steam.item_id(wrong)

    def test_search_encoding(self):
        url = steam.browse_url("雪 & moon #1", "new", 2)
        d = parse_qs(urlsplit(url).query)
        self.assertEqual(d["searchtext"], ["雪 & moon #1"])
        self.assertEqual(d["appid"], ["431960"])
        self.assertEqual(d["p"], ["2"])
        self.assertIn("Mature", d["excludedtags[]"])
        self.assertNotIn("key", d)

    def test_pages(self):
        for modern in (True, False):
            results, mode, total = steam.parse_page(page(dict(eresult=1, total_count=12,
                                                      results=[record()]), modern))
            self.assertEqual((results[0]["id"], mode, total), ("10001", "page", 12))

    def test_status(self):
        self.assertEqual(steam.parse_page(page(dict(eresult=1, results=[], total_count=0)))[0], [])
        with self.assertRaises(steam.Busy):
            steam.parse_page(page(dict(eresult=10)))
        for data in (b"<html>please log in</html>", page(dict(eresult=15)), b"not a page"):
            with self.assertRaises(steam.Problem):
                steam.parse_page(data)

    @patch("wallpaper_scout.steam.details", return_value=[row()])
    def test_fallback(self, details):
        links = b'<a href="/sharedfiles/filedetails/?id=10001">a</a><div data-publishedfileid="10001"></div>'
        items, mode, _ = steam.parse_page(links)
        self.assertEqual(mode, "links+details")
        self.assertEqual(items[0]["id"], "10001")
        details.assert_called_once_with(["10001"])

    @patch("wallpaper_scout.steam.request")
    def test_details_order_and_app(self, request):
        d = record(10002)
        d["consumer_app_id"] = d.pop("consumer_appid")
        records = [d, record(), record(10003, consumer_appid=99999), record(10004, result=9)]
        request.return_value = json.dumps({"response": {"publishedfiledetails": records}}).encode()
        items = steam.details([10001, 10002, 10002, 10003, 10004])
        self.assertEqual([i["id"] for i in items], ["10001", "10002"])
        form = parse_qs(request.call_args.kwargs["data"].decode())
        self.assertEqual(form["itemcount"], ["4"])
        self.assertEqual(form["publishedfileids[0]"], ["10001"])

    def test_invalid_rows(self):
        for obj in ({}, [], record(title=""), record(file_type=2), record(consumer_appid=123)):
            self.assertIsNone(steam.normalize(obj))
        self.assertFalse(steam.eligible(row(tags={})))
        self.assertNotIn("\x1b", row(title="\x1b[31ma")["title"])

    def test_safety_tags(self):
        for t in ("Mature", "Questionable", "Preset", "Application", "Unspecified", "Asset"):
            self.assertFalse(steam.eligible(row(tags=TAGS+[t])))
        self.assertFalse(steam.eligible(row(tags=TAGS[1:])))
        self.assertTrue(steam.eligible(row()))

    def test_image_hosts(self):
        self.assertEqual(steam.media_url(MEDIA), MEDIA)
        for url in ("file:///etc/test", "https://localhost/a", MEDIA.replace("com/", "com.invalid/"),
                    MEDIA.replace("https:", "http:"), MEDIA+"../foo", "https://images.steamusercontent.com/foo"):
            self.assertEqual(steam.media_url(url), "")
            with self.assertRaises(steam.Problem):
                steam.request(url, image=True)


class Ranking(unittest.TestCase):
    def test_normalization(self):
        self.assertTrue(rank.has(rank.words("ＣＡＦÉ―Dawn"), "cafe dawn"))
        self.assertTrue(rank.has("cafedawn", "cafe dawn"))
        self.assertTrue(rank.has("白月星x", "x"))
        self.assertFalse(rank.has("xylophone", "x"))
        self.assertFalse(rank.has("artist", "art"))
        self.assertTrue(rank.has("极地 黎明", "极地黎明"))

    def test_query_plan(self):
        args = rank.spec("星", game="远岛", aliases=["Star", "STAR"], game_aliases=["Far Isle"])
        self.assertEqual(rank.plan(args), ["星", "远岛 星", "Star Far Isle"])
        self.assertEqual(rank.plan(rank.spec("林野", aliases=["woods"])), ["林野", "woods"])
        with self.assertRaises(steam.Problem):
            rank.spec("??")
        with self.assertRaises(steam.Problem):
            rank.spec("x", game_aliases=["planet"])

    def test_scoped(self):
        rows = [row(10001, "Aster"), row(10002, "Blue Coast"), row(10003, "Aster Blue Coast"),
                row(10004, "Asteria Blue Coast")]
        result, counts = rank.rerank([("Aster", rows)], rank.spec("Aster", game="Blue Coast"))
        self.assertEqual([i["id"] for i in result], ["10003", "10001"])
        self.assertEqual(counts["weak"], 2)
        self.assertEqual(result[-1]["strength"], "name")

    def test_shared_title_word(self):
        items = [row(10001, "East Wind"), row(10002, "Wind | East Wind")]
        results, _ = rank.rerank([("Wind", items)], rank.spec("Wind", game="East Wind"))
        self.assertEqual([i["id"] for i in results], ["10002"])

    def test_one_glyph(self):
        items = [row(10001, "远岛星"), row(10002, "远岛 星月"), row(10003, "星空")]
        results, _ = rank.rerank([("星", items)], rank.spec("星", game="远岛"))
        self.assertEqual([i["id"] for i in results], ["10001"])

    def test_duplicates_and_filters(self):
        a, b = row(), row(10002, preview_url=MEDIA + "10001?x=1")
        c = row(10003, "Aster night")
        d = row(10004, tags=TAGS+["Asset"])
        out, stats = rank.rerank([("a", [a, b, c, d]), ("b", [a])],
                                 rank.spec("Aster", exclude=["night"], resolution="1920×1080"))
        self.assertEqual(len(out), 1)
        self.assertEqual(len(out[0]["sources"]), 2)
        self.assertEqual(sum(v for k, v in stats.items() if k != "received"), stats["received"])
        self.assertEqual(stats["repeated_preview"], 1)
        self.assertEqual(rank.rerank([("a", [a])], rank.spec("Aster", types=["Video"]))[0], [])

    def test_weak(self):
        rows = [row(10001, "sky", description="Aster"), row(10002, "Aster")]
        out, _ = rank.rerank([("a", rows)], rank.spec("Aster", weak=True))
        self.assertEqual([o["strength"] for o in out], ["match", "weak"])


class Output(unittest.TestCase):
    @patch("wallpaper_scout.steam.search_page")
    def test_quick_order(self, search):
        items = [row(10002, "Other"), row(), row(10003, tags=TAGS+["Mature"]), row()]
        search.return_value = (items, {"query": "Aster Blue Coast"})
        a = cli.parser().parse_args(["search", "Aster", "--game", "Blue Coast", "--quick"])
        result = cli.do_search(a)
        search.assert_called_once_with("Aster Blue Coast", "relevance", 1)
        self.assertEqual([it["id"] for it in result["items"]], ["10002", "10001"])
        self.assertEqual(result["items"][0]["strength"], "weak")
        self.assertNotIn("score", result["items"][0])

    @patch("wallpaper_scout.steam.search_page")
    def test_quick_game(self, search):
        search.return_value = ([row(10002, "Other"), row()], {"query": "Blue Coast"})
        a = cli.parser().parse_args(["search", "Blue Coast", "--quick", "--exclude", "other"])
        result = cli.do_search(a)
        self.assertEqual([it["id"] for it in result["items"]], ["10001"])
        search.assert_called_once_with("Blue Coast", "relevance", 1)
        with self.assertRaises(steam.Problem):
            cli.do_search(cli.parser().parse_args(["search", "x", "--alias", "y", "--quick"]))

    @patch("wallpaper_scout.previews.FFMPEG", None)
    @patch("wallpaper_scout.steam.request")
    def test_without_ffmpeg(self, request):
        request.return_value = previews.png(1, 1, bytes(3))
        items = [row(), row(10002, preview_url="")]
        with tempfile.TemporaryDirectory() as directory:
            result = previews.fetch(items, Path(directory))
            self.assertEqual(result, {"loaded": 1, "failed": 1, "sheet": None})
            self.assertTrue((Path(directory) / items[0]["thumbnail"]).is_file())
            self.assertIn("preview_error", items[1])

    def test_preview_comparison(self):
        pattern = bytes(v for y in range(180) for x in range(320)
                        for v in [((x * 12 // 320 + y // 15) % 2) * 235] * 3)
        mark = visual.signature(pattern)
        self.assertTrue(visual.close(visual.similarity(mark, mark)))
        self.assertFalse(visual.close(visual.similarity(mark, visual.signature(bytes(len(pattern))))))

    @patch("wallpaper_scout.previews.FFMPEG", None)
    @patch("wallpaper_scout.steam.request")
    def test_one_network_retry(self, request):
        request.side_effect = [steam.Interrupted("network"), previews.png(1, 1, bytes(3))]
        items = [row()]
        with tempfile.TemporaryDirectory() as directory:
            result = previews.fetch(items, Path(directory))
        self.assertEqual(request.call_count, 2)
        self.assertEqual(result["loaded"], 1)
        self.assertTrue(items[0]["preview_retried"])

    @patch("wallpaper_scout.steam.request", side_effect=steam.Restricted("rate limited"))
    def test_media_rate_limit_does_not_retry(self, request):
        with tempfile.TemporaryDirectory() as directory:
            result = previews.fetch([row()], Path(directory))
        self.assertEqual(request.call_count, 1)
        self.assertEqual(result["failed"], 1)

    @patch("wallpaper_scout.previews.FFMPEG", "ffmpeg")
    @patch("wallpaper_scout.previews.decode")
    @patch("wallpaper_scout.steam.request", return_value=b"GIF89a")
    def test_multiple_frames_from_one_request(self, request, decode):
        rgb = bytes(320*180*3)
        decode.side_effect = [rgb, [rgb, rgb]]
        items = [row()]
        with tempfile.TemporaryDirectory() as directory:
            previews.fetch(items, Path(directory), frames_only_if_gif=True)
            self.assertEqual(items[0]["frame_count"], 2)
            self.assertIn('href="thumbs/10001-frames.png"', gallery.card(items[0], 1))
            self.assertTrue((Path(directory) / items[0]["frame_sheet"]).is_file())
        request.assert_called_once()

    def test_sheet(self):
        sheet = previews.sheet([bytes(320*180*3), None, None], 2)
        self.assertEqual(previews.image_format(sheet)[1], "png")
        with self.assertRaises(steam.Problem):
            previews.image_format(b"<svg></svg>")

    @unittest.skipUnless(previews.FFMPEG, "Optional FFmpeg unavailable")
    def test_real_ffmpeg_still(self):
        data = previews.png(32, 18, bytes(32 * 18 * 3))
        rgb = previews.decode(data, "png_pipe")
        self.assertEqual(len(rgb), 320 * 180 * 3)

    def test_untrusted_titles(self):
        data = cli.base("search", "<script>alert('title')</script>")
        data["items"] = [row(title='<img onerror="alert(1)">')]
        html = gallery.render(data)
        self.assertNotIn("<img onerror", html)
        self.assertNotIn("<script>alert", html)
        self.assertIn("&lt;img", html)

    @patch("wallpaper_scout.steam.search_page")
    def test_partial(self, mocked):
        mocked.side_effect = [steam.Problem("timeout"), ([row()], {"query": "Aster"})]
        args = cli.parser().parse_args(["search", "星", "--alias", "Aster", "--audit"])
        r = cli.do_search(args)
        self.assertEqual(len(r["items"]), 1)
        self.assertEqual(len(r["warnings"]), 1)
        self.assertNotIn("direct_reranked", r)
        self.assertEqual(len(r["searches"][0]["baseline"]), 1)

    @patch("wallpaper_scout.steam.search_page", side_effect=steam.Restricted("429"))
    def test_restriction(self, mocked):
        args = cli.parser().parse_args(["search", "星", "--alias", "Star"])
        with self.assertRaises(steam.Restricted):
            cli.do_search(args)
        self.assertEqual(mocked.call_count, 1)

    @patch("wallpaper_scout.steam.search_page", return_value=([row()], {"query": "Aster"}))
    def test_json_and_no_overwrite(self, mocked):
        with tempfile.TemporaryDirectory() as folder:
            args = ["search", "Aster", "--out", folder, "--json"]
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(cli.main(args), 0)
            data = json.loads(out.getvalue())
            self.assertEqual(data["items"][0]["id"], "10001")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(args), 2)
            self.assertEqual(mocked.call_count, 1)

    @patch("wallpaper_scout.steam.details", return_value=[row()])
    def test_preview_reads_legacy_ids_and_writes_current_schema(self, details):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "results.json"
            path.write_text(json.dumps({"schema": "wallquest/1", "items": [{"id": "10001"}]}))
            data = cli.do_preview([str(path)])
            self.assertEqual(data["schema"], "wallpaper-scout/1")
            details.assert_called_once_with(["10001"])

    @patch("wallpaper_scout.steam.details", return_value=[row()])
    def test_preview_ignores_untrusted_fields(self, details):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "results.json"
            path.write_text(json.dumps({"schema": "wallpaper-scout/1", "items": [
                {"id": "10001", "preview": "https://invalid.example/test", "thumbnail": "../../x"}]}))
            data = cli.do_preview([str(path)])
            self.assertEqual(data["items"][0]["preview"], MEDIA + "10001")
            self.assertNotIn("thumbnail", data["items"][0])
            details.assert_called_once_with(["10001"])


if __name__ == "__main__":
    unittest.main()

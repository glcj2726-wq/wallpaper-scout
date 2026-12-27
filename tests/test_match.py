"""End-to-end CLI and budget checks with synthetic screenshots and fake Steam data."""
import contextlib
import io
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "wallpaper-scout" / "scripts"))
from wallpaper_scout import cli, match, previews, steam


def item(n, *, adult=False):
    tags = ["Mature" if adult else "Everyone", "Wallpaper", "Scene"]
    return steam.normalize(dict(publishedfileid=str(n+10000), consumer_appid=431960, tags=tags,
                                title="Other work", preview_url=f"https://images.steamusercontent.com/ugc/{n+10000}/"))


def page(*rows, total=None):
    return list(rows), dict(query="test", page=1, total=len(rows) if total is None else total)


def execute(*args):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = cli.main(["match", "private.jpg", *args, "--json"])
    return code, json.loads(output.getvalue())


class Limits(unittest.TestCase):
    def setUp(self):
        local = patch.object(match, "decode_input", return_value=object())
        self.ref = local.start()
        self.addCleanup(local.stop)
        compare = patch.object(match, "_compare", return_value=(20, b"unused"))
        self.compare = compare.start()
        self.addCleanup(compare.stop)
        browse = patch.object(steam, "search_page")
        self.page = browse.start()
        self.addCleanup(browse.stop)

    def test_first_batch_stops_network(self):
        self.page.return_value = page(*(item(i) for i in range(15)), total=200)
        self.compare.side_effect = lambda r, *_: (90 if r["id"] == "10002" else 40, b"")
        code, doc = execute("--query", "short", "--query", "other")
        self.assertEqual((code, doc["match"]["stop"]), (0, "early"))
        self.assertEqual(doc["items"][0]["id"], "10002")
        self.assertEqual(doc["counts"]["compared"], 4)
        self.page.assert_called_once_with("short", page=1)
        self.assertNotIn("private", json.dumps(doc))

    def test_disambiguate_even_with_top_one(self):
        self.page.return_value = page(*(item(i) for i in range(6)))
        self.compare.return_value = 85, b""
        code, doc = execute("--query", "short", "--top", "1")
        self.assertEqual(doc["match"]["status"], "ambiguous")
        self.assertEqual(len(doc["items"]), 1)
        self.assertEqual(doc["counts"]["compared"], 6)
        self.assertEqual(doc["items"][0]["id"], "10000")

    def test_unrelated_not_claimed(self):
        self.page.return_value = page(item(1), item(2))
        code, doc = execute("--query", "x")
        self.assertEqual((code, doc["match"]["status"]), (0, "weak"))

    def test_more_coverage_within_budget(self):
        self.page.side_effect = [page(*(item(i) for i in range(8)), total=200),
                                 page(item(0), item(11), item(12, adult=True), item(13, adult=True))]
        code, doc = execute("--query", "x", "--query", "y", "--rounds", "2", "--limit", "7")
        self.assertEqual(doc["counts"]["attempted"], 7)
        seen = [call.args[0]["id"] for call in self.compare.call_args_list]
        self.assertIn("10011", seen)
        self.assertNotIn("10012", seen)
        self.assertEqual(len(set(seen)), 7)
        self.assertEqual(self.page.call_count, 2)

    def test_complete_names_across_languages_before_partial_titles(self):
        first = [dict(item(i), title=f"Aurora{i}") for i in range(5)]
        second = [dict(item(9), title="夜曲"), dict(item(8), title="极光夜曲")]
        self.page.side_effect = [page(*first), page(*second)]
        code, doc = execute("--query", "Aurora", "--query", "极光夜曲", "--limit", "6")
        self.assertEqual(code, 0)
        seen = {call.args[0]["id"] for call in self.compare.call_args_list}
        self.assertEqual(seen, {r["id"] for r in first + [second[1]]})

    def test_partial_titles_still_comparable_when_budget_allows(self):
        self.page.return_value = page(item(0), dict(item(1), title="Bright Star"))
        code, doc = execute("--query", "Bright Star")
        self.assertEqual(doc["counts"]["compared"], 2)
        self.assertEqual(self.compare.call_args_list[0].args[0]["id"], "10001")

    def test_second_language_promotes_unseen_reserve(self):
        self.page.side_effect = [page(*(item(i) for i in range(12))), page(item(0), item(10), item(17))]
        code, doc = execute("--query", "x", "--query", "y", "--limit", "2")
        self.assertEqual(code, 0)
        seen = [call.args[0]["id"] for call in self.compare.call_args_list]
        self.assertEqual(seen, ["10000", "10010"])
        self.assertEqual(doc["counts"]["candidates"], 13)

    def test_pagination_and_deep_search(self):
        self.page.side_effect = [page(item(0), item(1), total=32), page(item(2))]
        self.compare.side_effect = lambda r, *_: (80 if r["id"] == "10000" else 30, b"")
        code, doc = execute("--query", "x", "--deep")
        self.assertEqual(doc["counts"]["compared"], 3)
        self.page.assert_called_with("x", page=2)

    def test_partial_service_error_still_uses_reserves(self):
        self.page.side_effect = [page(*(item(i) for i in range(17))), steam.Interrupted("timeout")]
        code, doc = execute("--query", "one", "--query", "two", "--limit", "18")
        self.assertEqual(doc["counts"]["compared"], 17)
        self.assertTrue(doc["warnings"])
        self.assertEqual(code, 0)

    def test_no_extra_requests_on_refusal(self):
        self.page.side_effect = steam.Restricted("restricted")
        code, doc = execute("--query", "a", "--query", "b")
        self.assertEqual(code, 2)
        self.page.assert_called_once()
        self.compare.assert_not_called()

    def test_media_refusal_ends_run(self):
        self.page.return_value = page(*(item(i) for i in range(13)))
        self.compare.side_effect = steam.Restricted("restricted")
        code, doc = execute("--query", "a", "--query", "b")
        self.assertEqual(code, 2)
        self.page.assert_called_once()
        self.assertLessEqual(self.compare.call_count, 4)

    def test_all_media_fail_not_empty_success(self):
        self.page.return_value = page(item(1))
        self.compare.side_effect = steam.Problem("bad image")
        code, doc = execute("--query", "a")
        self.assertEqual(code, 2)
        self.assertIn("bad image", doc["error"])

    @patch("wallpaper_scout.steam.details")
    def test_candidates_only_verify_workshop_ids(self, details):
        details.return_value = [item(4, adult=True), item(5)]
        code, doc = execute("--candidate", "10004", "--candidate", steam.item_link("10005"),
                            "--candidate", "10005")
        self.page.assert_not_called()
        details.assert_called_once_with(["10004", "10005"])
        self.assertEqual([r["id"] for r in doc["items"]], ["10005"])
        self.assertEqual(execute("--candidate", "https://other.example/")[0], 2)
        self.assertEqual(details.call_count, 1)

    @patch("wallpaper_scout.steam.details")
    def test_candidate_list_does_not_stop_at_the_first_similar_cover(self, details):
        details.return_value = [item(i) for i in range(5)]
        scores = {"10000": 81, "10004": 97}
        self.compare.side_effect = lambda r, *_: (scores.get(r["id"], 30), b"")
        args = [arg for i in range(5) for arg in ("--candidate", str(i+10000))]
        code, doc = execute(*args)
        self.assertEqual(doc["items"][0]["id"], "10004")
        self.assertEqual(doc["counts"]["compared"], 5)

    def test_output_collision_precedes_requests(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)/"kept.png"
            output.write_text("keep")
            self.assertEqual(execute("--sheet", str(output), "--query", "x")[0], 2)
            self.assertEqual(output.read_text(), "keep")
            self.page.assert_not_called()

    def test_empty_page_skips_output(self):
        self.page.return_value = page()
        with tempfile.TemporaryDirectory() as folder:
            code, data = execute("--sheet", str(Path(folder)/"none.png"), "--query", "x")
            self.assertEqual(code, 0)
            self.assertEqual(data["items"], [])
            self.assertFalse(list(Path(folder).iterdir()))

    def test_budget_and_term_validation(self):
        self.assertEqual(execute("--query", "one", "--query", "two", "--query", "three", "--query", "four")[0], 2)
        self.assertEqual(execute("--candidate", "12345", "--candidate", "54321", "--limit", "1")[0], 2)
        self.page.assert_not_called()


class Input(unittest.TestCase):
    @patch("wallpaper_scout.steam.request")
    def test_bad_crop_or_file_never_sent_to_network(self, request):
        for crop in ("0,0,99,101", "-1,0,91,10", "0,0,5,0", "3,1,22,4;movie=foo"):
            self.assertEqual(execute("--crop=" + crop, "--query", "x")[0], 2)
        self.assertEqual(execute("--query", "x")[0], 2)
        request.assert_not_called()

    @patch("wallpaper_scout.previews.FFMPEG", None)
    @patch("wallpaper_scout.steam.request")
    def test_missing_decoder(self, request):
        code, doc = execute("--query", "x")
        self.assertEqual(code, 2)
        self.assertIn("FFmpeg", doc["error"])
        request.assert_not_called()

    @unittest.skipUnless(previews.FFMPEG, "requires FFmpeg")
    @patch("wallpaper_scout.steam.search_page")
    @patch("wallpaper_scout.steam.request")
    def test_real_decode_rank_and_no_retention(self, request, browse):
        rgb = b"".join(bytes([int(126+65*math.sin(x*.1)+50*math.cos(y*.16*x*.02))])*3
                       for y in range(180) for x in range(320))
        cover = previews.png(320, 180, rgb)
        request.return_value = cover
        browse.return_value = page(item(5))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"Private share.png"
            path.write_bytes(previews.png(320, 200, rgb + bytes(320*20*3)))
            args = ["match", str(path), "--crop", "0,0,100,90", "--query", "public clue", "--json"]
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(cli.main(args), 0)
            self.assertEqual(json.loads(out.getvalue())["items"][0]["reference_score"], 100)
            self.assertNotIn("Private", out.getvalue())
            browse.assert_called_once_with("public clue", page=1)
            request.assert_called_once()
            self.assertTrue(request.call_args.kwargs["image"])
            self.assertNotIn("data", request.call_args.kwargs)
            self.assertNotIn("Private", request.call_args.args[0])
            self.assertEqual(list(Path(folder).iterdir()), [path])
            sheet = Path(folder)/"check.png"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(args + ["--sheet", str(sheet)]), 0)
            self.assertEqual(previews.image_format(sheet.read_bytes())[1], "png")
            self.assertEqual(set(Path(folder).iterdir()), {sheet, path})

    @patch("wallpaper_scout.previews.download", return_value=(b"GIF89a", "gif", "gif"))
    @patch("wallpaper_scout.previews.decode", return_value=[b"a", b"b", b"c"])
    @patch("wallpaper_scout.visual.match", side_effect=[20, 80, 30])
    def test_gif_returns_the_matching_frame(self, score, decode, download):
        self.assertEqual(match._compare(item(1), None, match.threading.Event()), (80, b"b"))
        download.assert_called_once()


if __name__ == "__main__":
    unittest.main()

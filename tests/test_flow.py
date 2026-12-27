"""Offline checks for bounded searches, explicit visual review and private local settings."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "wallpaper-scout" / "scripts"))
from wallpaper_scout import alternates, cli, flow, gallery, previews, properties, session, steam, visual

BASE = "https://images.steamusercontent.com/ugc/10000/"
TAGS = ["Everyone", "Wallpaper", "Scene", "1920 x 1080"]


def sample(num, name="Sora · Amber Sea", tags=None, preview=None):
    return steam.normalize(dict(publishedfileid=str(10000+num), consumer_appid=431960,
                                title=name, tags=tags or TAGS, creator=str(55555+num),
                                preview_url=BASE+str(num) if preview is None else preview))


class Commands(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pages = []
        for key, value in (("steam.search_page", self.page), ("previews.FFMPEG", None)):
            mock = patch("wallpaper_scout."+key, value)
            mock.start()
            self.addCleanup(mock.stop)
        mock = patch("wallpaper_scout.steam.request", return_value=previews.png(3, 3, b"\x03"*27))
        self.download = mock.start()
        self.addCleanup(mock.stop)
        self.calls = []

    def page(self, query, sort, page):
        self.calls.append((query, page))
        block = self.pages.pop(0)
        if isinstance(block, Exception):
            raise block
        return block, dict(total=500 if len(block) == 30 else len(block), source="page")

    def cli(self, *args, out="one", ok=True):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            code = cli.main([*map(str, args), "--out", str(self.root/out), "--json"])
        data = json.loads(output.getvalue())
        self.assertEqual(code, 0 if ok else 2, str(data)[:150])
        if ok:
            self.assertTrue((self.root/out/"index.html").is_file())
            self.assertEqual(json.loads((self.root/out/"results.json").read_text())["items"], data["items"])
        return data

    def search(self, *args, mode="explore", **kw):
        return self.cli("search", "Sora", "--mode", mode, "--game", "Amber Sea", "--alias",
                        "苍空", "--game-alias", "琥珀海", *args, **kw)

    def test_stop_at_one(self):
        self.pages = [[sample(i) for i in range(30)]]
        d = self.search(mode="exact")
        self.assertEqual(self.calls, [("Sora Amber Sea", 1)])
        self.assertEqual((len(d["items"]), len(d["reserve"])), (8,22))
        self.assertEqual((d["flow"]["stop"], d["flow"]["confirmed"]), ("candidates", []))
        self.assertEqual(d["flow"]["max_pages"], 3)
        self.assertEqual(self.download.call_count, 8)

    def test_ambiguous_name_requires_another_page(self):
        self.pages = [[sample(1, "Sora")], [sample(2, "琥珀海 苍空")]]
        d = self.search(mode="exact")
        self.assertEqual(self.calls, [("Sora Amber Sea", 1), ("琥珀海 苍空", 1)])
        self.assertEqual(d["flow"]["proposed"], [2])
        self.assertEqual(d["items"][0]["strength"], "name")

    def test_empty_primary_and_alias_advance_to_raw(self):
        self.pages = [[], [], [sample(3)]]
        d = self.search(mode="exact")
        self.assertEqual(self.calls[-1], ("Sora",1))
        self.assertEqual(d["flow"]["pages"], 3)
        self.assertEqual(d["flow"]["proposed"], [1])

    def test_at_most_three_pages(self):
        self.pages = [[sample(i,"Unrelated") for i in range(31)]]*3
        d = self.search("--query", "specific", mode="exact")
        self.assertEqual(len(self.calls), 3)
        self.assertEqual((d["counts"]["received"],d["flow"]["stop"]), (90, "page_limit"))
        self.assertFalse(d["items"])

    def test_second_page_only_when_worthwhile(self):
        first = [sample(1)] + [sample(i,"Other") for i in range(2,31)]
        self.pages = [first, [], [sample(2)]]
        d = self.search("--want", "2")
        self.assertEqual(self.calls[-1], ("Sora Amber Sea",2))
        self.assertEqual(d["flow"]["stop"], "candidates")

    def test_require_and_exclude_with_audit(self):
        r = sample(1,"Sora Amber Sea night")
        self.pages = [[r,r,sample(2),sample(3,"Sora Amber Sea night logo"),
                       sample(4,"Sora Amber Sea 夜"), sample(5, tags=TAGS+["Asset"]),
                       sample(6,"Sora Amber Sea night",preview=""), sample(7,"Other night")]]
        d = self.search("--require","Night|夜","--require","Scene","--exclude","logo",
                        "--audit","--rounds","1","--want","2")
        self.assertEqual([row["id"] for row in d["items"]], ["10001","10004"])
        self.assertEqual(d["searches"][0]["reasons"], dict(repeated_id=1, required=1,
                         excluded=1, content=1, no_preview=1, weak=1))
        self.assertEqual(len(d["searches"][0]["baseline"]), 7)
        self.assertEqual(sum(v for k,v in d["counts"].items() if k != "received"), 8)

    def test_type_and_resolution_are_strict(self):
        self.pages = [[sample(1), sample(2,tags=["Everyone","Wallpaper","Video","3840 x 2160"]),
                       sample(3,tags=["Everyone","Wallpaper","Video"])]]
        d = self.search("--resolution","3840x2160","--type","video", mode="exact")
        self.assertEqual([it["id"] for it in d["items"]], ["10002"])
        self.assertEqual(d["counts"]["resolution"], 1)
        self.assertEqual(d["counts"]["type"], 1)

    def test_same_preview_two_ids_one_group(self):
        self.pages = [[sample(1),sample(2,preview=BASE+"1?size=2")]]
        d = self.search("--want","2","--rounds","1")
        self.assertEqual(len(d["items"]),2)
        self.assertEqual(d["items"][1]["similar_to"],1)
        self.assertEqual(d["flow"]["proposed"],[1])
        self.assertEqual(d["flow"]["stop"],"page_limit")

    def test_review_legacy_gallery_preserves_source(self):
        self.pages = [[sample(1)]]
        self.search("--step", mode="exact")
        path = self.root / "one" / "results.json"
        result = json.loads(path.read_text())
        self.assertEqual(result["schema"], "wallpaper-scout/1")
        result["schema"] = "wallquest/1"
        path.write_text(json.dumps(result))
        original = path.read_bytes()
        updated = self.cli("review", path, "--keep", "1", "--finish", out="two")
        self.assertEqual(updated["schema"], "wallpaper-scout/1")
        self.assertEqual(updated["flow"]["confirmed"], [1])
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(len(self.calls), 1)

    def test_refine_without_network_and_preserve_order(self):
        self.pages = [[sample(i) for i in range(5)]]
        d = self.search("--batch","2","--want","2","--check","no text")
        self.assertEqual((d["flow"]["step"],d["flow"]["stop"]), (True,"review"))
        before = (self.root/"one"/"results.json").read_bytes()
        doc = self.cli("review",self.root/"one","--keep","2","--uncertain","1",
                       "--note","1=dark",out="two")
        self.assertEqual(len(self.calls),1)
        self.assertEqual(len(doc["items"]),4)
        self.assertEqual(doc["items"][0]["review"],"uncertain")
        self.assertEqual(self.download.call_count,4)
        doc = self.cli("review",self.root/"two"/"results.json","--keep","2,3",out="three")
        self.assertEqual(doc["flow"]["stop"],"confirmed")
        self.assertEqual(doc["flow"]["confirmed"], [2,3])
        self.assertEqual(doc["items"][0]["note"],"dark")
        self.assertEqual(doc["items"][1]["id"], d["items"][1]["id"])
        self.assertEqual(len(doc["reviews"]),2)
        self.assertEqual(self.download.call_count,4)
        self.assertEqual((self.root/"one"/"results.json").read_bytes(),before)

    def test_finish_offline_incomplete_no_more_requests(self):
        self.pages = [[sample(1)]]
        self.search("--step")
        d = self.cli("review",self.root/"one","--keep","none","--finish",out="two")
        self.assertEqual((len(self.calls),self.download.call_count), (1,1))
        self.assertEqual(d["flow"]["stop"], "finished")
        self.assertEqual(d["items"][0]["review"],"rejected")

    def test_review_new_query_and_budget(self):
        self.pages = [[sample(1)],[sample(2)]]
        self.search("--step","--rounds","2")
        d = self.cli("review",self.root/"one","--keep","none","--query","Moon",out="two")
        self.assertEqual(self.calls[-1],("Moon",1))
        self.assertEqual(d["flow"]["pages"],2)
        e = self.cli("review",self.root/"two","--keep","none",out="three")
        self.assertEqual(e["flow"]["stop"],"page_limit")
        self.cli("review",self.root/"two","--keep","none","--query","other",out="four",ok=False)

    def test_bad_review_numbers(self):
        self.pages = [[sample(1)]]
        self.search("--step")
        for keep, extra in [("9",[]),("1",["--uncertain","1"]),("1",["--note","1"]),
                            ("none",["--query","Sora Amber Sea"]),("-1",[])]:
            self.cli("review",self.root/"one","--keep",keep,*extra,out="two",ok=False)
        self.assertEqual(len(self.calls),1)

    def test_review_cannot_override_foreign_directory(self):
        self.pages = [[sample(1)]]
        self.search("--step")
        self.cli("review",self.root/"one","--keep","1",ok=False)
        self.assertEqual(len(self.calls),1)

    def test_empty_result_honest(self):
        self.pages = [[],[]]
        d = self.cli("search","Amber Sea","--alias","琥珀海","--mode","explore")
        self.assertEqual(d["flow"]["stop"],"exhausted")
        self.assertEqual(d["counts"]["received"],0)
        self.assertEqual(self.download.call_count,0)

    def test_hard_cap_on_previews(self):
        self.pages = [[sample(i,"Sora") for i in range(30)]]
        d = self.search("--limit","2",mode="exact")
        self.assertEqual(d["flow"]["stop"],"preview_limit")
        self.assertEqual(self.download.call_count,2)

    def test_incompatible_combinations(self):
        for args in (["--quick"],["--want","2"],["--rounds","4"],["--require","clock|"],
                     ["--page","2"],["--check"," "]):
            self.search(*args,mode="exact",ok=False)
        self.cli("search","Sky","--step",ok=False)
        self.assertFalse(self.calls)

    def test_restricted_search_returns_partial_and_stops(self):
        self.pages = [[sample(1)],steam.Restricted("HTTP 429")]
        d = self.search()
        self.assertEqual(d["flow"]["stop"],"restricted")
        self.assertEqual(len(self.calls),2)
        self.assertEqual(len(d["items"]),1)
        d = self.cli("review",self.root/"one","--keep","none",out="two")
        self.assertEqual(d["flow"]["stop"],"restricted")
        self.assertEqual(len(self.calls),2)

    def test_first_search_restricted(self):
        self.pages = [steam.Restricted("no")]
        self.search(ok=False)
        self.assertEqual(len(self.calls),1)

    def test_restricted_media_stops(self):
        self.pages = [[sample(1)]]
        self.download.side_effect = steam.Restricted("HTTP 403")
        d = self.search()
        self.assertTrue(d["flow"]["blocked"])
        self.assertEqual(d["previews"]["failed"], 1)
        self.assertEqual(len(self.calls),1)
        self.cli("review",self.root/"one","--keep","1",out="two",ok=False)

    def test_preview_error_cannot_fill_goal(self):
        self.pages = [[sample(1)]]
        self.download.side_effect = steam.Problem("unavailable")
        d = self.search("--rounds","1",mode="exact")
        self.assertEqual(d["flow"]["proposed"],[])
        self.assertEqual(d["flow"]["stop"],"page_limit")


    def test_malformed_or_tampered_session(self):
        self.pages = [[sample(1),sample(2)]]
        self.search("--step","--batch","1","--want","1")
        file = self.root/"one"/"results.json"
        original = file.read_text()
        cases = [("flow","max_pages",200),("flow","mode","other"),("flow","columns",False),
                 ("flow","queries",["\x00"]),("items","id","../10001"),
                 ("items","thumbnail","../../secret.png"), ("reserve","preview","https://example.com/xxx"),
                 ("reserve","tags",["Mature","Scene","Everyone","Wallpaper"])]
        for target,key,value in cases:
            doc = json.loads(original)
            row = doc[target] if target=="flow" else doc[target][0]
            row[key] = value
            file.write_text(json.dumps(doc))
            self.cli("review",self.root/"one","--keep","none",out="two",ok=False)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.download.call_count,1)

    def test_image_symlink_rejected(self):
        self.pages = [[sample(1)]]
        self.search("--step")
        img = self.root/"one/thumbs/10001.png"
        other = self.root/"outside.png"
        img.rename(other)
        img.symlink_to(other)
        self.cli("review",self.root/"one","--keep","1","--finish",out="two",ok=False)
        self.assertEqual(self.download.call_count,1)

    def test_html_notes_are_text(self):
        self.pages = [[sample(1)]]
        self.search("--check","<img onerror=x>")
        doc = self.cli("review",self.root/"one","--keep","1","--finish",
                       "--note","1=<script>alert(4)</script>",out="two")
        html = gallery.render(doc)
        self.assertNotIn("<script>alert",html)
        self.assertIn("&lt;script&gt;alert",html)
        self.assertIn("&lt;img onerror",html)
        self.assertIn('value="confirmed" selected',html)

    @patch("wallpaper_scout.steam.details", return_value=[sample(0)])
    @patch("wallpaper_scout.properties.inspect")
    def test_variants_keep_same_url_distinct_ids(self, inspect, detail):
        self.pages = [[sample(0),sample(1,preview=BASE+"0"), sample(2,preview=BASE+"0")]]
        d = self.cli("variants","10000","--query","Amber Sea","--want","2","--no-local")
        self.assertEqual(d["flow"]["proposed"],[1,2])
        self.assertEqual(d["flow"]["stop"],"candidates")
        self.assertEqual(d["counts"]["seed"],1)
        self.assertEqual([r["id"] for r in d["items"]],["10001","10002"])
        self.assertFalse(d["items"][0]["same_author"])
        self.assertEqual(d["flow"]["groups"],1)
        self.assertEqual(self.download.call_count,3)
        inspect.assert_not_called()
        detail.assert_called_once_with(["10000"])

    @patch("wallpaper_scout.steam.details", return_value=[sample(0)])
    def test_variants_names_alone_never_confirm(self, detail):
        self.pages = [[sample(1),sample(2,"Other")]]
        d = self.cli("variants","10000","--rounds","1","--library",self.root,"--want","1")
        self.assertEqual(d["flow"]["proposed"],[])
        self.assertEqual(d["flow"]["confirmed"],[])
        self.assertEqual(d["flow"]["stop"],"page_limit")
        self.assertEqual(len(d["items"]),1)
        self.assertFalse(d["local"]["installed"])
        self.assertNotIn(str(self.root),json.dumps(d["local"]))
        doc = self.cli("review",self.root/"one","--keep","1",out="two")
        self.assertEqual(doc["flow"]["stop"],"confirmed")
        detail.assert_called_once()

    @patch("wallpaper_scout.steam.details", return_value=[])
    def test_missing_seed(self, detail):
        self.cli("variants","10000",ok=False)
        self.assertFalse(self.calls)

    @patch("wallpaper_scout.steam.details", return_value=[sample(0)])
    def test_reference_does_not_appear_in_numbered_sheet(self, detail):
        self.pages = [[sample(1)]]
        rgb = bytes(320*180*3)
        with patch("wallpaper_scout.previews.FFMPEG","ffmpeg"),patch("wallpaper_scout.previews.decode",return_value=rgb):
            d = self.cli("variants","10000","--no-local","--step")
            self.assertEqual(d["previews"]["loaded"],1)
            self.assertEqual((self.root/"one/sheet.png").read_bytes(),previews.sheet([rgb]))
            d2 = self.cli("review",self.root/"one","--keep","1","--finish",out="two")
            self.assertTrue((self.root/"two"/d2["reference"]["thumbnail"]).exists())
            self.assertEqual(self.download.call_count,2)


class Installed(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.file = self.root/"Library/10001/project.json"
        self.file.parent.mkdir(parents=True)
        self.override = self.root/"wallpapers/10001.json"
        self.override.parent.mkdir()
        self.fields = {
            "mode":dict(type="combo",value="0",text="Mode",order=1,
                        options=[dict(label="A",value=0),dict(label="B",value=1)]),
            "xray":dict(type="bool",text="X-Ray",value=True,condition="mode.value==0"),
            "clock":dict(type="bool",text="Clock",value=True,condition="xray.value!=1 && mode.value=='0'"),
            "mouse":dict(type="bool",text="Mouse",value=False,condition="run()"),
            "files":dict(type="file",value="/private/example"),
            "text":dict(type="textinput",value="private contents"),
            "audio":dict(type="slider",value=20,text="Audio",condition="clock.value==1")}
        self.write()
        self.override.write_text(json.dumps(dict(workshop_id=10001,property_overrides={"xray":False})))

    def write(self):
        data = dict(workshopid=10001,title="Example",type="scene",general={"properties":self.fields})
        self.file.write_text(json.dumps(data))

    def test_defaults_and_overrides_and_conditions(self):
        original = self.file.read_bytes(), self.override.read_bytes()
        with patch("wallpaper_scout.steam.request") as req:
            doc = properties.inspect("10001",self.root)
            req.assert_not_called()
        by_key = {r["key"]:r for r in doc["properties"]}
        self.assertTrue(doc["read_only"])
        self.assertFalse(by_key["xray"]["value"])
        self.assertTrue(by_key["xray"]["default"])
        self.assertTrue(by_key["xray"]["visible"])
        self.assertTrue(by_key["clock"]["visible"])
        self.assertTrue(by_key["audio"]["visible"])
        self.assertIsNone(by_key["mouse"]["visible"])
        self.assertEqual(properties.setting(by_key["mode"]), "A")
        self.assertIn("默认开",properties.label(by_key["xray"]))
        self.assertNotIn("private",json.dumps(doc))
        self.assertEqual(original,(self.file.read_bytes(), self.override.read_bytes()))

    def test_custom_directory_defaults_only(self):
        d = properties.inspect("10001",self.root/"Library")
        self.assertFalse(d["overrides_available"])
        self.assertTrue(d["warnings"])
        self.assertTrue(next(p["value"] for p in d["properties"] if p["key"]=="xray"))

    def test_nested_overrides_and_hidden(self):
        self.override.write_text(json.dumps(dict(property_overrides={"mode":{"value":1}})))
        d = properties.inspect("10001",self.root)
        self.assertEqual(d["properties"][0]["choice"],"B")
        self.assertFalse(next(p["visible"] for p in d["properties"] if p["key"]=="xray"))

    def test_missing_or_no_properties(self):
        self.assertFalse(properties.inspect("10002",self.root)["installed"])
        self.file.write_text("{}")
        d = properties.inspect("10001",self.root)
        self.assertTrue(d["installed"])
        self.assertTrue(d["warnings"])
        self.assertFalse(d["properties"])

    def test_wrong_ids_malformed_large_values(self):
        for raw in ("[]", "{", '{"workshopid":"20002"}', "x"*(properties.MAX_CONFIG+1)):
            self.file.write_text(raw)
            with self.assertRaises(steam.Problem):
                properties.inspect("10001",self.root)
        self.fields["unsupported"] = {"type":["bool"]}
        self.fields["clock"]["value"] = 10**400
        self.write()
        d = properties.inspect("10001",self.root)
        self.assertIsNone(next(p["value"] for p in d["properties"] if p["key"]=="clock"))
        self.assertIsNone(properties._value(10**400))

    def test_config_symlink(self):
        self.override.unlink()
        self.override.symlink_to(self.file)
        with self.assertRaises(steam.Problem):
            properties.inspect("10001",self.root)

    def test_cli_inspect_offline_and_no_paths(self):
        with patch("wallpaper_scout.steam.request") as req, contextlib.redirect_stdout(io.StringIO()) as output:
            status = cli.main(["inspect",steam.item_link("10001"),"--library",str(self.root),"--json"])
            req.assert_not_called()
        self.assertEqual(status,0)
        self.assertNotIn(str(self.root),output.getvalue())
        self.assertTrue(json.loads(output.getvalue())["installed"])


class Similarity(unittest.TestCase):
    def test_mirror_and_brightness(self):
        def pattern(flip, tone):
            img = bytearray()
            for y in range(180):
                for x in range(320):
                    col = (319-x if flip else x)*12//320
                    val = (col*73 + (y//15)*53 + 17*col*(y//15))%180 + tone
                    img.extend([val]*3)
            return visual.signature(bytes(img))
        self.assertTrue(visual.close(visual.similarity(pattern(False,20),pattern(True,60))))
        self.assertIsNone(visual.signature(b"x"))
        self.assertIsNone(visual.signature(bytes(320*180*3)))

    def test_phrases_ignore_format(self):
        got = alternates.phrases("ABC Red Coast Rain《远海：夜航》[4K] [60fps] 3840x2160")
        self.assertIn("red coast",got)
        self.assertTrue(any("夜航" in s for s in got))
        self.assertFalse(any("4k" in s or "60fps" in s or "2160" in s for s in got))
        self.assertIn("夜航",alternates.tokens("新夜航海报"))
        with self.assertRaises(steam.Problem):
            alternates.phrases("[4K] 60fps")

    def test_threshold(self):
        self.assertFalse(visual.close(41.9))
        self.assertTrue(visual.close(42.0))
        self.assertFalse(visual.close(None))


if __name__ == "__main__":
    unittest.main()

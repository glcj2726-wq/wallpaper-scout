"""Resume only a bounded, local, numbered Wallpaper Scout result. No background state."""
from __future__ import annotations

import json
from pathlib import Path

from . import READABLE_SCHEMAS, RESULT_SCHEMA, VERSION, flow, previews, rank, steam

EXTENSIONS = {"png", "jpg", "webp", "gif"}
MAX_JSON = 6_000_000


def _valid(value):
    if not value:
        raise ValueError("invalid run")


def _strings(values, count=32, length=240):
    _valid(isinstance(values, list) and len(values) <= count)
    for value in values:
        _valid(isinstance(value, str) and len(value) <= length)
    return [steam.plain(value, length) for value in values]


def _check(doc):
    _valid(doc["schema"] in READABLE_SCHEMAS and doc["version"] in ("0.2.0", "0.2.1", VERSION))
    f = doc["flow"]
    _valid(doc["command"] in ("search", "variants") and f["mode"] in flow.MODES)
    _valid((doc["command"] == "variants") == (f["mode"] == "variants") == ("reference" in doc))
    for key, max_value in (("max_pages", flow.MODES[f["mode"]][1]), ("batch", 12),
                           ("want", 12), ("limit", 60), ("columns", 6)):
        _valid(type(f[key]) is int and 1 <= f[key] <= max_value)
    _valid(f["want"] <= f["limit"] and f["sort"] in steam.SORT)
    _valid(type(f["blocked"]) is bool and type(f["audit"]) is bool)
    f["queries"] = _strings(f["queries"], 20, 201)
    f["check"] = _strings(f["check"], 8, 180)
    if "credit_lookup" in f:
        f["credit_lookup"] = _strings(f["credit_lookup"], 12, 20)
        _valid(all(steam.ID.fullmatch(s) for s in f["credit_lookup"]))
    _valid(f["queries"] and all(rank.words(q) for q in f["queries"]))
    _valid(isinstance(f["batches"], list) and isinstance(f.get("notes"), dict))
    _valid(isinstance(doc["searches"], list) and len(doc["searches"]) <= f["max_pages"])
    for page in doc["searches"]:
        _valid(page["query"] in f["queries"] and isinstance(page["reasons"], dict))
        _valid(type(page["page"]) is int and 1 <= page["page"] <= f["max_pages"])
        for key in ("count", "strong", "accepted"):
            _valid(type(page[key]) is int and 0 <= page[key] <= steam.PAGE_SIZE)
        for name, n in page["reasons"].items():
            _valid(name in flow.REASONS and type(n) is int and 0 <= n <= steam.PAGE_SIZE)
        _valid(sum(page["reasons"].values()) + page["accepted"] == page["count"])
        _valid(type(page["more"]) is bool)
    intent = doc["intent"]
    _valid(intent["kind"] in ("topic", "game", "character"))
    for k in ("names", "games", "prefer", "exclude", "types"):
        intent[k] = _strings(intent[k], 100, 100)
    _valid(intent["names"] and intent["query"] == intent["names"][0])
    _valid(type(intent["include_weak"]) is bool)
    _valid(intent["resolution"] is None or rank.RES.fullmatch(intent["resolution"]))
    _valid(isinstance(intent["require"], list) and len(intent["require"]) <= 8)
    intent["require"] = [_strings(g, 8, 100) for g in intent["require"]]
    doc["title"] = steam.plain(doc["title"], 320)
    doc["warnings"] = _strings(doc["warnings"], 100, 2000)
    items, reserve = doc["items"], doc["reserve"]
    _valid(isinstance(items, list) and isinstance(reserve, list))
    _valid(len(items) <= f["limit"] and len(items) + len(reserve) ==
           sum(p["accepted"] for p in doc["searches"]))
    _valid(isinstance(doc.get("reviews", []), list))
    seed = doc.get("reference")
    if "reference" in doc:
        _valid(isinstance(seed, dict) and seed)
    ids = set()
    for row in items + reserve + ([seed] if seed else []):
        sid = row["id"]
        _valid(isinstance(sid, str) and steam.ID.fullmatch(sid) and sid not in ids)
        ids.add(sid)
        row["url"] = steam.item_link(sid)
        row["title"] = steam.plain(row["title"], 240)
        row["description"] = steam.plain(row.get("description"), 450)
        if "preview_error" in row:
            row["preview_error"] = steam.plain(row["preview_error"], 300)
        row["tags"] = _strings(row["tags"], 100, 100)
        _valid(steam.eligible(row) and steam.media_url(row["preview"]))
        _valid(isinstance(row["author_id"], str))
        row.pop("frame_sheet", None)
        for key in ("relation", "relation_note", "note", "review"):
            row.pop(key, None)
        if row is not seed and seed:
            row["same_author"] = (row["author_id"] == seed["author_id"]
                                  if row["author_id"] and seed["author_id"] else None)
        if row is not seed:
            _valid(row["strength"] in flow.TIER and type(row["score"]) in (int, float))
            _valid(-10000 < row["score"] < 10000)
            row["evidence"] = _strings(row["evidence"], 20, 12000)
        if "thumbnail" in row:
            _valid(row["thumbnail"] in {f"thumbs/{sid}.{ext}" for ext in EXTENSIONS})
    for row in reserve:
        _valid("thumbnail" not in row)
    if "local" in doc:
        local = doc["local"]
        _valid(local["id"] == seed["id"] and isinstance(local["properties"], list))
        for p in local["properties"]:
            _valid(isinstance(p, dict) and isinstance(p.get("label"), str))
            _valid(isinstance(p.get("options", []), list) and all(isinstance(o, dict) for o in p.get("options", [])))
            _valid(all(isinstance(o.get("label"), str) for o in p.get("options", [])))
        local["warnings"] = _strings(local.get("warnings", []))
    return doc


def read(path):
    path = Path(path).expanduser()
    if path.is_dir():
        path = path / "results.json"
    if path.is_symlink() or path.parent.is_symlink() or not path.is_file() or path.stat().st_size > MAX_JSON:
        raise steam.Problem("请传入本次分轮检索的本地目录或 results.json。")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        return _check(doc), path.parent
    except (KeyError, AttributeError, TypeError, ValueError, IndexError, RecursionError, OverflowError) as exc:
        raise steam.Problem("无法复核。请使用相同版本生成的完整分轮检索结果。") from exc


def _numbers(raw, total):
    if not raw or raw.strip().lower() == "none":
        return []
    try:
        parts = [int(s.strip()) for s in raw.replace("，", ",").split(",")]
        _valid(all(1 <= value <= total for value in parts))
    except (ValueError, TypeError) as exc:
        raise steam.Problem("请用逗号分隔已有编号，没有命中时填 none。") from exc
    return list(dict.fromkeys(parts))


def review(a, created):
    doc, root = read(a.previous)
    f, items = doc["flow"], doc["items"]
    total = len(items)
    if not a.keep.strip():
        raise steam.Problem("请指定完整的确认编号，没有命中时请明确填 none。")
    keep, maybe = _numbers(a.keep, total), _numbers(a.uncertain, total)
    if set(keep) & set(maybe):
        raise steam.Problem("已确认和待定编号不能重叠。")
    if any(not items[i-1].get("thumbnail") for i in keep):
        raise steam.Problem("缺少预览的编号无法标为已确认，请列为待定。")
    if len(a.phrases) > 5 or a.phrases and a.finish:
        raise steam.Problem("一次最多指定 5 条补充检索词，结束复核时无需加词。")
    if a.phrases:
        if f["blocked"] or len(doc["searches"]) >= f["max_pages"] or total >= f["limit"]:
            raise steam.Problem("当前检索没有剩余查询额度或访问受限，不能追加检索词。")
        phrases = rank.unique(a.phrases)
        tried = {rank.words(p["query"]) for p in doc["searches"]}
        if any(rank.words(q) in tried for q in phrases):
            raise steam.Problem("补充检索词与已经查过的词重复。")
        f["queries"] = list(dict.fromkeys(phrases + f["queries"]))
        if len(f["queries"]) > 20:
            raise steam.Problem("本次检索词已到上限。")
    notes = {str(i): steam.plain(f["notes"][str(i)], 200)
             for i in range(1, total+1) if str(i) in f["notes"]}
    for note in a.note:
        index, sep, text = note.partition("=")
        numbers = _numbers(index, total)
        if not sep or len(numbers) != 1 or not text.strip():
            raise steam.Problem("请用 --note '编号=说明' 记录复核依据。")
        notes[str(numbers[0])] = steam.plain(text, 200)
    for i, item in enumerate(items, 1):
        item["review"] = "confirmed" if i in keep else "uncertain" if i in maybe else "rejected"
        item["note"] = notes.get(str(i), "")
    f.update(confirmed=keep, uncertain=maybe, notes=notes, reviewed=total, step=True)
    doc.setdefault("reviews", []).append(dict(at=created, through=total, confirmed=keep,
                                               uncertain=maybe, notes=notes))
    doc.setdefault("started", doc["created"])
    doc["schema"] = RESULT_SCHEMA
    doc["version"] = VERSION
    doc["created"] = created
    return doc, root


def reuse(doc, root, target):
    """Read only ID-named, locally saved thumbnails. Never follow external paths."""
    frames = {}
    rows = doc["items"] + ([doc["reference"]] if "reference" in doc else [])
    for row in rows:
        if not row.get("thumbnail"):
            continue
        rel = row["thumbnail"]
        src = root / rel
        if (src.parent.is_symlink() or src.is_symlink() or not src.is_file()
                or src.stat().st_size > previews.SIZE_LIMIT):
            raise steam.Problem("原结果的预览文件缺失或不受支持，请保留原目录。")
        data = src.read_bytes()
        fmt, ext = previews.image_format(data)
        if src.suffix != "." + ext:
            raise steam.Problem("原结果的预览扩展名与内容不符。")
        frame = None
        if previews.FFMPEG:
            try:
                frame = previews.decode(data, fmt)
            except steam.Problem:
                doc["warnings"].append(f'预览 {row["id"]} 无法重新解码，已保留原文件。')
        frames[row["id"]] = frame
        (target / "thumbs").mkdir(exist_ok=True)
        (target / rel).write_bytes(data)
    return frames

"""Command line for local, user-initiated Workshop lookups."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

from . import READABLE_SCHEMAS, RESULT_SCHEMA, VERSION
from . import flow, gallery, match, previews, properties, rank, session, steam, visual


def bounded(low, high):
    def parse(value):
        n = int(value)
        if not low <= n <= high:
            raise argparse.ArgumentTypeError(f"请输入 {low} 到 {high} 之间的整数。")
        return n
    return parse


def parser():
    root = argparse.ArgumentParser(prog="wallpaper-scout", description="按截图、角色、游戏或画面关键词找 Wallpaper Engine 壁纸。")
    root.add_argument("--version", action="version", version=f"Wallpaper Scout {VERSION}")
    sub = root.add_subparsers(dest="command", required=True)
    photo = sub.add_parser("match", help="按图中线索查询工坊，在内存中比对本地截图")
    photo.add_argument("image", type=Path, metavar="FILE", help="本地 PNG/JPEG/WebP/GIF，不上传")
    clues = photo.add_mutually_exclusive_group(required=True)
    clues.add_argument("--candidate", action="append", metavar="ID",
                       help="只核对给定的工坊 ID 或作品链接，可重复，不查关键词")
    clues.add_argument("--query", action="append", metavar="PHRASE",
                       help="Agent 看图提取的作品、角色或短语。按顺序尝试，最多三组")
    photo.add_argument("--crop", metavar="X,Y,W,H", help="壁纸在截图中的左、上、宽、高，均为整数百分比")
    photo.add_argument("--limit", type=bounded(1, 60), default=32, help="预览请求条目上限，默认 32")
    photo.add_argument("--rounds", type=bounded(1, 3), default=3, help="搜索页上限，默认 3")
    photo.add_argument("--top", type=bounded(1, 9), default=3, help="返回最相近的候选数，默认 3")
    photo.add_argument("--deep", action="store_true", help="在预算内继续比较，关闭提前结束")
    photo.add_argument("--sheet", type=Path, metavar="FILE", help="另存候选对照 PNG，不含输入截图。默认不写文件")
    photo.add_argument("--json", action="store_true", help="标准输出只写 JSON")
    search = sub.add_parser("search", help="搜索、合并并按匹配依据排序")
    search.add_argument("query", help="要找的角色名、游戏名或短语")
    search.add_argument("--kind", choices=["character", "game", "topic"],
                        help="有 --game 时默认为 character，其他情况默认为 game")
    search.add_argument("--alias", action="append", default=[], help="同一目标的其他语言名，可重复")
    search.add_argument("--game", help="角色所属游戏或作品")
    search.add_argument("--game-alias", action="append", default=[], help="所属作品别名，按 --alias 的顺序配对")
    search.add_argument("--mode", choices=("exact", "explore"), help="分轮找一张或挑一组，自动生成画廊")
    variants = sub.add_parser("variants", help="以原作为参照，查找其他 ID 的同图版本")
    variants.add_argument("id", metavar="ID")
    inspect = sub.add_parser("inspect", help="离线读取指定已安装壁纸的属性和本机覆盖值")
    inspect.add_argument("id", metavar="ID")
    inspect.add_argument("--json", action="store_true")
    source = variants.add_mutually_exclusive_group()
    source.add_argument("--no-local", action="store_true", help="不读原作的本地属性")
    for cmd in (inspect, source):
        cmd.add_argument("--library", type=Path, help="WallpaperMachine 根目录或按数字 ID 存放项目的目录")
    review = sub.add_parser("review", help="看图后提交完整选择，在原有预算内继续或结束")
    review.add_argument("previous", type=Path, help="上一轮目录或 results.json")
    review.add_argument("--keep", required=True, metavar="1,3|none", help="截至目前所有确认编号，没有命中写 none")
    review.add_argument("--uncertain", default="", metavar="2,4", help="所有待定编号")
    review.add_argument("--note", action="append", default=[], metavar="N=理由", help="记录某张图的复核说明")
    review.add_argument("--finish", action="store_true", help="即使没找够也结束，整次复核不联网")
    for cmd in (search, variants, review):
        cmd.add_argument("--query", dest="phrases", action="append", default=[], metavar="PHRASE",
                         help="优先检索词，可重复。用于分轮搜索或复核补查")
    for cmd in (search, variants):
        cmd.add_argument("--prefer", action="append", default=[], help="标题或标签含该词时加分，可重复")
        cmd.add_argument("--exclude", action="append", default=[], help="排除标题或标签含该词的条目，可重复")
        cmd.add_argument("--require", action="append", default=[], help="分轮时标题或标签必含，可重复。用 | 分隔同义词")
        cmd.add_argument("--type", choices=rank.TYPES, type=str.title, action="append", default=[],
                         help="限定类型，多选取并集")
        cmd.add_argument("--resolution", help="精确匹配分辨率标签，如 3840x2160")
        cmd.add_argument("--sort", choices=steam.SORT, default="relevance", help="Steam 召回顺序，默认按相关性")
        cmd.add_argument("--audit", action="store_true", help="保留每个查询原序的前 10 张合规壁纸")
        cmd.add_argument("--want", type=bounded(1, 12), help="分轮搜索的目标张数")
        cmd.add_argument("--rounds", type=bounded(1, 5), help="搜索页上限，找一张最多 3 页，挑一组 4 页，同图 5 页")
        cmd.add_argument("--batch", type=bounded(1, 12), help="每批看几张，默认 8")
        cmd.add_argument("--step", action="store_true", help="每批暂停看图，配合 review")
        cmd.add_argument("--check", action="append", default=[], help="留给看图者的硬条件，自动逐批暂停，可重复")
    search.add_argument("--include-weak", action="store_true", help="把缺乏标题证据的结果放在末尾供复核")
    search.add_argument("--page", type=bounded(1, 100), default=1, help="每个检索词只取指定的一页")
    search.add_argument("--quick", action="store_true",
                        help="只搜一次，角色加所属作品，游戏用输入词。保留 Steam 原序并标注匹配证据")
    detail = sub.add_parser("detail", help="按 ID 或作品链接查询公开信息")
    detail.add_argument("ids", nargs="+", metavar="ID")
    related = sub.add_parser("related", help="同一位作者的其他公开壁纸")
    related.add_argument("id", metavar="ID")
    preview = sub.add_parser("preview", help="按工坊 ID、链接或 results.json 生成离线画廊")
    preview.add_argument("inputs", nargs="+", metavar="ID_OR_JSON")
    preview.add_argument("--frames", action="store_true",
                         help="对 GIF 缩略图额外抽取最多 9 帧供复核，需要 FFmpeg")
    doctor = sub.add_parser("doctor", help="检查运行环境，可选择实测网络")
    doctor.add_argument("--online", nargs="?", const="landscape", metavar="QUERY",
                        help="用一个关键词实际验证工坊搜索、详情和预览")
    for cmd in (search, variants, review, detail, related, preview, doctor):
        cmd.add_argument("--json", action="store_true", help="标准输出只写 JSON")
        if cmd is doctor:
            continue
        if cmd not in (preview, variants, review):
            cmd.add_argument("--preview", action="store_true", help="同时保存预览、编号总览和离线画廊")
        cmd.add_argument("--out", type=Path, metavar="DIR", help="新目录或空目录。默认只输出到终端，预览时自动建目录")
        if cmd is review:
            continue
        cmd.add_argument("--limit", type=bounded(1, 60), default=None if cmd in (search, variants) else 12 if cmd is related else 60,
                         help="最多返回条数，普通搜索默认 12，分轮时为累计候选预览上限")
        cmd.add_argument("--columns", type=bounded(1, 6), default=4, help="编号总览每行张数，默认 4")
    return root


def base(command, title):
    return dict(schema=RESULT_SCHEMA, version=VERSION, command=command, title=title,
                created=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                warnings=[], items=[])


def progress(message):
    if sys.stderr.isatty():
        print("Wallpaper Scout · " + message, file=sys.stderr, flush=True)


def in_order(query, rows, intent):
    """Single-query control. Apply explicit filters and label evidence, keep Steam order."""
    selected, counts, seen = [], Counter(received=len(rows)), set()
    for pos, item in enumerate(rows, 1):
        reason = rank.matches_filters(item, intent)
        if reason:
            counts[reason] += 1
        elif item["id"] in seen:
            counts["repeated_id"] += 1
        else:
            seen.add(item["id"])
            labeled = rank.score(item, intent, [(query, pos)])
            labeled.pop("score", None)
            selected.append(labeled)
    counts["candidates"] = len(selected)
    return selected, dict(counts)


def do_search(a):
    if a.quick and (a.alias or a.game_alias or a.prefer or a.include_weak):
        raise steam.Problem("--quick 只查单个词或角色与作品的组合。使用别名、偏好加分或弱匹配选项时请去掉 --quick。")
    intent = rank.spec(a.query, kind=a.kind, game=a.game, aliases=a.alias,
                       game_aliases=a.game_alias, prefer=a.prefer, exclude=a.exclude,
                       types=a.type, resolution=a.resolution, weak=a.include_weak)
    title = " · ".join(intent["games"][:1] + intent["names"][:1])
    result = base(a.command, title)
    result.update(intent=intent, searches=[])
    pages = []
    queries = rank.plan(intent)
    if a.quick:
        queries = queries[-1:]
        intent["quick"] = True
    for step, q in enumerate(queries, 1):
        progress(f"正在查询 {step}/{len(queries)}  {q}")
        try:
            rows, info = steam.search_page(q, a.sort, a.page)
        except steam.Restricted:
            raise
        except steam.Problem as exc:
            result["warnings"].append(f"“{q}”失败，{exc}")
            continue
        if a.audit:
            info["baseline"] = [x for x in rows if steam.eligible(x)][:10]
        result["searches"].append(info)
        pages.append((q, rows))
    if not pages:
        raise steam.Problem("所有查询均失败。" + " ".join(result["warnings"]))
    if a.quick:
        rows, counts = in_order(*pages[0], intent)
        result["warnings"].append("单次查询按 Steam 原序展示，含待核实候选。")
    else:
        rows, counts = rank.rerank(pages, intent)
    result.update(counts=counts, items=rows[:a.limit or 12])
    if a.audit and not a.quick and pages[0][0] == intent["query"]:
        direct, _ = rank.rerank(pages[:1], intent)
        result["direct_reranked"] = direct[:10]
    if intent["kind"] == "character" and not intent["games"]:
        result["warnings"].append("未指定所属作品，可能混入同名角色。")
    if not rows and counts.get("weak") and not a.include_weak:
        result["warnings"].append("没有足够的标题证据，可补充别名，或用 --include-weak 单独检查弱匹配。")
        if a.sort != "relevance":
            result["warnings"].append("当前排序的首批结果可能很宽泛，可改用 --sort relevance。")
    if counts.get("received") and counts.get("content") == counts["received"]:
        result["warnings"].append("没有符合公开壁纸分级和类型要求的结果。")
    return result


def do_detail(values):
    ids = list(dict.fromkeys(steam.item_id(x) for x in values))
    if len(ids) > 60:
        raise steam.Problem("单次最多读取 60 个工坊 ID。")
    result = base("detail", "工坊作品")
    result["items"] = [it for it in steam.details(ids) if steam.eligible(it)]
    valid = {i["id"] for i in result["items"]}
    missing = [i for i in ids if i not in valid]
    if missing:
        result["warnings"].append("未公开、非目标应用或分级类型不符的 ID 为 " + ", ".join(missing))
    return result


def do_related(value):
    items = do_detail([value])["items"]
    if not items:
        raise steam.Problem("找不到符合要求的原作，无法查作者。")
    seed = items[0]
    result = base("related", "同一作者 · " + seed["title"])
    rows, url = steam.author_items(seed)
    result.update(seed=seed["id"], author_url=url, items=[it for it in rows if steam.eligible(it)])
    return result


def do_preview(values):
    if len(values) == 1 and values[0].lower().endswith(".json"):
        # Never follow a URL, title, path or script from an input file.
        # Re-resolve numeric IDs only. Preserve the order, recheck age and type.
        path = Path(values[0])
        try:
            if path.stat().st_size > 2_000_000:
                raise steam.Problem("结果文件过大。")
            doc = json.loads(path.read_text(encoding="utf-8"))
            if doc.get("schema") not in READABLE_SCHEMAS or not isinstance(doc["items"], list):
                raise ValueError
            ids = [steam.item_id(row["id"]) for row in doc["items"]]
        except (ValueError, AttributeError, KeyError, TypeError, RecursionError) as exc:
            raise steam.Problem("请使用 Wallpaper Scout 输出的 results.json。") from exc
        result = do_detail(ids)
        result["title"] = steam.plain(doc.get("title"), 160) or "工坊预览"
    else:
        result = do_detail(values)
    result["command"] = "preview"
    return result


def do_doctor(a):
    data = {"version": VERSION, "python": sys.version.split()[0],
            "ffmpeg": bool(previews.FFMPEG), "online": False}
    if a.online is not None:
        rows, info = steam.search_page(rank.unique([a.online])[0])
        candidates = [r for r in rows if steam.eligible(r) and r["preview"]]
        if not candidates:
            raise steam.Problem("搜索已返回，当前词没有可核对的公开预览，请换词验证。")
        sample = candidates[0]
        detail = do_detail([sample["id"]])["items"]
        if not detail or sample["id"] != detail[0]["id"]:
            raise steam.Problem("工坊详情核对未通过。")
        raw = steam.request(previews.thumbnail_url(detail[0]["preview"]),
                            image=True, limit=previews.SIZE_LIMIT)
        fmt, ext = previews.image_format(raw)
        if previews.FFMPEG:
            previews.decode(raw, fmt)
        data.update(online=True, source=info["source"], count=len(rows),
                    verified_id=sample["id"], preview_format=ext)
    if a.json:
        print(serialize(data))
    else:
        print(f"Wallpaper Scout {VERSION} · Python {data['python']}")
        print("FFmpeg 可用，支持编号总览。" if previews.FFMPEG else "未找到 FFmpeg，仍可使用搜索和 HTML 画廊。")
        if data["online"]:
            print(f"公开搜索 {data['count']} 条，ID {data['verified_id']} 的详情和预览均已核对。")
        else:
            print("本地检查完成。加 --online 可检查 Steam 连接。")
    return 0


def serialize(data):
    return json.dumps(data, ensure_ascii=False, indent=2)


def new_folder(folder):
    if folder is None:
        folder = Path(tempfile.mkdtemp(prefix="wallpaper-scout-", dir="."))
    else:
        folder = folder.expanduser()
        folder.mkdir(parents=True, exist_ok=True)
    if any(folder.iterdir()):
        raise steam.Problem("输出目录已有文件，请使用新目录或空目录。")
    return folder.resolve()


def write(result, folder):
    (folder / "results.json").write_text(serialize(result) + "\n", encoding="utf-8")
    if "previews" in result:
        (folder / "index.html").write_text(gallery.render(result), encoding="utf-8")
    return folder


def save(result, folder, images, columns, frames=False):
    folder = new_folder(folder)
    if images:
        progress(f"正在读取 {len(result['items'])} 张公开预览")
        stats = previews.fetch(result["items"], folder, columns, frames_only_if_gif=frames)
        result["previews"] = stats
        if stats["failed"]:
            result["warnings"].append(f'{stats["failed"]} 张预览未能读取，已保留编号和原因。')
        if not previews.FFMPEG:
            result["warnings"].append("未找到 FFmpeg，仅生成 HTML 画廊，未做相似图提示。")
        if frames and not any(r.get("frame_sheet") for r in result["items"]):
            result["warnings"].append("没有可抽取多帧的预览，静态图或缺少 FFmpeg 时无法生成多帧总览。")
    return write(result, folder)


def show_local(data):
    print(f'{data.get("title") or "本地壁纸"}　·　{data["id"]}　·　只读')
    for p in data["properties"]:
        print("  " + properties.label(p))
    for warning in data["warnings"]:
        print("  " + warning)


def display(data, folder):
    print(f"{data['title']}  ·  {len(data['items'])} 条")
    if "match" in data:
        m = data["match"]
        label = {"strong": "高度相似，需核对版本", "possible": "有相似画面，待看图确认",
                 "ambiguous": "多个候选接近，无法区分版本", "weak": "未找到可靠同款"}[m["status"]]
        print(f'{label}　·　已比对 {data["counts"]["compared"]} 张　·　{m["seconds"]:.1f} 秒')
        if "sheet" in data:
            print("候选总览　" + data["sheet"])
    if "local" in data:
        show_local(data["local"])
    if "flow" in data:
        f = data["flow"]
        print(f'{f["message"]}　·　{f["pages"]}/{f["max_pages"]} 页　·　目标 {f["want"]} 张')
        for title, group in (("已确认", "confirmed"), ("待定", "uncertain"), ("机器建议", "shortlist")):
            if group == "shortlist" and f["reviewed"]:
                continue
            if f[group]:
                print(title + "　" + " ".join(f"#{i:02}" for i in f[group]))
        for check in f["check"]:
            print("看图要求　" + check)
    if data.get("searches"):
        print("检索词　" + "  /  ".join(q["query"] for q in data["searches"]))
        counts = data["counts"]
        print(f"收到 {counts['received']} 条，去重筛选后 {counts['candidates']} 条。")
    for index, it in enumerate(data["items"], 1):
        spec = " · ".join(t for t in it["tags"] if t in rank.TYPES or rank.RES.search(t))
        print(f"{index:02}. {it['title']}  [{spec}]")
        label = {"name": "仅有角色名", "weak": "待核实", "match": "标题匹配"}.get(it.get("strength"))
        notes = [label] if label else []
        if it.get("review"):
            notes.append({"confirmed": "已确认", "uncertain": "待定", "rejected": "未选"}[it["review"]])
        if it.get("note"):
            notes.append(it["note"])
        if "match" in data:
            notes.append(f'画面相似分 {it["reference_score"]:.1f} / 100')
        elif visual.close(it.get("reference_score")):
            notes.append("与原作预览相近")
        if it.get("relation_note"):
            notes.append(it["relation_note"])
        notes.extend(it.get("evidence", []))
        if it.get("similar_to"):
            notes.append(f"可能与 #{it['similar_to']:02} 同图")
        if it.get("preview_error"):
            notes.append(it["preview_error"])
        if it.get("frame_sheet"):
            notes.append(f'{it["frame_count"]} 帧预览见 {it["frame_sheet"]}')
        if notes:
            print("    " + " · ".join(notes))
        print("    " + it["url"])
    if not data["items"]:
        print("未找到符合条件的公开壁纸。")
    for warning in data["warnings"]:
        print("提示　" + warning, file=sys.stderr)
    if folder:
        print("已保存　" + str(folder / ("index.html" if "previews" in data else "results.json")))


def run(a):
    if a.command == "match":
        doc = match.search(base("match", "截图反查"), a, progress)
        if a.json:
            print(serialize(doc))
        else:
            display(doc, None)
        return 0
    if a.command == "doctor":
        return do_doctor(a)
    if a.command == "inspect":
        result = properties.inspect(a.id, a.library)
        if a.json:
            print(serialize(result))
        else:
            show_local(result)
        return 0
    if a.out and a.out.expanduser().exists():
        path = a.out.expanduser()
        if not path.is_dir() or any(path.iterdir()):
            raise steam.Problem("输出目录已有内容，请指定新目录或空目录。")
    if a.command == "review":
        data, root = session.review(a, base("review", "")["created"])
        folder = new_folder(a.out)
        frames = session.reuse(data, root, folder)
        flow.advance(data, folder, progress, frames=frames, finish=a.finish, force_query=bool(a.phrases))
        write(data, folder)
    elif a.command == "variants" or (a.command == "search" and a.mode):
        data = flow.start(base(a.command, ""), a)
        folder = new_folder(a.out)
        flow.advance(data, folder, progress)
        write(data, folder)
    else:
        images = a.command == "preview" or a.preview
        if a.command == "search":
            if a.step or a.check or a.want or a.rounds or a.batch or a.phrases or a.require:
                raise steam.Problem("使用分轮参数时请指定 --mode exact 或 --mode explore。")
            data = do_search(a)
        elif a.command == "detail":
            data = do_detail(a.ids)
        elif a.command == "related":
            data = do_related(a.id)
        else:
            data = do_preview(a.inputs)
        data["items"] = data["items"][:a.limit]
        folder = save(data, a.out, images, a.columns, getattr(a, "frames", False)) if a.out or images else None
    if a.json:
        print(serialize(dict(data, output=str(folder)) if folder else data))
    else:
        display(data, folder)
    return 0


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        return run(a)
    except BrokenPipeError:
        return 1
    except (steam.Problem, OSError, UnicodeError) as exc:
        message = steam.plain(exc, 1200)
        if a.json:
            print(serialize({"error": message}))
        else:
            print("Wallpaper Scout · " + message, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130

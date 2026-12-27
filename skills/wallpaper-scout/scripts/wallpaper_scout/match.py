"""Bounded, in-memory retrieval by visual clues. Never send the input to Steam."""
from __future__ import annotations

import re
import subprocess
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import previews, rank, steam, visual

INPUT_LIMIT = 32 * 1024 * 1024
WORKERS = 4
STRONG = 68
GAP = 8


def decode_input(path, crop=None):
    """Use a single local file as bytes. FFmpeg cannot follow its name or URLs."""
    if not previews.FFMPEG:
        raise steam.Problem("截图比对需要 FFmpeg。普通文字搜索仍可用。")
    filters = []
    if crop is not None:
        if not re.fullmatch(r"[0-9]{1,3}(?:,[0-9]{1,3}){3}", crop):
            raise steam.Problem("--crop 请按左,上,宽,高输入四个整数百分比。")
        x, y, w, h = map(int, crop.split(","))
        if not w or not h or x+w > 100 or y+h > 100:
            raise steam.Problem("--crop 必须在截图内部，宽高均须大于零。")
        filters.append(f"crop=iw*{w}/100:ih*{h}/100:iw*{x}/100:ih*{y}/100:exact=1")
    path = path.expanduser()
    if not path.is_file():
        raise steam.Problem("请指定可读的本地截图文件，不能用远程网址。")
    with path.open("rb") as src:
        data = src.read(INPUT_LIMIT + 1)
    if len(data) > INPUT_LIMIT:
        raise steam.Problem("截图超过 32 MiB。请先截取壁纸区域。")
    try:
        fmt, _ = previews.image_format(data)
    except steam.Problem:
        raise steam.Problem("截图请用 PNG、JPEG、WebP 或 GIF。") from None
    filters.append("scale=320:320:force_original_aspect_ratio=decrease")
    cmd = [previews.FFMPEG, "-v", "error", "-nostdin", "-protocol_whitelist", "pipe",
           "-max_alloc", "192000000", "-threads", "1", "-f", fmt, "-i", "pipe:0",
           "-filter_threads", "1", "-vf", ",".join(filters), "-an", "-sn",
           "-frames:v", "1", "-c:v", "ppm", "-pix_fmt", "rgb24", "-f", "image2pipe", "pipe:1"]
    try:
        raw = subprocess.run(cmd, input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             timeout=10, check=True).stdout
    except (subprocess.SubprocessError, OSError):
        raise steam.Problem("读取截图失败，请检查格式或裁切范围。") from None
    header = re.match(rb"P6\s+(\d{1,3})\s+(\d{1,3})\s+255\n", raw)
    if not header:
        raise steam.Problem("截图解码未返回有效画面。")
    width, height = map(int, header.groups())
    rgb = raw[header.end():]
    if min(width, height) < 24 or max(width, height) > 320 or len(rgb) != width*height*3:
        raise steam.Problem("截图比例或尺寸异常，请重新选取壁纸区域。")
    ref = visual.reference(rgb, width, height)
    if ref is None:
        raise steam.Problem("截图内能辨认的细节不足，请换一张或缩小选区。")
    return ref


def _compare(row, ref, stopped):
    if stopped.is_set():
        return None
    try:
        data, fmt, _ = previews.download(row, stopped)
    except steam.Restricted:
        stopped.set()
        raise
    try:
        frames = previews.decode(data, fmt, sample=True) if fmt == "gif" else []
    except steam.Problem:
        frames = []
    if not frames:
        frames = [previews.decode(data, fmt)]
    # Limit CPU on animated covers. Prefer a later pose only on better evidence.
    choices = [0, len(frames)//2, len(frames)-1]
    best = None
    for index in dict.fromkeys(choices):
        value = visual.match(ref, frames[index])
        if value is not None and (best is None or value > best[0]):
            best = value, frames[index]
        if value is not None and value >= 90:
            break
    if best is None:
        raise steam.Problem("封面细节不足。")
    return best


def _pages(phrases, ids, rounds, doc, progress):
    """Try different names before paginating. No second pass through the same ID."""
    if ids:
        progress(f"核查 {len(ids)} 个工坊候选")
        rows = steam.details(ids)
        accepted = [r for r in rows if steam.eligible(r) and steam.media_url(r["preview"])]
        doc["counts"].update(received=len(rows), candidates=len(accepted))
        yield accepted
        return
    todo = deque((q, 1) for q in phrases)
    found = set()
    for _ in range(rounds):
        if not todo:
            break
        query, page = todo.popleft()
        progress(f"查工坊　{query}　p{page}")
        try:
            rows, info = steam.search_page(query, page=page)
        except steam.Restricted:
            raise
        except steam.Problem as exc:
            doc["warnings"].append(f"查询失败　{query}　{exc}")
            yield []
            continue
        seen = set()
        accepted = []
        for row in rows[:steam.PAGE_SIZE]:
            if row["id"] in seen or not steam.eligible(row) or not steam.media_url(row["preview"]):
                continue
            seen.add(row["id"])
            accepted.append(row)
        doc["counts"]["received"] += len(rows)
        found.update(seen)
        doc["counts"]["candidates"] = len(found)
        doc["searches"].append(dict(info, accepted=len(accepted)))
        total = info.get("total")
        if rows and (len(rows) == steam.PAGE_SIZE if total is None else total > page*steam.PAGE_SIZE):
            todo.append((query, page+1))
        yield accepted


def _in_title(row, phrases):
    title = rank.words(row["title"])
    # Workshop titles often run a name and an edition number together.
    split_numbers = re.sub(r"(?<=[^\W\d_])(?=\d)", " ", title)
    return bool(rank.hits(title, phrases) or rank.hits(split_numbers, phrases))


def _batches(pages, phrases, limit):
    """Prioritize the first hits per language, then use the remaining page slots."""
    remaining = limit
    reserves, scheduled = deque(), set()
    weak = deque()
    phrase_count = len(phrases)

    def take(queue, n):
        # A first-page reserve can become a leading hit in another language.
        # Deduplicate when actually comparing, not when listing a page.
        batch = []
        while queue and len(batch) < n:
            row = queue.popleft()
            if row["id"] not in scheduled:
                scheduled.add(row["id"])
                batch.append(row)
        return batch

    for i, rows in enumerate(pages):
        pending, partial = deque(), deque()
        for row in rows:
            target = pending if not phrases or _in_title(row, phrases) else partial
            target.append(row)
        # A screenshot can belong to an untitled work. Delay, never drop,
        # partial matches; fall back to Workshop order if all titles are weak.
        if not pending:
            pending, partial = partial, pending
        if partial:
            weak.append(partial)
        share = max(1, min(12, remaining // max(1, phrase_count-i)))
        while pending and share:
            batch = take(pending, min(WORKERS, share))
            if not batch:
                break
            yield batch
            remaining -= len(batch)
            share -= len(batch)
            if not remaining:
                return
        if pending:
            reserves.append(pending)
        if i < phrase_count-1:
            continue
        # Spend the remaining slots on full names before partial hits.
        while reserves or weak:
            tier = reserves if reserves else weak
            queue = tier.popleft()
            batch = take(queue, min(WORKERS, remaining))
            if batch:
                yield batch
                remaining -= len(batch)
                if not remaining:
                    return
            if queue:
                tier.append(queue)


def _status(ranked):
    if not ranked or not visual.close(ranked[0][0]):
        return "weak"
    if len(ranked) > 1 and ranked[0][0] - ranked[1][0] < GAP:
        return "ambiguous"
    return "strong" if ranked[0][0] >= STRONG else "possible"


def search(doc, args, progress):
    started = time.monotonic()
    phrases = rank.unique(args.query or [])
    ids = list(dict.fromkeys(steam.item_id(x) for x in args.candidate or []))
    if len(ids) > args.limit:
        raise steam.Problem("输入的候选数量超过 --limit 预算。")
    if len(phrases) > 3:
        raise steam.Problem("截图反查一次最多提供三组不同的检索词。")
    sheet = args.sheet.expanduser() if args.sheet else None
    if sheet and (sheet.exists() or sheet.is_symlink() or not sheet.parent.is_dir()):
        raise steam.Problem("请在已有目录中指定未占用的总览图文件名。")
    ref = decode_input(args.image, args.crop)
    doc.update(searches=[], counts=dict(received=0, candidates=0, attempted=0, compared=0, failed=0))
    counts = doc["counts"]
    stopped = threading.Event()
    ranked = []
    times = []
    pages = _pages(phrases, ids, args.rounds, doc, progress)
    batches = _batches(pages, phrases[:args.rounds], args.limit)
    stop = "exhausted"
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for batch in batches:
            counts["attempted"] += len(batch)
            jobs = {pool.submit(_compare, row, ref, stopped): (i, row)
                    for i, row in enumerate(batch)}
            for future in as_completed(jobs):
                i, row = jobs[future]
                try:
                    result = future.result()
                except steam.Restricted:
                    raise
                except steam.Problem as exc:
                    counts["failed"] += 1
                    if counts["failed"] <= 3:
                        doc["warnings"].append(f"预览 {row['id']}　{exc}")
                    continue
                if result is not None:
                    score, frame = result
                    counts["compared"] += 1
                    ranked.append((score, counts["attempted"]-len(batch)+i, row, frame))
            ranked.sort(key=lambda r: (-r[0], r[1]))
            # Retain only the few best frames. Always keep two scores to flag ties.
            del ranked[max(2, args.top):]
            times.append(round(time.monotonic()-started, 3))
            progress(f"已比对 {counts['compared']} 张　{times[-1]:.1f} 秒")
            if not ids and not args.deep and _status(ranked) == "strong":
                stop = "early"
                break
            if counts["attempted"] >= args.limit:
                stop = "limit"
                break
    if not ids and not doc["searches"]:
        raise steam.Problem("没有可用的工坊查询结果。" + " ".join(doc["warnings"]))
    if counts["failed"] and not ranked:
        raise steam.Problem("无法比对任何候选。" + " ".join(doc["warnings"]))
    doc["items"] = [dict(r, reference_score=score) for score, _, r, _ in ranked[:args.top]]
    doc["match"] = dict(status=_status(ranked), stop=stop, batches=times,
                        seconds=round(time.monotonic()-started, 3))
    if sheet and ranked:
        data = previews.sheet([frame for _, _, _, frame in ranked[:args.top]], columns=3)
        with sheet.open("xb") as dest:
            dest.write(data)
        doc["sheet"] = str(sheet)
    return doc

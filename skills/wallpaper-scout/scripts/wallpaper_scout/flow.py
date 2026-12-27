"""Bounded, reviewable search. The machine proposes candidates. Only the reviewer confirms."""
from __future__ import annotations

from collections import Counter

from . import alternates, previews, properties, rank, steam, visual

# Default number of results, maximum search pages, previews per batch.
MODES = {"exact": (1, 3, 8), "explore": (6, 4, 8), "variants": (3, 5, 8)}
STOP = {
    "candidates": "候选已够，尚未看图确认",
    "review": "等候看图复核",
    "confirmed": "复核已达目标",
    "finished": "已按要求结束复核",
    "page_limit": "已达搜索页上限",
    "preview_limit": "已达候选预览上限",
    "exhausted": "没有更多可用检索词或下一页",
    "restricted": "访问受限，已停止网络请求",
    "error": "本轮搜索失败，已保留之前的结果",
}
TIER = {"match": 0, "possible": 0, "name": 1, "weak": 2}
REASONS = {"content": "分级或内容类型不符", "type": "壁纸类型不符", "resolution": "分辨率不符",
           "excluded": "命中排除词", "required": "缺少必需词", "repeated_id": "已出现的 ID",
           "seed": "原作本身", "weak": "名称证据不足", "no_preview": "没有可用预览"}


def requirements(values):
    groups = [rank.unique(part.strip() for part in raw.split("|")) for raw in values]
    if len(groups) > 8 or any(len(v) > 8 for v in groups):
        raise steam.Problem("最多 8 组必需词，每组最多 8 个同义词。")
    return groups


def start(doc, a):
    variant = a.command == "variants"
    mode = "variants" if variant else a.mode
    want, pages, batch = MODES[mode]
    if (a.rounds or 1) > pages:
        raise steam.Problem(f"{mode} 模式最多查 {pages} 页。")
    if mode == "exact" and a.want not in (None, 1):
        raise steam.Problem("exact 模式只找一张。找多张请改用 explore。")
    batch, pages, want = a.batch or batch, a.rounds or pages, a.want or want
    limit = a.limit or min(60, pages * batch)
    if want > limit:
        raise steam.Problem("目标数超过候选上限，请调小 --want 或提高 --limit。")
    if len(a.phrases) > 5:
        raise steam.Problem("最多指定 5 个优先检索词。")
    explicit = rank.unique(a.phrases)
    required = requirements(a.require)
    checks = [steam.plain(c, 180) for c in a.check]
    if len(checks) > 8 or not all(checks):
        raise steam.Problem("请提供 1 到 8 条非空的看图要求。")
    shared = dict(prefer=a.prefer, exclude=a.exclude, types=a.type, resolution=a.resolution)
    if variant:
        sid = steam.item_id(a.id)
        seeds = [r for r in steam.details([sid]) if steam.eligible(r)]
        if not seeds:
            raise steam.Problem("找不到符合分级要求的公开原作。")
        seed = seeds[0]
        if not seed["preview"]:
            raise steam.Problem("原作没有可用的公开预览，无法比较其他版本。")
        queries = explicit or alternates.phrases(seed["title"])
        intent = rank.spec(queries[0], kind="topic", **shared)
        doc.update(title="同图寻版 · " + seed["title"], reference=seed)
        if not a.no_local:
            try:
                doc["local"] = properties.inspect(sid, a.library)
            except (OSError, steam.Problem) as exc:
                doc["warnings"].append("未能读取原作的本地设置。" + (str(exc) if isinstance(exc, steam.Problem) else ""))
    else:
        if a.quick or a.page != 1:
            raise steam.Problem("分轮模式自动选择页码，请移除 --quick 和 --page。")
        intent = rank.spec(a.query, kind=a.kind, game=a.game, aliases=a.alias,
                           game_aliases=a.game_alias, weak=a.include_weak, **shared)
        planned = rank.plan(intent)
        if intent["games"]:
            planned = planned[1:] + planned[:1]
        queries = list(dict.fromkeys(explicit + planned))
        doc["title"] = " · ".join(intent["games"][:1] + intent["names"][:1])
        if intent["kind"] == "character" and not intent["games"]:
            doc["warnings"].append("未指定所属作品，请核实是否为同名角色。")
    intent["require"] = required
    doc.update(intent=intent, searches=[], reserve=[],
               flow=dict(mode=mode, want=want, max_pages=pages, batch=batch, limit=limit,
                         sort=a.sort, columns=a.columns, queries=queries, check=checks,
                         step=bool(a.step or checks), audit=a.audit, batches=[], blocked=False,
                         confirmed=[], uncertain=[], notes={}, reviewed=0, stop=""))
    return doc


def _next(doc, prefer=False):
    """Try alternate languages first, then a further page of the best source."""
    f, log = doc["flow"], doc["searches"]
    if len(log) >= f["max_pages"]:
        return None
    used = {row["query"] for row in log}
    untried = [q for q in f["queries"] if q not in used]
    # Only drop the game qualifier after the scoped phrases have run dry.
    broad = doc["intent"]["query"] if doc["intent"]["games"] else None
    if untried and (prefer or untried[0] != broad or not log):
        return untried[0], 1
    last = {s["query"]: s for s in log}
    options = [s for s in last.values() if s["more"] and s["accepted"]]
    if options:
        best = max(options, key=lambda s: (s["strong"], s["accepted"], -s["page"]))
        return best["query"], best["page"] + 1
    if untried:
        return untried[0], 1
    return None


def _filter(row, seen, doc, query, position):
    sid, intent = row["id"], doc["intent"]
    reason = rank.matches_filters(row, intent)
    seed = doc.get("reference")
    if not reason and seed and sid == seed["id"]:
        reason = "seed"
    if not reason and sid in seen:
        reason = "repeated_id"
    if not reason and not row["preview"]:
        reason = "no_preview"
    if not reason and intent["require"]:
        text = rank.words(" ".join([row["title"], *row["tags"]]))
        if not all(rank.hits(text, group) for group in intent["require"]):
            reason = "required"
    if reason:
        return None, reason
    if seed:
        label = alternates.score(row, seed, query, position, intent["prefer"])
    else:
        label = rank.score(row, intent, [(query, position)])
    if not label or (label["strength"] == "weak" and not intent["include_weak"]):
        return None, "weak"
    # Identical previews can belong to different, equally useful versions.
    seen.add(sid)
    return label, None


def _page(doc, query, page):
    f = doc["flow"]
    rows, info = steam.search_page(query, f["sort"], page)
    rows = rows[:steam.PAGE_SIZE]
    seen = {r["id"] for r in doc["items"] + doc["reserve"]}
    dropped, accepted = [], []
    for pos, row in enumerate(rows, 1):
        item, reason = _filter(row, seen, doc, query, pos)
        if reason:
            dropped.append(dict(id=row["id"], position=pos, reason=reason))
        else:
            item["sources"][0]["page"] = page
            accepted.append(item)
    total = info.get("total")
    more = (len(rows) >= steam.PAGE_SIZE if total is None else total > page*steam.PAGE_SIZE)
    info.update(query=query, page=page, count=len(rows), more=bool(more and rows),
                accepted=len(accepted), strong=sum(TIER[r["strength"]] == 0 for r in accepted),
                rejected=dropped, reasons=dict(Counter(x["reason"] for x in dropped)))
    if f["audit"]:
        info["baseline"] = [r for r in rows if steam.eligible(r)][:10]
    doc["searches"].append(info)
    doc["reserve"].extend(accepted)
    doc["reserve"].sort(key=lambda r: (TIER[r["strength"]], -r["score"], int(r["id"])))


def _summarize(doc, marks, comparisons):
    f = doc["flow"]
    items = doc["items"]
    seed = doc.get("reference")
    groups = visual.annotate(items, marks, seed, cache=comparisons)
    proposed, used = [], set()
    for i, row in enumerate(items, 1):
        if not row.get("thumbnail"):
            continue
        if seed:
            relation, reason = alternates.evidence(row, seed)
            row.update(relation=relation, relation_note=reason)
            if relation or visual.close(row.get("reference_score")):
                proposed.append(i)
        elif row["strength"] == "match":
            group = row.get("similar_to", i)
            if group not in used:
                used.add(group)
                proposed.append(i)
    if seed:
        proposed.sort(key=lambda i: (items[i-1]["relation"] != "credit", -(items[i-1]["reference_score"] or 0)))
    f.update(proposed=proposed, shortlist=proposed[:f["want"]], groups=len(groups), pages=len(doc["searches"]))


def _done(doc):
    f = doc["flow"]
    if f["blocked"]:
        return "restricted"
    if len(f["confirmed"]) >= f["want"]:
        return "confirmed"
    if f["step"] and len(doc["items"]) > f["reviewed"]:
        return "review"
    if not f["step"] and len(f["proposed"]) >= f["want"]:
        return "candidates"
    if len(doc["items"]) >= f["limit"]:
        return "preview_limit"
    if not doc["reserve"] and not _next(doc):
        return "page_limit" if len(doc["searches"]) >= f["max_pages"] else "exhausted"
    return ""


def _prepare(doc, target, frames):
    """Retain stable numbers across steps, including missing images."""
    rows, f = doc["items"], doc["flow"]
    f["pages"] = len(doc["searches"])
    stats = Counter(received=0)
    for log in doc["searches"]:
        stats.update(log["reasons"])
        stats["received"] += log["count"]
    stats["candidates"] = len(rows) + len(doc["reserve"])
    doc["counts"] = dict(stats)
    images = [frames.get(row["id"]) for row in rows]
    name = None
    if any(images):
        name = "sheet.png"
        (target / name).write_bytes(previews.sheet(images, f["columns"]))
    loaded = sum(bool(row.get("thumbnail")) for row in rows)
    doc["previews"] = dict(loaded=loaded, failed=len(rows)-loaded, sheet=name)
    if not previews.FFMPEG:
        note = "未找到 FFmpeg，保留本地预览。除共用预览链接外，画面是否相同需看图确认。"
        if note not in doc["warnings"]:
            doc["warnings"].append(note)
    f["message"] = STOP[f["stop"]]
    return doc


def advance(doc, target, progress, *, frames=None, finish=False, force_query=False):
    """Run up to one review checkpoint or a strict page / cover budget."""
    f = doc["flow"]
    comparisons = {}
    initial = frames is None
    frames = {} if initial else frames
    seed = doc.get("reference")
    if seed and initial:
        progress("正在读取原作预览")
        previews.fetch([seed], target, cache=frames)
        if seed.get("restricted"):
            f["blocked"] = True
        if not seed.get("thumbnail"):
            doc["warnings"].append("未能取得原作预览，无法自动确认同图。")
            if not f["blocked"]:
                f["step"] = True
    marks = {sid: visual.signature(frame) for sid, frame in frames.items()}
    _summarize(doc, marks, comparisons)
    if finish:
        f["stop"] = "confirmed" if len(f["confirmed"]) >= f["want"] else "finished"
        return _prepare(doc, target, frames)
    while True:
        f["stop"] = _done(doc)
        if f["stop"]:
            break
        pending, nxt = doc["reserve"], _next(doc, prefer=force_query)
        # Do not request another page if this one still offers a full strong batch.
        enough = sum(TIER[r["strength"]] == 0 for r in pending) >= min(f["batch"], f["want"])
        if nxt and (force_query or not pending or not enough or (seed and nxt[1] == 1)):
            q, p = nxt
            progress(f'正在查第 {len(doc["searches"])+1}/{f["max_pages"]} 页　{q}　p{p}')
            try:
                _page(doc, q, p)
            except steam.Problem as exc:
                f["blocked"] = isinstance(exc, steam.Restricted)
                f["stop"] = "restricted" if f["blocked"] else "error"
                doc["warnings"].append(f"“{q}”第 {p} 页未成功，{exc}")
                doc["searches"].append(dict(query=q, page=p, error=str(exc), count=0, more=False,
                                            strong=0, accepted=0, rejected=[], reasons={}))
                if not doc["items"] and not pending:
                    raise
                break
            force_query = False
        if not pending:
            continue
        first = len(doc["items"]) + 1
        n = min(f["batch"], f["limit"] - first + 1, len(pending))
        if seed and first == 1:
            f["source_slots"] = alternates.diversify(pending, n)
        batch = pending[:n]
        del pending[:n]
        progress(f"正在核对候选预览　#{first:02}–#{first+n-1:02}")
        previews.fetch(batch, target, cache=frames)
        for item in batch:
            marks[item["id"]] = visual.signature(frames.get(item["id"]))
            if item.get("restricted"):
                f["blocked"] = True
        if seed and not f["blocked"]:
            try:
                alternates.fill_credits(doc, batch)
            except steam.Problem as exc:
                f["blocked"] = isinstance(exc, steam.Restricted)
                doc["warnings"].append(f"补查原画署名失败，{exc}")
        doc["items"].extend(batch)
        f["batches"].append(dict(first=first, last=first+n-1, pages=len(doc["searches"])))
        _summarize(doc, marks, comparisons)
    return _prepare(doc, target, frames)

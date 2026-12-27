"""Small, deterministic ranker. User-provided names are the only vocabulary."""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from urllib.parse import urlsplit

from . import steam

CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff]")
RES = re.compile(r"(\d{2,5})\s*[x×]\s*(\d{2,5})", re.I)
TYPES = ("Scene", "Video", "Web")


def words(text):
    """Fold typography, accents and punctuation, but preserve word boundaries."""
    text = unicodedata.normalize("NFKC", text).casefold()
    parts = []
    for ch in text:
        if ch.isascii() or not "LATIN" in unicodedata.name(ch, ""):
            parts.append(ch)
        else:
            parts.extend(c for c in unicodedata.normalize("NFD", ch) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[\W_]+", " ", "".join(parts)).split())


def unique(values):
    out = {}
    for value in values:
        label = steam.plain(value, 130)
        if not words(label) or len(label) > 100:
            raise steam.Problem("请输入 1 到 100 字的名字，不能全是标点。")
        out.setdefault(words(label), label)
    return list(out.values())


def spec(query, *, kind=None, game=None, aliases=(), game_aliases=(),
         prefer=(), exclude=(), types=(), resolution=None, weak=False):
    kind = kind or ("character" if game else "game")
    if game_aliases and not game:
        raise steam.Problem("--game-alias 需要同时指定 --game。")
    if game and kind != "character":
        raise steam.Problem("--game 用于指定角色所属的游戏或作品。")
    names = unique([query, *aliases])
    games = unique([game, *game_aliases]) if game else []
    if any(words(n) == words(g) for n in names for g in games):
        raise steam.Problem("角色和所属作品不能同名。直接搜游戏时只需输入游戏名。")
    if max(len(names), len(games)) > 4:
        raise steam.Problem("一次最多使用 1 个名称和 3 个别名。")
    if resolution:
        m = RES.fullmatch(resolution.strip())
        if not m:
            raise steam.Problem("分辨率示例为 3840x2160。")
        resolution = "x".join(m.groups())
    return dict(query=names[0], kind=kind, names=names, games=games, prefer=unique(prefer),
                exclude=unique(exclude), types=list(types), resolution=resolution,
                include_weak=bool(weak))


def plan(intent):
    """Keep the direct query. Pair names by position, never a Cartesian product."""
    names, games = intent["names"], intent["games"]
    if not games:
        return names[:]
    queries = [names[0]]
    for i in range(max(len(names), len(games))):
        n, g = (names[i] if i < len(names) else names[0]), (games[i] if i < len(games) else games[0])
        queries.append(f"{g} {n}" if CJK.search(g) else f"{n} {g}")
    return list(dict.fromkeys(queries))


def has(text, term):
    """Inputs are normalized. A short Latin name must not match inside a word."""
    if not term or not text:
        return False
    if CJK.search(term):
        return term.replace(" ", "") in text.replace(" ", "")
    middle = re.escape(term)
    if len(term.replace(" ", "")) >= 6:
        middle = middle.replace(r"\ ", " *")
    pattern = r"(?<![^\W_])" + middle + r"(?![^\W_])"
    if re.search(pattern, text):
        return True
    # A CJK/Latin script boundary separates names even without punctuation.
    if CJK.search(text):
        return bool(re.search(pattern, CJK.sub(" ", text)))
    return False


def hits(text, labels):
    return [v for v in labels if has(text, words(v))]


def matches_filters(item, intent):
    if not steam.eligible(item):
        return "content"
    if intent["types"] and not set(intent["types"]).intersection(item["tags"]):
        return "type"
    if intent["resolution"]:
        sizes = {"x".join(m.groups()) for t in item["tags"] for m in RES.finditer(t)}
        if intent["resolution"] not in sizes:
            return "resolution"
    if intent["exclude"] and hits(words(item["title"] + " " + " ".join(item["tags"])), intent["exclude"]):
        return "excluded"
    return None


def score(item, intent, occurrences):
    names, games = intent["names"], intent["games"]
    title, desc = words(item["title"]), words(item["description"])
    key = hits(title, names)
    scope = hits(title, games)
    # A character's name can be a word in the game's title. Count it independently.
    if key and scope:
        stripped = title
        for g in sorted(scope, key=len, reverse=True):
            stripped = stripped.replace(words(g), " ")
        key = [n for n in key if not hits(" ".join(words(g) for g in scope), [n])
               or has(stripped, words(n))]
    desc_key = hits(desc, names) if not key else []
    desc_scope = hits(desc, games) if not scope else []
    # A one-glyph CJK name inside another name is weak evidence, even within one game.
    if key and all(len(words(n)) == 1 and CJK.search(n) for n in key):
        separated = title
        for g in scope:
            separated = separated.replace(words(g), " ")
        if not any(words(n) in separated.split() for n in key):
            desc_key, key = key, []
    why = []
    value = 0.0
    if key:
        why.append("标题含 " + " / ".join(key))
        value += 54 + min(2, len(key)-1) * 8
    elif desc_key:
        why.append("弱匹配 " + " / ".join(desc_key))
        value += 17
    if scope:
        why.append("同作 " + " / ".join(scope))
        value += 28 + min(2, len(scope)-1) * 3
    elif desc_scope:
        why.append("简介提到 " + desc_scope[0])
        value += 14
    if "Game" in item["tags"] and intent["kind"] in ("game", "character"):
        value += 5
        why.append("游戏标签")
    pref = hits(words(item["title"] + " " + " ".join(item["tags"])), intent["prefer"])
    if pref:
        value += min(3, len(pref)) * 7
        why.append("偏好 " + " / ".join(pref))
    # Rank by identity first. Votes, popularity and original position only break close ties.
    if not key:
        level = "weak"
    elif games and not (scope or desc_scope):
        level = "name"
    else:
        level = "match"
    value += 12 * max(10 / (9 + pos) for _, pos in occurrences)
    value += 5 * min(2, len(occurrences)-1)
    value += min(4.0, math.log10(1 + item["subscriptions"]) * 0.8)
    value += 1 if item.get("preview") else 0
    value -= min(9, max(0, len(title) - 60) / 8)
    return dict(item, score=round(value, 2), strength=level, evidence=why,
                sources=[dict(query=q, position=p) for q, p in occurrences])


def rerank(pages, intent):
    """Return all candidates, along with disjoint rejection counters."""
    records, occurrences, stats = {}, {}, Counter()
    for query, rows in pages:
        for pos, row in enumerate(rows, 1):
            stats["received"] += 1
            sid = row["id"]
            reason = matches_filters(row, intent)
            if reason:
                stats[reason] += 1
                continue
            if sid in records:
                stats["repeated_id"] += 1
            else:
                records[sid], occurrences[sid] = row, []
            if not any(src == query for src, _ in occurrences[sid]):
                occurrences[sid].append((query, pos))
    result = []
    for sid, row in records.items():
        ranked = score(row, intent, occurrences[sid])
        if ranked["strength"] == "weak" and not intent["include_weak"]:
            stats["weak"] += 1
            continue
        result.append(ranked)
    tier = {"match": 0, "name": 1, "weak": 2}
    result.sort(key=lambda x: (tier[x["strength"]], -x["score"], int(x["id"])))
    selected, seen = [], set()
    for row in result:
        path = urlsplit(row["preview"]).path.rstrip("/")
        if path and path in seen:
            stats["repeated_preview"] += 1
            continue
        if path:
            seen.add(path)
        selected.append(row)
    stats["candidates"] = len(selected)
    return selected, dict(stats)

"""Small, language-agnostic search hints for another rendering of a known cover."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from . import rank, steam

# Remove format labels only. Never substitute a franchise, role or proper name.
FORMAT = re.compile(r"(?i)\b(?:\d{1,2}k|\d{2,3}\s*fps|\d{3,4}p|f?hd|w?uhd|hdr|wallpaper|live\s+wallpaper)\b")
BREAKS = re.compile(r"[\[\]【】()（）《》「」/\\|·:：—–~～,，]+|\s+-\s+")
SHORT = re.compile(r"[A-Z]{2,5}")


def phrases(title):
    text = FORMAT.sub(" ", rank.RES.sub(" ", title))
    primary, rest = [], []
    # A short subtitle before a colon often qualifies a longer CJK name.
    subtitles = re.findall(r"([\u3400-\u9fff]{2,10})[：:]\s*([^《》【】\[\]：:|]+)", text)
    for prefix, rest_title in subtitles:
        terms = rank.words(rest_title).split()
        if len(terms) > 1:
            primary.append(prefix + " " + " ".join(terms[:2]))
    for fragment in BREAKS.split(text):
        raw = " ".join(fragment.split())
        name = rank.words(raw)
        if not name or name.isdecimal():
            continue
        if any(name == rank.words(prefix) for prefix, _ in subtitles):
            rest.append(name)
            continue
        parts = name.split()
        if len(parts) > 1 and any(rank.CJK.search(s) for s in parts):
            # Treat space-separated translations as alternatives. A short
            # mixed token may be an integral part of the original name.
            local = [s for s in parts if rank.CJK.search(s)]
            foreign = [s for s in parts if s not in local]
            if foreign and len("".join(foreign)) > 2:
                primary.extend([" ".join(local), " ".join(foreign)])
                rest.append(name)
                continue
        if len(parts) >= 3 and SHORT.fullmatch(raw.split()[0]):
            rest.append(name)
            parts = parts[1:]
            primary.append(" ".join(parts[:2]))
        elif len(parts) >= 3 and parts[1] in {"and", "in", "with", "of", "at"}:
            primary.append(parts[0] + " " + parts[2])
        else:
            primary.append(" ".join(parts[:3]))
        rest.append(" ".join(parts))
    choices = [s[:100] for s in primary + rest if len(s) > 1]
    if not choices:
        raise steam.Problem("原作标题不足以生成检索词，请用 --query 提供角色、作品或画面名称。")
    return rank.unique(choices)[:5]


def tokens(label):
    """Preserve whole Latin words, adjacent CJK pairs and exact short titles."""
    plain = rank.words(FORMAT.sub(" ", rank.RES.sub(" ", label)))
    units, run, word = set(), "", ""
    for ch in plain + " ":
        if rank.CJK.match(ch):
            if word:
                units.add(word)
            word = ""
            run += ch
        else:
            if run:
                units.update(run[i:i+2] for i in range(len(run)-1))
                if len(run) == 1:
                    units.add(run)
            run = ""
            if ch == " ":
                if word:
                    units.add(word)
                word = ""
            else:
                word += ch
    return {w for w in units if not w.isdecimal() or len(units) == 1}


def diversify(pending, n):
    """When most titles are identical, leave room for descriptive alternate names."""
    from collections import Counter
    if n < 3 or len(pending) <= n:
        return 0
    labels = Counter(rank.words(row["title"]) for row in pending[:n])
    if labels.most_common(1)[0][1] * 2 <= n:
        return 0
    slots = (n + 1) // 3
    head = pending[:n-slots]
    rest = pending[n-slots:]
    early = sorted(rest, key=lambda r: r["sources"][0]["position"])[:slots]
    ids = {r["id"] for r in early}
    pending[:] = head + early + [r for r in rest if r["id"] not in ids]
    for row in early:
        row["evidence"].append("保留工坊靠前结果")
    return slots


def score(item, seed, query, position, prefer):
    title = rank.words(item["title"])
    terms = tokens(item["title"])
    ref, hints = tokens(seed["title"]), tokens(query)
    shared, target = terms & ref, terms & hints
    src = urlsplit(item["preview"]).path.rstrip("/")
    identical = src and src == urlsplit(seed["preview"]).path.rstrip("/")
    if not (shared or target or identical):
        return None
    matched = sorted(shared | target)
    why = ["检索词重合 " + " / ".join(matched[:5])] if matched else []
    if identical:
        why.append("共用原作预览")
    bonus = rank.hits(rank.words(item["title"] + " " + " ".join(item["tags"])), prefer)
    if bonus:
        why.append("偏好 " + " / ".join(bonus))
    value = (100 if identical else 0) + 34*len(target)/max(1, len(hints))
    value += 45*len(shared)/max(1, len(ref | terms)) + min(4, len(shared))*4
    value += 9*rank.has(title, rank.words(query)) + 120/(9+position) + 7*min(3, len(bonus))
    same_author = (seed["author_id"] == item["author_id"]
                   if seed["author_id"] and item["author_id"] else None)
    return dict(item, score=round(value, 2), strength="possible", evidence=why,
                same_author=same_author, sources=[dict(query=query, position=position)])

# Public attribution only. These expressions yield labels, never network targets.
CREDITS = (
    ("Pixiv", re.compile(r"(?i)(?:\bpixiv\s*(?:artwork\s*)?id\s*[:：#]\s*|"
                         r"(?<![\w.-])(?:www\.)?pixiv\.net/(?:[a-z]{2}/)?artworks/)([1-9][0-9]{4,13})\b")),
    ("ArtStation", re.compile(r"(?i)(?<![\w.-])(?:www\.)?artstation\.com/artwork/([A-Za-z0-9]{4,18})\b")),
)
VERSION_WORD = re.compile(r"(?i)\b(?:edition|version|variant|ver\.?|alternative)\b|版本|改版|重制|重製|差分|修订|修訂|修正|別版|改编|改編")


def artwork(row):
    """Only accept one unambiguous, explicit artwork credit per description."""
    matches = {(site, code) for site, pattern in CREDITS for code in pattern.findall(row["description"])}
    return next(iter(matches)) if len(matches) == 1 else None


def fill_credits(doc, batch):
    """At most one extra public detail request per run, only for likely cut-off credits."""
    seed = doc["reference"]
    f = doc["flow"]
    if f.get("credit_lookup") or not artwork(seed):
        return
    pending = {r["id"]: r for r in batch if len(r["description"]) >= 240 and not artwork(r)
               and re.search(r"(?i)\b(?:pixiv|artstation)\b", r["description"])}
    if not pending:
        return
    f["credit_lookup"] = list(pending)
    for row in steam.details(list(pending)):
        if row["id"] in pending and steam.eligible(row) and artwork(row):
            pending[row["id"]]["description"] = row["description"]


def evidence(row, seed):
    """Differentiate declared artwork provenance, near covers and weaker edition clues."""
    source = artwork(seed)
    if source and artwork(row) == source:
        return "credit", f"两份简介均注明 {source[0]} 作品号 {source[1]}"
    if row.get("same_author") and (row.get("reference_score") or 0) >= 30:
        a, b = tokens(seed["title"]), tokens(row["title"])
        if (len(a & b) >= 3 and len(a & b) / len(a | b) >= .70
                and VERSION_WORD.search(row["title"] + " " + row["description"])):
            return "edition", "同一作者、标题高度重合，且简介或标题提到版本差异"
    return "", ""

"""Public Workshop pages plus the read-only published-file detail method.

No session, browser profile, private Steam endpoints or Web API keys are used.
"""
from __future__ import annotations

import json
import re
import ssl
import time
from html.parser import HTMLParser
from http.client import HTTPException, IncompleteRead, RemoteDisconnected
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

APP = 431960
COMMUNITY = "https://steamcommunity.com"
DETAILS = "https://api.steampowered.com/ISteamRemoteStorage/GetPublishedFileDetails/v1/"
MEDIA = frozenset({"images.steamusercontent.com", "steamuserimages-a.akamaihd.net",
                   "steamuserimages-a.akamai.steamstatic.com"})
SORT = {"relevance": ("textsearch", 7), "year": ("trend", 365),
        "popular": ("totaluniquesubscribers", 7), "new": ("mostrecent", 7),
        "updated": ("lastupdated", 7), "rated": ("toprated", 7)}
BLOCKED = ("Application", "Asset", "Questionable", "Mature", "Unspecified")
ID = re.compile(r"[1-9][0-9]{4,19}\Z")
CLEAN = re.compile(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
PAGE_SIZE = 30


class Problem(Exception):
    """Recoverable service, input or rendering failure."""


class Busy(Problem):
    """A busy Workshop search. Search retries this condition once."""


class Interrupted(Problem):
    """A transient transfer interruption, distinct from an HTTP refusal."""


class Restricted(Problem):
    """An access challenge or a rate limit. Do not try other queries."""


def plain(value, limit=256):
    return " ".join(CLEAN.sub(" ", str(value or "")).split())[:limit]


def number(value, default=0):
    try:
        return int(value)
    except (ValueError, TypeError, OverflowError):
        return default


def item_id(value):
    value = str(value).strip()
    if ID.fullmatch(value):
        return value
    try:
        url = urlsplit(value)
        if url.scheme in ("https", "http") and url.netloc.lower() == "steamcommunity.com" and (
            url.path.rstrip("/") in ("/sharedfiles/filedetails", "/workshop/filedetails")
        ):
            ids = parse_qs(url.query).get("id", [])
            if len(ids) == 1 and ID.fullmatch(ids[0]):
                return ids[0]
    except ValueError:
        pass
    raise Problem("请传入数字工坊 ID 或 Steam 创意工坊作品链接。")


def item_link(sid):
    if not ID.fullmatch(str(sid)):
        raise Problem("无效的工坊 ID。")
    return f"{COMMUNITY}/sharedfiles/filedetails/?id={sid}"


def media_url(value):
    """Only allow HTTPS preview files on explicit Steam CDN hosts."""
    if not isinstance(value, str) or len(value) > 2048 or CLEAN.search(value):
        return ""
    try:
        u = urlsplit(value)
        if (u.scheme == "https" and u.netloc.lower() in MEDIA
                and re.fullmatch(r"/ugc/[A-Za-z0-9_./-]+", u.path)
                and ".." not in u.path and not u.fragment):
            return value
    except ValueError:
        pass
    return ""


class SameServiceRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        src = urlsplit(req.full_url).netloc.lower()
        dest = urlsplit(newurl)
        same = dest.scheme == "https" and dest.netloc.lower() == src
        if src in MEDIA:
            same = bool(media_url(newurl))
        if not same or dest.path.startswith(("/login", "/openid")):
            raise Restricted("Steam 要求登录或跳转到了非预期地址，已停止。")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def request(url, *, data=None, timeout=16, limit=12_000_000, image=False):
    host = urlsplit(url).netloc.lower()
    if image:
        if not media_url(url):
            raise Problem("预览地址不受支持。")
    elif not (url.startswith(COMMUNITY + "/") or url == DETAILS):
        raise Problem("仅支持 Steam 创意工坊的公开请求。")
    headers = {"User-Agent": "WallpaperScout/0.3 (user-requested Workshop search)",
               "Accept-Encoding": "identity"}
    if data is not None:
        if url != DETAILS:
            raise Problem("不支持该请求。")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    try:
        with build_opener(SameServiceRedirect()).open(
                Request(url, data=data, headers=headers), timeout=timeout) as r:
            if r.status != 200:
                raise Problem(f"{host} HTTP {r.status}")
            if image and not r.headers.get_content_type().startswith("image/"):
                raise Problem("预览地址未返回图片。")
            if number(r.headers.get("Content-Length")) > limit:
                raise Problem("响应超出大小限制。")
            raw = r.read(limit + 1)
            if len(raw) > limit:
                raise Problem("响应超出大小限制。")
            return raw
    except HTTPError as exc:
        if exc.code in (401, 403, 429):
            raise Restricted(f"{host} HTTP {exc.code}，访问受限，已停止此请求。") from exc
        raise Problem(f"{host} HTTP {exc.code}") from exc
    except (URLError, OSError, ValueError, HTTPException) as exc:
        reason = getattr(exc, "reason", exc) if isinstance(exc, URLError) else exc
        if isinstance(reason, (TimeoutError, ssl.SSLEOFError, ConnectionResetError,
                               IncompleteRead, RemoteDisconnected)):
            raise Interrupted(f"{host} 连接中断或超时。") from exc
        raise Problem(f"{host} 连接失败：{plain(reason, 180)}") from exc


def browse_url(query, sort="relevance", page=1):
    order, days = SORT[sort]
    fields = {"appid": APP, "section": "readytouseitems", "browsesort": order,
              "searchtext": query, "p": page, "numperpage": PAGE_SIZE, "days": days,
              "l": "english", "excludedtags[]": BLOCKED}
    return COMMUNITY + "/workshop/browse/?" + urlencode(fields, doseq=True, quote_via=quote)


def normalize(entry):
    """Turn either of Steam's row shapes into a small, untrusted record."""
    if not isinstance(entry, dict):
        return None
    sid = str(entry.get("publishedfileid", ""))
    consumer = entry.get("consumer_appid", entry.get("consumer_app_id"))
    if (not ID.fullmatch(sid) or number(consumer) != APP or number(entry.get("result", 1)) != 1
            or number(entry.get("file_type")) == 2 or number(entry.get("creator_app_id")) == 766):
        return None
    title = plain(entry.get("title"), 240)
    if not title:
        return None
    tags = []
    raw_tags = entry.get("tags") or []
    for tag in (raw_tags[:100] if isinstance(raw_tags, list) else []):
        tag = plain(tag.get("tag") if isinstance(tag, dict) else tag, 100)
        if tag and tag not in tags:
            tags.append(tag)
    creator = str(entry.get("creator", ""))
    return dict(id=sid, url=item_link(sid), title=title, tags=tags,
                description=plain(entry.get("short_description") or entry.get("description"), 450),
                preview=media_url(entry.get("preview_url")),
                author_id=creator if ID.fullmatch(creator) else "",
                subscriptions=max(0, number(entry.get("subscriptions"))),
                updated=number(entry.get("time_updated")))


def eligible(item):
    tags = set(item["tags"])
    return ("Everyone" in tags and "Wallpaper" in tags
            and bool(tags.intersection({"Scene", "Video", "Web"}))
            and not tags.intersection({*BLOCKED, "Preset"}))


class WorkshopHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.payload = None
        self.legacy = None
        self.ids = {}
        self.capture = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script":
            self.capture = a.get("id") == "valve-ssr-data"
        candidate = a.get("data-publishedfileid")
        if candidate and ID.fullmatch(candidate):
            self.ids[candidate] = None
        if tag == "a" and a.get("href") and "filedetails" in a["href"]:
            try:
                self.ids[item_id(urljoin(COMMUNITY, a["href"]))] = None
            except (Problem, ValueError):
                pass

    def handle_endtag(self, tag):
        if tag == "script":
            self.capture = False

    def handle_data(self, content):
        if self.capture:
            self.payload = content
        elif "window.SSR.renderContext" in content:
            self.legacy = content

    def browse_result(self):
        try:
            if self.payload:
                context = json.loads(self.payload)["renderContext"]
            elif self.legacy:
                match = re.search(r"window\.SSR\.renderContext\s*=\s*JSON\.parse\(\s*", self.legacy)
                if not match:
                    return None
                literal, _ = json.JSONDecoder().raw_decode(self.legacy, match.end())
                context = json.loads(literal)
            else:
                return None
            info = context["queryData"]
            queries = json.loads(info) if isinstance(info, str) else info
            for q in queries["queries"]:
                if (q.get("queryKey") or [None])[0] == "workshop_browse":
                    return q["state"]["data"]
        except (ValueError, TypeError, AttributeError, KeyError, IndexError, RecursionError):
            return None
        return None


def details(ids):
    ids = list(dict.fromkeys(item_id(x) for x in ids))
    if not ids:
        return []
    if len(ids) > 100:
        raise Problem("单次最多查询 100 个工坊 ID。")
    form = {"itemcount": len(ids)}
    form.update({f"publishedfileids[{i}]": sid for i, sid in enumerate(ids)})
    raw = request(DETAILS, data=urlencode(form).encode("ascii"))
    try:
        rows = json.loads(raw)["response"]["publishedfiledetails"]
        if not isinstance(rows, list):
            raise TypeError
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        raise Problem("Steam 作品详情格式已变，未取得有效条目。") from exc
    lookup = {row["id"]: row for e in rows if (row := normalize(e))}
    return [lookup[i] for i in ids if i in lookup]


def parse_page(raw):
    doc = WorkshopHTML()
    try:
        doc.feed(raw.decode("utf-8"))
        doc.close()
    except (ValueError, AssertionError, RecursionError) as exc:
        raise Problem("Steam 搜索页面未能解析。") from exc
    result = doc.browse_result()
    if isinstance(result, dict) and "eresult" in result:
        status = number(result.get("eresult"))
        if status == 10:
            raise Busy("Steam 工坊繁忙，稍后重试。")
        if status == 15:
            raise Restricted("Steam 拒绝访问此搜索，已停止请求。")
        if status != 1:
            raise Problem(f"Steam 搜索拒绝了请求（eresult={status}）。")
        if isinstance(result.get("results"), list):
            entries = result["results"]
            if not entries and number(result.get("total_count")) == 0:
                return [], "page", 0
            rows = [row for e in entries if (row := normalize(e))]
            if rows or (not entries and number(result.get("current_page")) > 1):
                return rows, "page", number(result.get("total_count"), len(rows))
    if doc.ids:
        fallback = details(list(doc.ids)[:PAGE_SIZE])
        if fallback:
            return fallback, "links+details", None
    raise Restricted("公开页没有可识别的数据或作品链接，可能需要登录或页面结构已变。已停止请求。")


def search_page(query, sort="relevance", page=1):
    link = browse_url(query, sort, page)
    start = time.monotonic()
    for attempt in range(2):
        try:
            items, mode, total = parse_page(request(link))
            break
        except Busy:
            if attempt:
                raise
            time.sleep(1)
    return items, dict(query=query, url=link, page=page, sort=sort, source=mode, attempts=attempt+1,
                       count=len(items), total=total, seconds=round(time.monotonic()-start, 3))


def author_items(seed):
    creator = seed["author_id"]
    if not ID.fullmatch(creator):
        raise Problem("未取得公开作者 ID。")
    link = f"{COMMUNITY}/profiles/{creator}/myworkshopfiles/?appid={APP}&p=1&numperpage=30&l=english"
    doc = WorkshopHTML()
    doc.feed(request(link).decode("utf-8", errors="replace"))
    rows = details(list(doc.ids)[:PAGE_SIZE])
    if not rows:
        raise Problem("作者页没有可读取的公开作品。")
    return [i for i in rows if i["author_id"] == creator and i["id"] != seed["id"]], link

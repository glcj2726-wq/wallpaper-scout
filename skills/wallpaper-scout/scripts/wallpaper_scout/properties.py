"""Offline inspection of one installed wallpaper. No scripts, packages or settings writes."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from . import steam

DEFAULT = Path.home() / "Library" / "Application Support" / "WallpaperMachine"
EFFECTS = (
    (r"\bx[\s_-]*ray\b|透视|透視", "透视"),
    (r"parallax|视差|視差", "视差"),
    (r"cursor|mouse|鼠标|滑鼠", "鼠标"),
    (r"clock|time\s*(?:box|display)|时钟|時鐘|时间", "时钟"),
    (r"music|audio|sound|音乐|音频|音樂|音訊", "音频"),
    (r"theme|color|colour|主题|配色|顏色", "配色"),
    (r"text|quote|文字|文本|文案", "文字"),
)
CONDITION = re.compile(r"""([\w.-]+)\.value\s*(==|!=)\s*["']?([\w.-]+)["']?""")
TYPES = {"bool", "combo", "slider", "color"}
MAX_CONFIG = 2_000_000


def _read(root, *parts):
    path = root
    for part in parts:
        path = path / part
        if path.is_symlink():
            raise steam.Problem("不跟随配置目录或文件中的符号链接。")
    if not path.exists():
        return None
    if not path.is_file() or path.stat().st_size > MAX_CONFIG:
        raise steam.Problem("单个壁纸的配置文件不可读或过大。")
    try:
        obj = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(obj, dict):
            raise ValueError
        return obj
    except (ValueError, RecursionError, TypeError) as exc:
        raise steam.Problem("无法读取本地壁纸的 JSON 配置。") from exc


def _value(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (float, int)) and abs(v) <= 1e30 and math.isfinite(v):
        return v
    if isinstance(v, str) and len(v) <= 90 and not any(s in v for s in ("/", "://", "\\")):
        return steam.plain(v, 90)
    return None


def _label(value):
    text = steam.plain(value, 120)
    return steam.plain(re.sub(r"<[^>]*>", "", text), 90)


def _normal(v):
    return str(v).casefold()


def _decode(v, kind):
    if isinstance(v, dict):
        v = v.get("value")
    if kind == "bool":
        return {"true": True, "false": False, "0": False, "1": True}.get(_normal(v))
    return _value(v)


def _visible(condition, states):
    """Recognise only simple equality tests and conjunctions, never run JS."""
    results = []
    for part in condition.split("&&"):
        match = CONDITION.fullmatch(part.strip())
        if not match or states.get(match[1]) is None:
            return None
        value = states[match[1]]
        target = match[3]
        if isinstance(value, bool):
            target = _decode(target, "bool")
            if target is None:
                return None
        equal = _normal(value) == _normal(target)
        results.append(equal if match[2] == "==" else not equal)
    return all(results)


def inspect(value, library=None):
    sid = steam.item_id(value)
    root = Path(library).expanduser() if library else DEFAULT
    if root.is_symlink():
        raise steam.Problem("请指定真实的壁纸库路径。")
    result = dict(id=sid, url=steam.item_link(sid), installed=False, properties=[],
                  warnings=[], source="local", read_only=True)
    # The Mac app root includes overrides. A custom folder can instead be a
    # Wallpaper Engine workshop/content/431960 directory of individual projects.
    project = _read(root, "Library", sid, "project.json")
    mac = project is not None
    if library and not mac:
        project = _read(root, sid, "project.json")
    if project is None:
        result["warnings"].append("指定目录没有该 ID 的项目文件，互动效果未知。")
        return result
    if str(project.get("workshopid", sid)) != sid:
        raise steam.Problem("项目文件与给定工坊 ID 不一致。")
    result.update(installed=True, title=_label(project.get("title")), kind=_label(project.get("type")))
    group = project.get("general") or {}
    props = group.get("properties") if isinstance(group, dict) else None
    if not isinstance(props, dict):
        result["warnings"].append("没有可读属性，不能据此判断是否有鼠标特效。")
        return result
    config = _read(root, "wallpapers", sid + ".json") if mac else None
    if config and str(config.get("workshop_id", sid)) != sid:
        raise steam.Problem("覆盖设置与给定工坊 ID 不一致。")
    changes = (config or {}).get("property_overrides", {})
    if not isinstance(changes, dict):
        raise steam.Problem("无法识别此版本的属性覆盖设置。")
    result["overrides_available"] = config is not None
    if config is None:
        result["warnings"].append("此目录仅提供作者默认值，未读取播放器的当前设置。")
    states = {}
    for name, p in props.items():
        if not isinstance(p, dict) or not isinstance(p.get("type"), str) or p["type"] not in TYPES:
            continue
        kind = p["type"]
        default = _decode(p.get("value"), kind)
        current = _decode(changes.get(name, default), kind)
        states[name] = current
    for name in sorted(states, key=lambda n: steam.number(props[n].get("order"), 100000)):
        p = props[name]
        kind = p["type"]
        text = _label(p.get("text") or name)
        feature = next((label for regex, label in EFFECTS
                        if re.search(regex, text + " " + name, re.I)), "")
        if kind in ("slider", "color") and not feature:
            continue
        d = dict(key=steam.plain(name, 100), label=text, kind=kind, feature=feature,
                 default=_decode(p.get("value"), kind), value=states[name],
                 source="override" if name in changes else "default")
        if kind == "combo" and isinstance(p.get("options"), list):
            d["options"] = [dict(label=_label(o.get("label")), value=_value(o.get("value")))
                            for o in p["options"][:50] if isinstance(o, dict)]
            d["choice"] = next((o["label"] for o in d["options"]
                                if _normal(o["value"]) == _normal(d["value"])), None)
        condition = steam.plain(p.get("condition"), 161)
        d["visible"] = True
        if condition:
            d.update(condition=condition, visible=_visible(condition, states) if len(condition) <= 160 else None)
        result["properties"].append(d)
        if len(result["properties"]) >= 150:
            result["warnings"].append("仅展示前 150 项属性。")
            break
    if not result["properties"]:
        result["warnings"].append("未发现可展示的开关或选项。")
    return result


def setting(row, key="value"):
    value = row.get(key)
    if value is not None:
        value = next((o.get("label") for o in row.get("options", [])
                      if o.get("label") and _normal(o.get("value")) == _normal(value)), value)
    return ("未知" if value is None else "开" if value is True else "关" if value is False else str(value))


def label(row):
    shown = setting(row)
    source = "覆盖，作者默认" + setting(row, "default") if row.get("source") == "override" else "默认"
    if row.get("visible") is False:
        source += "，当前隐藏"
    elif row.get("visible") is None:
        source += "，条件未判明"
    return f'{row["label"]}　{shown}（{source}）'

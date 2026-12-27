"""Local, responsive gallery. Only local preview images and canonical Steam links."""
from html import escape
import re
from string import Template

from . import flow, properties, rank, steam, visual

TEMPLATE = Template("""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' file: data:; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<title>$title · Wallpaper Scout</title>
<style>
*{box-sizing:border-box} [hidden]{display:none!important}
:root{color-scheme:dark;--ink:#f1f3f8;--soft:#a8b2c2;--line:#2d3744;--mint:#94f7cf;--card:#161d27}
body{margin:0;background:#0e131b;color:var(--ink);font:14px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
main{max-width:1460px;margin:auto;padding:32px clamp(16px,4vw,62px)}
header,nav,footer,.edge{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
nav{padding-bottom:22px;border-bottom:1px solid var(--line);margin-bottom:32px;justify-content:space-between}
.brand{font-weight:800;letter-spacing:2px;font-size:14px}.brand i{font-style:normal;color:var(--mint);font-size:19px}
.sub,footer{color:var(--soft);font-size:13px}header{justify-content:space-between;margin:16px 0 25px}
h1{font-size:clamp(28px,3.2vw,42px);line-height:1.3;margin:0 0 9px;letter-spacing:-.6px;overflow-wrap:anywhere}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,280px),1fr));gap:22px 16px}
.grid:has(article:nth-child(2):last-child){max-width:980px}
.panel,details.log{border:1px solid var(--line);border-radius:13px;background:var(--card);margin-bottom:16px;padding:16px 18px;overflow-wrap:anywhere}
.panel{display:grid;grid-template-columns:minmax(220px,27%) 1fr;gap:22px;align-items:start}
.panel img{width:100%;border-radius:8px;display:block;margin-bottom:8px}
.panel strong,.mint,summary{color:var(--mint)}.panel p,.log p{margin:6px 0}.panel details{margin-top:8px}
.panel>div{min-width:0}summary{cursor:pointer}table{border-collapse:collapse;font-size:13px;text-align:left;width:100%;table-layout:fixed}
th,td{padding:6px 5px;vertical-align:top;border-bottom:1px solid var(--line)}th{color:var(--soft);font-weight:400}
.bar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:12px 0 20px}
.bar .sub{margin-left:auto}.chip{border-radius:5px;padding:2px 7px;color:#f5dcb1;background:#423424;line-height:1.55;font-size:12px}
.good{background:#15392f;color:var(--mint)}
.spec{flex-wrap:wrap;overflow-wrap:anywhere}article[data-state=confirmed]{border-color:#327860}
.log p{font-size:13px;color:var(--soft)}
.log summary{font-weight:500}.note{margin:-7px 0 12px;font-size:13px;overflow-wrap:anywhere}
@media(max-width:720px){.panel{grid-template-columns:1fr;gap:12px}.panel img{max-width:320px}.panel,details.log{padding:12px}.bar .sub{margin:0}th,td{padding:6px 3px}header>div{min-width:0}}
article{display:flex;flex-direction:column;background:var(--card);border:1px solid var(--line);border-radius:13px;overflow:hidden;max-width:480px;min-width:0}
article:hover{border-color:#627a84}article.picked{border-color:var(--mint)}
.cover{aspect-ratio:16/9;position:relative;display:grid;place-items:center;background:#090c11;color:var(--soft)}
.cover img{width:100%;height:100%;position:absolute;inset:0;object-fit:contain}
.no{position:absolute;top:10px;left:10px;background:#0a101aed;border-radius:5px;padding:2px 8px;color:var(--mint);font:bold 13px/1.6 ui-monospace,monospace}
.pad{padding:13px 15px 14px;display:flex;flex:1;flex-direction:column}
a{text-decoration:none;color:inherit}a:hover{color:var(--mint)}h2{font-size:16px;font-weight:600;line-height:1.45;margin:7px 0;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;overflow-wrap:anywhere}
.spec{display:flex;gap:9px;align-items:center;font-size:12px;letter-spacing:.35px;color:#c7d3df}
.spec strong{color:var(--mint)}.reason{margin:0 0 14px;color:var(--soft);font-size:12px;overflow-wrap:anywhere}
.edge{justify-content:space-between;margin-top:auto;padding-top:10px;border-top:1px solid var(--line)}
button,select{border:1px solid #394656;border-radius:8px;background:#1a2430;color:var(--ink);padding:7px 11px;font:inherit;font-size:13px;cursor:pointer}
button:hover,select:hover,button[aria-pressed=true]{background:#203d39;color:var(--mint);border-color:#497469}
.edge button{background:none;border:0;color:var(--soft);padding:3px}
.edge .save{font-size:20px;line-height:1}.save[aria-pressed=true]{color:var(--mint)}
.id{font:13px ui-monospace,monospace!important;letter-spacing:.2px}.edge a{color:var(--mint);font-size:13px}
.tools{display:flex;flex-wrap:wrap;gap:8px}footer{margin:30px 0 12px;border-top:1px solid var(--line);padding-top:20px;justify-content:space-between}
.warn{color:#fdca8d;margin:12px 0;overflow-wrap:anywhere}#message{position:fixed;bottom:25px;left:50%;transform:translateX(-50%);background:var(--mint);color:#081916;font-weight:600;border-radius:22px;padding:9px 18px;box-shadow:0 4px 15px #0005}
@media(max-width:600px){main{padding-top:16px}nav{margin-bottom:24px;padding-bottom:14px}.grid{gap:16px}header{gap:14px}.sub{font-size:12px}article{max-width:none}}
</style></head>
<body><main>
<nav><span class="brand"><i>◩</i> WALLPAPER SCOUT</span><span class="sub">Wallpaper Engine　/　公开工坊　·　$day</span></nav>
<header><div><h1>$title</h1><div class="sub">$summary</div></div>
<div class="tools"><select aria-label="壁纸类型" id="type"><option value="">全部类型</option>
<option>Scene</option><option>Video</option><option>Web</option></select>
<button aria-pressed="false" id="only">已选 0</button><button id="copy">复制已选 ID</button></div></header>
$reference$log$warnings$toolbar<section class="grid">$cards</section>
<p hidden id="empty">没有符合当前条件的作品。</p>
<footer><span>点击编号旁的画面查看 Steam 原作。星标只在本次页面打开期间保留。</span>$sheet</footer>
<div role="status" id="message" hidden></div></main><script>
const el=id=>document.getElementById(id),cards=[...document.querySelectorAll('article')],chosen=new Set();
let only=false,timer,fold=el('fold')?.getAttribute('aria-pressed')==='true';
function update(){
 el('only').textContent='已选 '+chosen.size;
 el('only').setAttribute('aria-pressed',String(only));
 const view=el('view')?.value||'',groups=new Set();
 if(el('fold')){
  el('fold').setAttribute('aria-pressed',String(fold));
  el('fold').textContent=fold?'展开同图版本':'每组只看一张';
 }
 cards.forEach(c=>{
  const hit=view==='near'?c.dataset.near==='yes':view==='short'?c.dataset.short==='yes':
            view==='credit'?c.dataset.credit==='yes':!view||c.dataset.state===view;
  c.hidden=!!((el('type').value&&c.dataset.kind!==el('type').value)||(!only&&!hit)
              ||(only&&!chosen.has(c.dataset.id))||(!only&&fold&&groups.has(c.dataset.group)));
  if(!c.hidden)groups.add(c.dataset.group);
 });
 if(el('tally'))el('tally').textContent='显示 '+cards.filter(c=>!c.hidden).length+' / '+cards.length;
 el('empty').hidden=cards.some(c=>!c.hidden);
}
function toast(t){let box=el('message');box.hidden=false;box.textContent=t;clearTimeout(timer);timer=setTimeout(()=>box.hidden=true,1800)}
async function copy(t,numbers=false){
 if(!t)return toast('请先点卡片右下角的星标');
 try{await navigator.clipboard.writeText(t);toast(numbers?'复核编号已复制':'工坊 ID 已复制')}catch(e){window.prompt(numbers?'请复制复核编号':'请复制工坊 ID',t)}
}
cards.forEach(c=>{
 const id=c.dataset.id,b=c.querySelector('.save');
 c.querySelector('.id').onclick=()=>copy(id);
 b.onclick=()=>{if(chosen.has(id))chosen.delete(id);else chosen.add(id);
 const yes=chosen.has(id);b.textContent=yes?'★':'☆';b.setAttribute('aria-pressed',String(yes));c.classList.toggle('picked',yes);update()};
});
el('type').onchange=update;
el('only').onclick=()=>{only=!only;update()};
if(el('fold'))el('fold').onclick=()=>{fold=!fold;only=false;update()};
if(el('view'))el('view').onchange=()=>{only=false;update()};
if(el('numbers'))el('numbers').onclick=()=>copy(cards.filter(c=>chosen.has(c.dataset.id)).map(c=>c.dataset.num).join(','),true);
el('copy').onclick=()=>copy([...chosen].join('\\n'));update();
</script></body></html>""")


def card(item, i, selected=False):
    sid = item["id"]
    url = steam.item_link(sid)
    title = escape(item["title"])
    path = item.get("thumbnail", "")
    image = "预览不可用"
    if re.fullmatch(r"thumbs/[0-9]+\.(?:png|jpg|webp|gif)", path):
        image = f'<img src="{path}" alt="{title}" loading="lazy">'
    kind = next((t for t in rank.TYPES if t in item["tags"]), "")
    size = next((t for t in item["tags"] if rank.RES.search(t)), "未标分辨率")
    labels = {"name": "仅匹配角色名", "weak": "待核实", "match": "标题匹配", "possible": "线索"}
    reason = labels.get(item.get("strength"), "公开作品")
    if item.get("evidence"):
        reason += " · " + " · ".join(item["evidence"][:3])
    if item.get("similar_to"):
        reason = f'与 #{item["similar_to"]:02} 画面相近 · ' + reason
    more = ""
    if item.get("frame_sheet") == f"thumbs/{sid}-frames.png":
        more = (f' <a style="color:var(--mint)" href="thumbs/{sid}-frames.png" '
                f'target="_blank" rel="noopener">查看 {int(item["frame_count"])} 帧 ↗</a>')
    attr = f'href="{url}" target="_blank" rel="noopener noreferrer"'
    states = {"confirmed": "已确认", "uncertain": "待定", "rejected": "未选", "pending": ""}
    state = item.get("review", "pending")
    badge = states.get(state, "")
    near = visual.close(item.get("reference_score"))
    credit = item.get("relation") == "credit"
    if item.get("relation_note"):
        reason = item["relation_note"] + " · " + reason
    if not badge and credit:
        badge = "同原画编号"
    if not badge and item.get("relation") == "edition":
        badge = "疑似改版"
    if not badge and near:
        badge = "与原作相近"
    if item.get("same_author") is True:
        reason = "原作者 · " + reason
    if "No Animation" in item["tags"]:
        reason = "作者标注无动画 · " + reason
    if item.get("preview_error"):
        reason = "预览未载入 · " + reason
    chip = ("<span class=\"chip" + (" good" if state == "confirmed" else "") + "\">" + badge + "</span>") if badge else ""
    note = f'<p class="note">{escape(item["note"])}</p>' if item.get("note") else ""
    return f"""<article data-id="{sid}" data-kind="{kind}" data-num="{i}" data-group="{int(item.get('similar_to', i))}"
        data-state="{escape(state)}" data-near="{'yes' if near else 'no'}"
        data-short="{'yes' if selected else 'no'}" data-credit="{'yes' if credit else 'no'}">
    <a class="cover" {attr}>{image}<span class="no">{i:02}</span></a>
    <div class="pad"><div class="spec"><strong>{kind}</strong><span>{escape(size)}</span>{chip}</div>
    <h2 title="{title}"><a {attr}>{title}</a></h2><p class="reason">{escape(reason)}{more}</p>{note}
    <div class="edge"><button title="复制工坊 ID" class="id">{sid} ⧉</button>
    <a {attr}>Steam ↗</a><button class="save" aria-pressed="false" aria-label="选中第 {i} 张">☆</button></div></div>
    </article>"""


def reference(doc):
    seed = doc.get("reference")
    if not seed:
        return ""
    sid = seed["id"]
    url = steam.item_link(sid)
    path = seed.get("thumbnail", "")
    img = ""
    if re.fullmatch(r"thumbs/[0-9]+\.(?:png|jpg|webp|gif)", path):
        img = f'<img src="{path}" alt="原作预览">'
    local = doc.get("local", {})
    heading = "原作设置未读取" if not local else "没有找到已安装的原作"
    body = ""
    if local.get("installed"):
        heading = "原作的本地属性 · 只读"
        rows, active = [], local.get("overrides_available")
        for p in local.get("properties", []):
            name = escape(p["label"])
            state = " · 条件隐藏" if p.get("visible") is False else " · 条件未知" if p.get("visible") is None else ""
            d, v = escape(properties.setting(p, "default")), escape(properties.setting(p))
            if p.get("source") == "override":
                v = '<strong>' + v + '</strong>'
            rows.append(f'<tr><td>{name}{state}</td><td>{d}</td><td>{v if active else "未知"}</td></tr>')
        if rows:
            controls = [p for p in local["properties"] if p.get("source") == "override"
                        or (p.get("kind") == "combo" and p.get("visible") is True)]
            body = "".join(f"<p>{escape(properties.label(p))}</p>" for p in controls[:4])
            body += (f"<details><summary>对比全部 {len(rows)} 项属性</summary><table><thead>"
                     "<tr><th>属性</th><th>作者默认</th><th>本机记录</th></tr></thead>"
                     "<tbody>" + "".join(rows) + "</tbody></table></details>")
        body += "".join(f'<p class="sub">{escape(t)}</p>' for t in local.get("warnings", []))
    return (f'<section class="panel"><a href="{url}" rel="noopener noreferrer" target="_blank">{img}'
            f'<span class="mint">原作　{sid} ↗</span></a><div><strong>{heading}</strong>{body}'
            '<p class="sub">原作不计入候选。本机属性只对应这个 ID，其他版本的鼠标效果和实际播放表现仍需验证。</p></div></section>')


def timeline(doc):
    f = doc.get("flow")
    if not f:
        return ""
    lines = []
    for row in doc["searches"]:
        reason = "、".join(f'{flow.REASONS[k]} {v}' for k,v in row["reasons"].items())
        term = f'{row["query"]} · 第 {row["page"]} 页'
        verdict = "查询失败" if "error" in row else f'收到 {row["count"]}，进入候选 {row["accepted"]}'
        lines.append(f'<p>{escape(term)}　{verdict}' + ("　/" + "　" + escape(reason) if reason else "") + "</p>")
    message = escape(f["message"])
    title = (f'{message}　·　搜索 {f["pages"]}/{f["max_pages"]} 页　·　'
             f'已确认 {len(f["confirmed"])} / 目标 {f["want"]} 张')
    checks = "".join(f'<p class="mint">看图要求　{escape(check)}</p>' for check in f["check"])
    if f.get("credit_lookup"):
        lines.append(f'<p>另外核对了 {len(f["credit_lookup"])} 份公开简介中的原画署名。</p>')
    return (checks + f'<details class="log"><summary>{title}</summary>' + "".join(lines)
            + f'<p>浏览了 {len(doc["items"])} 张候选，另有 {len(doc["reserve"])} 条未展开。'
              '相近提示来自预览图，所有工坊 ID 均可展开查看。</p></details>')


def controls(doc):
    f = doc.get("flow")
    duplicate = any(r.get("similar_to") for r in doc["items"])
    if not f and not duplicate:
        return ""
    bar = []
    if f:
        confirmed = len(f["confirmed"])
        picked = f.get("shortlist", f["proposed"][:f["want"]])
        view = ("confirmed" if confirmed and f["stop"] != "review" else
                "pending" if f["reviewed"] and f["stop"] == "review" else
                "short" if not f["step"] and picked and f["mode"] in ("exact", "variants") else "")
        choices = [("", "全部候选")]
        if not f["reviewed"] and picked:
            choices.append(("short", f"机器建议 {len(picked)} 张 · 未复核"))
        if f["mode"] == "variants":
            choices.append(("near", "预览相近"))
            if any(r.get("relation") == "credit" for r in doc["items"]):
                choices.append(("credit", "同原画编号"))
        if f["reviewed"]:
            choices += [("confirmed", f"已确认 {confirmed}"), ("uncertain", f'待定 {len(f["uncertain"])}'),
                        ("rejected", "未选")]
            if f["reviewed"] < len(doc["items"]):
                choices.append(("pending", "本轮新增"))
        opts = "".join(f'<option value="{key}"{" selected" if view == key else ""}>{name}</option>'
                       for key, name in choices)
        bar.append(f'<select id="view" aria-label="复核结果">{opts}</select>')
        bar.append('<button id="numbers" title="星标选中后，复制可用于 review 的编号">复制复核编号</button>')
    if duplicate:
        folded = "true" if f and f["mode"] == "explore" and not f["step"] else "false"
        bar.append(f'<button aria-pressed="{folded}" id="fold">每组只看一张</button>')
    return '<div class="bar">' + "".join(bar) + '<span class="sub" aria-live="polite" id="tally"></span></div>'


def render(doc):
    items = doc["items"]
    f = doc.get("flow", {})
    picks = f.get("shortlist", f.get("proposed", [])[:f.get("want", 0)])
    heading = doc["title"]
    images = doc.get("previews", {})
    sheet = '<a href="sheet.png">查看编号总览 ↗</a>' if images.get("sheet") else ""
    note = f'{len(items)} 个候选　·　{images.get("loaded", 0)} 张预览　·　点击工坊 ID 即可复制'
    return TEMPLATE.substitute(title=escape(heading), summary=note, reference=reference(doc),
                               log=timeline(doc), toolbar=controls(doc),
                               cards="".join(card(it, pos, pos in picks) for pos, it in enumerate(items, 1)),
                               warnings="".join(f'<p class="warn">{escape(w)}</p>' for w in doc["warnings"]),
                               day=escape(doc["created"][:10]), sheet=sheet)

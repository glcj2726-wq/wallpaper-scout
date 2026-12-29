# Wallpaper Scout 命令行指南

[返回首页](../README.md) · [角色和游戏](#文字搜索) · [截图](#按截图找同款) · [同图版本](#找同一幅画的其他版本) · [逐批选图](#逐批选图) · [排错](#常见问题)

示例适用于 Wallpaper Scout 0.3.0。在解压后的项目根目录执行，`python3 wallpaper-scout` 会运行这份源码。安装后，在任意目录都可以用 `wallpaper-scout` 替代它，前提是终端能找到该命令。

## 安装与卸载

只用命令行时，准备好 Python 3.9+ 就可以直接运行源码。项目只用 Python 标准库。要比对截图、生成编号总览或抽取 GIF 预览帧，请让 `ffmpeg` 在当前终端的 `PATH` 中可用。

```sh
python3 wallpaper-scout --version
python3 wallpaper-scout doctor
```

在 macOS 或 Linux 上，从项目根目录运行 `python3 install.py`。安装器会复制 Skill，创建 CLI 链接，再用装好的命令运行离线检查。它不会联网，也不会修改 shell 配置。重复安装相同内容不会覆盖本地文件。遇到同名程序或已有修改时，先按下方步骤核对原安装位置。

| 位置 | 内容 |
| --- | --- |
| `~/.codex/skills/wallpaper-scout/` | 完整技能副本。若设置了 `CODEX_HOME`，则位于 `$CODEX_HOME/skills/wallpaper-scout/` |
| `~/.local/bin/wallpaper-scout` | 指向上述目录中 `scripts/wallpaper-scout.py` 的符号链接 |
| 运行命令时的工作目录 | 未指定路径时，新画廊会放在独立的 `wallpaper-scout-*` 子目录里 |

**确认安装成功**　在 Codex 中输入 `$wallpaper-scout`，检查是否能选到技能。终端里运行 `~/.local/bin/wallpaper-scout doctor` 可以单独验证 CLI。它只检查本地运行环境，无法判断 Codex 是否已经加载了技能。

**找不到命令或提示同名冲突**　可以一直使用上面的完整路径。如果想在当前 zsh 或 bash 终端直接输入 `wallpaper-scout`，把安装目录放在搜索路径最前面。

```sh
export PATH="$HOME/.local/bin:$PATH"
command -v wallpaper-scout
wallpaper-scout doctor
```

第二行应显示当前用户的 `.local/bin/wallpaper-scout`。上述设置仅对当前终端及其子进程生效。新开终端后仍需设置时，可以把第一行加入自己的 `~/.zshrc` 或 `~/.bashrc`。如果该目录里有其他同名工具，调整顺序也会影响它们。

**Codex 里找不到技能**　确认安装时的 `CODEX_HOME` 与当前 Codex 一致，重启 Codex 再查一次。如果你的客户端只扫描 [Codex 文档](https://developers.openai.com/codex/skills/)列出的 `~/.agents/skills/`，可将该目录下的 `wallpaper-scout` 作为符号链接指向上表的完整技能目录。已有同名条目时先核对路径，避免重复安装。卸载时也要移除自己添加的链接。

**升级或卸载**时，先运行下面两条只读命令。两条命令显示的路径应该相同。若不一致，请先确认原安装位置，避免误动其他同名程序。

```sh
readlink "$HOME/.local/bin/wallpaper-scout"
printf '%s\n' "${CODEX_HOME:-$HOME/.codex}/skills/wallpaper-scout/scripts/wallpaper-scout.py"
```

核对无误后，移除这个符号链接，并把对应的 `wallpaper-scout` 技能目录移出 `skills`，留作备份。卸载到此结束。要升级，再从新版本目录运行安装器。已有画廊不会随卸载删除。修改源码目录也不会自动更新已安装的副本。

本文的实测环境是 macOS。Windows 可尝试用 `py -3 wallpaper-scout` 运行源码，跨行命令请合并成一行。`install.py` 不支持 Windows。

## 文字搜索

角色名可能重名，最好带上所属作品。下面依次是找一个角色、挑同一款游戏的不同画面、按场景短语筛选。每条命令都能独立运行。

```sh
python3 wallpaper-scout search "琴" --game "原神" \
  --alias "Jean" --game-alias "Genshin Impact" --mode exact --out runs/jean

python3 wallpaper-scout search "只狼" --alias "Sekiro" \
  --mode explore --want 6 --out runs/sekiro

python3 wallpaper-scout search "雨夜" --kind topic --alias "rainy night" \
  --prefer "city" --type scene --resolution 1920x1080 \
  --mode explore --want 3 --out runs/rain
```

直接用 CLI 时请提供短词。程序不会自行翻译角色名。角色检索会优先考虑能同时确认角色和作品的条目。只有名字证据的作品会单独标记。要查看标题证据较弱的结果，可加 `--include-weak`。

| 怎么选 | 默认目标 | 最多查几页 | 默认最多预览 |
| --- | ---: | ---: | ---: |
| `search --mode exact` | 1 张 | 3 | 24 张 |
| `search --mode explore` | 6 张 | 4 | 32 张 |
| `variants` | 3 张 | 5 | 40 张 |

一页最多 30 条。每批默认预览 8 张。程序会在每批结束时判断是否已找到足够的候选，所以即使只想选一张，画廊里也可能列出多张。

- `--want` 设置想选出的张数，范围 1～12，`exact` 固定为 1。`--batch` 设置每批预览数，范围 1～12。
- `--rounds` 调低页数上限。`--limit` 限制累计预览数，最大 60。默认按页数乘以每批张数计算，最多 60。目标数不能超过预览上限。
- `--alias` 和 `--game-alias` 各可补充最多 3 个名称。中英文角色名和作品名按位置配对。要先查特定短语，分轮搜索可加 `--query`。
- `--require "影画|Mindscape"` 要求标题或标签命中其中一个词。重复使用时每组都要满足。`--exclude` 排除命中词的条目。`--prefer` 只提高排序。
- `--type` 接受 `Scene`、`Video` 或 `Web`，多次指定时取并集。`--resolution` 检查分辨率标签。`--sort new` 按发布时间从新到旧取结果，没有日期范围限制。
- `--check` 记录需要人或助手看图核实的要求，并在每批后暂停。比如「没有大字」需要看画面，标题里没写“文字”不能证明画面没有字。

### 只想快速看链接

```sh
python3 wallpaper-scout search "扳机" --game "绝区零" --quick
python3 wallpaper-scout search "鸣潮" --alias "Wuthering Waves" --limit 8 --json
```

省略 `--mode` 时，程序默认取每组词的一页，合并去重后最多列 12 条。用 `--page 2` 改查第二页。这里的 `--limit` 控制返回条数。加 `--preview` 才会生成画廊，单独指定 `--out` 只保存 JSON。

`--quick` 只查一组词，保留工坊原序。它可以配合类型、分辨率和排除词，但不能与别名、`--prefer`、`--include-weak` 或分轮模式一起用。

## 按截图找同款

将示例路径换成自己的截图。建议把原图放在仓库外，路径含空格时保留双引号。支持 PNG、JPEG、WebP 和 GIF，输入图片上限 32 MiB。输入 GIF 时只看首帧。需要 FFmpeg。

```sh
python3 wallpaper-scout match "$HOME/Pictures/分享截图.jpg" \
  --query "Hollow Knight" --query "空洞骑士" --sheet check.png --json
```

第一步用检索词找公开作品，第二步将截图与候选封面在本机比对。CLI 需要一到三组检索词，或一组已知作品 ID。如果截图里已经能看见作品链接，就可以直接核对候选。

```sh
python3 wallpaper-scout match "$HOME/Pictures/桌面.png" --crop 5,8,90,80 \
  --candidate 3564068639 --candidate 3462525082
```

- `--crop` 按左、上、宽、高填写整数百分比。上例从左侧 5%、顶部 8% 开始，保留原图宽度的 90% 和高度的 80%。这适合去掉聊天框、菜单栏或任务栏。
- `--query` 和 `--candidate` 二选一。后者仍需联网获取作品详情和封面。程序检查全部符合分级且有可用预览的指定作品，不按首个高分结果提前结束。
- 关键词模式默认最多 3 页、32 个候选，每批最多 4 张。最高分达到 68 且领先第二名至少 8 分时，可在一批结束后停止。只有一个有效候选时也可能提前停止。加 `--deep` 可在现有上限内继续比较。
- `--limit` 最多 60，`--rounds` 最多 3。`--top` 控制列出的结果数，默认 3，可设 1～9。加大 `--top` 不会增加比较数量。
- `--sheet` 仅在有成功比对的候选时写出 PNG，内容是按结果顺序排列的公开封面。父目录须已存在，文件名须未占用。省略该选项时，命令不保存图片。

| `match.status` | 怎么看结果 |
| --- | --- |
| `strong` | 画面高度相似。核对角落、人物姿势和作者，再判断具体版本。 |
| `possible` | 有相似画面，需要进一步看图。 |
| `ambiguous` | 候选分数接近，保留多个可能版本。 |
| `weak` | 缺少可靠匹配。先检查关键词和裁切区域。 |

相似分不代表命中概率。封面、动画帧和实际截图可能不同。截图中的大面积遮挡、斜拍和特效也会影响比图。`counts.compared` 记录成功比较的作品数，`match.batches` 是各批完成时的累计秒数，`match.seconds` 不含助手看图和生成最终对照图的时间。

## 找同一幅画的其他版本

把数字换成已选作品的工坊 ID，也可以使用完整的 Steam 创意工坊作品链接。下面的命令只比较公开资料和封面。

```sh
python3 wallpaper-scout variants 3564068639 --no-local \
  --query "扳机 影画" --query "Trigger Mindscape" \
  --require "扳机|Trigger" --require "影画|Mindscape" \
  --want 2 --out runs/versions
```

省略全部 `--query` 时，程序从原作标题提取线索。找不到合适的版本时，可以先减少 `--require` 限制。画廊会单列原作，候选保留不同工坊 ID。相同原画编号、同作者的疑似改版和相似封面都只能作为判断依据。

如果想查自己已经安装的原作有哪些鼠标或显示选项，可离线运行下面的命令。

```sh
python3 wallpaper-scout inspect 3564068639
```

`inspect` 默认到 macOS 的 `~/Library/Application Support/WallpaperMachine` 查找指定 ID 的项目文件和本机设置。可用 `--library` 指定其他 WallpaperMachine 根目录，或按数字 ID 保存项目的目录。后一种通常只能看到作者默认值。命令不会执行壁纸脚本或更改播放器设置。没有读到选项时，实际效果仍然未知。

直接运行 `variants` 默认也会尝试读取原作的本地属性。只看公开作品请保留 `--no-local`。不要把原作的设置当作其他版本的设置。

## 逐批选图

`review` 用于接续 `search --mode exact`、`search --mode explore`、`variants` 及后续复核生成的分轮结果。给分轮命令加 `--step` 可以每批暂停看图。下面每批最多看 4 张，用 `--check` 指定画面要求时会自动暂停。

```sh
python3 wallpaper-scout search "只狼" --alias "Sekiro" --mode explore \
  --want 3 --batch 4 --check "月夜，画面上没有大字" --out runs/round-1
```

打开 `runs/round-1/index.html`，使用画廊里从 1 开始的**候选编号**。工坊 ID 不能用来提交选择。以下假设确认第 1、3 张，第 4 张还看不清。请按实际编号替换。

```sh
python3 wallpaper-scout review runs/round-1 --keep 1,3 --uncertain 4 \
  --note "4=画面太暗" --out runs/round-2
```

每次提交从第一轮到当前轮的**全部确认和待定编号**。没有确认项时用 `--keep none`。未列出的已看候选会标为未选，缺少预览的候选只能列为待定或未选。原目录及其中的 `thumbs/` 请保留到复核结束。

如果程序提示继续看图，下一次从最新目录开始。下面假设第二批确认第 6 张，放弃待定的第 4 张。普通复核可能联网查找更多作品。加 `--finish` 可以离线结束并保存选择，即使没凑满目标数也可以结束。

```sh
python3 wallpaper-scout review runs/round-2 --keep 1,3,6 --finish --out runs/final
```

仍有搜索额度时，`review` 可以用 `--query` 补充新检索词。这会联网，不能与 `--finish` 同用。`match` 的结果不能交给 `review`。

## 文件和输出

每次指定一个新目录或空目录。画廊中的星标只在当前页面有效。要持久保存选择，请用 `review`。只想回看结果，直接打开已有的 `index.html`，移动时连同整个目录一起移动。

| 文件 | 内容 |
| --- | --- |
| `results.json` | 查询、候选、工坊链接、停止原因和复核记录，具体字段随命令变化 |
| `index.html` | 本地画廊，可在浏览器里直接打开 |
| `thumbs/` | 成功获取的公开预览，以及按要求生成的 GIF 多帧图 |
| `sheet.png` | 编号总览，需要 FFmpeg 且至少有一张可解码的候选图 |

```sh
python3 wallpaper-scout detail 3564068639 --json
python3 wallpaper-scout related 3564068639 --limit 6 --preview --out runs/author
python3 wallpaper-scout preview 3564068639 --frames --out runs/frames
python3 wallpaper-scout preview runs/trigger/results.json --out runs/rebuilt
```

`detail` 查询公开详情，`related` 查同一作者的其他作品。`preview --frames` 对可解码的 GIF 预览最多抽取 9 帧。最后一条依赖[首页的命令行示例](../README.md#直接用命令行)生成的文件，会联网按 ID 重新获取公开详情和预览，不恢复原有的排序说明。

### 用脚本读取结果

`--json` 让 CLI 把结果写到标准输出。读取脚本应先检查退出码，再检查 JSON 的 `warnings` 和 `items`。命令成功退出时仍可能没有匹配，或只有部分查询成功。预览失败的原因见对应条目的 `preview_error`。

分轮检索中，`flow.shortlist` 是程序建议，`flow.confirmed` 是复核后确认的编号，`flow.uncertain` 是待定编号。`flow.stop` 解释本轮为什么停下。

| `flow.stop` | 含义 |
| --- | --- |
| `review` | 等待看图，可提交选择 |
| `candidates` | 候选建议已够，尚待核实 |
| `confirmed`、`finished` | 已确认足够数量，或用户主动结束 |
| `preview_limit`、`page_limit`、`exhausted` | 候选或页数已达上限，或没有更多结果 |
| `restricted`、`error` | 请求受限或失败，检查警告和已保存的结果 |

`--audit` 在每个成功的搜索页记录工坊原序中前 10 个符合分级和类型要求的结果，见 `searches[].baseline`。不带 `--mode`、未使用 `--quick` 且首个成功查询为原词时，启用审计还会生成 `direct_reranked`，用于查看仅靠原词重排的前 10 条。

## 常见问题

**命令找不到，或者运行的是旧版。** 先比较 `python3 wallpaper-scout --version` 和 `~/.local/bin/wallpaper-scout --version`。前者来自当前源码，后者来自安装副本。若完整路径可用，按[安装与卸载](#安装与卸载)检查 `PATH` 和同名命令。

**结果太杂或太少。** 同名角色先加 `--game`，再补中外文别名。结果过少时去掉不确定的分辨率、类型和必需词。程序只保留标记为 `Everyone` 的 Wallpaper Engine 壁纸，类型限 Scene、Video 和 Web。标签由发布者提供，不能保证画面内容或设备兼容性。

**有搜索结果但没有编号图。** 用 `python3 wallpaper-scout doctor` 检查终端能否找到 FFmpeg。没有它也可以直接看画廊中的预览。若没有成功解码的图，也不会生成总览。

**无法连接工坊。** 普通 `doctor` 不联网。`python3 wallpaper-scout doctor --online` 会实际请求公开搜索、详情和封面，并在 FFmpeg 可用时尝试解码。遇到登录提示、拒绝访问或限流时停止请求。不要通过更换入口绕过限制。

## 数据来源和分享注意事项

CLI 按次读取 [Steam 公开工坊](https://steamcommunity.com/workshop/browse/?appid=431960)，需要详情时使用 [GetPublishedFileDetails](https://partner.steamgames.com/doc/webapi/ISteamRemoteStorage#GetPublishedFileDetails)。程序不会在后台轮询，也不维护本地壁纸索引。Web API 的额度不适用于估算网页查询次数。请遵守 [Steam 用户协议](https://store.steampowered.com/subscriber_agreement/#4)和 [Web API 使用条款](https://steamcommunity.com/dev/apiterms)。

CLI 不向 Steam 发送输入截图或本地文件名。你填入的检索词会发给 Steam，请勿把通知、姓名或账号信息当作关键词。使用聊天助手时，附件由该助手处理。工坊连接中断时，技能可让助手用公开关键词在网页上查找候选链接。

分享作品时优先复制工坊链接或 ID。分享画廊前，请检查 `index.html` 和 `results.json` 中的查询、复核备注和原作的本机属性。运行 `variants` 时加 `--no-local` 可跳过读取本机设置。分享终端截图或 `--json` 输出前，请隐去完整路径中的用户名。

在项目目录里试用时，建议把输出放到 `runs/` 下。项目的 `.gitignore` 会排除常见截图格式和画廊文件，其他仓库有各自的忽略规则。清理时仅删除自己生成的输出目录和显式保存的对照图，保留输入截图。

项目参考了 [WallpaperMachine 的工坊浏览与下载说明](https://github.com/MMFoundation/WallpaperMachine/blob/v1.24.0/docs/features/workshop-downloads.md)。壁纸和预览归各自权利人所有。

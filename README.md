# Wallpaper Scout

用中文在 [Wallpaper Engine 创意工坊](https://steamcommunity.com/workshop/browse/?appid=431960) 找壁纸。可以按角色或游戏挑图，拿截图找同款，也可以从一个工坊链接再找其他版本。

> 帮我找几张《绝区零》扳机的壁纸。我喜欢她的意象影画，想看同一幅画的其他版本。

Codex 会把“扳机”和“绝区零”一起搜，必要时再试 `Trigger` 和 `Zenless Zone Zero`。选中[扳机的意象影画](https://steamcommunity.com/sharedfiles/filedetails/?id=3564068639)后，可以继续对照[扳机 影画1](https://steamcommunity.com/sharedfiles/filedetails/?id=3548071005)和 [Trigger Mindscape](https://steamcommunity.com/sharedfiles/filedetails/?id=3462525082)。至于鼠标移上去会不会变色，还得看作品设置或实际播放效果。

**搜索公开作品、查看预览无需登录 Steam、申请 API Key 或建立本地图库。** 在 [Codex 里](#在-codex-里用中文找)可以直接描述想看的画面，也可以用[命令行](#先试一次)指定检索词。Wallpaper Scout 提供工坊链接。订阅请在 Steam 完成，下载和设置壁纸由你的壁纸应用负责。

## 先试一次

需要 **Python 3.9 或更高版本**。下载并解压项目，在能看到 `wallpaper-scout` 和 `install.py` 的目录打开终端。直接运行下面两条命令，不需要额外安装 Python 包。

```sh
python3 wallpaper-scout doctor
python3 wallpaper-scout search "扳机" --game "绝区零" \
  --alias "Trigger" --game-alias "Zenless Zone Zero" \
  --mode explore --want 3 --out runs/trigger
```

第一条只检查本机环境。第二条会联网检索并生成本地画廊。打开 **`runs/trigger/index.html`** 就能看候选、复制工坊 ID 或跳到作品页。目标是挑出 3 张，画廊里可能有更多候选。再搜一次时，给 `--out` 换个新目录。

没装 [FFmpeg](https://www.ffmpeg.org/download.html) 也能搜文字、看画廊。截图比对、编号总览和 GIF 抽帧需要终端能找到 `ffmpeg`。

## 在 Codex 里用中文找

在 macOS 或 Linux 上，从项目根目录运行一次安装器。

```sh
python3 install.py
~/.local/bin/wallpaper-scout doctor
```

安装器把完整的 [Skill](skills/wallpaper-scout/SKILL.md) 复制到当前用户的 Codex 技能目录，并创建 `~/.local/bin/wallpaper-scout` 命令。遇到同名程序或不同版本会停止。详见[安装、更新和卸载](docs/cli.md#安装与卸载)。

在能加载该技能的 Codex 会话里，可以这样说。

| 想找什么 | 可以直接发给 Codex 的话 |
| --- | --- |
| 一个角色 | 帮我找《原神》里琴的壁纸，只要她是主角的，挑一张就行。 |
| 一款游戏 | 搜几张《只狼》的壁纸，想要月夜的画面，别带大字。 |
| 截图里的同款 | 帮我找截图里这张壁纸，给我最像的工坊链接。我不知道它叫什么。 |
| 同一幅画的其他版本 | 帮我找这张壁纸的其他版本，优先看没有时钟的。 |

找截图同款时请附图，并使用能看图的助手。如果 Codex 没有调用技能，可以在请求前加 `$wallpaper-scout`。只有明确提出找壁纸或继续选图时，助手才应启动检索。单独发图或讨论壁纸设置都不应触发搜索。

## 只有截图时，怎么找到原作？

助手先看图，提取角色、作品或独特场景。命令行用这些词向 Steam 找候选，再在本机逐张比较公开封面。直接用终端时，自己提供一到三组线索，把最确定的放在前面。

```sh
python3 wallpaper-scout match "分享截图.jpg" --query "Hollow Knight" --query "空洞骑士"
```

默认最多查 3 页、比对 32 个候选，列出最相近的 3 个。检索词没带回原作时，比图也找不到它。同一幅画可能有多个工坊 ID，分数高只能说明画面相似。

## 数据与隐私

- CLI 向 Steam 发送检索词或工坊 ID，并按需获取公开详情和封面。CLI 不上传截图或文件名。你发给聊天助手的附件由所用助手处理。
- `match` 默认不保存图片。画廊会保留查询记录和封面。用 `variants` 找同图版本时，加 `--no-local` 可跳过读取原作的本机设置。
- 项目独立开发，与 Valve、Wallpaper Engine 和 WallpaperMachine 均无隶属关系。使用前请阅读 [Steam 用户协议第 4 节](https://store.steampowered.com/subscriber_agreement/#4)和 [Web API 使用条款](https://steamcommunity.com/dev/apiterms)。

## 许可证

本项目的代码、Codex 技能和文档采用 [Apache License 2.0](LICENSE)（`Apache-2.0`）。工坊中的壁纸和预览图由各自的权利人授权，不在本项目的许可范围内。

[命令行指南](docs/cli.md) · [常见问题](docs/cli.md#常见问题) · [开发与测试](CONTRIBUTING.md)

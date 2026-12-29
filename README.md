# Wallpaper Scout

用中文在 [Wallpaper Engine 创意工坊](https://steamcommunity.com/workshop/browse/?appid=431960) 找壁纸。按角色、游戏或画面挑图，拿截图找同款，用工坊链接找其他版本。搜索公开作品无需登录 Steam、申请 API Key 或建立本地索引。

**[安装 Codex Skill 和 CLI](#快速安装)** · **[免安装试用 CLI](#直接用命令行)** · [使用指南](docs/cli.md)

![本地画廊展示三张海边列车壁纸，第二张已加星，可复制所选工坊 ID](docs/gallery-preview.png)

*本地画廊截图。封面、标题和编号为演示数据。*

## 快速安装

在 macOS 或 Linux 上用 Python 3.9+ 安装。文字搜索只需 Python 标准库，截图比对和编号总览还需要 [FFmpeg](https://www.ffmpeg.org/download.html)。

**交给 Codex 安装**　把下面这段话发给能操作本机文件和终端的 Codex。

```text
请从 https://github.com/glcj2726-wq/wallpaper-scout 安装 Wallpaper Scout。
先检查安装脚本，再安装 Skill 和 CLI，运行离线检查并告诉我怎么调用。
```

**自己安装**　有 Git 就在终端运行以下三行。也可以[下载 ZIP](https://github.com/glcj2726-wq/wallpaper-scout/archive/refs/heads/main.zip)，解压后进入包含 `install.py` 的目录，只运行最后一行。

```sh
git clone https://github.com/glcj2726-wq/wallpaper-scout.git
cd wallpaper-scout
python3 install.py
```

看到「CLI 离线检查通过」后，在 Codex 里输入 `$wallpaper-scout`，确认能选到技能。如果终端找不到命令，可以直接运行 `~/.local/bin/wallpaper-scout doctor`，或按安装器提示设置当前终端的 `PATH`。[安装位置、更新和卸载](docs/cli.md#安装与卸载)

## 在 Codex 里找壁纸

直接用中文提要求即可。第一次试用时可以带上技能名。

> $wallpaper-scout 帮我找三张海边列车的动态壁纸，白天、黄昏和夜景各一张，附上工坊链接。

| 场景 | 可以这样问 |
| --- | --- |
| 按角色找 | 帮我找《原神》里琴的壁纸，只要她是主角的，挑一张。 |
| 按游戏找 | 搜几张《只狼》的壁纸，想要月夜的画面，别带大字。 |
| 用截图找 | 帮我找截图里这张壁纸，给我最像的工坊链接。 |
| 换个版本 | 找这张壁纸的其他版本，优先没有时钟的。 |

**同图寻版示例**　从[扳机的意象影画](https://steamcommunity.com/sharedfiles/filedetails/?id=3564068639)出发，可以对照[扳机 影画1](https://steamcommunity.com/sharedfiles/filedetails/?id=3548071005)和 [Trigger Mindscape](https://steamcommunity.com/sharedfiles/filedetails/?id=3462525082)。封面相同的作品可能有不同的鼠标特效，需查看作品设置或实际播放才能确认。

[Skill](skills/wallpaper-scout/SKILL.md) 只在明确要求找壁纸或接着选图时启动检索。单独发图、讨论设置或询问工具用法都不应触发搜索。

## 直接用命令行

只需 Python 3.9+。把[项目 ZIP](https://github.com/glcj2726-wq/wallpaper-scout/archive/refs/heads/main.zip) 解压后，在包含 `install.py` 的目录运行下面的命令。已安装且终端能找到命令时，在任意目录用 `wallpaper-scout` 替代 `python3 wallpaper-scout` 即可。

```sh
python3 wallpaper-scout search "扳机" --game "绝区零" \
  --alias "Trigger" --game-alias "Zenless Zone Zero" \
  --mode explore --want 3 --out runs/trigger
```

打开 **`runs/trigger/index.html`** 看候选。点封面可打开 Steam 原作。用星标选图后，点「复制已选 ID」就能一次复制多个作品编号。目标是选出 3 张，候选可能更多。再次运行时请换一个新的输出目录。

**按截图找同款**　能看图的助手会从截图提取线索。自己用 CLI 时，把文件路径换成你的截图，再提供一到三组关键词。

```sh
python3 wallpaper-scout match "$HOME/Pictures/分享截图.jpg" \
  --query "Hollow Knight" --query "空洞骑士"
```

默认最多查 3 页、比对 32 张封面，列出最相近的 3 张。匹配范围限于检索词带回的候选。相似分只反映画面接近程度，无法单独证明原作身份。

## 数据与隐私

- CLI 向 Steam 发送检索词或工坊 ID，并按需获取公开详情和封面。截图比对在本机完成，CLI 不上传截图或文件名。发给聊天助手的附件由该助手处理。
- `match` 默认不保存图片。分享结果时优先发工坊链接。画廊和 JSON 可能含检索词、复核备注和本机设置，终端输出可能包含完整路径。只看公开信息时，给 `variants` 加 `--no-local`。
- 订阅、下载和设置壁纸请在 Steam 或播放器中完成。本项目与 Valve、Wallpaper Engine 和 WallpaperMachine 均无隶属关系。请阅读 [Steam 用户协议](https://store.steampowered.com/subscriber_agreement/#4)和 [Web API 使用条款](https://steamcommunity.com/dev/apiterms)。

## 许可证

代码、Skill 和文档采用 [Apache License 2.0](LICENSE)（`Apache-2.0`）。工坊作品和预览图的权利属于各自的权利人。

[命令行指南](docs/cli.md) · [常见问题](docs/cli.md#常见问题) · [开发与测试](CONTRIBUTING.md)

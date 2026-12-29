# 开发与测试

[首页](README.md) · [命令行指南](docs/cli.md)

从项目根目录运行源码。这样能直接测试工作目录里的改动，避免误用终端里已经安装的版本。

```sh
python3 wallpaper-scout doctor
python3 -B -m unittest discover -s tests -v
```

使用 Python 3.9+。测试使用合成数据、模拟的 Steam 响应和临时目录，不要求 Steam 账号或联网。安装器测试使用独立的临时用户目录。有些测试需要 FFmpeg，缺少它时请留意测试报告中的跳过项。

## 从哪里开始

| 想改的部分 | 入口 |
| --- | --- |
| Codex 什么时候检索、怎样看图 | [SKILL.md](skills/wallpaper-scout/SKILL.md) 和 [技能展示信息](skills/wallpaper-scout/agents/openai.yaml) |
| 终端命令、参数和输出 | [源码入口](wallpaper-scout) 和 [cli.py](skills/wallpaper-scout/scripts/wallpaper_scout/cli.py) |
| 公开工坊数据、标题和标签筛选 | [steam.py](skills/wallpaper-scout/scripts/wallpaper_scout/steam.py) 和 [rank.py](skills/wallpaper-scout/scripts/wallpaper_scout/rank.py) |
| 分批搜索、同图寻版和复核 | [flow.py](skills/wallpaper-scout/scripts/wallpaper_scout/flow.py)、[alternates.py](skills/wallpaper-scout/scripts/wallpaper_scout/alternates.py) 和 [session.py](skills/wallpaper-scout/scripts/wallpaper_scout/session.py) |
| 截图和预览比对 | [match.py](skills/wallpaper-scout/scripts/wallpaper_scout/match.py)、[visual.py](skills/wallpaper-scout/scripts/wallpaper_scout/visual.py) 和 [alignment.py](skills/wallpaper-scout/scripts/wallpaper_scout/alignment.py) |
| 预览、画廊和本机设置 | [previews.py](skills/wallpaper-scout/scripts/wallpaper_scout/previews.py)、[gallery.py](skills/wallpaper-scout/scripts/wallpaper_scout/gallery.py) 和 [properties.py](skills/wallpaper-scout/scripts/wallpaper_scout/properties.py) |
| 安装与回归测试 | [install.py](install.py) 和 [tests/](tests/) |

`skills/wallpaper-scout/` 是可以单独复制的完整技能。安装后的命令指向其中的 `scripts/wallpaper-scout.py`。修改运行时代码时，确保技能目录单独存在时也能运行。单独分发技能时，请随附项目根目录的 [Apache 2.0 许可证](LICENSE)。

## 如何复现问题

请附上操作系统、`python3 wallpaper-scout doctor` 的输出、可复现的最短命令、预期结果和实际结果。检索问题可以给出公开工坊 ID，并说明是没搜到、排序靠后，还是画面相同但版本不同。

不要提交个人截图、搜索目录、浏览器数据或账号信息。分享终端输出前，隐去完整路径、用户名和无关属性。测试尽量用合成图片和模拟响应，确需联网核对时请说明日期和检索条件。

## 提交前检查

- 覆盖正常结果和失败情况。修复问题时，补一个能复现原问题的测试。
- 如果改了命令或默认值，同步核对 `--help`、首页、命令行指南和技能示例。
- 用 `git diff --cached --name-only` 和 `git diff --cached` 查看准备提交的文件和内容。默认忽略常见截图、画廊文件和缩略图。首页展示图 `docs/gallery-preview.png` 是例外，替换时请检查素材授权、画面内容和元数据。忽略规则不会保护已跟踪文件。
- 用 `git var GIT_AUTHOR_IDENT` 和 `git var GIT_COMMITTER_IDENT` 在本机核对提交身份。需要隐藏邮箱时，可[为本仓库设置 GitHub 的隐私邮箱](https://docs.github.com/en/account-and-profile/how-tos/email-preferences/setting-your-commit-email-address)。不要把身份检查的输出贴到公开讨论中。
- 区分离线测试和实际联网验证。后者受工坊内容、页面结构和网络状态影响。

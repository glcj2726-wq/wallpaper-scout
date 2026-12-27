#!/usr/bin/env python3
"""Install a private copy of the local skill and link its CLI. No network."""
import os
import shutil
import sys
from pathlib import Path


def skill_files(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError(f"不是可用的技能目录，已停止。{root}")
    files = {}
    for p in root.rglob("*"):
        if p.is_symlink():
            raise ValueError(f"技能内有符号链接，已停止。{p}")
        rel = p.relative_to(root)
        if "__pycache__" in rel.parts or p.name == ".DS_Store":
            continue
        if p.is_file():
            files[rel] = p
    return files


def install(source, home, codex_home):
    dest = codex_home / "skills" / "wallpaper-scout"
    link = home / ".local" / "bin" / "wallpaper-scout"
    entry = dest / "scripts" / "wallpaper-scout.py"
    files = skill_files(source)
    if not all(Path(k) in files for k in ("SKILL.md", "agents/openai.yaml",
                                          "scripts/wallpaper-scout.py", "scripts/wallpaper_scout/cli.py")):
        raise ValueError("安装包不完整，请保留整个 skills/wallpaper-scout 目录。")
    linked = link.is_symlink() and os.readlink(link) == str(entry)
    if not linked and (link.exists() or link.is_symlink()):
        raise ValueError(f"同名命令已存在，未覆盖。{link}")
    new = not (dest.exists() or dest.is_symlink())
    if not new:
        prior = skill_files(dest)
        if (prior.keys() != files.keys() or
                any(prior[p].read_bytes() != files[p].read_bytes() for p in files)
                or not os.access(entry, os.X_OK)):
            raise ValueError(f"已有不同版本或本地修改，未覆盖。{dest}")
    link.parent.mkdir(parents=True, exist_ok=True)
    if new:
        dest.mkdir(parents=True, mode=0o700)
    try:
        if new:
            for rel, path in files.items():
                target = dest / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
            entry.chmod(0o755)
        if not linked:
            link.symlink_to(entry)
    except BaseException:
        if new:
            shutil.rmtree(dest)
        raise
    return dest, link


if __name__ == "__main__":
    if len(sys.argv) != 1 or sys.version_info < (3, 9) or os.name != "posix":
        raise SystemExit("请在 macOS 或 Linux 上使用 Python 3.9+ 运行 python3 install.py。")
    home = Path.home()
    root = Path(os.environ.get("CODEX_HOME") or home / ".codex").expanduser().absolute()
    try:
        folder, command = install(Path(__file__).resolve().parent / "skills" / "wallpaper-scout", home, root)
    except (OSError, ValueError) as e:
        raise SystemExit(f"Wallpaper Scout · {e}")
    print(f"Skill　{folder}\nCLI　{command}")

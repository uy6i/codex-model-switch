"""Install one component at a time, using only the Python standard library."""
import argparse
import os
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKILL = "codex-model-switch"
START = b"<!-- codex-model-switch:begin -->"
END = b"<!-- codex-model-switch:end -->"
FILES = ("SKILL.md", "scripts/check.py")


def signature(home, remove):
    path = home / "AGENTS.md"
    override = home / "AGENTS.override.md"
    if override.is_file() and override.read_bytes().strip():
        path = override
    if path.is_symlink():
        raise ValueError("规则文件为符号链接，请按 README 手动编辑。")
    original = path.read_bytes() if path.exists() else b""
    original.decode("utf-8")
    newline = b"\r\n" if b"\r\n" in original else b"\n"
    rule = (ROOT / "signature.md").read_text(encoding="utf-8").strip().encode()
    block = newline * 2 + newline.join([START, rule.replace(b"\n", newline), END, b""])
    if START in original or END in original:
        if original.count(START) != 1 or original.count(END) != 1 or block not in original:
            raise ValueError("署名区块已发生变化，请手动检查，保留已有编辑。")
        updated = original.replace(block, b"") if remove else original
    else:
        updated = original if remove else original + block
    if updated == original:
        return path
    home.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=home, delete=False) as stream:
        pending = Path(stream.name)
        stream.write(updated)
    try:
        if path.exists():
            shutil.copymode(path, pending)
        if (path.read_bytes() if path.exists() else b"") != original:
            raise ValueError("规则文件刚被修改，请重试。")
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)
    return path


def skill(folder, remove):
    target = folder / SKILL
    if target.is_symlink():
        raise ValueError("目标为符号链接，请手动检查。")
    if target.exists():
        if not target.is_dir():
            raise ValueError("同名路径已存在。")
        for name in FILES:
            installed = target / name
            if (installed.is_symlink() or installed.parent.is_symlink()
                    or not installed.is_file()
                    or installed.read_bytes() != (ROOT / SKILL / name).read_bytes()):
                raise ValueError("同名技能内容不同，请手动检查。")
        if remove:
            if target.resolve() == (ROOT / SKILL).resolve():
                raise ValueError("拒绝删除项目源码。")
            for name in FILES:
                (target / name).unlink()
            for directory in (target / "scripts", target):
                if not any(directory.iterdir()):
                    directory.rmdir()
    elif not remove:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            staged = Path(temp) / SKILL
            (staged / "scripts").mkdir(parents=True)
            for name in FILES:
                shutil.copyfile(ROOT / SKILL / name, staged / name)
            staged.rename(target)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("component", choices=["signature", "skill"])
    parser.add_argument("--remove", action="store_true")
    args = parser.parse_args()
    try:
        if args.component == "signature":
            home = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex").expanduser()
            path = signature(home, args.remove)
        else:
            path = skill(Path.home() / ".agents" / "skills", args.remove)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print("已检查卸载状态" if args.remove else "已安装", path)


if __name__ == "__main__":
    main()

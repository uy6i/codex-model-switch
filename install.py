"""Install or remove the Codex rules and their local verification skill."""
import argparse
import hashlib
import os
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKILL = "codex-model-switch"
START = b"<!-- codex-model-switch:begin -->"
END = b"<!-- codex-model-switch:end -->"
FILES = ("SKILL.md", "scripts/check.py")

# Unmodified release 57c4bf9, with line endings normalized to LF.
OLD_SIGNATURE = "aeebfdcbd0655c76314f5f9ae7e3a00bd22cfe8ffa1ca441771b92426a004a81"
OLD_SKILL = {
    "SKILL.md": "ae141ede7eebd6e18dbb7b86c4ffc9f7682ff64df3bf8dabf96194ad63180891",
    "scripts/check.py": "c338e36ce968a46b8d1e4aeb342f99cb748ccb27510b4826444a07503e2c47f2",
}


def normalized(data):
    return data.replace(b"\r\n", b"\n")


def digest(data):
    return hashlib.sha256(normalized(data)).hexdigest()


def read_file(path):
    if path.is_symlink():
        raise ValueError(f"请手动检查符号链接：{path}")
    return path.read_bytes() if path.exists() else None


def rule_change(home, component, remove):
    override = home / "AGENTS.override.md"
    path = override if override.is_file() and override.read_bytes().strip() else home / "AGENTS.md"
    before = read_file(path)
    original = before or b""
    original.decode("utf-8")
    newline = b"\r\n" if b"\r\n" in original else b"\n"
    full = (ROOT / "templates" / "AGENTS.md").read_text(encoding="utf-8").strip().encode()
    signature = (ROOT / "signature.md").read_text(encoding="utf-8").strip().encode()
    rule = full if component == "all" else signature
    begin = newline * 2 + START + newline
    end = newline + END + newline
    block = begin + rule.replace(b"\n", newline) + end

    if START not in original and END not in original:
        return path, before, before if remove else original + block

    if original.count(START) != 1 or original.count(END) != 1:
        raise ValueError(f"规则标记重复或不完整，请检查 {path}")
    prefix, first, rest = original.partition(begin)
    body, last, suffix = rest.partition(end)
    if not first or not last:
        raise ValueError(f"规则标记已修改，请检查 {path}")
    if normalized(body) == full:
        if component == "signature":
            if remove:
                raise ValueError("当前已安装整套规则，请使用 python install.py --remove。")
            return path, before, before
    elif normalized(body) != signature and digest(body) != OLD_SIGNATURE:
        raise ValueError(f"规则区块已被编辑，保留原文，请检查 {path}")
    return path, before, prefix + (b"" if remove else block) + suffix


def skill_changes(folder, remove):
    target = folder / SKILL
    if target.is_symlink() or (target / "scripts").is_symlink():
        raise ValueError("技能目录为符号链接，请手动检查。")
    if target.resolve() == (ROOT / SKILL).resolve():
        raise ValueError("请从安装目录之外的仓库副本运行安装器。")
    if target.exists() and not target.is_dir():
        raise ValueError(f"同名路径已存在：{target}")
    for name in FILES:
        path = target / name
        before = read_file(path)
        source = (ROOT / SKILL / name).read_bytes()
        if before is None:
            if target.exists() and any(target.iterdir()):
                raise ValueError(f"已有技能目录缺少文件，请先检查 {path}")
        elif normalized(before) != normalized(source) and digest(before) != OLD_SKILL[name]:
            raise ValueError(f"同名技能内容不同，保留已有文件：{path}")
        yield path, before, None if remove else source


def replace_file(path, before, after):
    if after is None:
        if read_file(path) != before:
            raise ValueError(f"文件已变化，请重试：{path}")
        path.unlink()
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        pending = Path(stream.name)
        stream.write(after)
    try:
        if before is not None:
            shutil.copymode(path, pending)
        if read_file(path) != before:
            raise ValueError(f"文件已变化，请重试：{path}")
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def remove_empty_dirs(directories):
    for directory in directories:
        if directory.is_dir() and not any(directory.iterdir()):
            directory.rmdir()


def install(home, folder, component="all", remove=False):
    # Validate the entire plan before touching either the rules or the skill.
    changes = []
    if component == "skill" and remove:
        # A full installation needs both components. Reject a dangling reference.
        rule_change(home, "signature", True)
    if component in ("skill", "all"):
        changes.extend(skill_changes(folder, remove))
    if component in ("signature", "all"):
        changes.append(rule_change(home, component, remove))
    if remove:
        changes.reverse()

    target = folder / SKILL
    directories = (target / "scripts", target)
    new_dirs = [path for path in directories if not path.exists()]
    applied = []
    try:
        for path, before, after in changes:
            if before != after:
                replace_file(path, before, after)
                applied.append((path, before, after))
    except (OSError, ValueError):
        for path, before, after in reversed(applied):
            replace_file(path, after, before)
        if component != "signature":
            remove_empty_dirs(new_dirs)
        raise

    if remove and any(path.parent == target for path, _, _ in applied):
        remove_empty_dirs(directories)
    return [path for path, _, _ in applied]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("component", choices=["all", "signature", "skill"], nargs="?", default="all")
    parser.add_argument("--remove", action="store_true")
    args = parser.parse_args()
    home = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex").expanduser()
    folder = Path.home() / ".agents" / "skills"
    try:
        paths = install(home, folder, args.component, args.remove)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if paths:
        print("已卸载" if args.remove else "已安装", *paths, sep="\n")
    else:
        print("文件已处于目标状态。")


if __name__ == "__main__":
    main()

"""Упаковка проекта из workspace/<project> в один Markdown-файл для загрузки в ИИ."""

from pathlib import Path
import sys
import traceback

IGNORE_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    ".idea",
    ".vscode",
    "node_modules",
    "target",
    "build",
    "dist",
    ".pytest_cache",
    ".mypy_cache",
}

IGNORE_EXTENSIONS = {
    ".pyc",
    ".pyo",
    ".pyd",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".bin",
    ".obj",
    ".o",
    ".a",
    ".lib",
    ".zip",
    ".tar",
    ".gz",
    ".7z",
    ".rar",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".webp",
    ".mp3",
    ".wav",
    ".mp4",
    ".pdf",
    ".db",
    ".sqlite",
    ".sqlite3",
}

LANG_MAP = {
    ".py": "py",
    ".rs": "rust",
    ".js": "js",
    ".ts": "ts",
    ".jsx": "jsx",
    ".tsx": "tsx",
    ".html": "html",
    ".css": "css",
    ".json": "json",
    ".toml": "toml",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".md": "md",
    ".sh": "bash",
    ".bat": "bat",
    ".ps1": "powershell",
    ".sql": "sql",
    ".c": "c",
    ".cpp": "cpp",
    ".h": "c",
    ".hpp": "cpp",
    ".java": "java",
    ".gd": "gdscript",
}


def _should_ignore(rel_path: Path, output_filename: str) -> bool:
    if rel_path.name == output_filename:
        return True
    for part in rel_path.parts:
        if part in IGNORE_DIRS or part.endswith(".egg-info"):
            return True
    if rel_path.suffix.lower() in IGNORE_EXTENSIONS:
        return True
    return False


def _build_tree(project_name: str, files: list[Path]) -> str:
    """Строит ASCII-дерево файлов проекта."""
    tree_dict: dict = {}
    for rel in files:
        node = tree_dict
        for part in rel.parts:
            node = node.setdefault(part, {})

    lines = [f"{project_name}/"]

    def _walk(node: dict, prefix: str = "") -> None:
        # Сначала папки, потом файлы, по алфавиту
        items = sorted(node.items(), key=lambda kv: (len(kv[1]) == 0, kv[0].lower()))
        for idx, (name, children) in enumerate(items):
            is_last = idx == len(items) - 1
            branch = "└─ " if is_last else "├─ "
            suffix = "/" if children else ""
            lines.append(f"{prefix}{branch}{name}{suffix}")
            if children:
                extension = "   " if is_last else "│  "
                _walk(children, prefix + extension)

    _walk(tree_dict)
    return "\n".join(lines)


def _format_file_block(rel_posix: str, content: str, suffix: str) -> str:
    lang = LANG_MAP.get(suffix.lower(), "")
    # Если внутри файла встречаются тройные бэктики, используем 4 бэктика
    fence = "````" if "```" in content else "```"

    if suffix.lower() in {".html", ".xml", ".svg", ".md"}:
        header = f"<!-- path: {rel_posix} -->"
    elif suffix.lower() in {".js", ".ts", ".jsx", ".tsx", ".rs", ".c", ".cpp", ".java", ".css"}:
        header = f"// path: {rel_posix}"
    else:
        header = f"# path: {rel_posix}"

    body = content.rstrip("\n")
    return f"{fence}{lang}\n{header}\n{body}\n{fence}"


def pack_project(project_dir: Path) -> tuple[Path, int, int]:
    project_name = project_dir.name
    output_filename = f"{project_name}.md"
    output_path = project_dir / output_filename

    collected_files: list[Path] = []
    for path in sorted(project_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(project_dir)
        if _should_ignore(rel, output_filename):
            continue
        collected_files.append(rel)

    if not collected_files:
        raise ValueError(f"В папке проекта {project_dir} не найдено ни одного подходящего файла.")

    tree_str = _build_tree(project_name, collected_files)
    manifest_lines = [rel.as_posix() for rel in collected_files]

    blocks: list[str] = []
    skipped_binary = 0

    for rel in collected_files:
        full_path = project_dir / rel
        rel_posix = rel.as_posix()
        try:
            text = full_path.read_text(encoding="utf-8")
            blocks.append(_format_file_block(rel_posix, text, rel.suffix))
        except UnicodeDecodeError:
            # Бинарные или не-UTF8 файлы помечаем как [BINARY: ...]
            blocks.append(f"[BINARY: {rel_posix}]")
            skipped_binary += 1

    parts = [
        "[ARCH]",
        "```tree",
        tree_str,
        "```",
        "[/ARCH]",
        "",
        "[MANIFEST]",
        *manifest_lines,
        "[/MANIFEST]",
        "",
        *blocks,
        "",
    ]

    output_path.write_text("\n".join(parts), encoding="utf-8", newline="\n")
    return output_path, len(collected_files), skipped_binary


def _choose_project(workspace: Path) -> Path:
    projects = sorted([p.name for p in workspace.iterdir() if p.is_dir()])

    print("=== Упаковка проекта в Markdown для ИИ ===")
    if projects:
        print("\nДоступные проекты в workspace:")
        for idx, name in enumerate(projects, start=1):
            print(f"  {idx}. {name}")
    else:
        print("\nВ папке workspace пока нет ни одной папки проекта.")

    raw = input("\nВведите название проекта (или номер из списка): ").strip()
    if not raw:
        raise ValueError("Название проекта не указано.")

    # Можно ввести как имя папки, так и её номер из списка
    if raw.isdigit() and projects:
        index = int(raw) - 1
        if 0 <= index < len(projects):
            raw = projects[index]

    project_dir = (workspace / raw).resolve()
    if workspace.resolve() not in project_dir.parents or not project_dir.is_dir():
        raise FileNotFoundError(f"Папка проекта не найдена: {workspace / raw}")

    return project_dir


def main():
    root = Path(__file__).resolve().parent
    workspace = root / "workspace"

    if not workspace.exists():
        raise FileNotFoundError(
            f"Не найдена папка workspace:\n{workspace}\n"
            "Создайте её рядом со start_edit.py."
        )

    project_dir = _choose_project(workspace)
    output_path, total, binary_count = pack_project(project_dir)

    print(f"\nГОТОВО: упаковано файлов: {total} (из них бинарных: {binary_count})")
    print(f"Итоговый файл: {output_path}")


def _wait_before_exit():
    if sys.stdin is not None and sys.stdin.isatty():
        try:
            input("\nНажмите Enter, чтобы закрыть окно...")
        except (EOFError, KeyboardInterrupt):
            pass


if __name__ == "__main__":
    try:
        main()
        _wait_before_exit()
    except KeyboardInterrupt:
        print("\nОШИБКА: выполнение прервано пользователем.", file=sys.stderr)
        _wait_before_exit()
        raise SystemExit(130)
    except Exception as exc:
        print("\nОШИБКА: упаковка проекта не выполнена.", file=sys.stderr)
        print(f"Причина: {type(exc).__name__}: {exc}", file=sys.stderr)
        print("\nПодробности для диагностики:", file=sys.stderr)
        traceback.print_exc()
        _wait_before_exit()
        raise SystemExit(1)

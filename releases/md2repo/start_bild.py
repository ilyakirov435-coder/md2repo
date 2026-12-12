"""Сборка проекта из workspace/input.md с поддержкой расширений и понятным выводом ошибок."""

import ctypes
import html
import importlib.util
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import sys
import traceback

from parser import parse_input


def is_admin() -> bool:
    """Проверяет, запущен ли скрипт с правами администратора."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def elevate() -> None:
    """Перезапускает скрипт с запросом прав администратора (UAC)."""
    params = " ".join(f'"{arg}"' for arg in sys.argv)
    rc = ctypes.windll.shell32.ShellExecuteW(
        None,
        "runas",
        sys.executable,
        params,
        None,
        1,
    )
    if int(rc) <= 32:
        raise RuntimeError(
            "Не удалось получить права администратора (UAC отклонён или недоступен)."
        )


def clean_copied_text(text: str) -> str:
    """Очищает текст от HTML-сущностей, лишних пустых строк и экранирования Markdown."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = html.unescape(text)

    lines = text.splitlines()
    odd_lines = lines[1::2]
    if len(lines) > 4 and odd_lines and sum(1 for line in odd_lines if line == "") >= len(odd_lines) * 0.8:
        lines = lines[::2]
    text = "\n".join(lines)

    text = re.sub(r"\\([\\`*_{}\[\]()#+\-.!])", r"\1", text)
    return text


def _validate_path(value):
    posix = PurePosixPath(value)
    windows = PureWindowsPath(value)
    if (
        not value
        or posix.is_absolute()
        or windows.is_absolute()
        or windows.drive
        or ".." in posix.parts
        or ".." in windows.parts
    ):
        raise ValueError(f"небезопасный путь: {value!r}")
    return Path(*posix.parts)


def _load_enabled_extensions(ext_root: Path) -> list[str]:
    """Читает extension/config.txt и возвращает список включённых расширений по порядку."""
    config_file = ext_root / "config.txt"
    if not ext_root.exists():
        ext_root.mkdir(parents=True, exist_ok=True)
    if not config_file.is_file():
        config_file.write_text(
            "# Формат: <имя_папки_расширения> <on|off>\n",
            encoding="utf-8",
            newline="\n",
        )
        return []

    enabled = []
    for line_num, raw_line in enumerate(config_file.read_text(encoding="utf-8-sig").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) != 2 or parts[1].lower() not in {"on", "off"}:
            raise ValueError(
                f"Ошибка в {config_file} (строка {line_num}): {raw_line!r}. "
                "Ожидается формат: <имя_расширения> <on|off>"
            )
        name, state = parts[0], parts[1].lower()
        if state == "on":
            enabled.append(name)
    return enabled


def _run_extensions(ext_root: Path, context: dict) -> None:
    """Запускает все расширения со статусом on из extension/config.txt."""
    enabled = _load_enabled_extensions(ext_root)
    if not enabled:
        return

    print("\nЗапуск расширений:")
    for name in enabled:
        ext_dir = (ext_root / name).resolve()
        if ext_root.resolve() not in ext_dir.parents or not ext_dir.is_dir():
            raise FileNotFoundError(f"Не найдена папка расширения '{name}': {ext_dir}")

        entry = ext_dir / "plugin.py"
        if not entry.is_file():
            raise FileNotFoundError(
                f"В расширении '{name}' отсутствует точка входа {entry}"
            )

        spec = importlib.util.spec_from_file_location(f"builder_ext_{name}", entry)
        if spec is None or spec.loader is None:
            raise ImportError(f"Не удалось загрузить модуль расширения: {entry}")

        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        if not hasattr(module, "run") or not callable(module.run):
            raise AttributeError(
                f"В {entry} должна быть определена функция run(context)"
            )

        print(f"  -> [{name}] выполняется...")
        module.run(context)
        print(f"  -> [{name}] готово")


def main():
    root = Path(__file__).resolve().parent
    workspace = root / "workspace"
    ext_root = root / "extension"
    source = workspace / "input.md"

    if not workspace.exists():
        raise FileNotFoundError(
            f"Не найдена папка workspace:\n{workspace}\n"
            "Создайте её рядом со start_bild.py."
        )
    if not source.is_file():
        raise FileNotFoundError(
            f"Не найден входной файл:\n{source}\n"
            "Поместите файл с описанием проекта в workspace и назовите его input.md."
        )

    try:
        raw_text = source.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"Файл {source} не является корректным UTF-8. "
            "Сохраните input.md в кодировке UTF-8."
        ) from exc

    clean_text = clean_copied_text(raw_text)
    project, files = parse_input(clean_text)
    project_path = _validate_path(project)
    out_dir = (workspace / project_path).resolve()

    # Проверяем все пути до записи, чтобы ошибка не оставляла частично собранный проект.
    prepared = []
    for rel, content in files:
        rel_path = _validate_path(rel)
        destination = (out_dir / rel_path).resolve()
        if destination != out_dir and out_dir not in destination.parents:
            raise ValueError(f"Путь выходит за пределы папки проекта: {rel!r}")
        prepared.append((destination, content))

    for destination, content in prepared:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8", newline="\n")

    print(f"\nГОТОВО: создано файлов: {len(prepared)}")
    print(f"Папка проекта: {out_dir}")

    context = {
        "project": project,
        "out_dir": out_dir,
        "workspace": workspace,
        "root": root,
        "files": files,
        "raw_text": clean_text,
    }
    _run_extensions(ext_root, context)


def _wait_before_exit():
    if sys.stdin is not None and sys.stdin.isatty():
        try:
            input("\nНажмите Enter, чтобы закрыть окно...")
        except (EOFError, KeyboardInterrupt):
            pass


if __name__ == "__main__":
    try:
        if not is_admin():
            elevate()
            raise SystemExit(0)
        main()
        _wait_before_exit()
    except KeyboardInterrupt:
        print("\nОШИБКА: выполнение прервано пользователем.", file=sys.stderr)
        _wait_before_exit()
        raise SystemExit(130)
    except Exception as exc:
        print("\nОШИБКА: сборка проекта не выполнена.", file=sys.stderr)
        print(f"Причина: {type(exc).__name__}: {exc}", file=sys.stderr)
        print("\nПодробности для диагностики:", file=sys.stderr)
        traceback.print_exc()
        _wait_before_exit()
        raise SystemExit(1)

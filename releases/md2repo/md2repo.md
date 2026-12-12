[ARCH]
```tree
md2repo/
├─ extension/
│  └─ config.txt
├─ workspace/
│  ├─ .gitkeep
│  └─ input.md
├─ parser.py
├─ skill_bilder.md
├─ start_bild.py
└─ start_edit.py
```
[/ARCH]

[MANIFEST]
extension/config.txt
parser.py
skill_bilder.md
start_bild.py
start_edit.py
workspace/.gitkeep
workspace/input.md
[/MANIFEST]

```
# path: extension/config.txt

```
````py
# path: parser.py
"""Парсер ответа ИИ-разработчика в формате ai-answer-form v1.1."""

from pathlib import PurePosixPath, PureWindowsPath
import re


_ARCH_RE = re.compile(r"\[ARCH\](.*?)\[/ARCH\]", re.DOTALL)
_TREE_RE = re.compile(r"(`{3,})tree[ \t]*\n(.*?)\n[ \t]*\1[ \t]*", re.DOTALL)
_SECTION_RE = re.compile(r"\[(ARCH|MANIFEST|NOTES)\].*?\[/\1\]", re.DOTALL)
_FILE_RE = re.compile(r"^\s*\[FILE:\s*(.+?)\]\s*$")
_BINARY_RE = re.compile(r"^\s*\[BINARY:\s*(.+?)\]\s*$")
_PLACEHOLDER_RE = re.compile(r"^\s*\[PLACEHOLDER:\s*(.+?)\]\s*$")
_TAG_RE = re.compile(
    r"^\s*\[(?:FILE:\s*.+?|BINARY:\s*.+?|PLACEHOLDER:\s*.+?|NOTES|ARCH|MANIFEST)\]\s*$"
)
_PATH_COMMENT_RE = re.compile(r"^\s*\\?(?://|#|--|;|%)\s*path:\s*(.+?)\s*$")
_PATH_HTML_RE = re.compile(r"^\s*<!--\s*path:\s*(.+?)\s*-->\s*$")


def _match_fence_open(line: str):
    stripped = line.strip()
    if not stripped.startswith("```"):
        return None
    backticks = len(stripped) - len(stripped.lstrip("`"))
    lang = stripped[backticks:].strip()
    if "`" in lang or " " in lang or "\t" in lang:
        return None
    return backticks, lang


def _is_fence_close(line: str, min_len: int) -> bool:
    stripped = line.strip()
    return len(stripped) >= min_len and set(stripped) == {"`"}


def _safe_relative_path(value: str) -> str:
    value = value.strip()
    posix = PurePosixPath(value)
    windows = PureWindowsPath(value)
    if not value or posix.is_absolute() or windows.is_absolute() or windows.drive:
        raise ValueError(f"unsafe path: {value!r}")
    if ".." in posix.parts or ".." in windows.parts:
        raise ValueError(f"unsafe path: {value!r}")
    return value


def _extract_project(text: str) -> str:
    match = _ARCH_RE.search(text)
    if not match:
        raise ValueError("no [ARCH] section in input")
    tree_match = _TREE_RE.search(match.group(1))
    if not tree_match:
        raise ValueError("no ```tree block in [ARCH]")
    tree_lines = [line for line in tree_match.group(2).splitlines() if line.strip()]
    if not tree_lines:
        raise ValueError("empty tree block")
    project = re.sub(r"^[├└│─\s]+", "", tree_lines[0]).strip().rstrip("/\\")
    if not project or project in {".", ".."} or "/" in project or "\\" in project:
        raise ValueError(f"unsafe project name: {project!r}")
    return project


def _strip_sections(text: str) -> str:
    return _SECTION_RE.sub("", text)


def _extract_path(body: str):
    lines = body.splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    if not lines:
        return None, body

    first_line = lines[0].strip()
    # Убираем случайный экранирующий слэш перед # или $ в конце
    cleaned_first = first_line.lstrip("\\")
    match = _PATH_COMMENT_RE.match(cleaned_first) or _PATH_HTML_RE.match(cleaned_first)
    if not match:
        return None, body

    path = match.group(1).strip()
    rest = lines[1:]
    if rest and not rest[0].strip():
        rest.pop(0)
    return path, "\n".join(rest)


def _scan(text: str):
    lines = text.splitlines()
    i = 0
    pending = None

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("[FILE:") and stripped.endswith("]"):
            if pending is not None:
                raise ValueError(f"file marker without content: {pending}")
            pending = _safe_relative_path(stripped[6:-1])
            i += 1
            continue

        if (stripped.startswith("[BINARY:") or stripped.startswith("[PLACEHOLDER:")) and stripped.endswith("]"):
            if pending is not None:
                raise ValueError(f"file marker without content: {pending}")
            inner = stripped.split(":", 1)[1][:-1]
            yield _safe_relative_path(inner), ""
            i += 1
            continue

        opening = _match_fence_open(line)
        if opening is not None:
            fence_len, _ = opening
            body_lines = []
            i += 1
            while i < len(lines):
                if _is_fence_close(lines[i], fence_len):
                    break
                body_lines.append(lines[i])
                i += 1
            if i >= len(lines):
                raise ValueError(f"unclosed fenced block starting near: {line!r}")

            body = "\n".join(body_lines)
            comment_path, content = _extract_path(body)
            path = pending if pending is not None else comment_path
            if not path:
                raise ValueError(f"no path for fenced block: {body[:80]!r}")
            yield _safe_relative_path(path), content
            pending = None
            i += 1
            continue

        if pending is not None:
            body_lines = []
            while i < len(lines):
                cur = lines[i].strip()
                if (
                    cur in {"[NOTES]", "[ARCH]", "[MANIFEST]"}
                    or cur.startswith(("[FILE:", "[BINARY:", "[PLACEHOLDER:"))
                    or _match_fence_open(lines[i]) is not None
                ):
                    break
                body_lines.append(lines[i])
                i += 1
            while body_lines and not body_lines[0].strip():
                body_lines.pop(0)
            while body_lines and not body_lines[-1].strip():
                body_lines.pop()
            yield pending, "\n".join(body_lines)
            pending = None
            continue

        i += 1

    if pending is not None:
        raise ValueError(f"file marker without content: {pending}")


def parse_input(text: str):
    """Извлекает имя проекта и пары (относительный путь, содержимое файлов)."""
    project = _extract_project(text)
    files = list(_scan(_strip_sections(text)))
    if not files:
        raise ValueError("no file blocks found")
    paths = [path for path, _ in files]
    if len(paths) != len(set(paths)):
        raise ValueError("duplicate file paths")
    return project, files
````
````md
<!-- path: skill_bilder.md -->
\# SKILL: ai-answer-form (v1.1)



\## Назначение

Ответ ИИ-разработчика должен собираться в проект на диск \*\*без ручного вмешательства\*\*. Парсер читает путь к файлу из первой строки содержимого блока кода (или из маркера `\[FILE: …]`). Нарушение формы = файл не создан или создан не туда.



\## Обязательная структура ответа

1\. `\[ARCH]` … `\[/ARCH]` — дерево проекта, ровно один fenced-блок `tree`.

2\. `\[MANIFEST]` … `\[/MANIFEST]` — опционально, плоский список путей (машинная сверка).

3\. Блоки файлов — по одному на файл, в порядке листьев `\[ARCH]`.

4\. `\[NOTES]` … `\[/NOTES]` — опционально, свободный текст; парсер игнорирует.



Между тегом и следующим за ним fenced-блоком не должно быть текста.



\## Теги

\- `\[ARCH]` … `\[/ARCH]` — дерево проекта; внутри один fenced-блок `tree`, `#`-комментарии в конце строк — краткое назначение.

\- `\[MANIFEST]` … `\[/MANIFEST]` — \*\*без fenced-обёртки\*\*, только пути по одному в строке, без префиксов и комментариев.

\- `\[FILE: path]` — аварийный маркер пути для блока \*\*без\*\* первой строки-комментария. Только если иначе никак (JSON, бинарь-текст, сложный MD). При наличии `\[FILE: …]` он \*\*главный\*\*.

\- `\[BINARY: path]` — бинарный ассет: только объявление, без тела.

\- `\[PLACEHOLDER: path]` — пустой файл-заглушка; только с явного разрешения в задаче.

\- `\[NOTES]` … `\[/NOTES]` — свободный текст, парсер игнорирует.



\## Источник истины для пути

Первая строка содержимого fenced-блока — комментарий:



&#x20;   <префикс> path: <относительный/путь/файла>



| Язык / тип | Префикс | Пример |

|---|---|---|

| Rust, Java, Kotlin, JS, TS, C, C++, Go, Scala, Swift, Dart, Groovy, `.gitignore` | `//` или `#` для `.gitignore` | `// path: src/main.rs` |

| Python, Shell, YAML, TOML, properties, Ruby, Dockerfile, `.gitignore` | `#` | `# path: Cargo.toml` |

| SQL, Lua, Haskell | `--` | `-- path: db/schema.sql` |

| HTML, XML, SVG, Markdown | `<!-- -->` | `<!-- path: README.md -->` |

| INI, Lisp | `;` | `; path: cfg/app.ini` |

| TeX, Erlang | `%` | `% path: doc/main.tex` |

| JSON, бинарь, иное без строчных комментариев | `\[FILE: path]` перед блоком | `\[FILE: core/dsl.json]` |



Если есть `\[FILE: …]` — он главный, комментарий внутри не обязателен. Если `\[FILE:]` нет — первая строка блока \*\*обязана\*\* быть комментарием-путём.



\## Жёсткие правила

1\. \*\*Один файл — один блок. Один блок — один файл.\*\*

2\. Содержимое блока — \*\*полный\*\* файл. Запрещены `...`, «остальное без изменений», «аналогично выше», сокращения.

3\. Внутри fenced-блока — только содержимое файла (первая строка-путь — часть содержимого). Никаких пояснений внутри.

4\. Язык fenced-блока обязателен и соответствует расширению (`rs`, `py`, `json`, `md`, `toml`, `gradle`, `html` и т.п.). Для бинаря язык не используется — только `\[BINARY: path]`.

5\. Путь всегда \*\*относительный\*\* от корня проекта, разделитель `/`, без `..`, без ведущего `/`, без диска.

6\. Путь идентичен \*\*символ-в-символ\*\* в трёх местах: `\[ARCH]` (лист дерева), `\[MANIFEST]` (если есть) и первая строка-комментарий / `\[FILE: …]`. Расхождение = ошибка.

7\. Бинарь (`.png`, `.jpg`, `.jar`, `.bin`, архивы) — только `\[BINARY: path]`, без тела.

8\. Неизменяемые существующие файлы не повторяй телом — укажи в `\[NOTES]` строкой `keep: path`.

9\. Если файл не влезает в один блок — не дроби его; раздели задачу на несколько файлов.

10\. Порядок блоков совпадает с порядком листьев `\[ARCH]` (сверху вниз, слева направо).

11\. \*\*Вложенные ограждения.\*\* Если содержимое файла содержит ` ``` `, внешний fenced-блок обязан быть \*\*строго длиннее\*\*: минимум ` ```` ` (4 обратные кавычки) при любом числе внутренних; при 4+ внутренних — внешний ещё на одну больше. Закрывающий fence — только с длиной ≥ открывающего.

12\. \*\*Альтернатива для сложных файлов.\*\* Для `.md` с блоками кода, `.json`, `.yaml` и подобных разрешено отправлять файл \*\*без fenced-обёртки\*\*:

&#x20;   ```

&#x20;   \[FILE: path]



&#x20;   <полное содержимое файла до следующего \[FILE:]/\[BINARY:]/\[PLACEHOLDER:]/\[NOTES] или EOF>

&#x20;   ```

13\. \*\*Приоритет маркеров.\*\* `\[FILE: path]` > первая строка-комментарий > `\[ARCH]`/`\[MANIFEST]` (проверочные). При расхождении парсер пишет по главному и предупреждает.

14\. \*\*Самопроверка на ` ``` `.\*\* Перед отправкой просканируй каждый блок на ` ``` ` внутри — если есть, применяй правило 11 или 12.

15\. \*\*`\[MANIFEST]` — без fence.\*\* Только пути построчно.

16\. \*\*Markdown с кодом.\*\* Внутри `.md` для блоков кода используй \*\*отступные\*\* блоки (4 пробела), а не ` ``` ` — внешний ` ```md ` не порвётся. Inline-код в одинарных backticks безопасен.

17\. \*\*`.gitignore`\*\* — префикс `#`.

18\. \*\*Путь для `.md`\*\* — первой строкой \*\*внутри\*\* блока `<!-- path: … -->`, затем заголовок и текст. Не снаружи.



\## Пример корректного ответа



&#x20;   \[ARCH]

&#x20;   ```tree

&#x20;   notepad/

&#x20;   ├─ Cargo.toml      # манифест

&#x20;   ├─ .gitignore      # игнор target

&#x20;   ├─ README.md       # описание

&#x20;   └─ src/

&#x20;      ├─ main.rs      # точка входа

&#x20;      └─ buffer.rs    # буфер

&#x20;   ```

&#x20;   \[/ARCH]



&#x20;   \[MANIFEST]

&#x20;   Cargo.toml

&#x20;   .gitignore

&#x20;   README.md

&#x20;   src/main.rs

&#x20;   src/buffer.rs

&#x20;   \[/MANIFEST]



&#x20;   ```toml

&#x20;   # path: Cargo.toml

&#x20;   \[package]

&#x20;   name = "notepad"

&#x20;   version = "0.1.0"

&#x20;   edition = "2021"



&#x20;   \[dependencies]

&#x20;   ```



&#x20;   ```gitignore

&#x20;   # path: .gitignore

&#x20;   /target

&#x20;   notepad

&#x20;   notepad.exe

&#x20;   ```



&#x20;   ```md

&#x20;   <!-- path: README.md -->

&#x20;   # Блокнот



&#x20;   ## Сборка



&#x20;       cargo run --release



&#x20;   Команда `help` — список команд.

&#x20;   ```



&#x20;   ```rust

&#x20;   // path: src/main.rs

&#x20;   fn main() {

&#x20;       println!("hello");

&#x20;   }

&#x20;   ```



&#x20;   ```rust

&#x20;   // path: src/buffer.rs

&#x20;   #\[derive(Default)]

&#x20;   pub struct Buffer {

&#x20;       lines: Vec<String>,

&#x20;   }

&#x20;   ```



\## Проверка перед отправкой

\- \[ ] `\[ARCH]` есть, ровно один `tree`-блок.

\- \[ ] `\[MANIFEST]` (если есть) — без fence, только пути.

\- \[ ] У каждого блока файла первая строка — комментарий-путь \*\*или\*\* перед блоком `\[FILE: path]`.

\- \[ ] Ни одного `...` / «остальное» / пояснений внутри блоков.

\- \[ ] В `.md` нет ` ``` ` внутри (только отступные блоки или inline).

\- \[ ] Нет вложенных ` ``` ` без более длинного внешнего fence.

\- \[ ] Все пути из блоков присутствуют в `\[ARCH]` и совпадают посимвольно.

\- \[ ] Бинарь — только `\[BINARY: path]`.

\- \[ ] Нет листьев `\[ARCH]` без блока (кроме `keep:` в `\[NOTES]`, `\[BINARY]`, `\[PLACEHOLDER]`).

\- \[ ] Порядок блоков = порядок листьев `\[ARCH]`.
````
```py
# path: start_bild.py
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
```
````py
# path: start_edit.py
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
````
```
# path: workspace/.gitkeep

```
```md
<!-- path: workspace/input.md -->

```

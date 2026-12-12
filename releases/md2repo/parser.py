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

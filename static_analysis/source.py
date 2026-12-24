"""Select Python sources and copy them to a disposable analysis view."""

import io
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import tokenize


EXCLUDED_DIRECTORIES = {
    ".git", ".hg", ".svn", ".venv", "venv", "env", "__pycache__",
    "node_modules", "site-packages", "dist", "build", ".tox", ".nox",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "vendor", "vendored",
}
SUPPRESSION = re.compile(r"\b(noqa|nosec|nosonar)\b|pylint\s*:|ruff\s*:", re.I)
ENCODING = re.compile(r"^([ \t\f]*#.*?coding[:=][ \t]*)[-\w.]+")


def _is_link(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _check_file(root, path):
    relative = path.relative_to(root)
    try:
        resolved = path.resolve(strict=True)
    except OSError as error:
        raise ValueError(f"Source file is unavailable: {relative.as_posix()}") from error
    parents = (parent for parent in path.parents if parent != root and parent.is_relative_to(root))
    if (
        resolved != path
        or not path.is_file()
        or _is_link(path)
        or any(_is_link(parent) for parent in parents)
    ):
        raise ValueError(f"Source file must be a regular file in the source tree: {relative.as_posix()}")
    return relative.as_posix()


def _raise_walk_error(error):
    raise error


def production_files(root, selections):
    """Honor explicit files, or use Python files under the provided source directory."""
    if selections:
        paths = []
        for name in selections:
            relative = Path(name)
            if (
                relative.anchor
                or PureWindowsPath(name).anchor
                or ".." in relative.parts
                or any(":" in part for part in relative.parts)
                or relative.suffix.lower() != ".py"
            ):
                raise ValueError(f"Expected a relative .py path: {name}")
            paths.append(root / relative)
    else:
        paths = []
        for directory, folders, names in os.walk(root, onerror=_raise_walk_error):
            parent = Path(directory)
            folders[:] = [
                name for name in folders
                if name.casefold() not in EXCLUDED_DIRECTORIES and not _is_link(parent / name)
            ]
            paths.extend(
                parent / name for name in names
                if Path(name).suffix.lower() == ".py" and not _is_link(parent / name)
            )
    return sorted({_check_file(root, path) for path in paths})


def _analysis_text(data):
    """Normalize encoding and tool directives while preserving source line numbers."""
    encoding, header = tokenize.detect_encoding(io.BytesIO(data).readline)
    source = data.decode(encoding).replace("\r\n", "\n").replace("\r", "\n")
    # Match tokenize's physical lines even when a string contains U+2028 or form feed.
    lines = io.StringIO(source).readlines()
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type == tokenize.COMMENT and SUPPRESSION.search(token.string):
                index = token.start[0] - 1
                lines[index] = lines[index][:token.start[1]] + "# quality suppression removed" + lines[index][token.end[1]:]
    except (tokenize.TokenError, SyntaxError):
        # Preserve malformed source so analyzers can report the parse failure.
        pass
    for index in range(len(header)):
        lines[index] = ENCODING.sub(r"\g<1>utf-8", lines[index], count=1)
    return "".join(lines)


def prepare_view(root, view, files):
    """Copy the selected sources without importing or changing the original files."""
    for relative in files:
        source = root / relative
        target = view / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            text = _analysis_text(source.read_bytes())
        except (LookupError, SyntaxError, UnicodeError) as error:
            raise ValueError(f"Cannot decode the source file: {relative}") from error
        target.write_text(text, encoding="utf-8", newline="\n")

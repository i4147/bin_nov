#!/data/data/com.termux/files/usr/bin/env python
import re
from dataclasses import dataclass, field
from pathlib import Path

import libcst as cst


OUTPUT_DIR: str = "output"
CLASSES_DIR: Path = Path(OUTPUT_DIR).joinpath("classes")
FUNCTIONS_DIR: Path = Path(OUTPUT_DIR).joinpath("functions")
CONST_DIR: Path = Path(OUTPUT_DIR).joinpath("const")
EXCLUDE_DIRS: set[str] = {
    "test",
    "tests",
    "example",
    "examples",
    "output",
    "build",
    "dist",
    "node_modules",
    "venv",
    "env",
    "site-packages",
    "__pycache__",
    ".git",
    ".tox",
    ".mypy_cache",
    ".pytest_cache",
    ".eggs",
}
_UNSAFE_CHARS: re.Pattern[str] = re.compile(r"[^0-9A-Za-z_.-]")


def _resolve_max_workers() -> int:
    import os

    cpu_total: int = os.cpu_count() or 1
    configured: object = None
    try:
        from dh import MAX_WORKERS as dh_max_workers

        configured = dh_max_workers
    except Exception:
        configured = None
    value: int = cpu_total
    if isinstance(configured, int) and not isinstance(configured, bool) and configured > 0:
        value = configured
    return max(1, min(value, max(cpu_total * 4, 8)))


MAX_WORKERS: int = _resolve_max_workers()


def is_python_script(path: Path) -> bool:
    if path.suffix == ".py":
        return True
    try:
        with open(path, "rb") as f:
            first_line: bytes = f.readline(512)
    except OSError:
        return False
    text: str = first_line.decode("utf-8", errors="ignore").strip()
    return text.startswith("#!") and "python" in text.lower()


def is_excluded_dir(name: str) -> bool:
    return name.startswith(".") or name.lower() in EXCLUDE_DIRS


def is_virtualenv(path: Path) -> bool:
    try:
        return path.joinpath("pyvenv.cfg").is_file()
    except OSError:
        return False


def _resolve_path(path: Path) -> Path | None:
    try:
        return path.resolve()
    except OSError:
        return None


def collect_files(inputs: list[str]) -> tuple[list[Path], list[str]]:
    import os

    files: list[Path] = []
    warnings: list[str] = []
    seen: set[Path] = set()
    output_root: Path | None = _resolve_path(Path(OUTPUT_DIR))
    for raw_input in inputs:
        candidate_input: Path = Path(raw_input)
        resolved: Path | None = _resolve_path(candidate_input)
        if resolved is None:
            warnings.append(f"{raw_input}: could not resolve path")
            continue
        if not resolved.exists():
            warnings.append(f"{raw_input}: path does not exist")
            continue
        discovered: list[Path] = []
        if resolved.is_file():
            if is_python_script(resolved):
                discovered.append(resolved)
            else:
                warnings.append(f"{raw_input}: not a Python script")
        elif resolved.is_dir():
            for root, dirs, fnames in os.walk(resolved, followlinks=False):
                root_path: Path = Path(root)
                kept_dirs: list[str] = []
                for directory_name in sorted(dirs):
                    if is_excluded_dir(directory_name):
                        continue
                    child: Path = root_path.joinpath(directory_name)
                    if is_virtualenv(child):
                        continue
                    child_resolved: Path | None = _resolve_path(child)
                    if output_root is not None and child_resolved == output_root:
                        continue
                    kept_dirs.append(directory_name)
                dirs[:] = kept_dirs
                for fname in sorted(fnames):
                    file_path: Path = root_path.joinpath(fname)
                    if is_python_script(file_path):
                        discovered.append(file_path)
        else:
            warnings.append(f"{raw_input}: not a regular file or directory")
            continue
        for file_path in discovered:
            key: Path | None = _resolve_path(file_path)
            if key is None:
                warnings.append(f"{file_path}: could not resolve path")
                continue
            if key in seen:
                continue
            seen.add(key)
            files.append(key)
    return files, warnings


def is_constant_name(name: str) -> bool:
    if not name.isidentifier():
        return False
    if name.startswith("__") and name.endswith("__"):
        return False
    return name.isupper()


def sanitize_component(name: str) -> str:
    import os

    safe: str = _UNSAFE_CHARS.sub("_", name.replace(os.sep, "_").replace("/", "_"))
    return safe or "_"


def names_from_target(target: cst.BaseExpression) -> list[str]:
    if isinstance(target, cst.Name):
        return [target.value]
    if isinstance(target, (cst.Tuple, cst.List)):
        collected: list[str] = []
        for element in target.elements:
            if not isinstance(element, cst.Element):
                return []
            nested: list[str] = names_from_target(element.value)
            if not nested:
                return []
            collected.extend(nested)
        return collected
    return []


class EntityExtractor(cst.CSTVisitor):
    def __init__(self, module: cst.Module) -> None:
        self.module: cst.Module = module
        self.classes: dict[str, str] = {}
        self.funcs: dict[str, str] = {}
        self.consts: dict[str, str] = {}
        self.skipped: int = 0
        self._block_depth: int = 0

    def visit_IndentedBlock(self, node: cst.IndentedBlock) -> bool:
        del node
        self._block_depth += 1
        return True

    def leave_IndentedBlock(self, original_node: cst.IndentedBlock) -> None:
        del original_node
        self._block_depth -= 1

    def visit_ClassDef(self, node: cst.ClassDef) -> bool:
        if self._block_depth == 0:
            self.classes[node.name.value] = self.module.code_for_node(node)
        else:
            self.skipped += 1
        return True

    def visit_FunctionDef(self, node: cst.FunctionDef) -> bool:
        if self._block_depth == 0:
            self.funcs[node.name.value] = self.module.code_for_node(node)
        else:
            self.skipped += 1
        return True

    def _record_constants(self, node: cst.CSTNode, names: list[str]) -> None:
        if not names:
            return
        if not all(is_constant_name(name) for name in names):
            return
        source: str = self.module.code_for_node(node)
        for name in names:
            self.consts[name] = source

    def visit_Assign(self, node: cst.Assign) -> bool:
        if self._block_depth == 0:
            names: list[str] = []
            for target in node.targets:
                names.extend(names_from_target(target.target))
            self._record_constants(node, names)
        return False

    def visit_AnnAssign(self, node: cst.AnnAssign) -> bool:
        if self._block_depth == 0:
            self._record_constants(node, names_from_target(node.target))
        return False

    def visit_AugAssign(self, node: cst.AugAssign) -> bool:
        if self._block_depth == 0:
            self._record_constants(node, names_from_target(node.target))
        return False


@dataclass
class ExtractionResult:
    path: Path
    classes: dict[str, str] = field(default_factory=dict)
    functions: dict[str, str] = field(default_factory=dict)
    constants: dict[str, str] = field(default_factory=dict)
    skipped: int = 0
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


def read_source(path: Path) -> tuple[str | None, list[str], str | None]:
    warnings: list[str] = []
    try:
        raw: bytes = path.read_bytes()
    except OSError as exc:
        return None, warnings, f"read failed: {exc}"
    try:
        return raw.decode("utf-8"), warnings, None
    except UnicodeDecodeError:
        warnings.append("invalid UTF-8; decoded with replacement characters")
        return raw.decode("utf-8", errors="replace"), warnings, None


def extract_from_file(path: Path) -> ExtractionResult:
    source: str | None
    warnings: list[str]
    read_error: str | None
    source, warnings, read_error = read_source(path)
    if source is None:
        return ExtractionResult(path=path, warnings=warnings, error=read_error)
    try:
        tree: cst.Module = cst.parse_module(source)
    except cst.ParserSyntaxError as exc:
        return ExtractionResult(path=path, warnings=warnings, error=f"parse failed: {exc}")
    except Exception as exc:
        return ExtractionResult(
            path=path,
            warnings=warnings,
            error=f"parse failed: {type(exc).__name__}: {exc}",
        )
    extractor: EntityExtractor = EntityExtractor(tree)
    try:
        tree.visit(extractor)
    except Exception as exc:
        return ExtractionResult(
            path=path,
            warnings=warnings,
            error=f"visit failed: {type(exc).__name__}: {exc}",
        )
    return ExtractionResult(
        path=path,
        classes=extractor.classes,
        functions=extractor.funcs,
        constants=extractor.consts,
        skipped=extractor.skipped,
        warnings=warnings,
    )


def build_source_key(path: Path, used_keys: set[str]) -> str:
    resolved: Path | None = _resolve_path(path)
    if resolved is None:
        resolved = path
    parts: list[str]
    try:
        parts = list(resolved.relative_to(Path.cwd().resolve()).parts)
    except (ValueError, OSError):
        parts = [part for part in resolved.parts if part != resolved.anchor]
    if parts:
        suffix: str = Path(parts[-1]).suffix
        if suffix:
            parts[-1] = parts[-1][: -len(suffix)]
    base: str = "__".join(sanitize_component(part) for part in parts) or "module"
    key: str = base
    counter: int = 1
    while key in used_keys:
        key = f"{base}__{counter}"
        counter += 1
    used_keys.add(key)
    return key


def reset_directory(directory: Path) -> list[str]:
    import shutil

    errors: list[str] = []
    try:
        if directory.exists():
            shutil.rmtree(directory)
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        errors.append(f"{directory}: {exc}")
    return errors


def write_entity(
    directory: Path,
    source_key: str,
    name: str,
    src: str,
    used_paths: set[Path],
) -> str | None:
    target_dir: Path = directory.joinpath(source_key)
    safe_name: str = sanitize_component(name)
    fpath: Path = target_dir.joinpath(f"{safe_name}.py")
    counter: int = 1
    while fpath in used_paths:
        fpath = target_dir.joinpath(f"{safe_name}_{counter}.py")
        counter += 1
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        fpath.write_text(src.rstrip() + "\n", encoding="utf-8")
    except OSError as exc:
        return f"{fpath}: {exc}"
    used_paths.add(fpath)
    return None


def count_entities(entities: dict[str, dict[str, str]]) -> int:
    return sum(len(group) for group in entities.values())


def main() -> int:
    import multiprocessing as mp
    import sys

    inputs: list[str] = sys.argv[1:] or ["."]
    files: list[Path]
    discovery_warnings: list[str]
    files, discovery_warnings = collect_files(inputs)
    for warning in discovery_warnings:
        print(f"Warning: {warning}", file=sys.stderr)
    if not files:
        print("No Python files found.")
        return 0

    errors: list[str] = []
    warnings: list[str] = []
    for directory in (CLASSES_DIR, FUNCTIONS_DIR, CONST_DIR):
        errors.extend(reset_directory(directory))

    all_classes: dict[str, dict[str, str]] = {}
    all_funcs: dict[str, dict[str, str]] = {}
    all_consts: dict[str, dict[str, str]] = {}
    used_keys: set[str] = set()
    skipped_total: int = 0
    failed_files: int = 0

    with mp.Pool(MAX_WORKERS) as pool:
        for result in pool.imap_unordered(extract_from_file, files):
            for warning in result.warnings:
                warnings.append(f"{result.path}: {warning}")
            if result.error is not None:
                failed_files += 1
                errors.append(f"{result.path}: {result.error}")
                continue
            skipped_total += result.skipped
            if not (result.classes or result.functions or result.constants):
                continue
            key: str = build_source_key(result.path, used_keys)
            all_classes[key] = dict(result.classes)
            all_funcs[key] = dict(result.functions)
            all_consts[key] = dict(result.constants)

    used_paths: set[Path] = set()
    written: int = 0
    targets: tuple[tuple[Path, dict[str, dict[str, str]]], ...] = (
        (CLASSES_DIR, all_classes),
        (FUNCTIONS_DIR, all_funcs),
        (CONST_DIR, all_consts),
    )
    for directory, entities in targets:
        for source_key in sorted(entities):
            group: dict[str, str] = entities[source_key]
            for name in sorted(group):
                write_error: str | None = write_entity(directory, source_key, name, group[name], used_paths)
                if write_error is None:
                    written += 1
                else:
                    errors.append(write_error)

    for warning in warnings:
        print(f"Warning: {warning}", file=sys.stderr)
    for error in errors:
        print(f"Error: {error}", file=sys.stderr)

    print(f"Scanned files : {len(files)}")
    print(f"Failed files  : {failed_files}")
    print(f"Classes       : {count_entities(all_classes)}")
    print(f"Functions     : {count_entities(all_funcs)}")
    print(f"Constants     : {count_entities(all_consts)}")
    print(f"Skipped nested: {skipped_total}")
    print(f"Files written : {written}")
    print("Outputs saved to:", OUTPUT_DIR)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())

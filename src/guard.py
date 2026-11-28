"""Outbound-channel guard for the SAI (recruitment AI) module.

The guard enumerates every route and dependency under app/modules/sai and
asserts that none of them references a platform outbound client (mail, SMS,
or message push). Export is the only permitted way content leaves the module,
and only as a file, only after review approval.

Scope, stated exactly (M4): the guard scans the SAI module source plus
every local module the SAI code imports, traced transitively through the
import graph (AST-based, not a fixed directory list and not a route regex).
It does not scan the whole repository, it does not resolve dynamic imports
(importlib, __import__, exec/eval), and it does not inspect third-party or
installed packages. A forbidden token in a shared module that SAI imports
is a violation; a forbidden token in a module SAI never imports is out of
scope and is not claimed as checked.

Static imports (M15): ``from package import submodule`` resolves the
alias as a submodule too, not just the package, so a shared dependency
reached only through that form is still traced. A file the guard cannot
parse blocks the guard (GuardError naming the file) instead of being
silently skipped: fail-closed, never fail-open.

Package initialisation (M19): resolving a submodule also traces every
``__init__.py`` from the top package down to that submodule's own
package, because importing the submodule executes that initialisation
code — an outbound client hiding in a package ``__init__.py`` must be
scanned too.
"""

from __future__ import annotations

import ast
from pathlib import Path

SAI_ROOT = Path(__file__).resolve().parent.parent / "app" / "modules" / "sai"
REPO_ROOT = Path(__file__).resolve().parent.parent

# Any reference to a platform outbound client is a violation. The guard
# scans source text, so a commented-out import still counts: remove it.
FORBIDDEN_TOKENS = (
    "SmsClient",
    "EmailClient",
    "MessagePushClient",
    "WechatClient",
    "PushClient",
    "send_sms",
    "send_email",
    "send_wechat",
    "send_miniprogram_message",
    "send_message",
    "MailClient",
    "SmsSender",
)


class GuardError(Exception):
    """Guard failure: a file the guard must read cannot be parsed."""


def _parse(path: Path):
    """Parse one file. A file that cannot be parsed blocks the guard.

    Raises GuardError naming the file on SyntaxError or undecodable
    bytes: fail-closed, so a broken or evasive file can never pass by
    being silently skipped.
    """
    try:
        return ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError) as exc:
        raise GuardError("guard: cannot parse %s: %s" % (path, exc)) from exc


def _resolve_module(module: str, repo_root: Path):
    """Resolve a dotted module name to a .py file under repo_root, or None."""
    parts = module.split(".")
    candidates = [
        repo_root.joinpath(*parts).with_suffix(".py"),
        repo_root.joinpath(*parts, "__init__.py"),
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def _package_inits(target: Path, repo_root: Path) -> list:
    """Every __init__.py from the top package down to the target's own
    package (M19), top package first.

    Importing a submodule executes each enclosing package's __init__.py,
    so an outbound client hiding in one of them must be scanned too.
    Returns existing files only, never the target itself.
    """
    inits = []
    try:
        rel = target.relative_to(repo_root)
    except ValueError:
        return inits
    for depth in range(1, len(rel.parts)):
        cand = repo_root.joinpath(*rel.parts[:depth], "__init__.py")
        if cand.is_file() and cand != target and cand not in inits:
            inits.append(cand)
    return inits


def _local_imports(path: Path, repo_root: Path) -> list:
    """Local modules imported by one file (AST-based, incl. relative).

    Raises GuardError when the file cannot be parsed: fail-closed, never
    silently skipped. ``from package import submodule`` resolves every
    alias as a submodule as well as the package itself, so a shared
    dependency reached only through that form is still traced. Resolving
    a submodule also traces every enclosing package's __init__.py (M19):
    importing it executes that initialisation code.
    """
    tree = _parse(path)
    found = []

    def _add(target):
        if target is None:
            return
        for cand in [target] + _package_inits(target, repo_root):
            if cand not in found:
                found.append(cand)

    package = path.parent.relative_to(repo_root).parts
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                _add(_resolve_module(alias.name, repo_root))
        elif isinstance(node, ast.ImportFrom):
            level = node.level or 0
            if level:
                base = list(package[:len(package) - level + 1]) if level <= len(package) else []
            else:
                base = []
            mod = (node.module or "").split(".") if node.module else []
            prefix = base + mod
            if prefix:
                _add(_resolve_module(".".join(prefix), repo_root))
            for alias in node.names:
                if alias.name == "*":
                    continue
                _add(_resolve_module(".".join(prefix + [alias.name]), repo_root))
    return found


def _effective_repo_root(root: Path, repo_root: Path) -> Path:
    """Use the given repo root when the module lives under it; otherwise
    fall back to the module's parent dir (throwaway copies in tests)."""
    try:
        Path(root).relative_to(repo_root)
        return Path(repo_root)
    except ValueError:
        return Path(root).parent


def trace_dependencies(root: Path = SAI_ROOT, repo_root: Path = REPO_ROOT) -> list:
    """Every .py file in the SAI module plus every local module it imports,
    transitively. Returns sorted paths."""
    root = Path(root)
    repo_root = _effective_repo_root(root, Path(repo_root))
    seen = set()
    queue = []
    for p in sorted(root.rglob("*.py")):
        # M19: importing a module in this package executes the enclosing
        # packages' __init__.py files, so they are scanned too.
        queue.append(p)
        queue.extend(_package_inits(p, repo_root))
    while queue:
        path = queue.pop(0)
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for dep in _local_imports(path, repo_root):
            if dep not in seen:
                queue.append(dep)
    return sorted(seen)


def list_sai_routes(root: Path = SAI_ROOT) -> list:
    """Enumerate routes and handlers (AST-based, not regex).

    Each entry is "relative-path:handler" for every function defined under
    the SAI module, with "@router.<verb>" prefixed for route-decorated
    functions, plus every entry of the ROUTES registry list.

    Raises GuardError when a file cannot be parsed: an unparsable file
    blocks enumeration instead of being silently skipped.
    """
    routes = []
    for path in sorted(Path(root).rglob("*.py")):
        tree = _parse(path)
        rel = str(path.relative_to(root))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                deco = ""
                for d in node.decorator_list:
                    src = ast.unparse(d)
                    if src.startswith("router."):
                        deco = "@" + src + " "
                routes.append("%s:%s%s" % (rel, deco, node.name))
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "ROUTES":
                        if isinstance(node.value, ast.List):
                            for elt in node.value.elts:
                                if isinstance(elt, ast.Constant):
                                    routes.append("%s:ROUTES %s" % (rel, elt.value))
    return routes


def scan_sai_module(root: Path = SAI_ROOT, repo_root: Path = REPO_ROOT) -> list:
    """Return violations as (path, line number, token) triples.

    Scans the SAI module and every local module it imports (see
    trace_dependencies). Paths are relative to repo_root so a violation in
    a shared dependency is reported at its real location.
    """
    repo_root = _effective_repo_root(root, Path(repo_root))
    violations = []
    for path in trace_dependencies(root, repo_root):
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for token in FORBIDDEN_TOKENS:
                if token in line:
                    violations.append((str(path.relative_to(repo_root)), lineno, token))
    return violations


def guard_check(root: Path = SAI_ROOT, repo_root: Path = REPO_ROOT) -> dict:
    """Run the guard; raise AssertionError on any violation or empty module.

    Raise GuardError when a scanned file cannot be parsed: fail-closed,
    the guard never passes over an unreadable file.
    """
    repo_root = _effective_repo_root(root, Path(repo_root))
    routes = list_sai_routes(root)
    scanned = trace_dependencies(root, repo_root)
    violations = scan_sai_module(root, repo_root)
    if not routes:
        raise AssertionError("guard: no SAI routes enumerated, refusing to pass")
    if violations:
        detail = "; ".join("%s:%s %s" % v for v in violations)
        raise AssertionError("guard: outbound client reference found: %s" % detail)
    return {"routes": routes, "violations": violations,
            "scanned_files": [str(p.relative_to(repo_root)) for p in scanned]}

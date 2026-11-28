"""Tests for the SAI outbound-channel guard (ClawHunt #2642, S5-SAI-042).

AC3: the guard passes on the clean module, and fails when any SAI route
references an outbound client. Each negative case uses a throwaway copy so
the real module is never polluted.
"""

import shutil
import tempfile
from pathlib import Path

import pytest

from src.guard import SAI_ROOT, GuardError, guard_check, list_sai_routes, scan_sai_module

GUARD_RUNS = 2  # AC3 asks for two runs of the guard evidence


def test_ac3_guard_passes_clean_module():
    result = guard_check()
    assert result["violations"] == []
    assert len(result["routes"]) > 0


def test_ac3_guard_runs_twice_same_result():
    first = guard_check()
    second = guard_check()
    assert first == second
    assert GUARD_RUNS == 2


def _inject_and_scan(token: str):
    tmp = Path(tempfile.mkdtemp(prefix="sai-guard-"))
    try:
        copy_root = tmp / "sai"
        shutil.copytree(SAI_ROOT, copy_root)
        target = copy_root / "routes.py"
        target.write_text(target.read_text() + "\n# injected for test\nclient = %s()\n" % token)
        return scan_sai_module(copy_root)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_ac3_guard_fails_on_sms_reference():
    violations = _inject_and_scan("SmsClient")
    assert violations, "guard missed an injected SMS client reference"
    assert any(tok == "SmsClient" for _, _, tok in violations)


def test_ac3_guard_fails_on_email_reference():
    violations = _inject_and_scan("EmailClient")
    assert violations, "guard missed an injected email client reference"
    assert any(tok == "EmailClient" for _, _, tok in violations)


def test_ac3_guard_fails_on_wechat_reference():
    violations = _inject_and_scan("send_wechat")
    assert violations, "guard missed an injected WeChat send reference"
    assert any(tok == "send_wechat" for _, _, tok in violations)


def test_ac3_guard_enumerates_routes():
    routes = list_sai_routes()
    assert any("export_endpoint" in r for r in routes)
    assert any("export_proposal" in r or "export" in r for r in routes)


# ---- M4 (31st batch rework): shared-dependency counterexample ----

def test_m4_guard_traces_shared_dependency():
    result = guard_check()
    assert "app/shared/formatting.py" in result["scanned_files"]


def test_m4_guard_fails_on_shared_dependency_outbound_reference():
    build_root = Path(__file__).resolve().parent.parent
    tmp = Path(tempfile.mkdtemp(prefix="sai-guard-shared-"))
    try:
        repo = tmp / "repo"
        shutil.copytree(
            build_root, repo,
            ignore=shutil.ignore_patterns(".venv", "__pycache__", ".pytest_cache", ".git", ".tmp-pip"),
        )
        shared = repo / "app" / "shared" / "formatting.py"
        shared.write_text(shared.read_text() + "\nclient = SmsClient()\n")
        with pytest.raises(AssertionError) as excinfo:
            guard_check(repo / "app" / "modules" / "sai", repo)
        assert "app/shared/formatting.py" in str(excinfo.value)
        assert "SmsClient" in str(excinfo.value)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

# ---- M15 (31st batch round-2 rework): from-import submodules are traced,
# and an unparsable file blocks the guard instead of being skipped ----

def _copy_repo_with_from_import(tmp_prefix, extra_body, route_extra_import):
    """Throwaway repo copy whose SAI route reaches a shared module only
    via ``from app.shared import <name>`` (the form the old guard missed:
    it resolved only the package, never the alias as a submodule)."""
    build_root = Path(__file__).resolve().parent.parent
    tmp = Path(tempfile.mkdtemp(prefix=tmp_prefix))
    repo = tmp / "repo"
    shutil.copytree(
        build_root, repo,
        ignore=shutil.ignore_patterns(".venv", "__pycache__", ".pytest_cache", ".git", ".tmp-pip"),
    )
    (repo / "app" / "shared" / "extra.py").write_text(extra_body)
    routes = repo / "app" / "modules" / "sai" / "routes.py"
    routes.write_text(routes.read_text().replace(
        "from app.shared.formatting import format_proposal_no",
        route_extra_import + "\nfrom app.shared.formatting import format_proposal_no"))
    return tmp, repo


def test_m15_from_import_traced():
    tmp, repo = _copy_repo_with_from_import(
        "sai-guard-from-import-",
        '"""Shared helper reached only via from-import (M15)."""\n\n\ndef extra_value():\n    return 42\n',
        "from app.shared import extra")
    try:
        result = guard_check(repo / "app" / "modules" / "sai", repo)
        assert "app/shared/extra.py" in result["scanned_files"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_m15_from_import_submodule_outbound_fails():
    tmp, repo = _copy_repo_with_from_import(
        "sai-guard-from-import-outbound-",
        '"""Shared helper reached only via from-import (M15)."""\n\nclient = SmsClient()\n',
        "from app.shared import extra")
    try:
        with pytest.raises(AssertionError) as excinfo:
            guard_check(repo / "app" / "modules" / "sai", repo)
        assert "app/shared/extra.py" in str(excinfo.value)
        assert "SmsClient" in str(excinfo.value)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _copy_repo_with_broken_file(tmp_prefix):
    build_root = Path(__file__).resolve().parent.parent
    tmp = Path(tempfile.mkdtemp(prefix=tmp_prefix))
    repo = tmp / "repo"
    shutil.copytree(
        build_root, repo,
        ignore=shutil.ignore_patterns(".venv", "__pycache__", ".pytest_cache", ".git", ".tmp-pip"),
    )
    (repo / "app" / "modules" / "sai" / "broken.py").write_text("def broken(:\n")
    return tmp, repo


def test_m15_syntax_error_blocks_guard():
    tmp, repo = _copy_repo_with_broken_file("sai-guard-syntax-")
    try:
        with pytest.raises(GuardError) as excinfo:
            guard_check(repo / "app" / "modules" / "sai", repo)
        assert "broken.py" in str(excinfo.value)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_m15_list_routes_fails_on_syntax_error():
    tmp, repo = _copy_repo_with_broken_file("sai-guard-syntax-routes-")
    try:
        with pytest.raises(GuardError) as excinfo:
            list_sai_routes(repo / "app" / "modules" / "sai")
        assert "broken.py" in str(excinfo.value)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

# ---- M19 (31st batch round-3 rework): every enclosing package
# __init__.py is traced when a submodule is resolved, because importing
# the submodule executes that initialisation code ----

def _copy_repo_with_package_inits(tmp_prefix, init_body=None):
    """Throwaway repo copy with a top-level app/__init__.py present and an
    SAI route reaching a shared module only via ``from app.shared import
    extra``. The old guard traced extra.py but never the package
    __init__.py files that importing it executes."""
    build_root = Path(__file__).resolve().parent.parent
    tmp = Path(tempfile.mkdtemp(prefix=tmp_prefix))
    repo = tmp / "repo"
    shutil.copytree(
        build_root, repo,
        ignore=shutil.ignore_patterns(".venv", "__pycache__", ".pytest_cache", ".git", ".tmp-pip"),
    )
    (repo / "app" / "__init__.py").write_text('"""Top package (M19)."""\n')
    (repo / "app" / "shared" / "extra.py").write_text(
        '"""Shared helper reached only via from-import (M19)."""\n\n\ndef extra_value():\n    return 42\n')
    routes = repo / "app" / "modules" / "sai" / "routes.py"
    routes.write_text(routes.read_text().replace(
        "from app.shared.formatting import format_proposal_no",
        "from app.shared import extra\nfrom app.shared.formatting import format_proposal_no"))
    if init_body is not None:
        shared_init = repo / "app" / "shared" / "__init__.py"
        shared_init.write_text(shared_init.read_text() + init_body)
    return tmp, repo


def test_m19_inits_traced():
    tmp, repo = _copy_repo_with_package_inits("sai-guard-inits-")
    try:
        result = guard_check(repo / "app" / "modules" / "sai", repo)
        assert "app/shared/extra.py" in result["scanned_files"]
        assert "app/__init__.py" in result["scanned_files"]
        assert "app/shared/__init__.py" in result["scanned_files"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_m19_init_outbound_fails():
    tmp, repo = _copy_repo_with_package_inits(
        "sai-guard-init-outbound-", "\nclient = SmsClient()\n")
    try:
        with pytest.raises(AssertionError) as excinfo:
            guard_check(repo / "app" / "modules" / "sai", repo)
        assert "app/shared/__init__.py" in str(excinfo.value)
        assert "SmsClient" in str(excinfo.value)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

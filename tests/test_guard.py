"""Tests for the SAI outbound-channel guard (ClawHunt #2642, S5-SAI-042).

AC3: the guard passes on the clean module, and fails when any SAI route
references an outbound client. Each negative case uses a throwaway copy so
the real module is never polluted.
"""

import shutil
import tempfile
from pathlib import Path

import pytest

from src.guard import SAI_ROOT, guard_check, list_sai_routes, scan_sai_module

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

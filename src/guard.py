"""Outbound-channel guard for the SAI (recruitment AI) module.

The guard enumerates every route and dependency under app/modules/sai and
asserts that none of them references a platform outbound client (mail, SMS,
or message push). Export is the only permitted way content leaves the module,
and only as a file, only after review approval.
"""

from __future__ import annotations

import re
from pathlib import Path

SAI_ROOT = Path(__file__).resolve().parent.parent / "app" / "modules" / "sai"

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

_DEF_RE = re.compile(r"^def (\w+)", re.MULTILINE)
_ROUTE_RE = re.compile(r"@router\.(get|post|put|patch|delete)\(")


def list_sai_routes(root: Path = SAI_ROOT) -> list:
    """Enumerate every Python file and every route/def under app/modules/sai."""
    routes = []
    for path in sorted(Path(root).rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for match in _ROUTE_RE.finditer(text):
            routes.append("%s:%s" % (path.relative_to(root), match.group(0)))
        for match in _DEF_RE.finditer(text):
            routes.append("%s:%s" % (path.relative_to(root), match.group(1)))
    return routes


def scan_sai_module(root: Path = SAI_ROOT) -> list:
    """Return violations as (relative path, line number, token) triples."""
    violations = []
    for path in sorted(Path(root).rglob("*.py")):
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for token in FORBIDDEN_TOKENS:
                if token in line:
                    violations.append((str(path.relative_to(root)), lineno, token))
    return violations


def guard_check(root: Path = SAI_ROOT) -> dict:
    """Run the guard; raise AssertionError on any violation or empty module."""
    routes = list_sai_routes(root)
    violations = scan_sai_module(root)
    if not routes:
        raise AssertionError("guard: no SAI routes enumerated, refusing to pass")
    if violations:
        detail = "; ".join("%s:%s %s" % v for v in violations)
        raise AssertionError("guard: outbound client reference found: %s" % detail)
    return {"routes": routes, "violations": violations}

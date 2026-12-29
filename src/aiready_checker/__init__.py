"""AI crawler readiness checks for websites."""

from .audit import audit
from importlib.metadata import PackageNotFoundError, version

from .models import AuditReport, CheckResult

__all__ = ["audit", "AuditReport", "CheckResult"]
try:
    __version__ = version("aiready-checker")
except PackageNotFoundError:
    __version__ = "0+unknown"

"""AI crawler readiness checks for websites."""

from .audit import audit
from .models import AuditReport, CheckResult

__all__ = ["audit", "AuditReport", "CheckResult"]
__version__ = "0.1.0"

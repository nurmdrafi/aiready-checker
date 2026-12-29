"""Public result models."""
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass
class CheckResult:
    name: str
    score: int
    max_score: int
    status: str
    summary: str
    details: Dict[str, Any] = field(default_factory=dict)
    recommendations: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AuditReport:
    url: str
    score: int
    max_score: int
    grade: str
    checks: List[CheckResult]

    def to_dict(self) -> Dict[str, Any]:
        return {"url": self.url, "score": self.score, "max_score": self.max_score,
                "grade": self.grade, "checks": [check.to_dict() for check in self.checks]}

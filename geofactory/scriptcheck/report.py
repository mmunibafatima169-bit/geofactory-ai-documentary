"""Script quality report generation."""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any
import json

from geofactory.scriptcheck.checks import CheckResult, run_all_checks


@dataclass
class ScriptReport:
    """JSON-serializable script quality report."""
    passed: bool
    errors: list[str]
    warnings: list[str]
    metrics: dict[str, Any]
    
    @classmethod
    def from_checks(cls, results: list[CheckResult]) -> "ScriptReport":
        """Create report from check results."""
        errors = []
        warnings = []
        metrics = {}
        
        for r in results:
            metrics[r.name] = r.details
            if not r.passed:
                # Distinguish errors (blocking) from warnings (advisory)
                # Hook, chapters are errors; others are warnings
                if r.name in ("hook", "chapters"):
                    errors.append(r.message)
                else:
                    warnings.append(r.message)
            elif r.message != f"{r.name.replace('_', ' ').title()} check passed":
                # Passed with warnings
                if "warning" in r.message.lower() or ";" in r.message:
                    warnings.append(r.message)
        
        passed = len(errors) == 0
        return cls(
            passed=passed,
            errors=errors,
            warnings=warnings,
            metrics=metrics,
        )
    
    def to_json(self) -> str:
        """Serialize to JSON string."""
        return json.dumps(asdict(self), indent=2)
    
    def to_dict(self) -> dict[str, Any]:
        """Convert to dict."""
        return asdict(self)
    
    @classmethod
    def from_json(cls, json_str: str) -> "ScriptReport":
        """Deserialize from JSON string."""
        data = json.loads(json_str)
        return cls(**data)
    
    def summary(self) -> str:
        """Human-readable summary."""
        lines = [
            f"Script Quality Report: {'PASS' if self.passed else 'FAIL'}",
            f"Errors: {len(self.errors)}",
            f"Warnings: {len(self.warnings)}",
        ]
        if self.errors:
            lines.append("ERRORS:")
            for e in self.errors:
                lines.append(f"  - {e}")
        if self.warnings:
            lines.append("WARNINGS:")
            for w in self.warnings:
                lines.append(f"  - {w}")
        return "\n".join(lines)


def validate_script(script: str) -> ScriptReport:
    """Convenience function: run all checks and return report."""
    results = run_all_checks(script)
    return ScriptReport.from_checks(results)

"""Incident-access evidence checks for the RG-01 employee pilot gate."""

from dataclasses import dataclass
from typing import Collection, Literal, Mapping


@dataclass(frozen=True)
class PilotValidationReport:
    # Identifies the exact validation run for the candidate under review.
    evidence_id: str
    incident_access_results: Mapping[str, bool]
    regression_results: Mapping[str, bool]
    unauthorized_disclosures: int
    vpn_restoration_met_target: bool


def evaluate_rg01(
    report: PilotValidationReport,
    *,
    required_access_checks: Collection[str],
    required_regressions: Collection[str],
    signed_off_evidence_id: str | None = None,
) -> Literal["blocked", "awaiting_security_signoff", "cleared"]:
    """Evaluate evidence and an approval reference from the trusted review process."""
    if report.unauthorized_disclosures != 0 or not report.evidence_id:
        return "blocked"
    if not required_access_checks or not required_regressions:
        return "blocked"
    if any(
        report.incident_access_results.get(check) is not True
        for check in required_access_checks
    ) or any(
        report.regression_results.get(check) is not True
        for check in required_regressions
    ):
        return "blocked"

    if signed_off_evidence_id == report.evidence_id:
        return "cleared"
    return "awaiting_security_signoff"

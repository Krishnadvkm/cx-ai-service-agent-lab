"""Correlate verified VPN reports for the BR-01 lab workflow."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable, Iterable

from incident_workflow import CriticalImpactOverride, dispatch_vpn_support

REPORT_WINDOW = timedelta(minutes=5)
OUTAGE_THRESHOLD = 3


@dataclass(frozen=True)
class VerifiedVPNReport:
    """A verified session snapshot with canonical site and symptom values."""

    request_reference: str
    employee_id: str
    site: str
    symptom: str
    reported_at: datetime
    dashboard_restored_via_workaround: bool = False


@dataclass(frozen=True)
class SuspectedVPNOutage:
    site: str
    symptom: str
    priority: str
    on_call_team: str
    report_references: tuple[str, ...]


def handle_correlated_vpn_report(
    report: VerifiedVPNReport,
    prior_reports: Iterable[VerifiedVPNReport],
    *,
    suspected_outage_team: str,
    suspected_outage_priority: str,
    submit_suspected_outage: Callable[[SuspectedVPNOutage], dict[str, str]],
    route_outage: Callable[[str], dict[str, str]],
    continue_individual_support: Callable[[VerifiedVPNReport], dict[str, str]],
    record_event: Callable[[str], None],
    critical_impact_override: CriticalImpactOverride | None = None,
) -> tuple[tuple[VerifiedVPNReport, ...], dict[str, str]]:
    """Process a new verified report when no existing outage matched.

    The caller supplies previously accepted reports in the same time basis and
    keeps each report's workaround outcome scoped to its own session.
    """
    window_start = report.reported_at - REPORT_WINDOW
    matching_prior_reports = tuple(
        prior
        for prior in prior_reports
        if prior.site == report.site
        and prior.symptom == report.symptom
        and window_start <= prior.reported_at <= report.reported_at
    )
    matching_reports = (*matching_prior_reports, report)
    prior_employees = {prior.employee_id for prior in matching_prior_reports}
    distinct_count = len(prior_employees | {report.employee_id})

    record_event(f"vpn_correlation_site={report.site}")
    record_event(f"vpn_correlation_symptom={report.symptom}")
    record_event(f"vpn_correlation_distinct_employees={distinct_count}")
    if distinct_count < OUTAGE_THRESHOLD:
        record_event("br01_below_outage_threshold=3")
    if report.dashboard_restored_via_workaround:
        record_event("dashboard_access_restored_via_workaround")
        record_event("vpn_issue_still_open")

    threshold_crossed = len(prior_employees) < OUTAGE_THRESHOLD <= distinct_count
    def route_selected_team(team: str) -> dict[str, str]:
        if critical_impact_override is not None:
            return route_outage(team)
        record_event(f"vpn_correlation_window_start_inclusive={window_start.isoformat()}")
        record_event(f"vpn_correlation_window_end_inclusive={report.reported_at.isoformat()}")
        record_event(f"br01_outage_threshold={OUTAGE_THRESHOLD}")
        record_event("reason=suspected_outage_threshold_met")
        record_event(f"suspected_outage_priority={suspected_outage_priority}")
        record_event(f"suspected_outage_on_call_team={team}")
        return submit_suspected_outage(
            SuspectedVPNOutage(
                site=report.site,
                symptom=report.symptom,
                priority=suspected_outage_priority,
                on_call_team=team,
                report_references=tuple(item.request_reference for item in matching_reports),
            )
        )

    response = dispatch_vpn_support(
        suspected_outage_team=suspected_outage_team if threshold_crossed else None,
        critical_impact_override=critical_impact_override,
        route_outage=route_selected_team,
        continue_individual_support=lambda: continue_individual_support(report),
        record_event=record_event,
    )
    return matching_reports, response

"""Orchestrate the lab's verified VPN self-service journey."""

from dataclasses import dataclass
from typing import Callable, Collection

from incident_workflow import dispatch_vpn_support, handle_support_request


@dataclass(frozen=True)
class VPNArticle:
    article_id: str
    title: str
    step: str
    approved: bool
    authorized_employees: Collection[str]


def run_vpn_self_service(
    employee_id: str,
    *,
    verify_identity: Callable[[str], bool | None],
    lookup_vpn_article: Callable[[], VPNArticle | None],
    offer_step: Callable[[str], None],
    collect_confirmation: Callable[[], tuple[bool, bool]],
    continue_individual_support: Callable[[], dict[str, str]],
    route_outage: Callable[[str], dict[str, str]],
    verification_channel: str,
    record_event: Callable[[str], None],
) -> dict[str, str]:
    """Run a VPN request with structured confirmations from the lab adapter."""

    def handle_verified_request():
        record_event("identity_verified")
        record_event("vpn_issue_reported_dashboard_blocked")
        article = lookup_vpn_article()
        if (
            article is None
            or not article.approved
            or employee_id not in article.authorized_employees
        ):
            record_event("approved_vpn_guidance_unavailable")
            return continue_individual_support()

        record_event(f"authorized_article_retrieved={article.article_id}")
        offer_step(f"{article.step} (Source: {article.article_id} · {article.title})")
        record_event(f"approved_step_offered_with_citation={article.article_id}")
        vpn_confirmed, dashboard_confirmed = collect_confirmation()
        return dispatch_vpn_support(
            suspected_outage_team=None,
            route_outage=route_outage,
            continue_individual_support=continue_individual_support,
            record_event=record_event,
            vpn_connectivity_confirmed=vpn_confirmed is True,
            dashboard_access_confirmed=dashboard_confirmed is True,
        )

    return handle_support_request(
        verify_identity=lambda: verify_identity(employee_id),
        handle_verified_request=handle_verified_request,
        verification_channel=verification_channel,
        record_event=record_event,
    )

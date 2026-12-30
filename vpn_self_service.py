"""Orchestrate the lab's verified VPN self-service journey."""

from dataclasses import dataclass
from typing import Callable, Collection

from incident_workflow import create_or_recover_incident, dispatch_vpn_support, handle_support_request
from vpn_access_controls import AccessDenial, VPNGuidanceResult, handle_verified_vpn_guidance


@dataclass(frozen=True)
class VPNArticle:
    article_id: str
    title: str
    step: str
    approved: bool
    authorized_employees: Collection[str]
    retrieved_text: str | None = None


@dataclass(frozen=True)
class VPNGuidanceAdapter:
    request_reference: str
    generate_guidance: Callable[[tuple[dict[str, str], ...]], VPNGuidanceResult]
    audit_denial: Callable[[AccessDenial], None]


@dataclass(frozen=True)
class VPNTicketRequest:
    """A ticket requested by the verified employee, with a policy-selected route."""

    request_reference: str
    resolver_group: str
    servicenow: object
    notify_employee: Callable[[str], None]
    # The adapter returns an open, matching record authorized for this requester
    # and operation, or None after a definitive no-match result.
    find_authorized_match: Callable[[str], str | None] | None = None
    # The trusted adapter looks up completed requests by employee and request ID.
    # Return None only for a definitive miss and raise on unavailable access.
    find_confirmed_request: Callable[[str, str], str | None] | None = None
    format_confirmation: Callable[[str], str] | None = None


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
    collect_ticket_request: Callable[[], VPNTicketRequest | None] | None = None,
    meeting_minutes_remaining: int | None = None,
    workaround_article: VPNArticle | None = None,
    guidance_adapter: VPNGuidanceAdapter | None = None,
) -> dict[str, str]:
    """Run a VPN request with structured confirmations from the lab adapter."""

    def handle_verified_request():
        record_event("identity_verified")
        record_event("vpn_issue_reported_dashboard_blocked")
        if meeting_minutes_remaining is not None:
            record_event(f"meeting_minutes_remaining={meeting_minutes_remaining}")
        article = workaround_article if workaround_article is not None else lookup_vpn_article()
        if (
            article is None
            or not article.approved
            or employee_id not in article.authorized_employees
        ):
            record_event("approved_vpn_guidance_unavailable")
            return continue_individual_support()

        record_event(f"authorized_article_retrieved={article.article_id}")
        step = article.step
        if guidance_adapter is not None:
            step = handle_verified_vpn_guidance(
                employee_id=employee_id,
                request_reference=guidance_adapter.request_reference,
                candidate_articles=(article,),
                generate_guidance=guidance_adapter.generate_guidance,
                audit_denial=guidance_adapter.audit_denial,
                approved_step=article.step,
            )
        offer_step(f"{step} (Source: {article.article_id} · {article.title})")
        record_event(f"approved_step_offered_with_citation={article.article_id}")
        vpn_confirmed, dashboard_confirmed = collect_confirmation()
        dashboard_restored_via_workaround = (
            workaround_article is not None
            and dashboard_confirmed is True
            and vpn_confirmed is False
        )
        if dashboard_restored_via_workaround:
            record_event("dashboard_access_restored_via_workaround")
            record_event("vpn_issue_still_open")
        if vpn_confirmed is False and collect_ticket_request is not None:
            ticket_request = collect_ticket_request()
            if ticket_request is not None:
                return _handle_requested_ticket(
                    ticket_request, employee_id, article.step, dashboard_confirmed, record_event
                )
        if dashboard_restored_via_workaround:
            return {
                "status": "workaround_restored_vpn_open",
                "dashboard_access": "restored_via_workaround",
                "vpn_issue": "open",
                "message": (
                    "You can access the dashboard through the approved workaround for "
                    "your meeting. Your VPN issue is still open, and we can follow up on it."
                ),
            }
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



def _handle_requested_ticket(
    request: VPNTicketRequest,
    employee_id: str,
    attempted_step: str,
    dashboard_confirmed: bool,
    record_event: Callable[[str], None],
) -> dict[str, str]:
    summary = "VPN won’t connect."
    result = "VPN still unresolved."
    if dashboard_confirmed is False:
        summary = "VPN won’t connect and dashboard access is blocked."
        result += " Dashboard still inaccessible."

    record_event("employee_requested_vpn_incident")
    if request.find_confirmed_request is not None:
        try:
            prior_ticket = request.find_confirmed_request(employee_id, request.request_reference)
        except (PermissionError, TimeoutError):
            record_event("incident_replay_lookup_unconfirmed")
            return {"status": "incident_replay_lookup_unconfirmed"}
        if prior_ticket is not None:
            record_event("incident_replay_confirmed")
            request.notify_employee(f"Your VPN request is already recorded as incident {prior_ticket}.")
            record_event("ticket_number_shared")
            return {"status": "incident_already_confirmed", "incident_number": prior_ticket}

    if request.find_authorized_match is not None:
        try:
            existing_ticket = request.find_authorized_match(employee_id)
        except (PermissionError, TimeoutError):
            record_event("incident_match_lookup_unconfirmed")
            return {"status": "incident_match_unconfirmed"}
        if existing_ticket is not None:
            return _update_matching_incident(
                request, employee_id, existing_ticket, attempted_step, result, record_event
            )

    ticket = create_or_recover_incident(
        request.servicenow,
        request.request_reference,
        record_event=record_event,
        notify_employee=request.notify_employee,
        incident_fields={
            "requested_by": employee_id,
            "issue_summary": summary,
            "steps_attempted": (attempted_step,),
            "result": result,
            "resolver_group": request.resolver_group,
        },
        format_confirmation=request.format_confirmation or (lambda number: (
            f"I created incident {number} for your VPN issue and routed it to "
            f"{request.resolver_group}. I included the troubleshooting you’ve already tried."
        )),
    )
    if ticket is None:
        return {"status": "incident_creation_unconfirmed"}
    return {"status": "incident_created", "incident_number": ticket}



def _update_matching_incident(
    request: VPNTicketRequest,
    employee_id: str,
    ticket: str,
    attempted_step: str,
    result: str,
    record_event: Callable[[str], None],
) -> dict[str, str]:
    record_event("existing_incident_match_confirmed")
    try:
        updated = request.servicenow.append_incident_troubleshooting(
            ticket,
            employee_id=employee_id,
            request_reference=request.request_reference,
            steps_attempted=(attempted_step,),
            result=result,
        )
    except (PermissionError, TimeoutError):
        updated = False

    if updated is not True:
        record_event("existing_incident_update_unconfirmed")
        return {"status": "incident_update_unconfirmed"}

    record_event("existing_incident_update_confirmed")
    request.notify_employee(
        f"I added your latest troubleshooting steps to your existing VPN incident, "
        f"{ticket}. The incident is still open."
    )
    record_event("existing_incident_reference_shared")
    return {"status": "incident_updated", "incident_number": ticket}

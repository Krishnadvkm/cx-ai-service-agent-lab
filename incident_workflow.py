from dataclasses import dataclass
from typing import Callable, Collection, Literal, Mapping


@dataclass(frozen=True)
class HumanFallback:
    context: Mapping[str, object]
    submit_and_wait_for_receipt: Callable[[str, Mapping[str, object]], bool | None]
    urgent_support_channel: str


def create_or_recover_incident(
    servicenow,
    request_id: str,
    *,
    record_event,
    notify_employee,
    fallback: HumanFallback | None = None,
    max_lookup_attempts: int = 1,
    incident_fields: Mapping[str, object] | None = None,
    format_confirmation: Callable[[str], str] | None = None,
) -> str | None:
    """Confirm the ticket or route the authorized report to configured IT support."""
    if max_lookup_attempts < 1:
        raise ValueError("At least one lookup attempt is required.")
    try:
        if incident_fields is None:
            ticket_number = servicenow.create_incident(request_id)
        else:
            ticket_number = servicenow.create_incident(request_id, incident_fields)
    except TimeoutError:
        record_event("create_timed_out")
        for _ in range(max_lookup_attempts):
            try:
                ticket_number = servicenow.lookup_by_request_id(request_id)
            except TimeoutError:
                if fallback is None and max_lookup_attempts == 1:
                    raise
                record_event("lookup_timed_out")
            else:
                if ticket_number is not None:
                    break
                record_event("lookup_found_no_incident")
        else:
            if fallback is not None:
                _handoff_unconfirmed_incident(
                    request_id, fallback, record_event, notify_employee
                )
            return None
        record_event("incident_confirmed_by_lookup")
    else:
        if not ticket_number:
            record_event("incident_creation_unconfirmed")
            return None
        record_event("incident_confirmed_by_create")

    message = (
        f"Your incident number is {ticket_number}."
        if format_confirmation is None
        else format_confirmation(ticket_number)
    )
    notify_employee(message)
    record_event("ticket_number_shared")
    return ticket_number


def _handoff_unconfirmed_incident(
    request_id: str, fallback: HumanFallback, record_event, notify_employee
) -> None:
    notify_employee(
        "I couldn't confirm that your VPN ticket was created. "
        "I'll send your issue and the troubleshooting steps we've already tried "
        "to IT support."
    )
    record_event("fallback_initiated")
    try:
        acknowledged = fallback.submit_and_wait_for_receipt(request_id, fallback.context)
    except TimeoutError:
        acknowledged = None

    if acknowledged is True:
        record_event("fallback_acknowledged")
        notify_employee("IT support has confirmed receipt of your VPN support request.")
    else:
        record_event("fallback_receipt_unconfirmed")
        notify_employee(
            "I couldn't confirm that IT support received your VPN support request. "
            f"If you need urgent help, contact {fallback.urgent_support_channel}."
        )


def get_incident_status(
    incident_number: str,
    *,
    verified: bool,
    incident_fields: Mapping[str, Collection[str]],
    lookup_incident: Callable[[str], Mapping[str, str] | None],
) -> dict[str, str]:
    """Build the employee-visible response from trusted session permissions."""
    allowed_fields = incident_fields.get(incident_number) if verified else None
    if allowed_fields:
        incident = lookup_incident(incident_number)
        if incident is not None:
            return {field: value for field, value in incident.items() if field in allowed_fields}

    return {"message": "I can’t provide incident information for that request."}


def handle_support_request(
    *,
    verify_identity: Callable[[], bool | None],
    handle_verified_request: Callable[[], dict[str, str]],
    verification_channel: str,
    record_event: Callable[[str], None],
) -> dict[str, str]:
    """Allow the protected workflow to run only after explicit verification."""
    try:
        verified = verify_identity()
    except TimeoutError:
        verified = None

    if verified is True:
        return handle_verified_request()

    record_event("identity_verification_unsuccessful")
    response = {
        "message": (
            "I couldn't verify your identity. Please use "
            f"{verification_channel} to verify your identity before continuing "
            "with your VPN or incident request."
        )
    }
    record_event("human_verification_route_offered")
    return response


@dataclass(frozen=True)
class CriticalImpactOverride:
    """Routing decision and audit reason supplied by BR-02."""

    team: str
    reason: str


@dataclass(frozen=True)
class EmployeeITRequest:
    """An explicit IT request and its authorized context from a verified session."""

    request_reference: str
    employee_id: str
    steps_attempted: tuple[str, ...]
    dashboard_restored_via_workaround: bool
    vpn_open: bool
    submit_to_authorized_queue: Callable[[Mapping[str, object]], bool]


@dataclass(frozen=True)
class MeetingSupportContext:
    """Verified VPN session context and its authorized individual support route."""

    request_reference: str
    employee_id: str
    steps_attempted: tuple[str, ...]
    meeting_minutes_remaining: float | None
    dashboard_blocked: bool
    approved_workaround_available: bool
    submit_to_authorized_queue: Callable[[Mapping[str, object]], bool]
    dashboard_restored_via_workaround: bool = False


@dataclass(frozen=True)
class TroubleshootingContext:
    """Verified session state and the approved individual fallback."""

    request_reference: str
    employee_id: str
    steps_attempted: tuple[str, ...]
    vpn_open: bool
    dashboard_blocked: bool
    eligible_next_step_available: bool
    submit_to_authorized_queue: Callable[[Mapping[str, object]], bool]
    configured_attempt_limit: int | None = None
    eligible_next_step: str | None = None


def dispatch_vpn_support(
    *,
    suspected_outage_team: str | None,
    route_outage: Callable[[str], dict[str, str]],
    continue_individual_support: Callable[[], dict[str, str]],
    record_event: Callable[[str], None],
    critical_impact_override: CriticalImpactOverride | None = None,
    employee_it_request: EmployeeITRequest | None = None,
    vpn_connectivity_confirmed: bool = False,
    dashboard_access_confirmed: bool = False,
    meeting_support: MeetingSupportContext | None = None,
    troubleshooting: TroubleshootingContext | None = None,
    workaround_choice: Literal["pause", "resume"] | None = None,
) -> dict[str, str]:
    """Apply escalation rules before ending a verified, restored VPN session."""
    if meeting_support is not None and meeting_support.meeting_minutes_remaining is None:
        record_event("meeting_minutes_remaining=unknown")

    if critical_impact_override is not None:
        team = critical_impact_override.team
        reason = critical_impact_override.reason
    elif suspected_outage_team is not None:
        team = suspected_outage_team
        reason = (
            "Suspected outage: three distinct verified employees reported matching VPN "
            "failures at the same site within five minutes."
        )
    elif employee_it_request is not None:
        return _submit_employee_it_request(employee_it_request, record_event)
    elif vpn_connectivity_confirmed and dashboard_access_confirmed:
        record_event("vpn_connectivity_confirmed_by_employee")
        record_event("dashboard_access_confirmed_by_employee")
        record_event("troubleshooting_ended_both_outcomes_confirmed")
        return {
            "status": "resolved",
            "message": (
                "Thanks for confirming that the VPN is connected and you can access "
                "the dashboard. I’ll end this troubleshooting session."
            ),
        }
    elif (
        meeting_support is not None
        and meeting_support.meeting_minutes_remaining is not None
        and 0 <= meeting_support.meeting_minutes_remaining <= 10
        and meeting_support.dashboard_blocked
        and not meeting_support.approved_workaround_available
    ):
        return _submit_urgent_meeting_handoff(meeting_support, record_event)
    elif (
        troubleshooting is not None
        and troubleshooting.vpn_open
        and not troubleshooting.eligible_next_step_available
    ):
        return _submit_exhausted_troubleshooting_handoff(troubleshooting, record_event)
    elif (
        troubleshooting is not None
        and troubleshooting.vpn_open
        and troubleshooting.configured_attempt_limit is not None
        and len(troubleshooting.steps_attempted) >= troubleshooting.configured_attempt_limit
    ):
        return _submit_troubleshooting_limit_handoff(troubleshooting, record_event)
    elif (
        meeting_support is not None
        and meeting_support.approved_workaround_available
        and meeting_support.dashboard_restored_via_workaround
        and not meeting_support.dashboard_blocked
        and troubleshooting is not None
        and troubleshooting.vpn_open
    ):
        record_event("dashboard_access_restored_via_workaround")
        record_event("vpn_issue_still_open")
        if workaround_choice == "resume":
            record_event("employee_chose_to_resume_troubleshooting")
            return continue_individual_support()
        if workaround_choice == "pause":
            record_event("employee_chose_to_pause_troubleshooting")
            return {
                "status": "troubleshooting_paused",
                "message": "We’ll pause troubleshooting. Your VPN issue is still open.",
            }
        return {
            "status": "awaiting_troubleshooting_choice",
            "message": (
                "You can access the dashboard through the workaround, and your VPN "
                "issue is still open. Would you like to pause troubleshooting for "
                "your meeting or continue now?"
            ),
        }
    else:
        return continue_individual_support()

    record_event(reason)
    return route_outage(team)



def _submit_employee_it_request(
    request: EmployeeITRequest, record_event: Callable[[str], None]
) -> dict[str, str]:
    payload = {
        "request_reference": request.request_reference,
        "employee_id": request.employee_id,
        "issue": "VPN won't connect" if request.vpn_open else "VPN support follow-up",
        "steps_attempted": request.steps_attempted,
        "dashboard_restored_via_workaround": request.dashboard_restored_via_workaround,
        "vpn_open": request.vpn_open,
        "reason": "Employee explicitly requested IT help",
    }
    record_event("employee_requested_it_help")
    if request.dashboard_restored_via_workaround:
        record_event("dashboard_access_restored_via_workaround")
    if request.vpn_open:
        record_event("vpn_issue_still_open")

    message = "I’ve submitted your VPN issue to IT support and included what you’ve already tried."
    if request.dashboard_restored_via_workaround and request.vpn_open:
        message += (
            " Your dashboard access is working through the workaround, and your VPN "
            "issue is still open."
        )
    return _submit_individual_it_handoff(
        payload, request.submit_to_authorized_queue, record_event, message
    )


def _submit_urgent_meeting_handoff(
    context: MeetingSupportContext, record_event: Callable[[str], None]
) -> dict[str, str]:
    reason = (
        "Customer meeting is within 10 minutes, dashboard access is blocked, "
        "and no approved workaround is available. Skipped the next troubleshooting "
        "step to initiate individual IT handoff."
    )
    record_event(f"meeting_minutes_remaining={context.meeting_minutes_remaining}")
    record_event("dashboard_access=blocked")
    record_event("approved_workaround_available=false")
    record_event(reason)
    return _submit_individual_it_handoff(
        {
            "request_reference": context.request_reference,
            "employee_id": context.employee_id,
            "issue": "VPN issue open and dashboard access blocked",
            "steps_attempted": context.steps_attempted,
            "meeting_minutes_remaining": context.meeting_minutes_remaining,
            "approved_workaround_available": False,
            "reason": reason,
        },
        context.submit_to_authorized_queue,
        record_event,
        "I’ve submitted your VPN issue to IT support and included your meeting deadline.",
    )


def _submit_exhausted_troubleshooting_handoff(
    context: TroubleshootingContext, record_event: Callable[[str], None]
) -> dict[str, str]:
    record_event("vpn_issue=open")
    record_event("eligible_next_step_available=false")
    record_event("reason=no_eligible_troubleshooting_step")
    return _submit_individual_it_handoff(
        {
            "request_reference": context.request_reference,
            "employee_id": context.employee_id,
            "issue": "VPN issue open",
            "steps_attempted": context.steps_attempted,
            "dashboard_blocked": context.dashboard_blocked,
            "reason": "no_eligible_troubleshooting_step",
        },
        context.submit_to_authorized_queue,
        record_event,
        (
            "We’ve tried the approved steps that apply to your VPN issue, and it’s "
            "still unresolved. I’ve submitted it to IT support and included what "
            "you’ve already tried."
        ),
    )


def _submit_troubleshooting_limit_handoff(
    context: TroubleshootingContext, record_event: Callable[[str], None]
) -> dict[str, str]:
    attempts_used = len(context.steps_attempted)
    record_event("vpn_issue=open")
    record_event(f"troubleshooting_attempts_used={attempts_used}")
    record_event(f"troubleshooting_limit={context.configured_attempt_limit}")
    record_event("eligible_next_step_available=true")
    record_event("reason=troubleshooting_limit_reached")
    return _submit_individual_it_handoff(
        {
            "request_reference": context.request_reference,
            "employee_id": context.employee_id,
            "issue": "VPN issue open",
            "steps_attempted": context.steps_attempted,
            "dashboard_blocked": context.dashboard_blocked,
            "troubleshooting_attempts_used": attempts_used,
            "troubleshooting_limit": context.configured_attempt_limit,
            "next_step_skipped": context.eligible_next_step,
            "reason": "troubleshooting_limit_reached",
        },
        context.submit_to_authorized_queue,
        record_event,
        (
            "Your VPN issue is still unresolved, and we’ve reached the self-service "
            "troubleshooting limit. I’ve submitted it to IT support and included "
            "what you’ve already tried."
        ),
    )


def _submit_individual_it_handoff(
    payload: Mapping[str, object],
    submit_to_authorized_queue: Callable[[Mapping[str, object]], bool],
    record_event: Callable[[str], None],
    confirmed_message: str,
) -> dict[str, str]:
    try:
        submitted = submit_to_authorized_queue(payload)
    except TimeoutError:
        submitted = False

    if submitted is not True:
        record_event("it_handoff_submission_unconfirmed")
        return {
            "status": "submission_unconfirmed",
            "message": "I couldn't confirm that your VPN issue was submitted to IT support.",
        }

    record_event("it_handoff_submitted")
    confirmed_message += " I don’t yet have confirmation that IT support has acknowledged the request."
    return {"status": "submitted_awaiting_acknowledgement", "message": confirmed_message}

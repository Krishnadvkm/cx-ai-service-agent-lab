from dataclasses import dataclass
from typing import Callable, Collection, Mapping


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
) -> str | None:
    """Confirm the ticket or route the authorized report to configured IT support."""
    if max_lookup_attempts < 1:
        raise ValueError("At least one lookup attempt is required.")
    try:
        ticket_number = servicenow.create_incident(request_id)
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
        record_event("incident_confirmed_by_create")

    notify_employee(f"Your incident number is {ticket_number}.")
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


def dispatch_vpn_support(
    *,
    suspected_outage_team: str | None,
    route_outage: Callable[[str], dict[str, str]],
    continue_individual_support: Callable[[], dict[str, str]],
    record_event: Callable[[str], None],
    critical_impact_override: CriticalImpactOverride | None = None,
) -> dict[str, str]:
    """Dispatch a verified VPN request using the upstream BR-01 and BR-02 decisions."""
    if critical_impact_override is not None:
        team = critical_impact_override.team
        reason = critical_impact_override.reason
    elif suspected_outage_team is not None:
        team = suspected_outage_team
        reason = (
            "Suspected outage: three distinct verified employees reported matching VPN "
            "failures at the same site within five minutes."
        )
    else:
        return continue_individual_support()

    record_event(reason)
    return route_outage(team)

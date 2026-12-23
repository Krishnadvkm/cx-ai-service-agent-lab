def create_or_recover_incident(
    servicenow, request_id: str, *, record_event, notify_employee
) -> str | None:
    """Share the ticket number after ServiceNow confirms it."""
    try:
        ticket_number = servicenow.create_incident(request_id)
    except TimeoutError:
        record_event("create_timed_out")
        ticket_number = servicenow.lookup_by_request_id(request_id)
        if ticket_number is None:
            record_event("lookup_found_no_incident")
            return None
        record_event("incident_confirmed_by_lookup")
    else:
        record_event("incident_confirmed_by_create")

    notify_employee(f"Your incident number is {ticket_number}.")
    record_event("ticket_number_shared")
    return ticket_number
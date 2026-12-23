from runpy import run_path

from incident_workflow import create_or_recover_incident

fake_class = run_path("tests/fakes/servicenow.py")["LostResponseServiceNow"]
servicenow = fake_class()
request_id = "REQ-AC12-001"
observed = []

def record_event(event):
    observed.append(("event", event))

def notify_employee(message):
    observed.append(("notification", message))

assert not servicenow.incidents_by_request_id, "Expected an empty incident store."

ticket_number = create_or_recover_incident(
    servicenow,
    request_id,
    record_event=record_event,
    notify_employee=notify_employee,
)

assert ticket_number == "INC0012345", f"Unexpected ticket: {ticket_number!r}"
assert servicenow.incidents_by_request_id == {request_id: "INC0012345"}
assert servicenow.create_calls == [request_id], (
    f"Expected one create call for {request_id}, got {servicenow.create_calls!r}."
)
expected = [
    ("event", "create_timed_out"),
    ("event", "incident_confirmed_by_lookup"),
    ("notification", "Your incident number is INC0012345."),
    ("event", "ticket_number_shared"),
]
assert observed == expected, f"Unexpected sequence: {observed!r}"

for kind, value in observed:
    print(f"{kind}: {value}")
print("PASS: AC-12 recovered one incident and notified the employee after confirmation.")
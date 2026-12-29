"""Interactive, non-production runner for the VPN reference journeys."""

import argparse
import json
from copy import deepcopy
from uuid import uuid4

from vpn_self_service import VPNArticle, VPNTicketRequest, run_vpn_self_service


class LabServiceNow:
    """Record simulated VPN incident operations within one CLI process."""

    def __init__(self, employee_id: str, seed_match: bool):
        self.calls = []
        self.completed = {}
        self.incidents = {}
        if seed_match:
            self.incidents["INC0015001"] = {
                "requested_by": employee_id,
                "resolver_group": "Network Operations",
                "status": "open",
                "troubleshooting": [],
            }

    def find_confirmed_request(self, employee_id, request_reference):
        self.calls.append("lookup_completed_request")
        return self.completed.get((employee_id, request_reference))

    def find_authorized_match(self, employee_id):
        self.calls.append("lookup_authorized_match")
        return next(
            (number for number, fields in self.incidents.items()
             if fields["requested_by"] == employee_id and fields["status"] == "open"),
            None,
        )

    def create_incident(self, request_reference, fields):
        self.calls.append("create_incident")
        number = f"INC{15001 + len(self.incidents):07d}"
        self.incidents[number] = {**fields, "status": "open", "troubleshooting": []}
        self.completed[(fields["requested_by"], request_reference)] = number
        return number

    def append_incident_troubleshooting(
        self, number, *, employee_id, request_reference, steps_attempted, result,
    ):
        self.calls.append("update_incident")
        incident = self.incidents[number]
        if incident["requested_by"] != employee_id:
            raise PermissionError
        incident["troubleshooting"].append({
            "steps_attempted": steps_attempted,
            "result": result,
        })
        self.completed[(employee_id, request_reference)] = number
        return True


LAB_EMPLOYEE_ID = "LAB-EMPLOYEE-001"


def lab_vpn_article(employee_id: str) -> VPNArticle:
    return VPNArticle(
        "KB-VPN-001",
        "Restart the Windows VPN client",
        "Close the VPN client, reopen it, and reconnect.",
        True,
        frozenset({employee_id}),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ticket-mode", choices=("create", "reuse", "replay"))
    ticket_mode = parser.parse_args().ticket_mode
    employee_id = LAB_EMPLOYEE_ID
    session_id = f"{'RJ02' if ticket_mode else 'RJ01'}-{uuid4().hex}"
    service = LabServiceNow(employee_id, seed_match=ticket_mode == "reuse") if ticket_mode else None
    article = lab_vpn_article(employee_id)
    evidence = {
        "session_id": session_id,
        "transcript": [],
        "trace": [],
        "timeline": [],
        "incident_adapter": "in-memory simulator" if service else "disabled in this guidance-only fixture",
        "incident_creates": 0,
        "incident_updates": 0,
        "handoffs": [],
    }

    def show(message: str) -> None:
        evidence["transcript"].append({"speaker": "Agent", "text": message})
        evidence["timeline"].append({"message": message})
        print(f"Agent: {message}")

    def ask(question: str) -> bool:
        while True:
            answer = input(f"{question} [yes/no] ").strip().lower()
            if answer in {"yes", "y", "no", "n"}:
                evidence["transcript"].extend([
                    {"speaker": "Agent", "text": question},
                    {"speaker": "Priya", "text": answer},
                ])
                return answer in {"yes", "y"}
            print("Enter yes or no.")

    def capture_handoff(team: str) -> dict[str, str]:
        evidence["handoffs"].append(team)
        return {"status": "simulated_handoff", "message": "A lab handoff was recorded."}

    print(f"VPN support lab | Test Priya | {session_id}")
    evidence["transcript"].append({
        "speaker": "Priya",
        "text": "My VPN won’t connect, and I can’t open the dashboard.",
    })
    def record_event(event: str) -> None:
        evidence["trace"].append(event)
        evidence["timeline"].append({"event": event})

    def collect_confirmation():
        return ask("Is the VPN connected?"), ask("Can you open the dashboard?")

    ticket_request = None
    if service is not None:
        ticket_request = VPNTicketRequest(
            session_id, "Network Operations", service, show,
            find_authorized_match=service.find_authorized_match,
            find_confirmed_request=service.find_confirmed_request,
        )

    def collect_ticket_request():
        if ask("Would you like me to create an IT ticket?"):
            return ticket_request
        return None

    def run_workflow(confirmation, ticket=None):
        return run_vpn_self_service(
            employee_id,
            verify_identity=lambda candidate: candidate == employee_id,
            lookup_vpn_article=lambda: article,
            offer_step=show,
            collect_confirmation=confirmation,
            continue_individual_support=lambda: {
                "status": "unresolved",
                "message": "Your issue is still open. This lab session ends here.",
            },
            route_outage=capture_handoff,
            verification_channel="IT Service Desk Identity Verification",
            record_event=record_event,
            collect_ticket_request=ticket,
        )

    answers = None

    def remember_confirmation():
        nonlocal answers
        answers = collect_confirmation()
        return answers

    try:
        result = run_workflow(remember_confirmation, collect_ticket_request if service else None)
    except (EOFError, KeyboardInterrupt):
        print("\nLab session ended before the required answers were collected.")
        return 1

    if "message" in result:
        show(result["message"])
    evidence["status"] = result["status"]
    if "incident_number" in result:
        evidence["incident_number"] = result["incident_number"]
    if ticket_mode == "replay" and result["status"] == "incident_created":
        prior_store = deepcopy(service.incidents)
        prior_calls = len(service.calls)
        prior_handoffs = len(evidence["handoffs"])
        replay = run_workflow(lambda: answers, lambda: ticket_request)
        evidence["replay"] = {
            **replay,
            "store_unchanged": service.incidents == prior_store,
            "incident_calls": service.calls[prior_calls:],
            "handoff_count": len(evidence["handoffs"]) - prior_handoffs,
        }
    if service is not None:
        evidence["incident_creates"] = service.calls.count("create_incident")
        evidence["incident_updates"] = service.calls.count("update_incident")
        evidence["incident_calls"] = service.calls
        evidence["incident_store"] = service.incidents
    print("LAB_EVIDENCE " + json.dumps(evidence, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

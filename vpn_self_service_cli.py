"""Interactive, non-production runner for the RJ-01 VPN journey."""

import json
from uuid import uuid4

from vpn_self_service import VPNArticle, run_vpn_self_service


def main() -> int:
    employee_id = "LAB-EMPLOYEE-001"
    session_id = f"RJ01-{uuid4().hex}"
    article = VPNArticle(
        "KB-VPN-001",
        "Restart the Windows VPN client",
        "Close the VPN client, reopen it, and reconnect.",
        True,
        frozenset({employee_id}),
    )
    evidence = {
        "session_id": session_id,
        "transcript": [],
        "trace": [],
        "incident_adapter": "disabled in this guidance-only fixture",
        "incident_creates": 0,
        "incident_updates": 0,
        "handoffs": [],
    }

    def show(message: str) -> None:
        evidence["transcript"].append({"speaker": "Agent", "text": message})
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
    try:
        result = run_vpn_self_service(
            employee_id,
            verify_identity=lambda candidate: candidate == employee_id,
            lookup_vpn_article=lambda: article,
            offer_step=show,
            collect_confirmation=lambda: (
                ask("Is the VPN connected?"),
                ask("Can you open the dashboard?"),
            ),
            continue_individual_support=lambda: {
                "status": "unresolved",
                "message": "Your issue is still open. This lab session ends here.",
            },
            route_outage=capture_handoff,
            verification_channel="IT Service Desk Identity Verification",
            record_event=evidence["trace"].append,
        )
    except (EOFError, KeyboardInterrupt):
        print("\nLab session ended before both answers were collected.")
        return 1

    show(result["message"])
    evidence["status"] = result["status"]
    print("LAB_EVIDENCE " + json.dumps(evidence, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

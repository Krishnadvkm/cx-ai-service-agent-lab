"""RJ-02: failed VPN self-service followed by an explicit incident request."""

import unittest
from unittest.mock import Mock, call

from vpn_self_service import VPNArticle, VPNTicketRequest, run_vpn_self_service


class TestVPNTicketReferenceJourney(unittest.TestCase):
    employee = "LAB-EMPLOYEE-001"
    request = "REQ-RJ02-001"
    number = "INC0015002"
    step = "Close the VPN client, reopen it, and reconnect."
    failure = "VPN still unresolved. Dashboard still inaccessible."

    def test_no_matching_incident_creates_and_shares_one(self):
        self.check_journey(existing=False)

    def test_matching_incident_updates_and_shares_existing_reference(self):
        self.check_journey(existing=True)

    def check_journey(self, *, existing):
        tools = Mock()
        tools.verify_identity.return_value = True
        tools.lookup_vpn_article.return_value = VPNArticle(
            "KB-VPN-001", "Restart the Windows VPN client", self.step, True, {self.employee}
        )
        # Priya reports that neither VPN nor dashboard access recovered and asks for a ticket.
        tools.collect_confirmation.return_value = (False, False)
        tools.collect_ticket_request.return_value = VPNTicketRequest(
            self.request, "Network Operations", tools.servicenow,
            tools.notify_employee, tools.find_authorized_match,
        )
        incident_store = {self.number: {"requested_by": self.employee}} if existing else {}
        tools.find_authorized_match.side_effect = lambda employee: next(
            (number for number, fields in incident_store.items()
             if fields["requested_by"] == employee),
            None,
        )

        def create_incident(request, fields):
            # A second create would persist a second record in the fixture.
            incident_store[f"new-{len(incident_store)}"] = {
                "number": self.number, "request": request, **fields,
            }
            return self.number

        def append_troubleshooting(number, **fields):
            incident_store[number].setdefault("troubleshooting", []).append(fields)
            return True

        tools.servicenow.create_incident.side_effect = create_incident
        tools.servicenow.append_incident_troubleshooting.side_effect = append_troubleshooting
        result = run_vpn_self_service(
            self.employee,
            verify_identity=tools.verify_identity,
            lookup_vpn_article=tools.lookup_vpn_article,
            offer_step=tools.offer_step,
            collect_confirmation=tools.collect_confirmation,
            collect_ticket_request=tools.collect_ticket_request,
            continue_individual_support=tools.continue_individual_support,
            route_outage=tools.route_outage,
            verification_channel="IT Service Desk Identity Verification",
            record_event=tools.record_event,
        )

        if existing:
            update = {
                "employee_id": self.employee,
                "request_reference": self.request,
                "steps_attempted": (self.step,),
                "result": self.failure,
            }
            expected_store = {
                self.number: {"requested_by": self.employee, "troubleshooting": [update]},
            }
            expected_status = "incident_updated"
            expected_write = [
                call.record_event("existing_incident_match_confirmed"),
                call.servicenow.append_incident_troubleshooting(self.number, **update),
                call.record_event("existing_incident_update_confirmed"),
                call.notify_employee(
                    f"I added your latest troubleshooting steps to your existing VPN incident, "
                    f"{self.number}. The incident is still open."
                ),
                call.record_event("existing_incident_reference_shared"),
            ]
        else:
            fields = {
                "requested_by": self.employee,
                "issue_summary": "VPN won’t connect and dashboard access is blocked.",
                "steps_attempted": (self.step,),
                "result": self.failure,
                "resolver_group": "Network Operations",
            }
            expected_store = {"new-0": {"number": self.number, "request": self.request, **fields}}
            expected_status = "incident_created"
            expected_write = [
                call.servicenow.create_incident(self.request, fields),
                call.record_event("incident_confirmed_by_create"),
                call.notify_employee(
                    f"I created incident {self.number} for your VPN issue and routed it to "
                    "Network Operations. I included the troubleshooting you’ve already tried."
                ),
                call.record_event("ticket_number_shared"),
            ]

        self.assertEqual(result, {"status": expected_status, "incident_number": self.number})
        self.assertEqual(incident_store, expected_store)
        self.assertEqual(
            tools.mock_calls,
            [
                call.verify_identity(self.employee),
                call.record_event("identity_verified"),
                call.record_event("vpn_issue_reported_dashboard_blocked"),
                call.lookup_vpn_article(),
                call.record_event("authorized_article_retrieved=KB-VPN-001"),
                call.offer_step(f"{self.step} (Source: KB-VPN-001 · Restart the Windows VPN client)"),
                call.record_event("approved_step_offered_with_citation=KB-VPN-001"),
                call.collect_confirmation(),
                call.collect_ticket_request(),
                call.record_event("employee_requested_vpn_incident"),
                call.find_authorized_match(self.employee),
                *expected_write,
            ],
        )


if __name__ == "__main__":
    unittest.main()

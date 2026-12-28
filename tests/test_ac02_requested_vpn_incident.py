"""AC-02 verifies creation of one confirmed incident after failed self-service."""

import unittest
from unittest.mock import Mock, call

from vpn_self_service import VPNArticle, VPNTicketRequest, run_vpn_self_service


class TestAC02RequestedVPNIncident(unittest.TestCase):
    def setUp(self):
        self.actions = Mock()
        self.incidents = {}
        self.employee_id = "LAB-EMPLOYEE-001"
        self.step = "Close the VPN client, reopen it, and reconnect."
        self.actions.verify_identity.return_value = True
        self.actions.lookup_vpn_article.return_value = VPNArticle(
            "KB-VPN-001", "Restart the Windows VPN client", self.step, True,
            frozenset({self.employee_id}),
        )
        self.actions.collect_confirmation.return_value = (False, False)
        # Lab input represents Priya's explicit request after the failed restart.
        self.actions.collect_ticket_request.return_value = VPNTicketRequest(
            "REQ-AC02-001", "Network Operations", self.actions.servicenow,
            self.actions.notify_employee,
        )
        self.actions.continue_individual_support.return_value = {"status": "continue"}

    def run_journey(self):
        return run_vpn_self_service(
            self.employee_id,
            verify_identity=self.actions.verify_identity,
            lookup_vpn_article=self.actions.lookup_vpn_article,
            offer_step=self.actions.offer_step,
            collect_confirmation=self.actions.collect_confirmation,
            continue_individual_support=self.actions.continue_individual_support,
            route_outage=self.actions.route_outage,
            verification_channel="IT Service Desk Identity Verification",
            record_event=self.actions.record_event,
            collect_ticket_request=self.actions.collect_ticket_request,
        )

    def test_creates_one_routed_incident_and_shares_only_after_confirmation(self):
        def create_incident(request_reference, fields):
            self.incidents[request_reference] = {"number": "INC0015002", **fields}
            return "INC0015002"

        self.actions.servicenow.create_incident.side_effect = create_incident
        fields = {
            "requested_by": self.employee_id,
            "issue_summary": "VPN won’t connect and dashboard access is blocked.",
            "steps_attempted": (self.step,),
            "result": "VPN still unresolved. Dashboard still inaccessible.",
            "resolver_group": "Network Operations",
        }

        self.assertEqual(
            self.run_journey(),
            {"status": "incident_created", "incident_number": "INC0015002"},
        )
        self.actions.servicenow.create_incident.assert_called_once_with("REQ-AC02-001", fields)
        self.assertEqual(self.incidents, {"REQ-AC02-001": {"number": "INC0015002", **fields}})
        self.assertEqual(
            self.actions.mock_calls[-6:],
            [
                call.collect_ticket_request(),
                call.record_event("employee_requested_vpn_incident"),
                call.servicenow.create_incident("REQ-AC02-001", fields),
                call.record_event("incident_confirmed_by_create"),
                call.notify_employee(
                    "I created incident INC0015002 for your VPN issue and routed it to "
                    "Network Operations. I included the troubleshooting you’ve already tried."
                ),
                call.record_event("ticket_number_shared"),
            ],
        )
        self.actions.continue_individual_support.assert_not_called()
        self.actions.route_outage.assert_not_called()

    def test_unsuccessful_troubleshooting_without_ticket_request_does_not_create(self):
        self.actions.collect_ticket_request.return_value = None

        self.assertEqual(self.run_journey(), {"status": "continue"})
        self.actions.servicenow.create_incident.assert_not_called()
        self.actions.notify_employee.assert_not_called()

    def test_unconfirmed_creation_does_not_share_a_reference(self):
        self.actions.servicenow.create_incident.return_value = None

        self.assertEqual(self.run_journey(), {"status": "incident_creation_unconfirmed"})
        self.actions.servicenow.create_incident.assert_called_once()
        self.actions.notify_employee.assert_not_called()


if __name__ == "__main__":
    unittest.main()

"""AC-04 verifies that a confirmed match updates the existing incident once."""

import unittest
from unittest.mock import Mock, call

from vpn_self_service import VPNArticle, VPNTicketRequest, run_vpn_self_service


class TestAC04UpdateMatchingIncident(unittest.TestCase):
    def setUp(self):
        self.actions = Mock()
        self.employee_id = "LAB-EMPLOYEE-001"
        self.ticket = "INC0015002"
        self.reference = "REQ-AC04-001"
        self.step = "Restarted the VPN client and tried reconnecting."
        self.result = "VPN still unresolved. Dashboard still inaccessible."
        self.store = {
            self.ticket: {"status": "open", "notes": ["Original VPN incident"]}
        }
        self.actions.verify_identity.return_value = True
        self.actions.lookup_vpn_article.return_value = VPNArticle(
            "KB-VPN-001", "Restart the Windows VPN client", self.step, True,
            frozenset({self.employee_id}),
        )
        self.actions.collect_confirmation.return_value = (False, False)
        self.actions.find_authorized_match.return_value = self.ticket
        self.actions.collect_ticket_request.return_value = VPNTicketRequest(
            self.reference, "Network Operations", self.actions.servicenow,
            self.actions.notify_employee, self.actions.find_authorized_match,
        )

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

    def test_existing_incident_is_updated_once_and_shared_after_confirmation(self):
        def append_troubleshooting(ticket, *, employee_id, request_reference, steps_attempted, result):
            self.assertEqual(employee_id, self.employee_id)
            self.store[ticket]["notes"].append((request_reference, steps_attempted, result))
            return True

        self.actions.servicenow.append_incident_troubleshooting.side_effect = append_troubleshooting

        self.assertEqual(
            self.run_journey(), {"status": "incident_updated", "incident_number": self.ticket}
        )
        self.assertEqual(
            self.actions.mock_calls[-6:],
            [
                call.find_authorized_match(self.employee_id),
                call.record_event("existing_incident_match_confirmed"),
                call.servicenow.append_incident_troubleshooting(
                    self.ticket, employee_id=self.employee_id,
                    request_reference=self.reference, steps_attempted=(self.step,),
                    result=self.result,
                ),
                call.record_event("existing_incident_update_confirmed"),
                call.notify_employee(
                    "I added your latest troubleshooting steps to your existing VPN "
                    "incident, INC0015002. The incident is still open."
                ),
                call.record_event("existing_incident_reference_shared"),
            ],
        )
        self.actions.servicenow.append_incident_troubleshooting.assert_called_once()
        self.actions.servicenow.create_incident.assert_not_called()
        self.assertEqual(
            self.store,
            {self.ticket: {"status": "open", "notes": [
                "Original VPN incident", (self.reference, (self.step,), self.result),
            ]}},
        )

    def test_unconfirmed_update_does_not_share_or_create_an_incident(self):
        self.actions.servicenow.append_incident_troubleshooting.side_effect = TimeoutError

        self.assertEqual(self.run_journey(), {"status": "incident_update_unconfirmed"})
        self.actions.servicenow.append_incident_troubleshooting.assert_called_once()
        self.actions.servicenow.create_incident.assert_not_called()
        self.actions.notify_employee.assert_not_called()

    def test_denied_lookup_does_not_create_or_update_an_incident(self):
        self.actions.find_authorized_match.side_effect = PermissionError

        self.assertEqual(self.run_journey(), {"status": "incident_match_unconfirmed"})
        self.assertEqual(self.actions.servicenow.mock_calls, [])
        self.actions.notify_employee.assert_not_called()


if __name__ == "__main__":
    unittest.main()

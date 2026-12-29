"""PI-03 checks sequential replay of a confirmed VPN request."""

import unittest
from copy import deepcopy
from unittest.mock import Mock, call

from vpn_self_service import VPNArticle, VPNTicketRequest, run_vpn_self_service


class TestVPNTicketReplay(unittest.TestCase):
    employee = "LAB-EMPLOYEE-001"
    request = "REQ-PI03-001"
    number = "INC0015002"

    def setUp(self):
        self.adapters = Mock()
        self.store = []
        self.adapters.verify_identity.return_value = True
        self.adapters.collect_confirmation.return_value = (False, False)
        self.adapters.find_authorized_match.return_value = None
        self.adapters.find_confirmed_request.side_effect = self.find_confirmed_request
        self.adapters.servicenow.create_incident.side_effect = self.create_incident
        self.adapters.lookup_article.return_value = VPNArticle(
            "KB-VPN-001", "Restart the Windows VPN client",
            "Close the VPN client, reopen it, and reconnect.", True, {self.employee},
        )
        self.adapters.collect_ticket_request.return_value = VPNTicketRequest(
            request_reference=self.request,
            resolver_group="Network Operations",
            servicenow=self.adapters.servicenow,
            notify_employee=self.adapters.notify_employee,
            find_authorized_match=self.adapters.find_authorized_match,
            find_confirmed_request=self.adapters.find_confirmed_request,
        )

    def create_incident(self, request, fields):
        number = f"INC{15002 + len(self.store):07d}"
        self.store.append({"request": request, "number": number, **fields})
        return number

    def find_confirmed_request(self, employee, request):
        return next(
            (row["number"] for row in self.store
             if row["requested_by"] == employee and row["request"] == request),
            None,
        )

    def run_request(self):
        return run_vpn_self_service(
            self.employee,
            verify_identity=self.adapters.verify_identity,
            lookup_vpn_article=self.adapters.lookup_article,
            offer_step=self.adapters.offer_step,
            collect_confirmation=self.adapters.collect_confirmation,
            continue_individual_support=self.adapters.continue_individual_support,
            route_outage=self.adapters.route_outage,
            verification_channel="IT Service Desk Identity Verification",
            record_event=self.adapters.record_event,
            collect_ticket_request=self.adapters.collect_ticket_request,
        )

    def test_replay_returns_confirmed_ticket_without_more_writes_or_handoffs(self):
        self.assertEqual(self.run_request(), {
            "status": "incident_created", "incident_number": self.number,
        })
        self.assertEqual(len(self.store), 1)
        snapshot = deepcopy(self.store)
        call_count = len(self.adapters.mock_calls)
        self.adapters.find_authorized_match.return_value = self.number

        self.assertEqual(self.run_request(), {
            "status": "incident_already_confirmed", "incident_number": self.number,
        })
        self.assertEqual(self.store, snapshot)
        self.assertEqual(self.adapters.servicenow.create_incident.call_count, 1)
        self.adapters.servicenow.append_incident_troubleshooting.assert_not_called()
        self.adapters.find_authorized_match.assert_called_once_with(self.employee)
        self.adapters.continue_individual_support.assert_not_called()
        self.adapters.route_outage.assert_not_called()
        replay_calls = self.adapters.mock_calls[call_count:]
        self.assertEqual(replay_calls[-4:], [
            call.find_confirmed_request(self.employee, self.request),
            call.record_event("incident_replay_confirmed"),
            call.notify_employee(f"Your VPN request is already recorded as incident {self.number}."),
            call.record_event("ticket_number_shared"),
        ])

    def test_unconfirmed_replay_lookup_never_falls_through_to_a_write(self):
        self.adapters.find_confirmed_request.side_effect = TimeoutError

        self.assertEqual(self.run_request(), {"status": "incident_replay_lookup_unconfirmed"})
        self.assertEqual(self.store, [])
        self.adapters.find_authorized_match.assert_not_called()
        self.assertEqual(self.adapters.servicenow.mock_calls, [])
        self.adapters.notify_employee.assert_not_called()
        self.adapters.continue_individual_support.assert_not_called()
        self.adapters.route_outage.assert_not_called()


if __name__ == "__main__":
    unittest.main()

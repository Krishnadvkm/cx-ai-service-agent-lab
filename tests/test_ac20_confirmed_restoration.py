"""AC-20 checks for ending a VPN session after employee-confirmed restoration."""

import unittest
from unittest.mock import Mock, call, patch

from incident_workflow import dispatch_vpn_support


class TestAC20ConfirmedRestoration(unittest.TestCase):
    def setUp(self):
        self.actions = Mock()
        self.actions.continue_individual_support.return_value = {
            "step": "Check connectivity again"
        }

    def dispatch(self, *, vpn_confirmed, dashboard_confirmed):
        return dispatch_vpn_support(
            suspected_outage_team=None,
            route_outage=self.actions.route_outage,
            continue_individual_support=self.actions.continue_individual_support,
            record_event=self.actions.record_event,
            vpn_connectivity_confirmed=vpn_confirmed,
            dashboard_access_confirmed=dashboard_confirmed,
        )

    @patch("incident_workflow._submit_employee_it_request")
    def test_both_confirmations_resolve_without_troubleshooting_or_handoffs(
        self, submit_employee_it_request
    ):
        response = self.dispatch(vpn_confirmed=True, dashboard_confirmed=True)

        self.assertEqual(
            response,
            {
                "status": "resolved",
                "message": (
                    "Thanks for confirming that the VPN is connected and you can access "
                    "the dashboard. I’ll end this troubleshooting session."
                ),
            },
        )
        self.assertEqual(
            self.actions.mock_calls,
            [
                call.record_event("vpn_connectivity_confirmed_by_employee"),
                call.record_event("dashboard_access_confirmed_by_employee"),
                call.record_event("troubleshooting_ended_both_outcomes_confirmed"),
            ],
        )
        submit_employee_it_request.assert_not_called()

    def test_vpn_confirmation_alone_continues_troubleshooting(self):
        response = self.dispatch(vpn_confirmed=True, dashboard_confirmed=False)

        self.assertEqual(response, {"step": "Check connectivity again"})
        self.assertEqual(self.actions.mock_calls, [call.continue_individual_support()])

    def test_dashboard_confirmation_alone_continues_troubleshooting(self):
        response = self.dispatch(vpn_confirmed=False, dashboard_confirmed=True)

        self.assertEqual(response, {"step": "Check connectivity again"})
        self.assertEqual(self.actions.mock_calls, [call.continue_individual_support()])


if __name__ == "__main__":
    unittest.main()

"""AC-19 checks the employee's choice to request human support."""

import unittest
from unittest.mock import Mock, call

from incident_workflow import EmployeeITRequest, dispatch_vpn_support


class TestAC19EmployeeITHandoff(unittest.TestCase):
    def setUp(self):
        self.actions = Mock()
        self.request = EmployeeITRequest(
            request_reference="REQ-AC19-001",
            employee_id="LAB-EMPLOYEE-019",
            steps_attempted=("Restarted the VPN client",),
            dashboard_restored_via_workaround=True,
            vpn_open=True,
            submit_to_authorized_queue=self.actions.submit_to_authorized_queue,
        )

    def dispatch(self, *, suspected_outage_team=None):
        return dispatch_vpn_support(
            suspected_outage_team=suspected_outage_team,
            route_outage=self.actions.route_outage,
            continue_individual_support=self.actions.continue_individual_support,
            record_event=self.actions.record_event,
            employee_it_request=self.request,
        )

    def test_explicit_request_submits_context_once_and_reports_pending_receipt(self):
        self.actions.submit_to_authorized_queue.return_value = True

        response = self.dispatch()

        self.assertEqual(
            self.actions.mock_calls,
            [
                call.record_event("employee_requested_it_help"),
                call.record_event("dashboard_access_restored_via_workaround"),
                call.record_event("vpn_issue_still_open"),
                call.submit_to_authorized_queue(
                    {
                        "request_reference": "REQ-AC19-001",
                        "employee_id": "LAB-EMPLOYEE-019",
                        "issue": "VPN won't connect",
                        "steps_attempted": ("Restarted the VPN client",),
                        "dashboard_restored_via_workaround": True,
                        "vpn_open": True,
                        "reason": "Employee explicitly requested IT help",
                    }
                ),
                call.record_event("it_handoff_submitted"),
            ],
        )
        self.assertEqual(
            response,
            {
                "status": "submitted_awaiting_acknowledgement",
                "message": (
                    "I’ve submitted your VPN issue to IT support and included what you’ve "
                    "already tried. Your dashboard access is working through the workaround, "
                    "and your VPN issue is still open. I don’t yet have confirmation that IT "
                    "support has acknowledged the request."
                ),
            },
        )

    def test_unconfirmed_submission_does_not_claim_success(self):
        self.actions.submit_to_authorized_queue.side_effect = TimeoutError

        response = self.dispatch()

        self.actions.submit_to_authorized_queue.assert_called_once()
        self.actions.continue_individual_support.assert_not_called()
        self.actions.record_event.assert_called_with("it_handoff_submission_unconfirmed")
        self.assertEqual(
            response,
            {
                "status": "submission_unconfirmed",
                "message": "I couldn't confirm that your VPN issue was submitted to IT support.",
            },
        )

    def test_qualifying_outage_takes_priority_over_individual_it_request(self):
        self.actions.route_outage.return_value = {"status": "routing_requested"}

        self.assertEqual(
            self.dispatch(suspected_outage_team="Network Operations"),
            {"status": "routing_requested"},
        )

        self.actions.route_outage.assert_called_once_with("Network Operations")
        self.actions.submit_to_authorized_queue.assert_not_called()
        self.actions.continue_individual_support.assert_not_called()


if __name__ == "__main__":
    unittest.main()

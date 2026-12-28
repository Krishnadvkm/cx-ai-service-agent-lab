"""Verify the AC-23 fallback when approved troubleshooting is exhausted."""

import unittest
from dataclasses import replace
from unittest.mock import Mock, call

from incident_workflow import TroubleshootingContext, dispatch_vpn_support


class TestAC23NoEligibleNextStep(unittest.TestCase):
    def setUp(self):
        self.actions = Mock()
        self.context = TroubleshootingContext(
            request_reference="REQ-AC23-001",
            employee_id="LAB-EMPLOYEE-023",
            steps_attempted=("Restarted the VPN client", "Disconnected and reconnected the VPN"),
            vpn_open=True,
            dashboard_blocked=True,
            eligible_next_step_available=False,
            submit_to_authorized_queue=self.actions.submit_to_authorized_queue,
        )

    def dispatch(self, context):
        return dispatch_vpn_support(
            suspected_outage_team=None,
            route_outage=self.actions.route_outage,
            continue_individual_support=self.actions.continue_individual_support,
            record_event=self.actions.record_event,
            troubleshooting=context,
        )

    def test_exhausted_steps_submit_once_and_report_pending_acknowledgement(self):
        self.actions.submit_to_authorized_queue.return_value = True

        response = self.dispatch(self.context)

        self.assertEqual(
            self.actions.mock_calls,
            [
                call.record_event("vpn_issue=open"),
                call.record_event("eligible_next_step_available=false"),
                call.record_event("reason=no_eligible_troubleshooting_step"),
                call.submit_to_authorized_queue(
                    {
                        "request_reference": "REQ-AC23-001",
                        "employee_id": "LAB-EMPLOYEE-023",
                        "issue": "VPN issue open",
                        "steps_attempted": (
                            "Restarted the VPN client",
                            "Disconnected and reconnected the VPN",
                        ),
                        "dashboard_blocked": True,
                        "reason": "no_eligible_troubleshooting_step",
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
                    "We’ve tried the approved steps that apply to your VPN issue, and it’s "
                    "still unresolved. I’ve submitted it to IT support and included what "
                    "you’ve already tried. I don’t yet have confirmation that IT support "
                    "has acknowledged the request."
                ),
            },
        )

    def test_submission_timeout_reports_unconfirmed(self):
        self.actions.submit_to_authorized_queue.side_effect = TimeoutError

        self.assertEqual(
            self.dispatch(self.context),
            {
                "status": "submission_unconfirmed",
                "message": "I couldn't confirm that your VPN issue was submitted to IT support.",
            },
        )
        self.actions.submit_to_authorized_queue.assert_called_once()
        self.actions.continue_individual_support.assert_not_called()
        self.assertEqual(
            self.actions.record_event.call_args, call("it_handoff_submission_unconfirmed")
        )

    def test_eligible_step_still_available_continues_self_service(self):
        self.dispatch(replace(self.context, eligible_next_step_available=True))

        self.assertEqual(self.actions.mock_calls, [call.continue_individual_support()])


if __name__ == "__main__":
    unittest.main()

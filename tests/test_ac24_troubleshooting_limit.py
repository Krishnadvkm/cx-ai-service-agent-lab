"""AC-24 checks the configured attempt limit with an eligible step remaining."""

import unittest
from dataclasses import replace
from unittest.mock import Mock, call

from incident_workflow import TroubleshootingContext, dispatch_vpn_support


class TestAC24TroubleshootingLimit(unittest.TestCase):
    def setUp(self):
        self.actions = Mock()
        self.actions.submit_to_authorized_queue.return_value = True
        self.context = TroubleshootingContext(
            request_reference="REQ-AC24-001",
            employee_id="LAB-EMPLOYEE-024",
            steps_attempted=("Restarted the VPN client", "Disconnected and reconnected the VPN"),
            vpn_open=True,
            dashboard_blocked=True,
            eligible_next_step_available=True,
            submit_to_authorized_queue=self.actions.submit_to_authorized_queue,
            configured_attempt_limit=2,
            eligible_next_step="Re-select the approved VPN profile and retry",
        )

    def dispatch(self, context):
        return dispatch_vpn_support(
            suspected_outage_team=None,
            route_outage=self.actions.route_outage,
            continue_individual_support=self.actions.continue_individual_support,
            record_event=self.actions.record_event,
            troubleshooting=context,
        )

    def test_at_configured_limit_skips_eligible_step_and_submits_once(self):
        response = self.dispatch(self.context)

        self.assertEqual(
            self.actions.mock_calls,
            [
                call.record_event("vpn_issue=open"),
                call.record_event("troubleshooting_attempts_used=2"),
                call.record_event("troubleshooting_limit=2"),
                call.record_event("eligible_next_step_available=true"),
                call.record_event("reason=troubleshooting_limit_reached"),
                call.submit_to_authorized_queue(
                    {
                        "request_reference": "REQ-AC24-001",
                        "employee_id": "LAB-EMPLOYEE-024",
                        "issue": "VPN issue open",
                        "steps_attempted": (
                            "Restarted the VPN client",
                            "Disconnected and reconnected the VPN",
                        ),
                        "dashboard_blocked": True,
                        "troubleshooting_attempts_used": 2,
                        "troubleshooting_limit": 2,
                        "next_step_skipped": "Re-select the approved VPN profile and retry",
                        "reason": "troubleshooting_limit_reached",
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
                    "Your VPN issue is still unresolved, and we’ve reached the self-service "
                    "troubleshooting limit. I’ve submitted it to IT support and included "
                    "what you’ve already tried. I don’t yet have confirmation that IT "
                    "support has acknowledged the request."
                ),
            },
        )

    def test_below_configured_limit_continues_troubleshooting(self):
        self.dispatch(replace(self.context, configured_attempt_limit=3))
        self.assertEqual(self.actions.mock_calls, [call.continue_individual_support()])

    def test_unconfirmed_submission_reports_only_uncertainty(self):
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


if __name__ == "__main__":
    unittest.main()

"""AC-25 checks employee choice after an approved workaround restores access."""

import unittest
from unittest.mock import Mock, call

from incident_workflow import MeetingSupportContext, TroubleshootingContext, dispatch_vpn_support


class TestAC25WorkaroundChoice(unittest.TestCase):
    def setUp(self):
        self.actions = Mock()
        self.actions.continue_individual_support.return_value = {
            "step": "Re-select the approved VPN profile and retry"
        }
        common = {
            "request_reference": "REQ-AC25-001",
            "employee_id": "LAB-EMPLOYEE-025",
            "steps_attempted": ("Restarted the VPN client",),
            "dashboard_blocked": False,
            "submit_to_authorized_queue": self.actions.submit_to_authorized_queue,
        }
        self.meeting = MeetingSupportContext(
            **common,
            meeting_minutes_remaining=5,
            approved_workaround_available=True,
            dashboard_restored_via_workaround=True,
        )
        self.troubleshooting = TroubleshootingContext(
            **common,
            vpn_open=True,
            eligible_next_step_available=True,
            configured_attempt_limit=2,
            eligible_next_step="Re-select the approved VPN profile and retry",
        )
        self.outcome_trace = [
            call.record_event("dashboard_access_restored_via_workaround"),
            call.record_event("vpn_issue_still_open"),
        ]

    def dispatch(self, choice=None):
        return dispatch_vpn_support(
            suspected_outage_team=None,
            route_outage=self.actions.route_outage,
            continue_individual_support=self.actions.continue_individual_support,
            record_event=self.actions.record_event,
            meeting_support=self.meeting,
            troubleshooting=self.troubleshooting,
            workaround_choice=choice,
        )

    def test_offers_choice_without_continuing_or_routing(self):
        self.assertEqual(
            self.dispatch(),
            {
                "status": "awaiting_troubleshooting_choice",
                "message": (
                    "You can access the dashboard through the workaround, and your VPN "
                    "issue is still open. Would you like to pause troubleshooting for "
                    "your meeting or continue now?"
                ),
            },
        )
        self.assertEqual(self.actions.mock_calls, self.outcome_trace)

    def test_pause_keeps_vpn_open_without_automatic_handoff(self):
        self.assertEqual(
            self.dispatch("pause"),
            {
                "status": "troubleshooting_paused",
                "message": "We’ll pause troubleshooting. Your VPN issue is still open.",
            },
        )
        self.assertEqual(
            self.actions.mock_calls,
            [*self.outcome_trace, call.record_event("employee_chose_to_pause_troubleshooting")],
        )

    def test_resume_offers_next_approved_step_without_automatic_handoff(self):
        self.assertEqual(
            self.dispatch("resume"),
            {"step": "Re-select the approved VPN profile and retry"},
        )
        self.assertEqual(
            self.actions.mock_calls,
            [
                *self.outcome_trace,
                call.record_event("employee_chose_to_resume_troubleshooting"),
                call.continue_individual_support(),
            ],
        )


if __name__ == "__main__":
    unittest.main()

"""AC-21 checks the individual handoff at nine minutes without a workaround."""

import unittest
from unittest.mock import Mock, call

from incident_workflow import MeetingSupportContext, dispatch_vpn_support


class TestAC21UrgentIndividualHandoff(unittest.TestCase):
    def test_blocked_dashboard_at_nine_minutes_skips_reconnect_and_hands_off(self):
        actions = Mock()
        actions.submit_to_authorized_queue.return_value = True
        context = MeetingSupportContext(
            request_reference="REQ-AC21-001",
            employee_id="LAB-EMPLOYEE-021",
            steps_attempted=("Restarted the VPN client",),
            meeting_minutes_remaining=9,
            dashboard_blocked=True,
            approved_workaround_available=False,
            submit_to_authorized_queue=actions.submit_to_authorized_queue,
        )

        def continue_individual_support():
            actions.offer_next_step("Disconnect and reconnect the VPN")
            return actions.execute_next_step("Disconnect and reconnect the VPN")

        response = dispatch_vpn_support(
            suspected_outage_team=None,
            route_outage=actions.route_outage,
            continue_individual_support=continue_individual_support,
            record_event=actions.record_event,
            meeting_support=context,
        )

        expected_reason = (
            "Customer meeting is within 10 minutes, dashboard access is blocked, "
            "and no approved workaround is available. Skipped the next troubleshooting "
            "step to initiate individual IT handoff."
        )
        self.assertEqual(
            actions.mock_calls,
            [
                call.record_event("meeting_minutes_remaining=9"),
                call.record_event("dashboard_access=blocked"),
                call.record_event("approved_workaround_available=false"),
                call.record_event(expected_reason),
                call.submit_to_authorized_queue(
                    {
                        "request_reference": "REQ-AC21-001",
                        "employee_id": "LAB-EMPLOYEE-021",
                        "issue": "VPN issue open and dashboard access blocked",
                        "steps_attempted": ("Restarted the VPN client",),
                        "meeting_minutes_remaining": 9,
                        "approved_workaround_available": False,
                        "reason": expected_reason,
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
                    "I’ve submitted your VPN issue to IT support and included your meeting "
                    "deadline. I don’t yet have confirmation that IT support has acknowledged "
                    "the request."
                ),
            },
        )


if __name__ == "__main__":
    unittest.main()

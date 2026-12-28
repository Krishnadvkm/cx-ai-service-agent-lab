"""AC-21, AC-22, AC-26, and AC-27 check urgency and missing deadlines."""

import unittest
from unittest.mock import Mock, call

from incident_workflow import MeetingSupportContext, dispatch_vpn_support


class TestAC21UrgentIndividualHandoff(unittest.TestCase):
    def test_ac21_nine_minutes_skips_reconnect_and_hands_off(self):
        self.assert_urgent_handoff(9, "REQ-AC21-001", "LAB-EMPLOYEE-021")

    def test_ac22_exactly_ten_minutes_skips_reconnect_and_hands_off(self):
        self.assert_urgent_handoff(10, "REQ-AC22-001", "LAB-EMPLOYEE-022")

    def test_ac26_eleven_minutes_offers_reconnect_without_handoff(self):
        self.assert_no_urgent_handoff(11, "026", [])

    def test_ac27_unknown_deadline_is_traced_and_offers_reconnect_without_handoff(self):
        self.assert_no_urgent_handoff(
            None, "027", [call.record_event("meeting_minutes_remaining=unknown")]
        )

    def assert_no_urgent_handoff(self, minutes, case_number, expected_trace):
        actions = Mock()
        actions.continue_individual_support.return_value = {
            "step": "Disconnect and reconnect the VPN"
        }
        context = MeetingSupportContext(
            request_reference=f"REQ-AC{case_number[-2:]}-001",
            employee_id=f"LAB-EMPLOYEE-{case_number}",
            steps_attempted=("Restarted the VPN client",),
            meeting_minutes_remaining=minutes,
            dashboard_blocked=True,
            approved_workaround_available=False,
            submit_to_authorized_queue=actions.submit_to_authorized_queue,
        )

        response = dispatch_vpn_support(
            suspected_outage_team=None,
            route_outage=actions.route_outage,
            continue_individual_support=actions.continue_individual_support,
            record_event=actions.record_event,
            meeting_support=context,
        )

        self.assertEqual(response, {"step": "Disconnect and reconnect the VPN"})
        self.assertEqual(actions.mock_calls, [*expected_trace, call.continue_individual_support()])

    def assert_urgent_handoff(self, minutes, request_reference, employee_id):
        actions = Mock()
        actions.submit_to_authorized_queue.return_value = True
        context = MeetingSupportContext(
            request_reference=request_reference,
            employee_id=employee_id,
            steps_attempted=("Restarted the VPN client",),
            meeting_minutes_remaining=minutes,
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
                call.record_event(f"meeting_minutes_remaining={minutes}"),
                call.record_event("dashboard_access=blocked"),
                call.record_event("approved_workaround_available=false"),
                call.record_event(expected_reason),
                call.submit_to_authorized_queue(
                    {
                        "request_reference": request_reference,
                        "employee_id": employee_id,
                        "issue": "VPN issue open and dashboard access blocked",
                        "steps_attempted": ("Restarted the VPN client",),
                        "meeting_minutes_remaining": minutes,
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

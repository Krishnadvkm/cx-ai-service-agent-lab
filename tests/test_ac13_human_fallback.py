import unittest
from runpy import run_path

from incident_workflow import HumanFallback, create_or_recover_incident

UnsavedIncidentServiceNow = run_path("tests/fakes/servicenow.py")[
    "UnsavedIncidentServiceNow"
]


class TestAC13HumanFallback(unittest.TestCase):
    def exercise_fallback(self, acknowledged, max_lookup_attempts):
        request_id = "REQ-AC13-001"
        context = {
            "issue": "Unresolved VPN connectivity",
            "steps_attempted": ("Restarted the VPN client",),
        }
        servicenow = UnsavedIncidentServiceNow()
        observed = []

        def submit_and_wait_for_receipt(sent_request_id, sent_context):
            observed.append(("handoff", (sent_request_id, sent_context)))
            if acknowledged is None:
                raise TimeoutError("The acknowledgement window expired.")
            return acknowledged

        ticket_number = create_or_recover_incident(
            servicenow,
            request_id,
            record_event=lambda event: observed.append(("event", event)),
            notify_employee=lambda message: observed.append(("notification", message)),
            fallback=HumanFallback(context, submit_and_wait_for_receipt, "IT hotline"),
            max_lookup_attempts=max_lookup_attempts,
        )

        self.assertIsNone(ticket_number)
        self.assertEqual(servicenow.create_calls, [request_id])
        self.assertEqual(servicenow.lookup_calls, [request_id] * max_lookup_attempts)
        self.assertEqual(servicenow.incidents_by_request_id, {})
        prefix = [
            ("event", "create_timed_out"),
            *([("event", "lookup_found_no_incident")] * max_lookup_attempts),
            (
                "notification",
                "I couldn't confirm that your VPN ticket was created. "
                "I'll send your issue and the troubleshooting steps we've already tried "
                "to IT support.",
            ),
            ("event", "fallback_initiated"),
            ("handoff", (request_id, context)),
        ]
        self.assertEqual(observed[:len(prefix)], prefix)
        return observed[len(prefix):]

    def test_it_acknowledges_handoff(self):
        self.assertEqual(
            self.exercise_fallback(acknowledged=True, max_lookup_attempts=1),
            [
                ("event", "fallback_acknowledged"),
                ("notification", "IT support has confirmed receipt of your VPN support request."),
            ],
        )

    def test_receipt_remains_unconfirmed(self):
        self.assertEqual(
            self.exercise_fallback(acknowledged=None, max_lookup_attempts=2),
            [
                ("event", "fallback_receipt_unconfirmed"),
                (
                    "notification",
                    "I couldn't confirm that IT support received your VPN support request. "
                    "If you need urgent help, contact IT hotline.",
                ),
            ],
        )


if __name__ == "__main__":
    unittest.main()

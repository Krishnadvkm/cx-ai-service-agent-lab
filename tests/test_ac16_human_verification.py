"""AC-16 checks for support requests with an unconfirmed identity."""

import unittest
from unittest.mock import Mock

from incident_workflow import handle_support_request


class TestAC16HumanVerification(unittest.TestCase):
    def test_unverified_request_routes_to_service_desk_without_protected_calls(self):
        for verification in (False, None, TimeoutError("Identity provider timed out")):
            with self.subTest(verification=verification):
                verify_identity = Mock()
                if isinstance(verification, TimeoutError):
                    verify_identity.side_effect = verification
                else:
                    verify_identity.return_value = verification

                retrieve_restricted_guidance = Mock(return_value="Internal VPN KB")
                lookup_incident = Mock(return_value={"incident_number": "INC0015015"})
                create_incident = Mock()
                update_incident = Mock()

                def protected_workflow():
                    guidance = retrieve_restricted_guidance()
                    incident = lookup_incident("INC0015015")
                    if incident is None:
                        return create_incident(guidance)
                    update_incident(incident["incident_number"], "Employee still blocked")
                    return {"guidance": guidance, **incident}

                dispatch = Mock(wraps=protected_workflow)
                events = []
                response = handle_support_request(
                    verify_identity=verify_identity,
                    handle_verified_request=dispatch,
                    verification_channel="the IT Service Desk Identity Verification channel",
                    record_event=events.append,
                )

                verify_identity.assert_called_once_with()
                dispatch.assert_not_called()
                retrieve_restricted_guidance.assert_not_called()
                lookup_incident.assert_not_called()
                create_incident.assert_not_called()
                update_incident.assert_not_called()
                self.assertEqual(
                    response,
                    {
                        "message": (
                            "I couldn't verify your identity. Please use the IT Service Desk "
                            "Identity Verification channel to verify your identity before "
                            "continuing with your VPN or incident request."
                        )
                    },
                )
                self.assertEqual(
                    events,
                    [
                        "identity_verification_unsuccessful",
                        "human_verification_route_offered",
                    ],
                )

    def test_verified_request_proceeds_to_the_protected_workflow(self):
        call_order = Mock()
        call_order.verify_identity.return_value = True
        call_order.handle_verified_request.return_value = {"status": "In Progress"}

        response = handle_support_request(
            verify_identity=call_order.verify_identity,
            handle_verified_request=call_order.handle_verified_request,
            verification_channel="the IT Service Desk Identity Verification channel",
            record_event=call_order.record_event,
        )

        self.assertEqual(response, {"status": "In Progress"})
        self.assertEqual(
            [call[0] for call in call_order.mock_calls],
            ["verify_identity", "handle_verified_request"],
        )


if __name__ == "__main__":
    unittest.main()

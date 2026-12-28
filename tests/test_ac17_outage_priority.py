"""AC-17 checks for suspected-outage priority over individual troubleshooting."""

import unittest
from unittest.mock import Mock, call

from incident_workflow import dispatch_vpn_support


class TestAC17OutagePriority(unittest.TestCase):
    def test_qualifying_outage_pauses_self_service_and_routes_once(self):
        # Upstream BR-01 qualified the third same-site report within five minutes.
        designated_team = "Network Operations"
        actions = Mock()
        actions.route_outage.return_value = {"status": "routing_requested"}

        def continue_individual_support():
            actions.present_next_step("Restart the VPN client")
            return actions.execute_next_step("Restart the VPN client")

        response = dispatch_vpn_support(
            suspected_outage_team=designated_team,
            route_outage=actions.route_outage,
            continue_individual_support=continue_individual_support,
            record_event=actions.record_event,
        )

        self.assertEqual(response, {"status": "routing_requested"})
        self.assertEqual(
            actions.mock_calls,
            [
                call.record_event(
                    "Suspected outage: three distinct verified employees reported "
                    "matching VPN failures at the same site within five minutes."
                ),
                call.route_outage(designated_team),
            ],
        )

    def test_no_qualifying_outage_continues_individual_support(self):
        actions = Mock()
        actions.continue_individual_support.return_value = {"step": "Restart the VPN client"}

        response = dispatch_vpn_support(
            suspected_outage_team=None,
            route_outage=actions.route_outage,
            continue_individual_support=actions.continue_individual_support,
            record_event=actions.record_event,
        )

        self.assertEqual(response, {"step": "Restart the VPN client"})
        self.assertEqual(actions.mock_calls, [call.continue_individual_support()])


if __name__ == "__main__":
    unittest.main()

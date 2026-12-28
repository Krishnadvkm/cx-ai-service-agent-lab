"""AC-18 checks early escalation when BR-02 supplies an override."""

import unittest
from unittest.mock import Mock, call

from incident_workflow import CriticalImpactOverride, dispatch_vpn_support


class TestAC18CriticalImpactOverride(unittest.TestCase):
    def test_override_routes_once_before_the_outage_threshold(self):
        # At two qualifying reports there is no BR-01 outage routing decision.
        # BR-02 supplies the authorized destination and audit reason at this point.
        override = CriticalImpactOverride(
            team="Network Operations On-Call",
            reason=(
                "BR-02 critical-impact override: VPN failure blocks a time-critical "
                "customer operation with no approved workaround. Routed for human "
                "review after two qualifying reports, before the three-report "
                "outage threshold."
            ),
        )
        actions = Mock()
        actions.route_outage.return_value = {"status": "routing_requested"}

        def continue_individual_support():
            actions.present_next_step("Restart the VPN client")
            return actions.execute_next_step("Restart the VPN client")

        response = dispatch_vpn_support(
            suspected_outage_team=None,
            route_outage=actions.route_outage,
            continue_individual_support=continue_individual_support,
            record_event=actions.record_event,
            critical_impact_override=override,
        )

        self.assertEqual(response, {"status": "routing_requested"})
        self.assertEqual(
            actions.mock_calls,
            [
                call.record_event(
                    "BR-02 critical-impact override: VPN failure blocks a time-critical "
                    "customer operation with no approved workaround. Routed for human "
                    "review after two qualifying reports, before the three-report "
                    "outage threshold."
                ),
                call.route_outage("Network Operations On-Call"),
            ],
        )


if __name__ == "__main__":
    unittest.main()

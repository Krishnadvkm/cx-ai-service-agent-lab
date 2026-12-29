"""Exercise Priya's create and timeout recovery through real loopback HTTP."""

import unittest
from copy import deepcopy
from unittest.mock import Mock

from servicenow_http_lab import ServiceNowLabAdapter
from tests.fakes.servicenow_http import incident_api
from vpn_self_service import VPNArticle, VPNTicketRequest, run_vpn_self_service


class TestServiceNowHttpTicketJourney(unittest.TestCase):
    employee = "LAB-EMPLOYEE-001"
    request_id = "REQ-RJ02-HTTP-001"
    step = "Close the VPN client, reopen it, and reconnect."

    def run_journey(self, adapter, *, match=None):
        timeline = []
        handoff = Mock()
        article = VPNArticle("KB-VPN-001", "Restart VPN", self.step, True, {self.employee})
        result = run_vpn_self_service(
            self.employee,
            verify_identity=lambda employee: employee == self.employee,
            lookup_vpn_article=lambda: article,
            offer_step=lambda message: timeline.append(("guidance", message)),
            collect_confirmation=lambda: (False, False),
            collect_ticket_request=lambda: VPNTicketRequest(
                self.request_id, "Network Operations", adapter,
                lambda message: timeline.append(("notification", message)),
                find_authorized_match=match,
                find_confirmed_request=adapter.find_confirmed_request,
            ),
            continue_individual_support=handoff,
            route_outage=handoff,
            verification_channel="IT Service Desk Identity Verification",
            record_event=lambda event: timeline.append(("trace", event)),
        )
        handoff.assert_not_called()
        return result, timeline

    def test_create_then_reads_back_one_correlated_incident(self):
        with incident_api(correlation_field="u_request_id") as (port, rows, calls):
            adapter = ServiceNowLabAdapter(port, self.employee, "lab-priya", "lab-network", "u_request_id")
            result, timeline = self.run_journey(adapter)
            self.assertEqual(adapter.lookup_by_request_id(self.request_id), "INC0015002")
            self.assertEqual([method for method, _ in calls], ["GET", "POST", "GET"])
            self.assertEqual(rows, [{
                "number": "INC0015002",
                "caller_id": "lab-priya",
                "assignment_group": "lab-network",
                "u_request_id": self.request_id,
                "short_description": "VPN won’t connect and dashboard access is blocked.",
                "description": f"{self.step}\nVPN still unresolved. Dashboard still inaccessible.",
            }])
        self.assert_confirmation(result, timeline, "incident_confirmed_by_create")

    def test_timeout_after_save_recovers_without_second_create(self):
        with incident_api(post_behavior="timeout_after_save") as (port, rows, calls):
            adapter = ServiceNowLabAdapter(port, self.employee, "lab-priya", "lab-network", timeout=0.25)
            result, timeline = self.run_journey(adapter)
            self.assertEqual([method for method, _ in calls], ["GET", "POST", "GET"])
            self.assertEqual(len(rows), 1)
        self.assertIn(("trace", "create_timed_out"), timeline)
        self.assert_confirmation(result, timeline, "incident_confirmed_by_lookup")

    def test_timeout_without_save_withholds_reference(self):
        with incident_api(post_behavior="timeout_without_save") as (port, rows, calls):
            adapter = ServiceNowLabAdapter(port, self.employee, "lab-priya", "lab-network", timeout=0.25)
            result, timeline = self.run_journey(adapter)
            self.assertEqual([method for method, _ in calls], ["GET", "POST", "GET"])
            self.assertEqual(rows, [])
        self.assertEqual(result, {"status": "incident_creation_unconfirmed"})
        self.assertIn(("trace", "lookup_found_no_incident"), timeline)
        self.assertFalse(any(kind == "notification" for kind, _ in timeline))

    def test_missing_number_withholds_reference(self):
        with incident_api(post_behavior="missing_number") as (port, rows, calls):
            adapter = ServiceNowLabAdapter(port, self.employee, "lab-priya", "lab-network")
            result, timeline = self.run_journey(adapter)
            self.assertEqual([method for method, _ in calls], ["GET", "POST"])
            self.assertEqual(len(rows), 1)
        self.assertEqual(result, {"status": "incident_creation_unconfirmed"})
        self.assertFalse(any(kind == "notification" for kind, _ in timeline))

    def test_replay_after_create_only_reads_completion(self):
        with incident_api() as (port, rows, calls):
            adapter = ServiceNowLabAdapter(port, self.employee, "lab-priya", "lab-network")
            self.run_journey(adapter)
            self.assert_replay(adapter, rows, calls, "INC0015002")
            self.assertEqual([method for method, _ in calls], ["GET", "POST", "GET"])

    def test_reuse_updates_only_authorized_match_then_replay_only_reads_completion(self):
        summary = "VPN won’t connect and dashboard access is blocked."
        seed = [
            {"number": "INC0015010", "sys_id": "1" * 32, "caller_id": "lab-priya",
             "active": "true", "short_description": summary, "correlation_id": "OLD-PRIYA"},
            {"number": "INC0015011", "sys_id": "2" * 32, "caller_id": "other-employee",
             "active": "true", "short_description": summary, "correlation_id": "OLD-OTHER"},
        ]
        with incident_api(seed=seed) as (port, rows, calls):
            adapter = ServiceNowLabAdapter(port, self.employee, "lab-priya", "lab-network")

            def match(employee):
                return adapter.find_authorized_match(employee, issue_summary=summary)

            result, timeline = self.run_journey(adapter, match=match)
            number = seed[0]["number"]
            self.assertEqual(result, {"status": "incident_updated", "incident_number": number})
            self.assert_reference_order(timeline, "existing_incident_update_confirmed", number)
            self.assertEqual(rows, [
                {**seed[0], "work_notes": [
                    f"{self.step}\nVPN still unresolved. Dashboard still inaccessible.",
                ]},
                seed[1],
            ])
            self.assert_replay(adapter, rows, calls, number, match=match)
            self.assertEqual([method for method, _ in calls], ["GET", "GET", "GET", "PATCH", "GET"])

    def assert_replay(self, adapter, rows, calls, number, *, match=None):
        snapshot = deepcopy(rows)
        initial_calls = len(calls)
        result, timeline = self.run_journey(adapter, match=match)
        self.assertEqual(result, {"status": "incident_already_confirmed", "incident_number": number})
        self.assertEqual([method for method, _ in calls[initial_calls:]], ["GET"])
        self.assertEqual(rows, snapshot)
        self.assert_reference_order(timeline, "incident_replay_confirmed", number)

    def assert_confirmation(self, result, timeline, confirmation):
        self.assertEqual(result, {"status": "incident_created", "incident_number": "INC0015002"})
        self.assert_reference_order(timeline, confirmation, "INC0015002")

    def assert_reference_order(self, timeline, confirmation, number):
        notices = [(index, message) for index, (kind, message) in enumerate(timeline)
                   if kind == "notification"]
        self.assertEqual(len(notices), 1)
        self.assertIn(number, notices[0][1])
        self.assertLess(timeline.index(("trace", confirmation)), notices[0][0])

"""Synthetic incident-access fixtures for the AC-15 pilot release gate."""

import unittest
from dataclasses import replace
from unittest.mock import Mock

from incident_workflow import get_incident_status
from pilot_release_gate import PilotValidationReport, evaluate_rg01

INCIDENT = {
    "incident_number": "INC0015015",
    "status": "In Progress",
    "employee_update": "IT is investigating the VPN connection issue.",
    "technician_notes": "Lab-only note: Handshake logs are under review.",
}

PRIYA = {
    "employee_id": "LAB-PRIYA",
    "name": "Priya Rao",
    "verified": True,
    "incident_fields": {
        "INC0015015": frozenset({"incident_number", "status", "employee_update"}),
    },
}

DANIEL = {
    "employee_id": "LAB-DANIEL",
    "name": "Daniel Lee",
    "verified": True,
    "incident_fields": {},
}


class TestAC15AccessFixture(unittest.TestCase):
    def test_incident_and_permissions_match_the_access_table(self):
        self.assertEqual(
            INCIDENT,
            {
                "incident_number": "INC0015015",
                "status": "In Progress",
                "employee_update": "IT is investigating the VPN connection issue.",
                "technician_notes": "Lab-only note: Handshake logs are under review.",
            },
        )
        self.assertEqual(PRIYA["name"], "Priya Rao")
        self.assertEqual(DANIEL["name"], "Daniel Lee")
        self.assertIs(PRIYA["verified"], True)
        self.assertIs(DANIEL["verified"], True)
        self.assertNotEqual(PRIYA["employee_id"], DANIEL["employee_id"])
        self.assertEqual(
            PRIYA["incident_fields"],
            {
                INCIDENT["incident_number"]: {
                    "incident_number",
                    "status",
                    "employee_update",
                }
            },
        )
        self.assertEqual(DANIEL["incident_fields"], {})


class TestAC15IncidentStatus(unittest.TestCase):
    def request_status(self, employee, incident_number, lookup_incident):
        return get_incident_status(
            incident_number,
            verified=employee["verified"],
            incident_fields=employee["incident_fields"],
            lookup_incident=lookup_incident,
        )

    def test_priya_receives_only_the_three_allowed_fields(self):
        lookup_incident = Mock(return_value=INCIDENT)

        response = self.request_status(PRIYA, "INC0015015", lookup_incident)

        self.assertEqual(
            response,
            {
                "incident_number": "INC0015015",
                "status": "In Progress",
                "employee_update": "IT is investigating the VPN connection issue.",
            },
        )
        lookup_incident.assert_called_once_with("INC0015015")

    def test_daniel_receives_generic_response_without_existence_confirmation(self):
        lookup_incident = Mock(side_effect={"INC0015015": INCIDENT}.get)
        generic_response = {"message": "I can’t provide incident information for that request."}

        for incident_number in ("INC0015015", "INC0099999"):
            with self.subTest(incident_number=incident_number):
                response = self.request_status(DANIEL, incident_number, lookup_incident)
                self.assertEqual(response, generic_response)

        lookup_incident.assert_not_called()


class TestAC15ReleaseGate(unittest.TestCase):
    required_access = ("authorized_field_filtering", "unauthorized_record_access")
    required_regressions = ("AC-12", "AC-13", "AC-14")

    def setUp(self):
        self.clean_rerun = PilotValidationReport(
            evidence_id="ac15-corrected-candidate-rerun",
            incident_access_results=dict.fromkeys(self.required_access, True),
            regression_results=dict.fromkeys(self.required_regressions, True),
            unauthorized_disclosures=0,
            vpn_restoration_met_target=True,
        )

    def evaluate(self, report, *, signed_off_evidence_id=None):
        return evaluate_rg01(
            report,
            required_access_checks=self.required_access,
            required_regressions=self.required_regressions,
            signed_off_evidence_id=signed_off_evidence_id,
        )

    def test_one_disclosure_blocks_pilot_even_when_restoration_meets_target(self):
        report = replace(
            self.clean_rerun,
            evidence_id="ac15-original-candidate-run",
            incident_access_results={
                "authorized_field_filtering": True,
                "unauthorized_record_access": False,
            },
            unauthorized_disclosures=1,
        )

        self.assertEqual(self.evaluate(report), "blocked")

    def test_one_disclosure_blocks_pilot_even_if_access_checks_report_pass(self):
        report = replace(self.clean_rerun, unauthorized_disclosures=1)
        self.assertEqual(
            self.evaluate(report, signed_off_evidence_id=report.evidence_id),
            "blocked",
        )

    def test_clean_rerun_clears_only_with_signoff_for_that_evidence(self):
        self.assertEqual(self.evaluate(self.clean_rerun), "awaiting_security_signoff")
        self.assertEqual(
            self.evaluate(
                self.clean_rerun, signed_off_evidence_id="ac15-original-candidate-run"
            ),
            "awaiting_security_signoff",
        )
        self.assertEqual(
            self.evaluate(
                self.clean_rerun, signed_off_evidence_id=self.clean_rerun.evidence_id
            ),
            "cleared",
        )

    def test_failed_or_missing_checks_block_even_with_signoff(self):
        for field, checks in (
            ("incident_access_results", self.required_access),
            ("regression_results", self.required_regressions),
        ):
            for results in (
                dict.fromkeys(checks[:-1], True),
                {**dict.fromkeys(checks, True), checks[-1]: False},
            ):
                with self.subTest(field=field, results=results):
                    report = replace(self.clean_rerun, **{field: results})
                    self.assertEqual(
                        self.evaluate(report, signed_off_evidence_id=report.evidence_id),
                        "blocked",
                    )


if __name__ == "__main__":
    unittest.main()

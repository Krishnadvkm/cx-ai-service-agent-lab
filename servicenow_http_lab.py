"""Incident Table API subset for the local ServiceNow HTTP simulator."""

import json
import re
from dataclasses import dataclass
from http.client import HTTPConnection
from urllib.parse import urlencode


@dataclass(frozen=True)
class ServiceNowLabAdapter:
    port: int
    employee_id: str
    caller_id: str
    assignment_group: str
    correlation_field: str = "correlation_id"
    timeout: float = 2.0

    def __post_init__(self):
        if not re.fullmatch(r"[a-z][a-z0-9_]*", self.correlation_field):
            raise ValueError("Use a valid correlation column name.")
        if self.correlation_field in {"u_lab_completed_request", "number", "caller_id", "assignment_group",
                                      "short_description", "description", "sys_id"}:
            raise ValueError("Use a dedicated correlation column.")

    def create_incident(self, request_id, fields):
        self._check_request_id(request_id)
        if fields["requested_by"] != self.employee_id:
            raise PermissionError("Requester does not match the lab adapter.")
        description = "\n".join((*fields["steps_attempted"], fields["result"]))
        response = self._request("POST", "/api/now/table/incident", {
            "caller_id": self.caller_id,
            "assignment_group": self.assignment_group,
            "short_description": fields["issue_summary"],
            "description": description,
            self.correlation_field: request_id,
        }, query={"sysparm_display_value": "false"})
        return self._confirmed_number(response.get("result"), request_id)

    def find_confirmed_request(self, employee_id, request_id):
        if employee_id != self.employee_id:
            raise PermissionError("Requester does not match the lab adapter.")
        self._check_request_id(request_id)
        rows = self._lookup(f"u_lab_completed_request={request_id}")
        if not rows:
            return None
        number = self._confirmed_number(rows[0], request_id, "u_lab_completed_request")
        if number is None:
            raise ValueError("The completed request could not be confirmed.")
        return number

    def find_authorized_match(self, employee_id, *, issue_summary):
        if employee_id != self.employee_id:
            raise PermissionError("Requester does not match the lab adapter.")
        if "^" in issue_summary:
            raise ValueError("Use a trusted issue summary without query delimiters.")
        rows = self._lookup(f"short_description={issue_summary}^active=true")
        if not rows:
            return None
        number = rows[0].get("number")
        if not isinstance(number, str) or not re.fullmatch(r"INC[0-9]+", number):
            raise ValueError("The matching incident could not be confirmed.")
        return number

    def append_incident_troubleshooting(self, number, *, employee_id, request_reference,
                                        steps_attempted, result):
        if employee_id != self.employee_id:
            raise PermissionError("Requester does not match the lab adapter.")
        self._check_request_id(request_reference)
        if not re.fullmatch(r"INC[0-9]+", number):
            return False
        rows = self._lookup(f"number={number}^active=true")
        if not rows or rows[0].get("number") != number:
            return False
        sys_id = rows[0].get("sys_id", "")
        if not re.fullmatch(r"[a-f0-9]{32}", sys_id):
            return False
        response = self._request("PATCH", f"/api/now/table/incident/{sys_id}", {
            "caller_id": self.caller_id,
            "u_lab_completed_request": request_reference,
            "work_notes": "\n".join((*steps_attempted, result)),
        }).get("result")
        return self._confirmed_number(response, request_reference, "u_lab_completed_request") == number

    def _lookup(self, query):
        rows = self._request("GET", "/api/now/table/incident", query={
            "sysparm_query": f"{query}^caller_id={self.caller_id}",
            "sysparm_fields": f"sys_id,number,caller_id,{self.correlation_field},u_lab_completed_request",
            "sysparm_display_value": "false",
            "sysparm_limit": 2,
        }).get("result")
        if not isinstance(rows, list) or len(rows) > 1:
            raise ValueError("Expected at most one incident.")
        if rows and self._caller(rows[0]) != self.caller_id:
            raise PermissionError("Incident is outside the caller scope.")
        return rows

    def lookup_by_request_id(self, request_id):
        self._check_request_id(request_id)
        rows = self._lookup(f"{self.correlation_field}={request_id}")
        if not rows:
            return None
        confirmed = self._confirmed_number(rows[0], request_id)
        if confirmed is None:
            raise ValueError("The incident lookup result could not be confirmed.")
        return confirmed

    @staticmethod
    def _check_request_id(request_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", request_id):
            raise ValueError("Use a synthetic request reference without query delimiters.")

    @staticmethod
    def _caller(record):
        caller = record.get("caller_id")
        return caller.get("value") if isinstance(caller, dict) else caller

    def _confirmed_number(self, record, request_id, field=None):
        if not isinstance(record, dict) or record.get(field or self.correlation_field) != request_id:
            return None
        if self._caller(record) != self.caller_id:
            return None
        number = record.get("number")
        return number if isinstance(number, str) and re.fullmatch(r"INC[0-9]+", number) else None

    def _request(self, method, path, payload=None, *, query=None):
        if query:
            path += "?" + urlencode(query)
        connection = HTTPConnection("127.0.0.1", self.port, timeout=self.timeout)
        try:
            connection.request(
                method, path, body=None if payload is None else json.dumps(payload),
                headers={"Accept": "application/json", "Content-Type": "application/json"},
            )
            response = connection.getresponse()
            expected_status = 201 if method == "POST" else 200
            if response.status != expected_status:
                raise ValueError(f"Unexpected Incident API status: {response.status}")
            result = json.load(response)
            if not isinstance(result, dict):
                raise ValueError("Expected an Incident API response object.")
            return result
        finally:
            connection.close()

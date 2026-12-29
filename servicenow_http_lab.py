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
        if self.correlation_field in {"number", "caller_id", "assignment_group",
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
        return self.lookup_by_request_id(request_id)

    def lookup_by_request_id(self, request_id):
        self._check_request_id(request_id)
        rows = self._request("GET", "/api/now/table/incident", query={
            "sysparm_query": f"{self.correlation_field}={request_id}^caller_id={self.caller_id}",
            "sysparm_fields": f"number,caller_id,{self.correlation_field}",
            "sysparm_display_value": "false",
            "sysparm_limit": 2,
        }).get("result")
        if not isinstance(rows, list):
            raise ValueError("Expected an incident result list.")
        if not rows:
            return None
        if len(rows) != 1:
            raise ValueError("The request lookup returned multiple incidents.")
        confirmed = self._confirmed_number(rows[0], request_id)
        if confirmed is None:
            raise ValueError("The incident lookup result could not be confirmed.")
        return confirmed

    @staticmethod
    def _check_request_id(request_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", request_id):
            raise ValueError("Use a synthetic request reference without query delimiters.")

    def _confirmed_number(self, record, request_id):
        if not isinstance(record, dict) or record.get(self.correlation_field) != request_id:
            return None
        caller = record.get("caller_id")
        if isinstance(caller, dict):
            caller = caller.get("value")
        if caller != self.caller_id:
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

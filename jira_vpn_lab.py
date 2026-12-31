"""Opt-in Jira Service Management create/read-back adapter for the VPN lab."""

import base64
import json
import os
import re
from http.client import HTTPException, HTTPSConnection
from uuid import UUID


class JiraVpnLab:
    def __init__(self, cloud_id: str, email: str, token: str, *, requester_id: str | None = None):
        self._requester_id = requester_id
        self.path = f"/ex/jira/{UUID(cloud_id)}/rest/servicedeskapi/request"
        credential = base64.b64encode(f"{email}:{token}".encode()).decode("ascii")
        self._headers = {
            "Authorization": f"Basic {credential}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        self.calls: list[str] = []
        self.confirmed_key: str | None = None

    @classmethod
    def from_environment(cls, *, requester_id: str | None = None):
        values = [os.environ.get(name, "").strip() for name in (
            "VPN_LAB_JIRA_CLOUD_ID", "VPN_LAB_JIRA_EMAIL", "VPN_LAB_JIRA_TOKEN",
        )]
        if not all(values):
            raise ValueError("Jira sandbox configuration is incomplete.")
        return cls(*values, requester_id=requester_id)

    def create_incident(self, request_reference, fields):
        # One POST per lab session, including when the outcome is uncertain.
        if "create_incident" in self.calls:
            return None
        summary = f"[VPN LAB {request_reference}] Priya cannot connect to VPN"
        payload = {
            "serviceDeskId": "1",
            "requestTypeId": "10",
            "requestFieldValues": {
                "summary": summary,
                "description": "\n".join((
                    "Synthetic VPN lab request.",
                    fields["issue_summary"],
                    *fields["steps_attempted"],
                    fields["result"],
                )),
            },
        }

        if self._requester_id is not None:
            payload["raiseOnBehalfOf"] = self._requester_id

        self.calls.append("create_incident")
        created = self._request("POST", self.path, 201, payload)
        key = created.get("issueKey")
        if not isinstance(key, str) or not re.fullmatch(r"IT-[1-9][0-9]*", key):
            return None

        self.calls.append("read_back_request")
        saved = self._request("GET", f"{self.path}/{key}", 200)
        fields = saved.get("requestFieldValues")
        reporter = saved.get("reporter")
        if (
            saved.get("issueKey") == key
            and str(saved.get("serviceDeskId")) == "1"
            and str(saved.get("requestTypeId")) == "10"
            and (
                self._requester_id is None
                or (isinstance(reporter, dict) and reporter.get("accountId") == self._requester_id)
            )
            and isinstance(fields, list)
            and any(isinstance(field, dict) and field.get("fieldId") == "summary"
                    and field.get("value") == summary for field in fields)
        ):
            if self._requester_id is not None:
                self.calls.append("reporter_verified")
            self.calls.append("read_back_confirmed")
            self.confirmed_key = key
            return key
        return None

    def _request(self, method, path, expected_status, payload=None):
        connection = HTTPSConnection("api.atlassian.com", timeout=15)
        try:
            body = None if payload is None else json.dumps(payload)
            connection.request(method, path, body=body, headers=self._headers)
            response = connection.getresponse()
            if response.status != expected_status:
                return {}
            result = json.load(response)
            return result if isinstance(result, dict) else {}
        except (OSError, HTTPException, ValueError):
            # An uncertain write must never be retried or displayed as confirmed.
            return {}
        finally:
            connection.close()

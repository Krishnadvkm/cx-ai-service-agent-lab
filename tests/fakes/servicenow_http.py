"""Loopback simulator for the Incident Table API calls used in the lab."""

import json
from contextlib import contextmanager
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from urllib.parse import parse_qs, urlsplit


@contextmanager
def incident_api(*, post_behavior="confirm", seed=(), correlation_field="correlation_id"):
    rows = deepcopy(list(seed))
    completed_updates = {}
    calls = []
    release_post = Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def reply(self, status, result):
            body = json.dumps({"result": result}).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if urlsplit(self.path).path != "/api/now/table/incident":
                self.send_error(404)
                return
            fields = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append(("POST", fields))
            incident = {"number": "INC0015002", **fields}
            if post_behavior != "timeout_without_save":
                rows.append(incident)
            if post_behavior in {"timeout_after_save", "timeout_without_save"}:
                release_post.wait(5)
                return
            if post_behavior == "missing_number":
                incident = {key: value for key, value in incident.items() if key != "number"}
            self.reply(201, incident)

        def do_PATCH(self):
            path = urlsplit(self.path).path
            fields = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append(("PATCH", fields))
            target = next((row for row in rows if
                           path == f"/api/now/table/incident/{row.get('sys_id')}"
                           and row["caller_id"] == fields["caller_id"]
                           and row.get("active") == "true"), None)
            if target is None:
                self.send_error(404)
                return
            request = fields["u_lab_completed_request"]
            target.setdefault("work_notes", []).append(fields["work_notes"])
            completed_updates[(fields["caller_id"], request)] = target["number"]
            self.reply(200, {**target, "u_lab_completed_request": request})

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path != "/api/now/table/incident":
                self.send_error(404)
                return
            query = parse_qs(url.query)
            calls.append(("GET", query))
            filters = dict(term.split("=", 1) for term in query["sysparm_query"][0].split("^"))
            request = filters.pop("u_lab_completed_request", None)
            matches = [row for row in rows if all(row.get(k) == v for k, v in filters.items())]
            if request is not None:
                updated_number = completed_updates.get((filters["caller_id"], request))
                matches = [
                    {**row, "u_lab_completed_request": request}
                    for row in matches
                    if row.get(correlation_field) == request
                    or row["number"] == updated_number
                ]
            self.reply(200, matches[:int(query["sysparm_limit"][0])])

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            yield server.server_port, rows, calls
        finally:
            release_post.set()
            server.shutdown()
            thread.join()

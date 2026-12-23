class LostResponseServiceNow:
    """Simulate a successful incident write followed by a lost response."""

    def __init__(self):
        self.incidents_by_request_id: dict[str, str] = {}
        self.create_calls: list[str] = []

    def create_incident(self, request_id: str) -> str:
        self.create_calls.append(request_id)
        self.incidents_by_request_id[request_id] = "INC0012345"
        raise TimeoutError("Incident saved, but the create response was lost.")

    def lookup_by_request_id(self, request_id: str) -> str | None:
        return self.incidents_by_request_id.get(request_id)
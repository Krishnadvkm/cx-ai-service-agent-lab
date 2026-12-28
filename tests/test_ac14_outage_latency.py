"""AC-14 timing and outcome rules for the simulated outage lab."""

import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from threading import Barrier
from time import perf_counter, sleep
from unittest.mock import Mock

from incident_workflow import create_or_recover_incident

SUBMISSION_COUNT = 100
BATCH_SIZE = 5
LATENCY_TARGET_SECONDS = 8.0
TIMEOUT_SECONDS = 15.0


def classify_submission(
    received_at: float,
    *,
    displayed_at: float | None = None,
    failed_at: float | None = None,
) -> str:
    """Classify the outcome observed by the deadline using monotonic timestamps.

    Call once a terminal outcome is observed or the deadline has elapsed.
    A submission has at most one terminal outcome.
    """
    if displayed_at is not None:
        elapsed = displayed_at - received_at
        if elapsed <= LATENCY_TARGET_SECONDS:
            return "within_target"
        if elapsed <= TIMEOUT_SECONDS:
            return "over_target"
    elif failed_at is not None and failed_at - received_at <= TIMEOUT_SECONDS:
        return "failure"

    return "timeout"


def submit_and_capture_timing(
    servicenow, request_id, *, output, record_event, clock=perf_counter,
    received_at=None,
):
    """Time a preverified lab submission from entry through flushed display."""
    if received_at is None:
        received_at = clock()
    displayed_at = None

    def display_confirmation(message):
        nonlocal displayed_at
        print(message, file=output, flush=True)
        displayed_at = clock()

    ticket_number = create_or_recover_incident(
        servicenow,
        request_id,
        record_event=record_event,
        notify_employee=display_confirmation,
    )
    return ticket_number, received_at, displayed_at


class TestAC14SingleSubmission(unittest.TestCase):
    def test_receipt_precedes_create_and_display_timestamp_follows_flush(self):
        request_id = "REQ-AC14-001"
        events = []

        class TracedOutput(StringIO):
            def flush(self):
                events.append(("display_flushed", self.getvalue()))
                super().flush()

        def create_incident(submitted_id):
            events.append(("create", submitted_id))
            return "INC0014010"

        timestamps = iter((100.0, 106.0))

        def clock():
            timestamp = next(timestamps)
            events.append(("timestamp", timestamp))
            return timestamp

        servicenow = Mock(spec=["create_incident"])
        servicenow.create_incident.side_effect = create_incident
        ticket_number, received_at, displayed_at = submit_and_capture_timing(
            servicenow,
            request_id,
            output=TracedOutput(),
            record_event=lambda event: events.append(("workflow", event)),
            clock=clock,
        )

        self.assertEqual(ticket_number, "INC0014010")
        self.assertEqual((received_at, displayed_at), (100.0, 106.0))
        self.assertEqual(
            classify_submission(received_at, displayed_at=displayed_at),
            "within_target",
        )
        self.assertEqual(
            events,
            [
                ("timestamp", 100.0),
                ("create", request_id),
                ("workflow", "incident_confirmed_by_create"),
                ("display_flushed", "Your incident number is INC0014010.\n"),
                ("timestamp", 106.0),
                ("workflow", "ticket_number_shared"),
            ],
        )


class TestAC14ConcurrentBatch(unittest.TestCase):
    def test_five_overlapping_submissions_keep_separate_results(self):
        expected_tickets = {
            f"REQ-AC14-{index:03d}": f"INC{14010 + index:07d}"
            for index in range(1, BATCH_SIZE + 1)
        }
        create_barrier = Barrier(BATCH_SIZE)

        class ConcurrentServiceNow:
            def create_incident(self, request_id):
                # Make all five calls reach ServiceNow before any gets a receipt.
                create_barrier.wait(timeout=TIMEOUT_SECONDS)
                return expected_tickets[request_id]

        servicenow = ConcurrentServiceNow()

        def run_submission(request_id):
            output = StringIO()
            ticket, received_at, displayed_at = submit_and_capture_timing(
                servicenow,
                request_id,
                output=output,
                record_event=lambda event: None,
            )
            outcome = classify_submission(received_at, displayed_at=displayed_at)
            return request_id, ticket, received_at, displayed_at, outcome, output.getvalue()

        with ThreadPoolExecutor(max_workers=BATCH_SIZE) as executor:
            results = list(executor.map(run_submission, expected_tickets))

        self.assertEqual([result[0] for result in results], list(expected_tickets))
        for request_id, ticket, received_at, displayed_at, outcome, output in results:
            with self.subTest(request_id=request_id):
                self.assertEqual(ticket, expected_tickets[request_id])
                self.assertEqual(output, f"Your incident number is {ticket}.\n")
                self.assertIsNotNone(displayed_at)
                self.assertLess(received_at, displayed_at)
                self.assertEqual(outcome, "within_target")
                print(
                    f"{request_id} receipt={received_at:.9f} display={displayed_at:.9f} "
                    f"elapsed={(displayed_at - received_at) * 1000:.3f} ms "
                    f"outcome={outcome}"
                )

        self.assertLess(max(row[2] for row in results), min(row[3] for row in results))


class SimulatedSubmissionFailure(Exception):
    """The simulated dependency returned a terminal failure."""


class LabDeadlineExpired(Exception):
    """The submission used its lab time budget without a terminal result."""


class DeadlineAwareServiceNow:
    def __init__(self, deadline, behavior, create_barrier):
        self.deadline = deadline
        self.behavior = behavior
        self.create_barrier = create_barrier

    def create_incident(self, request_id):
        self.create_barrier.wait(timeout=max(0, self.deadline - perf_counter()))
        delay = 0.01 if self.behavior != "stall" else TIMEOUT_SECONDS + 1
        remaining = self.deadline - perf_counter()
        if delay >= remaining:
            sleep(max(0, remaining))
            raise LabDeadlineExpired
        sleep(delay)
        if perf_counter() >= self.deadline:
            raise LabDeadlineExpired
        if self.behavior == "failure":
            raise SimulatedSubmissionFailure
        return f"INC{14000 + int(request_id.rsplit('-', 1)[-1]):07d}"


def run_lab_submission(request_id, behavior, create_barrier):
    received_at = perf_counter()
    servicenow = DeadlineAwareServiceNow(
        received_at + TIMEOUT_SECONDS, behavior, create_barrier
    )
    displayed_at = None
    failed_at = None
    try:
        _, _, displayed_at = submit_and_capture_timing(
            servicenow,
            request_id,
            output=StringIO(),
            record_event=lambda event: None,
            received_at=received_at,
        )
    except LabDeadlineExpired:
        pass
    except SimulatedSubmissionFailure:
        failed_at = perf_counter()

    outcome = classify_submission(
        received_at, displayed_at=displayed_at, failed_at=failed_at
    )
    return request_id, received_at, displayed_at, failed_at, outcome


def run_lab_batches(behaviors):
    results = []
    with ThreadPoolExecutor(max_workers=BATCH_SIZE) as executor:
        for start in range(0, SUBMISSION_COUNT, BATCH_SIZE):
            create_barrier = Barrier(BATCH_SIZE)
            batch = []
            for index in range(start + 1, start + BATCH_SIZE + 1):
                request_id = f"REQ-AC14-{index:03d}"
                behavior = behaviors.get(request_id, "success")
                batch.append(
                    executor.submit(run_lab_submission, request_id, behavior, create_barrier)
                )
            results.extend(future.result() for future in batch)
    return results


class TestAC14LabRun(unittest.TestCase):
    def test_twenty_batches_report_latency_failures_and_timeouts(self):
        behaviors = {
            "REQ-AC14-002": "failure",
            "REQ-AC14-003": "failure",
            "REQ-AC14-004": "stall",
            "REQ-AC14-005": "stall",
        }
        results = run_lab_batches(behaviors)
        counts = Counter(result[-1] for result in results)
        within_target = counts["within_target"]
        over_target = counts["over_target"]
        successful = within_target + over_target

        self.assertEqual(len({row[0] for row in results}), SUBMISSION_COUNT)
        self.assertEqual(sum(counts.values()), SUBMISSION_COUNT)
        self.assertEqual(
            {row[0] for row in results if row[-1] == "failure"},
            {request_id for request_id, behavior in behaviors.items() if behavior == "failure"},
        )
        self.assertEqual(
            {row[0] for row in results if row[-1] == "timeout"},
            {request_id for request_id, behavior in behaviors.items() if behavior == "stall"},
        )

        rate = f"{within_target / successful:.2%}" if successful else "not measurable"
        print(
            f"AC-14 lab: {SUBMISSION_COUNT} submissions, "
            f"{SUBMISSION_COUNT // BATCH_SIZE} batches of {BATCH_SIZE}, "
            f"{TIMEOUT_SECONDS:g}s deadline per submission"
        )
        print(
            f"Within 8s: {within_target}; over 8s: {over_target}; "
            f"failures: {counts['failure']}; timeouts: {counts['timeout']}; "
            f"within-target rate among successes: {rate}"
        )
        for request_id, _, _, _, outcome in results:
            if outcome in ("failure", "timeout"):
                print(f"{request_id}: {outcome}")

        self.assertGreater(successful, 0)
        self.assertGreaterEqual(within_target * 100, 95 * successful)


class TestAC14TimingRules(unittest.TestCase):
    def test_display_boundaries(self):
        for seconds, expected in (
            (8.0, "within_target"),
            (8.001, "over_target"),
            (15.0, "over_target"),
            (15.001, "timeout"),
        ):
            with self.subTest(seconds=seconds):
                self.assertEqual(
                    classify_submission(100.0, displayed_at=100.0 + seconds),
                    expected,
                )

    def test_failure_and_timeout_are_separate(self):
        self.assertEqual(classify_submission(100.0, failed_at=115.0), "failure")
        self.assertEqual(classify_submission(100.0, failed_at=115.001), "timeout")
        self.assertEqual(classify_submission(100.0), "timeout")


if __name__ == "__main__":
    unittest.main()

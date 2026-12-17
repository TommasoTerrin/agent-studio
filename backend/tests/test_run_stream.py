"""Contract tests: exact UI Message Stream v1 chunk sequences for a run's events."""

import json
from typing import Any

import pytest

from app.agents.registry import AgentEvent
from app.modules.runs.channel import RunChannel
from app.modules.runs.stream import StreamEncoder, sse_stream

pytestmark = pytest.mark.unit

ARTIFACT = {"id": "a1", "title": "Job screening · 2 postings", "mime_type": "text/html"}


def run_part(status: str) -> dict[str, Any]:
    return {"type": "data-run", "id": "run", "data": {"run_id": "r1", "status": status}}


def encode(events: list[AgentEvent]) -> list[dict[str, Any]]:
    encoder = StreamEncoder("m1", "r1")
    chunks = encoder.start()
    for event in events:
        chunks += encoder.encode(event)
    return chunks + encoder.finish()


def test_success_sequence() -> None:
    chunks = encode(
        [
            AgentEvent("status", {"status": "running"}),
            AgentEvent("progress", {"summary": ""}),
            AgentEvent("progress", {"summary": "Analysed First role: 100/100\n"}),
            AgentEvent(
                "progress",
                {"summary": "Analysed First role: 100/100\nAnalysed Second role: 50/100\n"},
            ),
            AgentEvent("rendering"),
            AgentEvent("status", {"status": "succeeded"}),
            AgentEvent("artifact", ARTIFACT),
        ]
    )
    assert chunks == [
        {"type": "start", "messageId": "m1"},
        {"type": "start-step"},
        run_part("running"),
        {"type": "text-start", "id": "text-1"},
        {"type": "text-delta", "id": "text-1", "delta": "Analysed First role: 100/100\n"},
        {"type": "text-delta", "id": "text-1", "delta": "Analysed Second role: 50/100\n"},
        {"type": "text-end", "id": "text-1"},
        run_part("rendering"),
        run_part("succeeded"),
        {"type": "data-artifact", "data": ARTIFACT},
        {"type": "finish-step"},
        {"type": "finish"},
    ]


def test_failure_sequence_closes_text_and_reports_the_error() -> None:
    chunks = encode(
        [
            AgentEvent("status", {"status": "running"}),
            AgentEvent("progress", {"summary": "Partial"}),
            AgentEvent("status", {"status": "failed"}),
            AgentEvent(
                "error",
                {"code": "agent_output_invalid", "message": "Invalid report.", "refunded": True},
            ),
        ]
    )
    assert chunks == [
        {"type": "start", "messageId": "m1"},
        {"type": "start-step"},
        run_part("running"),
        {"type": "text-start", "id": "text-1"},
        {"type": "text-delta", "id": "text-1", "delta": "Partial"},
        {"type": "text-end", "id": "text-1"},
        run_part("failed"),
        {
            "type": "error",
            "errorText": "Invalid report. (agent_output_invalid) Your credit has been refunded.",
        },
        {"type": "finish-step"},
        {"type": "finish"},
    ]


def test_failure_whose_refund_is_pending_says_so() -> None:
    chunks = encode(
        [AgentEvent("error", {"code": "x_code", "message": "Boom.", "refunded": False})]
    )
    (error,) = [c for c in chunks if c["type"] == "error"]
    assert error["errorText"] == (
        "Boom. (x_code) Your credit will be refunded when the service recovers."
    )


def test_part_event_becomes_data_chunk() -> None:
    chunks = encode(
        [
            AgentEvent("progress", {"summary": "Text"}),
            AgentEvent("part", {"type": "data-note", "data": {"note": "hi"}}),
        ]
    )
    assert chunks == [
        {"type": "start", "messageId": "m1"},
        {"type": "start-step"},
        {"type": "text-start", "id": "text-1"},
        {"type": "text-delta", "id": "text-1", "delta": "Text"},
        {"type": "text-end", "id": "text-1"},
        {"type": "data-note", "data": {"note": "hi"}},
        {"type": "finish-step"},
        {"type": "finish"},
    ]


def test_error_chunk_for_uncharged_run() -> None:
    chunks = encode(
        [
            AgentEvent("status", {"status": "failed"}),
            AgentEvent(
                "error",
                {
                    "code": "agent_unexpected_error",
                    "message": "The run failed unexpectedly.",
                    "refunded": True,
                    "charged": False,
                },
            ),
        ]
    )
    (error,) = [c for c in chunks if c["type"] == "error"]
    assert error["errorText"] == (
        "The run failed unexpectedly. (agent_unexpected_error) No credit was charged."
    )


def test_a_summary_that_is_not_an_extension_is_ignored() -> None:
    chunks = encode(
        [
            AgentEvent("progress", {"summary": "Alpha"}),
            AgentEvent("progress", {"summary": "Beta"}),
            AgentEvent("progress", {"summary": "Alpha beta"}),
        ]
    )
    deltas = [c["delta"] for c in chunks if c["type"] == "text-delta"]
    assert deltas == ["Alpha", " beta"]


def test_finish_without_events_is_still_well_formed() -> None:
    assert encode([]) == [
        {"type": "start", "messageId": "m1"},
        {"type": "start-step"},
        {"type": "finish-step"},
        {"type": "finish"},
    ]


async def collect(channel: RunChannel, keepalive: float = 5.0) -> list[str]:
    return [frame async for frame in sse_stream(channel, "r1", "m1", keepalive)]


async def test_sse_framing_ends_with_done() -> None:
    channel = RunChannel()
    await channel.publish(AgentEvent("status", {"status": "running"}))
    await channel.publish(AgentEvent("status", {"status": "succeeded"}))
    await channel.publish(AgentEvent("artifact", ARTIFACT))
    await channel.close()
    frames = await collect(channel)
    assert all(f.startswith("data: ") and f.endswith("\n\n") for f in frames)
    assert frames[-1] == "data: [DONE]\n\n"
    first = json.loads(frames[0].removeprefix("data: "))
    assert first == {"type": "start", "messageId": "m1"}
    assert json.loads(frames[-2].removeprefix("data: ")) == {"type": "finish"}
    assert "\n" not in frames[0].removesuffix("\n\n")


async def test_keepalive_comments_while_idle() -> None:
    channel = RunChannel()
    await channel.publish(AgentEvent("status", {"status": "running"}))
    frames: list[str] = []
    async for frame in sse_stream(channel, "r1", "m1", keepalive_seconds=0.05):
        frames.append(frame)
        if frames.count(": ping\n\n") >= 2:
            break
    assert frames.count(": ping\n\n") == 2
    assert not channel.closed  # idle pings never end the stream
    await channel.close()

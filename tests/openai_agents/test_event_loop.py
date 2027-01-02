#  Copyright (c) Microsoft Corporation. All rights reserved.
#  Licensed under the MIT License.
import asyncio
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import agents.run
import pytest

from azure.durable_functions import DFApp, DurableOrchestrationContext
from azure.durable_functions.models.history.HistoryEventType import HistoryEventType
from azure.durable_functions.openai_agents.event_loop import ensure_event_loop
from azure.durable_functions.openai_agents.usage_telemetry import UsageTelemetry


def test_durable_openai_orchestrator_reuses_current_loop(monkeypatch):
    """Successive synchronous orchestrator calls must keep their current loop."""
    # The runner is global in the Agents SDK; restore it after the test.
    monkeypatch.setattr(agents.run, "DEFAULT_AGENT_RUNNER", agents.run.DEFAULT_AGENT_RUNNER)
    monkeypatch.setattr(UsageTelemetry, "_usage_logged", UsageTelemetry._usage_logged)
    app = DFApp()
    observed_loops = []

    @app.durable_openai_agent_orchestrator
    def orchestrator(context):
        observed_loops.append(asyncio.get_event_loop())
        return "ok"

    def invoke_twice():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            for _ in range(2):
                context = DurableOrchestrationContext(
                    history=[{
                        "EventType": HistoryEventType.ORCHESTRATOR_STARTED,
                        "EventId": 0,
                        "IsPlayed": False,
                        "Timestamp": "2026-01-02T00:00:00Z",
                    }],
                    instanceId="instance",
                    isReplaying=False,
                    parentInstanceId=None,
                )
                with pytest.raises(StopIteration) as returned:
                    next(orchestrator(context))
                assert returned.value.value == "ok"
            assert observed_loops == [loop, loop]
        finally:
            for current in set(observed_loops) | {loop}:
                current.close()
            asyncio.set_event_loop(None)

    # Durable synchronous invocations run on worker threads. Avoid mutating
    # pytest's own current event loop in the test.
    with ThreadPoolExecutor(max_workers=1) as executor:
        executor.submit(invoke_twice).result()


@pytest.mark.parametrize("closed_current", [False, True])
def test_ensure_event_loop_creates_usable_loop_when_missing_or_closed(closed_current):
    """A worker with no usable current event loop needs a fresh one."""
    def check():
        current = None
        if closed_current:
            current = asyncio.new_event_loop()
            asyncio.set_event_loop(current)
            current.close()
        available = None
        try:
            ensure_event_loop()
            available = asyncio.get_event_loop()
            assert available is not current
            assert not available.is_closed()
        finally:
            if available is not None:
                available.close()
            asyncio.set_event_loop(None)

    with ThreadPoolExecutor(max_workers=1) as executor:
        executor.submit(check).result()


@pytest.mark.asyncio
async def test_ensure_event_loop_keeps_running_loop():
    """Do not replace the running loop when invoked from async code."""
    running = asyncio.get_running_loop()
    ensure_event_loop()
    assert asyncio.get_event_loop() is running


def test_ensure_event_loop_does_not_reuse_loop_running_in_another_thread():
    """A foreign running loop cannot service run_until_complete in this thread."""
    foreign = asyncio.new_event_loop()
    started = Event()
    foreign.call_soon(started.set)

    def check():
        asyncio.set_event_loop(foreign)
        current = None
        try:
            ensure_event_loop()
            current = asyncio.get_event_loop()
            assert current is not foreign
            assert not current.is_closed()
            assert not current.is_running()
            assert foreign.is_running()
        finally:
            if current is not None and current is not foreign:
                current.close()
            asyncio.set_event_loop(None)

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            running = executor.submit(foreign.run_forever)
            try:
                assert started.wait(timeout=5)
                executor.submit(check).result(timeout=5)
            finally:
                foreign.call_soon_threadsafe(foreign.stop)
                running.result(timeout=5)
    finally:
        foreign.close()


def test_ensure_event_loop_in_fresh_main_thread_with_warnings_as_errors():
    """Handle Python versions that warn when implicitly creating a default loop."""
    subprocess.run(
        [sys.executable, "-c", """
import asyncio
import warnings
from azure.durable_functions.openai_agents.event_loop import ensure_event_loop
warnings.simplefilter("error", DeprecationWarning)
ensure_event_loop()
loop = asyncio.get_event_loop()
assert not loop.is_closed()
loop.close()
asyncio.set_event_loop(None)
"""],
        check=True,
        timeout=30,
    )

import json
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, unquote, urlsplit
from uuid import UUID

import aiohttp
import pytest
from aiohttp import web

from azure.durable_functions.models.DurableOrchestrationClient import DurableOrchestrationClient
from azure.durable_functions.models.utils.entity_utils import EntityId
from tests.test_utils.constants import RPC_BASE_URL

RAW = "a/b?c#d&e=f%2Fg+h i@é"
ENC = "a%2Fb%3Fc%23d%26e%3Df%252Fg%2Bh%20i%40%C3%A9"
STATUS = {"name": "n", "instanceId": "i", "createdTime": "2020-01-01T05:00:00Z",
          "lastUpdatedTime": "2020-01-01T05:00:00Z", "runtimeStatus": "Running"}

# (call, response, expected path, expected decoded query)
OPERATIONS = {
    "start_new": (lambda c: c.start_new(RAW, RAW, version=RAW), [202, {"id": "i"}],
                  f"orchestrators/{ENC}/{ENC}", {"version": RAW}),
    "raise_event": (lambda c: c.raise_event(RAW, RAW, None, RAW, RAW), [202, None],
                    f"instances/{ENC}/raiseEvent/{ENC}", {"taskHub": RAW, "connection": RAW}),
    "get_status": (lambda c: c.get_status(RAW), [200, STATUS], f"instances/{ENC}", {}),
    "get_status_by": (lambda c: c.get_status_by(instance_id_prefix=RAW), [200, []],
                      "instances/", {"instanceIdPrefix": RAW}),
    "purge": (lambda c: c.purge_instance_history(RAW), [200, {"instancesDeleted": 1}],
              f"instances/{ENC}", {}),
    "terminate": (lambda c: c.terminate(RAW, RAW), [202, None],
                  f"instances/{ENC}/terminate", {"reason": RAW}),
    "suspend": (lambda c: c.suspend(RAW, RAW), [202, None],
                f"instances/{ENC}/suspend", {"reason": RAW}),
    "resume": (lambda c: c.resume(RAW, RAW), [202, None],
               f"instances/{ENC}/resume", {"reason": RAW}),
    "restart": (lambda c: c.restart(RAW), [202, "i"],
                f"instances/{ENC}/restart", {"restartWithNewInstanceId": "true"}),
    "rewind": (lambda c: c.rewind(RAW, RAW, RAW, RAW), [202, None],
               f"instances/{ENC}/rewind", {"reason": RAW, "taskHub": RAW, "connection": RAW}),
    "read_entity_state": (lambda c: c.read_entity_state(EntityId(RAW, RAW), RAW, RAW),
                          [200, {}], f"entities/{ENC}/{ENC}",
                          {"taskHub": RAW, "connection": RAW}),
    "signal_entity": (lambda c: c.signal_entity(EntityId(RAW, RAW), RAW, None, RAW, RAW),
                      [202, None], f"entities/{ENC}/{ENC}",
                      {"op": RAW, "taskHub": RAW, "connection": RAW}),
}


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.asyncio
async def test_rpc_urls_encode_caller_values(binding_string, operation):
    call, response, expected_path, expected_query = OPERATIONS[operation]
    client = DurableOrchestrationClient(binding_string)
    request = AsyncMock(return_value=response)
    client._get_async_request = request
    client._post_async_request = request
    client._delete_async_request = request

    await call(client)

    url = urlsplit(request.await_args.args[0])
    assert f"{url.scheme}://{url.netloc}{url.path}" == RPC_BASE_URL + expected_path
    assert {k: v[0] for k, v in parse_qs(url.query, strict_parsing=bool(url.query)).items()} \
        == expected_query
    assert url.fragment == ""


@pytest.mark.parametrize("segment", [".", "..", "%2E", "%2e%2E", ".%2e"])
@pytest.mark.parametrize("call", [
    lambda c, s: c.start_new(s),
    lambda c, s: c.start_new("fn", s),
    lambda c, s: c.raise_event(s, "event"),
    lambda c, s: c.raise_event("id", s),
    lambda c, s: c.get_status(s),
    lambda c, s: c.purge_instance_history(s),
    lambda c, s: c.terminate(s, "reason"),
    lambda c, s: c.suspend(s, "reason"),
    lambda c, s: c.resume(s, "reason"),
    lambda c, s: c.restart(s),
    lambda c, s: c.rewind(s, "reason"),
    lambda c, s: c.read_entity_state(EntityId(s, "key")),
    lambda c, s: c.signal_entity(EntityId("name", s), "op"),
])
@pytest.mark.asyncio
async def test_dot_segments_are_rejected_before_sending(binding_string, call, segment):
    client = DurableOrchestrationClient(binding_string)
    request = AsyncMock()
    client._get_async_request = request
    client._post_async_request = request
    client._delete_async_request = request

    with pytest.raises(ValueError, match="cannot be used"):
        await call(client, segment)

    request.assert_not_awaited()


def test_start_new_url_accepts_non_string_instance_id(binding_string):
    instance_id = UUID("2e2568e7-a906-43bd-8364-c81733c5891e")
    client = DurableOrchestrationClient(binding_string)

    assert client._get_start_new_url(instance_id, "fn") == \
        f"{RPC_BASE_URL}orchestrators/fn/{instance_id}"


def test_management_urls_encode_instance_id_but_not_plain_id(binding_string):
    payload = DurableOrchestrationClient(binding_string).create_http_management_payload(RAW)

    assert payload.pop("id") == RAW
    for url in payload.values():
        assert f"/instances/{ENC}" in urlsplit(url).path


@pytest.mark.asyncio
async def test_encoding_survives_aiohttp_url_normalization(binding_string):
    """aiohttp re-normalizes string URLs, so verify what is actually sent."""
    targets = []

    async def handler(request):
        targets.append(request.raw_path)
        return web.json_response(None, status=202)

    app = web.Application()
    app.router.add_route("*", "/{tail:.*}", handler)
    runner = web.AppRunner(app)
    await runner.setup()
    try:
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = runner.addresses[0][1]
        binding = json.loads(binding_string)
        binding["rpcBaseUrl"] = f"http://127.0.0.1:{port}/durabletask/"
        client = DurableOrchestrationClient(json.dumps(binding))

        async with aiohttp.ClientSession() as session:
            async def post(url, data=None, *args, **kwargs):
                async with session.post(url, json=data) as response:
                    return [response.status, await response.json()]

            client._post_async_request = post
            await client.signal_entity(EntityId("counter", RAW), RAW)
    finally:
        await runner.cleanup()

    path, _, query = targets[0].partition("?")
    # aiohttp unescapes characters that are legal in a path, such as `@`, so
    # compare the decoded path and check that delimiters stayed escaped.
    assert unquote(path) == f"/durabletask/entities/counter/{RAW}"
    assert path.count("/") == 4
    assert "+" not in path
    assert parse_qs(query) == {"op": [RAW]}

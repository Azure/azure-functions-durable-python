import json
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, unquote, unquote_plus, urlsplit
from uuid import UUID

import aiohttp
import pytest
from aiohttp import web

from azure.durable_functions.models.DurableOrchestrationClient import DurableOrchestrationClient
from azure.durable_functions.models.utils.entity_utils import EntityId
from azure.durable_functions.models.utils.url_utils import encode_path_segment
from tests.test_utils.constants import RPC_BASE_URL

RAW = "a/b?c#d&e=f%2Fg+h i@é"
SEGMENT = "a&b=c%2Fd+e f@é"
ENC = "a%26b%3Dc%2525252Fd%252Be%20f%40%C3%A9"
STATUS = {"name": "n", "instanceId": "i", "createdTime": "2020-01-01T05:00:00Z",
          "lastUpdatedTime": "2020-01-01T05:00:00Z", "runtimeStatus": "Running"}

# (call, response, expected path, expected decoded query)
OPERATIONS = {
    "start_new": (lambda c: c.start_new(SEGMENT, SEGMENT, version=RAW), [202, {"id": "i"}],
                  f"orchestrators/{ENC}/{ENC}", {"version": RAW}),
    "raise_event": (lambda c: c.raise_event(SEGMENT, SEGMENT, None, RAW, RAW), [202, None],
                    f"instances/{ENC}/raiseEvent/{ENC}", {"taskHub": RAW, "connection": RAW}),
    "get_status": (lambda c: c.get_status(SEGMENT), [200, STATUS], f"instances/{ENC}", {}),
    "get_status_by": (lambda c: c.get_status_by(instance_id_prefix=RAW), [200, []],
                      "instances/", {"instanceIdPrefix": RAW}),
    "purge": (lambda c: c.purge_instance_history(SEGMENT), [200, {"instancesDeleted": 1}],
              f"instances/{ENC}", {}),
    "terminate": (lambda c: c.terminate(SEGMENT, RAW), [202, None],
                  f"instances/{ENC}/terminate", {"reason": RAW}),
    "suspend": (lambda c: c.suspend(SEGMENT, RAW), [202, None],
                f"instances/{ENC}/suspend", {"reason": RAW}),
    "resume": (lambda c: c.resume(SEGMENT, RAW), [202, None],
               f"instances/{ENC}/resume", {"reason": RAW}),
    "restart": (lambda c: c.restart(SEGMENT), [202, "i"],
                f"instances/{ENC}/restart", {"restartWithNewInstanceId": "true"}),
    "rewind": (lambda c: c.rewind(SEGMENT, RAW, RAW, RAW), [202, None],
               f"instances/{ENC}/rewind", {"reason": RAW, "taskHub": RAW, "connection": RAW}),
    "read_entity_state": (lambda c: c.read_entity_state(EntityId(SEGMENT, SEGMENT), RAW, RAW),
                          [200, {}], f"entities/{ENC}/{ENC}",
                          {"taskHub": RAW, "connection": RAW}),
    "signal_entity": (lambda c: c.signal_entity(EntityId(SEGMENT, SEGMENT), RAW, None, RAW, RAW),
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


@pytest.mark.parametrize("segment", [".", "..", "a/b", "a\\b", "a?b", "a#b", "a\nb", "a\x85b"])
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
async def test_invalid_segments_are_rejected_before_sending(binding_string, call, segment):
    client = DurableOrchestrationClient(binding_string)
    request = AsyncMock()
    client._get_async_request = request
    client._post_async_request = request
    client._delete_async_request = request

    with pytest.raises(ValueError, match="cannot be used"):
        await call(client, segment)

    request.assert_not_awaited()


def decode_like_host(path):
    """Apply the decoding steps of Kestrel, the Durable handler, and its route matcher."""
    return unquote(unquote_plus(unquote(path)))


@pytest.mark.parametrize("value", [
    "plain", "guid:0", "a b", "a+b", "100%", "%", "a%20b", "a%2Bb", "a%2Fb", "a%2520b",
    "%2E%2E", "%252E", "+%2B+", "é日😀", "a@b=c&d;e,f"])
def test_path_segments_survive_host_decoding(value):
    assert decode_like_host(encode_path_segment(value)) == value


def test_start_new_url_accepts_non_string_instance_id(binding_string):
    instance_id = UUID("2e2568e7-a906-43bd-8364-c81733c5891e")
    client = DurableOrchestrationClient(binding_string)

    assert client._get_start_new_url(instance_id, "fn") == \
        f"{RPC_BASE_URL}orchestrators/fn/{instance_id}"


def test_management_urls_encode_instance_id_but_not_plain_id(binding_string):
    payload = DurableOrchestrationClient(binding_string).create_http_management_payload(SEGMENT)

    assert payload.pop("id") == SEGMENT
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
            await client.signal_entity(EntityId("counter", SEGMENT), RAW)
    finally:
        await runner.cleanup()

    path, _, query = targets[0].partition("?")
    assert decode_like_host(path) == f"/durabletask/entities/counter/{SEGMENT}"
    assert parse_qs(query) == {"op": [RAW]}

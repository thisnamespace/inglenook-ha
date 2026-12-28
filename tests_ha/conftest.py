import json
from unittest.mock import patch

import httpx2
import pytest


def pytest_configure(config):
    config.addinivalue_line("markers", "tries_the_key: lets a typed key be checked with the stand-in provider")


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
async def _let_it_finish(hass):
    """Inglenook tries its own guard in the background as it starts. A short test can end
    in the middle of that, and leave a timer of Home Assistant's behind."""
    yield
    await hass.async_block_till_done()


class Provider:
    """Stands in for Anthropic's server. The real client talks to it, so a test
    sees exactly what would have left the house."""

    def __init__(self):
        self.requests = []
        self.status = 200
        self.offline = False
        self.reply = {"text": "About five metres.", "stop_reason": "end_turn"}
        self.content = None  # the whole content, in place of the reply's text

    def __call__(self, request):
        self.requests.append(json.loads(request.content or b"{}"))
        if self.offline:
            raise httpx2.ConnectError("no internet")
        if self.status != 200:
            return httpx2.Response(
                self.status, json={"type": "error", "error": {"type": "x", "message": "x"}}
            )
        return httpx2.Response(
            200,
            json={
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": "claude-haiku-5-5",
                "content": self.content
                or [
                    {"type": "thinking", "thinking": "", "signature": "x"},
                    {"type": "text", "text": self.reply["text"]},
                ],
                "stop_reason": self.reply["stop_reason"],
                "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        )


@pytest.fixture(autouse=True)
def key_works(request):
    """A key typed in is tried straight away. Only the tests about that let it happen."""
    if request.node.get_closest_marker("tries_the_key"):
        yield
        return
    with patch("custom_components.inglenook.config_flow.key_problem", return_value=None):
        yield


@pytest.fixture
def provider():
    fake = Provider()
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(fake))
    with (
        patch("custom_components.inglenook.conversation.get_async_client", return_value=client),
        patch("custom_components.inglenook.config_flow.get_async_client", return_value=client),
    ):
        yield fake


@pytest.fixture
def no_provider(provider):
    """For tests where nothing may be sent."""
    yield
    assert provider.requests == []

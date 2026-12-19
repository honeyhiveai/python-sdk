"""Unit tests for the deprecated methods that work only with a classic API key.

No data plane route writes configurations, so the ``ConfigurationsAPI``
methods that create, update and delete one, aliases included, each raise one
``DeprecationWarning`` in their own name and carry a static deprecation
marker. These methods and ``events.get_by_session_id`` take no
``project_id``, so without a classic API key they refuse the call before
sending, with a ``MissingApiKeyError`` that names the classic key instead of
the ``project_id`` path the ``project`` kind names for every other method.

Every warning is checked for the file it is attributed to, because Python's
default filter hides a ``DeprecationWarning`` that is attributed to the SDK.
"""

# pylint: disable=protected-access

import os
import warnings
from dataclasses import dataclass
from typing import Any, Callable, Tuple
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from honeyhive import MissingApiKeyError
from honeyhive.api import client as client_module
from honeyhive.api.client import ConfigurationsAPI, HoneyHive
from honeyhive.models import CreateConfigurationRequest, UpdateConfigurationRequest

DATA_PLANE_KEY = "hh_fgdp_" + "A" * 24 + "_" + "b" * 64
PROJECT_KEY = "hh_" + "x" * 32
CONFIG_ID = "cfg-1"

CREATE = CreateConfigurationRequest(
    name="c", provider="openai", parameters={"call_type": "chat", "model": "gpt-4o"}
)
UPDATE = UpdateConfigurationRequest(name="c")


@dataclass(frozen=True)
class Write:
    """A public configuration write method and the generated function it sends."""

    method: str
    service: str
    args: Tuple[Any, ...]
    sent: Callable[[MagicMock], None]
    is_async: bool = False


def _sent_create(mock: MagicMock) -> None:
    assert mock.call_args.kwargs == {"data": CREATE}


def _sent_update(mock: MagicMock) -> None:
    assert mock.call_args.kwargs == {"configId": CONFIG_ID, "data": UPDATE}


def _sent_delete(mock: MagicMock) -> None:
    assert mock.call_args.kwargs == {"configId": CONFIG_ID}


WRITES = [
    Write("create", "createConfiguration", (CREATE,), _sent_create),
    Write("update", "updateConfiguration", (CONFIG_ID, UPDATE), _sent_update),
    Write("delete", "deleteConfiguration", (CONFIG_ID,), _sent_delete),
    Write("create_async", "createConfiguration", (CREATE,), _sent_create, True),
    Write(
        "update_async", "updateConfiguration", (CONFIG_ID, UPDATE), _sent_update, True
    ),
    Write("delete_async", "deleteConfiguration", (CONFIG_ID,), _sent_delete, True),
    Write("create_configuration", "createConfiguration", (CREATE,), _sent_create),
    Write(
        "update_configuration",
        "updateConfiguration",
        (CONFIG_ID, UPDATE),
        _sent_update,
    ),
    Write("delete_configuration", "deleteConfiguration", (CONFIG_ID,), _sent_delete),
]
WRITE_PARAMS = [pytest.param(write, id=write.method) for write in WRITES]


def _client(**keys: str) -> HoneyHive:
    with patch.dict(os.environ, {}, clear=True):
        return HoneyHive(**keys)


def _patch_service(write: Write) -> Any:
    """Patch the generated function ``write`` sends, sync or async."""
    if write.is_async:
        return patch.object(
            client_module.configs_svc_async, write.service, new_callable=AsyncMock
        )
    return patch.object(client_module.configs_svc, write.service)


async def _call(api: ConfigurationsAPI, write: Write) -> Any:
    result = getattr(api, write.method)(*write.args)
    if write.is_async:
        result = await result
    return result


@pytest.mark.parametrize("write", WRITE_PARAMS)
class TestConfigurationWrites:
    """``create``, ``update``, ``delete``, their async forms and their aliases."""

    @pytest.mark.asyncio
    async def test_sends_on_the_classic_key_and_warns_once_in_its_own_name(
        self, write: Write
    ) -> None:
        client = _client(api_key=PROJECT_KEY, data_plane_api_key=DATA_PLANE_KEY)
        with _patch_service(write) as service:
            with pytest.warns(DeprecationWarning) as caught:
                result = await _call(client.configurations, write)

        assert result is service.return_value
        service.assert_called_once()
        (api_config,) = service.call_args.args
        assert api_config.access_token == PROJECT_KEY
        write.sent(service)
        [warning] = caught
        assert str(warning.message) == (
            f"configurations.{write.method}() is deprecated and will be removed "
            "in v2.0."
        )
        assert warning.filename == __file__

    @pytest.mark.asyncio
    async def test_without_a_classic_key_names_it_and_sends_nothing(
        self, write: Write
    ) -> None:
        client = _client(data_plane_api_key=DATA_PLANE_KEY)
        with _patch_service(write) as service:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                with pytest.raises(MissingApiKeyError) as exc_info:
                    await _call(client.configurations, write)

        assert exc_info.value.key_kind == "project"
        assert str(exc_info.value) == (
            f"Missing classic API key: configurations.{write.method}() is "
            "deprecated and works only with an existing classic API key"
        )
        service.assert_not_called()

    def test_carries_a_static_deprecation_marker(self, write: Write) -> None:
        message = getattr(
            getattr(ConfigurationsAPI, write.method), "__deprecated__", None
        )

        assert message == (
            f"configurations.{write.method}() is deprecated and will be removed "
            "in v2.0."
        )


class TestGetBySessionIdWithoutAClassicKey:
    """``events.get_by_session_id`` names its replacement when it refuses."""

    def test_sync_names_export_and_sends_nothing(self) -> None:
        events = _client(data_plane_api_key=DATA_PLANE_KEY).events
        with patch.object(events, "_export") as export:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                with pytest.raises(MissingApiKeyError) as exc_info:
                    events.get_by_session_id(session_id="s1")

        assert exc_info.value.key_kind == "project"
        assert str(exc_info.value) == (
            "Missing classic API key: events.get_by_session_id() is deprecated "
            "and works only with an existing classic API key. Use "
            "events.export() with project_id instead."
        )
        export.assert_not_called()

    @pytest.mark.asyncio
    async def test_async_names_export_async_and_sends_nothing(self) -> None:
        events = _client(data_plane_api_key=DATA_PLANE_KEY).events
        with patch.object(events, "_export_async", new_callable=AsyncMock) as export:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                with pytest.raises(MissingApiKeyError) as exc_info:
                    await events.get_by_session_id_async(session_id="s1")

        assert exc_info.value.key_kind == "project"
        assert str(exc_info.value) == (
            "Missing classic API key: events.get_by_session_id_async() is "
            "deprecated and works only with an existing classic API key. Use "
            "events.export_async() with project_id instead."
        )
        export.assert_not_called()

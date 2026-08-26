"""Tests for version parsing and update comparison."""

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from jot.core.updater import (
    UpdateCheckStatus,
    fetch_latest_release,
    is_newer,
    parse_version,
)


def test_parse_version():
    assert parse_version("0.1.0") == (0, 1, 0)
    assert parse_version("v1.2.3") == (1, 2, 3)
    assert parse_version("2.0.0-beta") == (2, 0, 0)


def test_is_newer():
    assert is_newer("0.2.0", "0.1.0")
    assert is_newer("1.0.0", "0.9.9")
    assert not is_newer("0.1.0", "0.1.0")
    assert not is_newer("0.1.0", "0.2.0")


@pytest.mark.asyncio
async def test_fetch_latest_release_no_releases():
    response = MagicMock()
    response.status_code = 404

    client = AsyncMock()
    client.get.return_value = response
    client.__aenter__.return_value = client
    client.__aexit__.return_value = None

    with patch("jot.core.updater.httpx.AsyncClient", return_value=client):
        result = await fetch_latest_release()

    assert result.status == UpdateCheckStatus.NO_RELEASES
    assert result.release is None


@pytest.mark.asyncio
async def test_fetch_latest_release_network_error():
    client = AsyncMock()
    client.get.side_effect = httpx.ConnectError("offline")
    client.__aenter__.return_value = client
    client.__aexit__.return_value = None

    with patch("jot.core.updater.httpx.AsyncClient", return_value=client):
        result = await fetch_latest_release()

    assert result.status == UpdateCheckStatus.NETWORK_ERROR
    assert result.release is None


@pytest.mark.asyncio
async def test_fetch_latest_release_ok():
    response = MagicMock()
    response.status_code = 200
    response.json.return_value = {
        "tag_name": "v0.2.0",
        "html_url": "https://github.com/QuarkOS/jot-gemini-transcribe-linux-windows/releases/tag/v0.2.0",
        "body": "Bug fixes",
    }

    client = AsyncMock()
    client.get.return_value = response
    client.__aenter__.return_value = client
    client.__aexit__.return_value = None

    with patch("jot.core.updater.httpx.AsyncClient", return_value=client):
        result = await fetch_latest_release()

    assert result.status == UpdateCheckStatus.OK
    assert result.release is not None
    assert result.release.version == "0.2.0"

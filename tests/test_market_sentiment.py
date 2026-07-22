# SPDX-FileCopyrightText: 2026-present Adanos <contact@adanos.org>
#
# SPDX-License-Identifier: Apache-2.0

from unittest.mock import AsyncMock, Mock, patch

import httpx
import pytest
from haystack.tools import ComponentTool
from haystack.utils import Secret

from haystack_integrations.components.tools.adanos import AdanosError, AdanosMarketSentiment
from haystack_integrations.components.tools.adanos.market_sentiment import DEFAULT_TIMEOUT

HTTPX_GET = "haystack_integrations.components.tools.adanos.market_sentiment.httpx.get"
HTTPX_ASYNC_CLIENT = "haystack_integrations.components.tools.adanos.market_sentiment.httpx.AsyncClient"
API_KEY = "placeholder"  # pragma: allowlist secret


@pytest.fixture
def sentiment() -> AdanosMarketSentiment:
    return AdanosMarketSentiment(api_key=Secret.from_token(API_KEY))


def response(payload: object, *, status_code: int = 200, request_id: str | None = None) -> httpx.Response:
    request = httpx.Request("GET", "https://api.adanos.org/test")
    headers = {"X-Request-ID": request_id} if request_id else None
    return httpx.Response(status_code, request=request, json=payload, headers=headers)


def test_init_rejects_invalid_timeout() -> None:
    with pytest.raises(ValueError, match="greater than zero"):
        AdanosMarketSentiment(api_key=Secret.from_token(API_KEY), timeout=0)


def test_serialization_uses_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADANOS_API_KEY", API_KEY)
    component = AdanosMarketSentiment(timeout=30)

    data = component.to_dict()
    assert data["init_parameters"]["api_key"] == {"type": "env_var", "env_vars": ["ADANOS_API_KEY"], "strict": True}

    restored = AdanosMarketSentiment.from_dict(data)

    assert restored.api_key.resolve_value() == API_KEY
    assert restored.timeout == 30


def test_component_can_be_wrapped_as_agent_tool(sentiment: AdanosMarketSentiment) -> None:
    tool = ComponentTool(component=sentiment, name="market_sentiment", description="Get market sentiment.")

    properties = tool.tool_spec["parameters"]["properties"]

    assert "operation" in properties
    assert set(properties["operation"]["enum"]) == {
        "sentiment",
        "trending",
        "market_sentiment",
        "compare",
        "search",
        "stats",
    }


@patch(HTTPX_GET)
def test_fetches_stock_sentiment_with_dates(mock_get: Mock, sentiment: AdanosMarketSentiment) -> None:
    mock_get.return_value = response({"ticker": "NVDA", "sentiment_score": 0.4})

    result = sentiment.run(
        operation="sentiment",
        asset_type="stock",
        source="news",
        symbol="$nvda",
        from_date="2026-07-01",
        to_date="2026-07-07",
    )

    assert result == {"result": {"ticker": "NVDA", "sentiment_score": 0.4}}
    mock_get.assert_called_once_with(
        "https://api.adanos.org/news/stocks/v1/stock/NVDA",
        headers={"X-API-Key": API_KEY, "Accept": "application/json"},
        params={"from": "2026-07-01", "to": "2026-07-07"},
        timeout=httpx.Timeout(DEFAULT_TIMEOUT, connect=10.0),
    )


@patch(HTTPX_GET)
def test_fetches_crypto_sentiment(mock_get: Mock, sentiment: AdanosMarketSentiment) -> None:
    mock_get.return_value = response({"symbol": "BTC"})

    sentiment.run(operation="sentiment", asset_type="crypto", symbol="btc")

    assert mock_get.call_args.args[0] == "https://api.adanos.org/reddit/crypto/v1/token/BTC"


@patch(HTTPX_GET)
def test_timeout_caps_sync_connect_phase(mock_get: Mock) -> None:
    mock_get.return_value = response({"total_mentions": 100})
    sentiment = AdanosMarketSentiment(api_key=Secret.from_token(API_KEY), timeout=1.0)

    sentiment.run(operation="stats")

    assert mock_get.call_args.kwargs["timeout"] == httpx.Timeout(1.0, connect=1.0)


@patch(HTTPX_GET)
def test_fetches_trending_with_pagination(mock_get: Mock, sentiment: AdanosMarketSentiment) -> None:
    mock_get.return_value = response([{"ticker": "AAPL"}])

    result = sentiment.run(operation="trending", source="x", limit=5, offset=10)

    assert result == {"result": {"results": [{"ticker": "AAPL"}]}}
    assert mock_get.call_args.args[0] == "https://api.adanos.org/x/stocks/v1/trending"
    assert mock_get.call_args.kwargs["params"] == {"limit": 5, "offset": 10}


@patch(HTTPX_GET)
def test_compares_unique_crypto_symbols(mock_get: Mock, sentiment: AdanosMarketSentiment) -> None:
    mock_get.return_value = response({"tokens": []})

    sentiment.run(operation="compare", asset_type="crypto", symbols=["btc", "$ETH", "BTC"])

    assert mock_get.call_args.args[0] == "https://api.adanos.org/reddit/crypto/v1/compare"
    assert mock_get.call_args.kwargs["params"] == {"symbols": "BTC,ETH"}


@patch(HTTPX_GET)
def test_search_uses_fixed_window_parameters(mock_get: Mock, sentiment: AdanosMarketSentiment) -> None:
    mock_get.return_value = response({"results": []})

    sentiment.run(operation="search", source="polymarket", query="tesla", limit=3)

    assert mock_get.call_args.args[0] == "https://api.adanos.org/polymarket/stocks/v1/search"
    assert mock_get.call_args.kwargs["params"] == {"q": "tesla", "limit": 3}


@patch(HTTPX_GET)
def test_stats_omits_query_parameters(mock_get: Mock, sentiment: AdanosMarketSentiment) -> None:
    mock_get.return_value = response({"total_mentions": 100})

    sentiment.run(operation="stats", source="reddit")

    assert mock_get.call_args.args[0] == "https://api.adanos.org/reddit/stocks/v1/stats"
    assert mock_get.call_args.kwargs["params"] == {}


@pytest.mark.asyncio
@patch(HTTPX_ASYNC_CLIENT)
async def test_async_request(mock_client_class: Mock, sentiment: AdanosMarketSentiment) -> None:
    client = AsyncMock()
    client.get.return_value = response({"sentiment": "bullish"})
    mock_client_class.return_value.__aenter__.return_value = client

    result = await sentiment.run_async(operation="market_sentiment")

    assert result == {"result": {"sentiment": "bullish"}}
    client.get.assert_awaited_once()


@pytest.mark.asyncio
@patch(HTTPX_ASYNC_CLIENT)
async def test_timeout_caps_async_connect_phase(mock_client_class: Mock) -> None:
    client = AsyncMock()
    client.get.return_value = response({"total_mentions": 100})
    mock_client_class.return_value.__aenter__.return_value = client
    sentiment = AdanosMarketSentiment(api_key=Secret.from_token(API_KEY), timeout=1.0)

    await sentiment.run_async(operation="stats")

    assert client.get.call_args.kwargs["timeout"] == httpx.Timeout(1.0, connect=1.0)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"operation": "unknown"}, "Unsupported operation"),
        ({"operation": "stats", "asset_type": "fund"}, "asset_type"),
        ({"operation": "stats", "source": "crypto"}, "Unsupported stock source"),
        ({"operation": "sentiment", "symbol": "AAPL/../../admin"}, "valid stock ticker"),
        ({"operation": "sentiment", "asset_type": "crypto", "symbol": "BTC ETH"}, "crypto symbol"),
        ({"operation": "trending", "limit": 0}, "between 1 and 100"),
        ({"operation": "trending", "offset": -1}, "zero or greater"),
        ({"operation": "search", "query": "x"}, "at least two"),
        ({"operation": "search", "query": "bitcoin", "limit": 51}, "between 1 and 50"),
        ({"operation": "compare", "symbols": ["AAPL"]}, "between 2 and 10"),
        ({"operation": "stats", "from_date": "2026-07-01"}, "not supported"),
        ({"operation": "sentiment", "symbol": "AAPL", "from_date": "07/01/2026"}, "YYYY-MM-DD"),
        (
            {"operation": "sentiment", "symbol": "AAPL", "from_date": "2026-07-07", "to_date": "2026-07-01"},
            "cannot be after",
        ),
        ({"operation": "sentiment", "asset_type": "crypto", "source": "news", "symbol": "BTC"}, "requires"),
    ],
)
def test_rejects_invalid_inputs(sentiment: AdanosMarketSentiment, kwargs: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        sentiment.run(**kwargs)


@patch(HTTPX_GET)
def test_http_errors_are_sanitized(mock_get: Mock, sentiment: AdanosMarketSentiment) -> None:
    mock_get.return_value = response(
        {"detail": "sensitive upstream response"},
        status_code=401,
        request_id="adanos-request-123",
    )

    with pytest.raises(AdanosError, match=r"HTTP 401.*adanos-request-123") as exc_info:
        sentiment.run(operation="sentiment", symbol="AAPL")

    assert "sensitive upstream response" not in str(exc_info.value)
    assert API_KEY not in str(exc_info.value)


@patch(HTTPX_GET)
def test_network_errors_are_sanitized(mock_get: Mock, sentiment: AdanosMarketSentiment) -> None:
    request = httpx.Request("GET", "https://api.adanos.org/reddit/stocks/v1/stats")
    mock_get.side_effect = httpx.ConnectError("internal network detail", request=request)

    with pytest.raises(AdanosError, match="could not be completed") as exc_info:
        sentiment.run(operation="stats")

    assert "internal network detail" not in str(exc_info.value)


@patch(HTTPX_GET)
def test_timeout_errors_are_sanitized(mock_get: Mock, sentiment: AdanosMarketSentiment) -> None:
    request = httpx.Request("GET", "https://api.adanos.org/reddit/stocks/v1/stats")
    mock_get.side_effect = httpx.ReadTimeout("internal timeout detail", request=request)

    with pytest.raises(TimeoutError, match="request timed out") as exc_info:
        sentiment.run(operation="stats")

    assert "internal timeout detail" not in str(exc_info.value)


@patch(HTTPX_GET)
def test_invalid_json_is_reported_without_response_body(mock_get: Mock, sentiment: AdanosMarketSentiment) -> None:
    request = httpx.Request("GET", "https://api.adanos.org/reddit/stocks/v1/stats")
    mock_get.return_value = httpx.Response(200, request=request, text="not-json-sensitive-body")

    with pytest.raises(AdanosError, match="invalid JSON") as exc_info:
        sentiment.run(operation="stats")

    assert "not-json-sensitive-body" not in str(exc_info.value)


@pytest.mark.asyncio
@patch(HTTPX_ASYNC_CLIENT)
async def test_async_http_errors_are_sanitized(mock_client_class: Mock, sentiment: AdanosMarketSentiment) -> None:
    client = AsyncMock()
    client.get.return_value = response({"detail": "sensitive"}, status_code=403)
    mock_client_class.return_value.__aenter__.return_value = client

    with pytest.raises(AdanosError, match="HTTP 403") as exc_info:
        await sentiment.run_async(operation="stats")

    assert "sensitive" not in str(exc_info.value)

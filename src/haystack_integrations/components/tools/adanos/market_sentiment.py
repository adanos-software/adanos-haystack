# SPDX-FileCopyrightText: 2026-present Adanos <contact@adanos.org>
#
# SPDX-License-Identifier: Apache-2.0

import re
from datetime import date
from typing import Any, Literal
from urllib.parse import quote

import httpx
from haystack import ComponentError, component, default_from_dict, default_to_dict
from haystack.utils import Secret, deserialize_secrets_inplace

ADANOS_API_BASE_URL = "https://api.adanos.org"
DEFAULT_TIMEOUT = 95.0
MAX_RESULT_LIMIT = 100
MAX_SEARCH_LIMIT = 50
MAX_COMPARE_ASSETS = 10
MIN_COMPARE_ASSETS = 2
MIN_SEARCH_QUERY_LENGTH = 2
MIN_NUMERIC_STOCK_SYMBOL_LENGTH = 3

Operation = Literal["sentiment", "trending", "market_sentiment", "compare", "search", "stats"]
AssetType = Literal["stock", "crypto"]
StockSource = Literal["reddit", "x", "news", "polymarket"]

_OPERATIONS = {"sentiment", "trending", "market_sentiment", "compare", "search", "stats"}
_STOCK_SOURCES = {"reddit", "x", "news", "polymarket"}
_STOCK_SYMBOL_PATTERN = re.compile(r"^(?:[A-Z0-9]{1,10}|[A-Z0-9]{1,8}[.-][A-Z])$")
_CRYPTO_SYMBOL_PATTERN = re.compile(r"^\$?[A-Z0-9]{1,20}$")
_PERIOD_OPERATIONS = {"sentiment", "trending", "market_sentiment", "compare"}


class AdanosError(ComponentError):
    """An error returned while calling the Adanos API."""


@component
class AdanosMarketSentiment:
    """
    Retrieve Adanos stock and crypto market sentiment for Haystack pipelines and agents.

    The component supports asset sentiment, trending assets, aggregate market sentiment,
    comparisons, search, and dataset statistics. Stock data can come from Reddit, X / FinTwit,
    financial news, or Polymarket. Crypto data currently comes from Reddit.

    Usage:
    ```python
    from haystack_integrations.components.tools.adanos import AdanosMarketSentiment

    component = AdanosMarketSentiment()
    result = component.run(
        operation="sentiment",
        asset_type="stock",
        source="reddit",
        symbol="AAPL",
    )
    ```
    """

    def __init__(
        self,
        api_key: Secret | None = None,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        """
        Initialize the Adanos component.

        :param api_key: Adanos API key. Defaults to the `ADANOS_API_KEY` environment variable.
        :param timeout: Total request timeout in seconds.
        """
        if timeout <= 0:
            msg = "timeout must be greater than zero."
            raise ValueError(msg)
        default = Secret.from_env_var("ADANOS_API_KEY")
        self.api_key = api_key or default
        self.timeout = timeout
        self.api_key.resolve_value()

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize the component to a dictionary.

        :returns: A dictionary with serialized component data.
        """
        return default_to_dict(self, api_key=self.api_key.to_dict(), timeout=self.timeout)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AdanosMarketSentiment":
        """
        Deserialize the component from a dictionary.

        :param data: Serialized component data.
        :returns: The deserialized component.
        """
        deserialize_secrets_inplace(data["init_parameters"], keys=["api_key"])
        return default_from_dict(cls, data)

    @component.output_types(result=dict[str, Any])
    def run(
        self,
        operation: Operation,
        asset_type: AssetType = "stock",
        source: StockSource = "reddit",
        symbol: str | None = None,
        symbols: list[str] | None = None,
        query: str | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, dict[str, Any]]:
        """
        Retrieve structured market sentiment from Adanos.

        :param operation: One of `sentiment`, `trending`, `market_sentiment`, `compare`, `search`, or `stats`.
        :param asset_type: Use `stock` for equities and ETFs or `crypto` for crypto assets.
        :param source: Stock data source: `reddit`, `x`, `news`, or `polymarket`. Crypto requires `reddit`.
        :param symbol: Ticker or crypto symbol required by the `sentiment` operation.
        :param symbols: Two to ten tickers or crypto symbols required by the `compare` operation.
        :param query: Asset name or symbol query required by the `search` operation.
        :param from_date: Optional inclusive UTC start date in `YYYY-MM-DD` format.
        :param to_date: Optional inclusive UTC end date in `YYYY-MM-DD` format.
        :param limit: Result limit for `trending` (1-100) and `search` (1-50).
        :param offset: Number of results to skip for `trending` pagination.
        :returns: A dictionary containing the Adanos JSON response under `result`.
        :raises AdanosError: If the API request fails.
        :raises TimeoutError: If the API request times out.
        :raises ValueError: If component inputs are invalid.
        """
        path, params = self._prepare_request(
            operation=operation,
            asset_type=asset_type,
            source=source,
            symbol=symbol,
            symbols=symbols,
            query=query,
            from_date=from_date,
            to_date=to_date,
            limit=limit,
            offset=offset,
        )
        try:
            response = httpx.get(
                f"{ADANOS_API_BASE_URL}{path}",
                headers=self._headers(),
                params=params,
                timeout=httpx.Timeout(self.timeout, connect=min(self.timeout, 10.0)),
            )
            return {"result": self._response_data(response)}
        except httpx.TimeoutException as error:
            msg = "The Adanos API request timed out."
            raise TimeoutError(msg) from error
        except httpx.HTTPStatusError as error:
            raise self._http_error(error.response) from error
        except httpx.HTTPError as error:
            msg = "The Adanos API request could not be completed."
            raise AdanosError(msg) from error

    @component.output_types(result=dict[str, Any])
    async def run_async(
        self,
        operation: Operation,
        asset_type: AssetType = "stock",
        source: StockSource = "reddit",
        symbol: str | None = None,
        symbols: list[str] | None = None,
        query: str | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, dict[str, Any]]:
        """
        Asynchronously retrieve structured market sentiment from Adanos.

        This is the asynchronous version of `run` with the same parameters and return value.

        :param operation: One of `sentiment`, `trending`, `market_sentiment`, `compare`, `search`, or `stats`.
        :param asset_type: Use `stock` for equities and ETFs or `crypto` for crypto assets.
        :param source: Stock data source: `reddit`, `x`, `news`, or `polymarket`. Crypto requires `reddit`.
        :param symbol: Ticker or crypto symbol required by the `sentiment` operation.
        :param symbols: Two to ten tickers or crypto symbols required by the `compare` operation.
        :param query: Asset name or symbol query required by the `search` operation.
        :param from_date: Optional inclusive UTC start date in `YYYY-MM-DD` format.
        :param to_date: Optional inclusive UTC end date in `YYYY-MM-DD` format.
        :param limit: Result limit for `trending` (1-100) and `search` (1-50).
        :param offset: Number of results to skip for `trending` pagination.
        :returns: A dictionary containing the Adanos JSON response under `result`.
        :raises AdanosError: If the API request fails.
        :raises TimeoutError: If the API request times out.
        :raises ValueError: If component inputs are invalid.
        """
        path, params = self._prepare_request(
            operation=operation,
            asset_type=asset_type,
            source=source,
            symbol=symbol,
            symbols=symbols,
            query=query,
            from_date=from_date,
            to_date=to_date,
            limit=limit,
            offset=offset,
        )
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{ADANOS_API_BASE_URL}{path}",
                    headers=self._headers(),
                    params=params,
                    timeout=httpx.Timeout(self.timeout, connect=min(self.timeout, 10.0)),
                )
            return {"result": self._response_data(response)}
        except httpx.TimeoutException as error:
            msg = "The Adanos API request timed out."
            raise TimeoutError(msg) from error
        except httpx.HTTPStatusError as error:
            raise self._http_error(error.response) from error
        except httpx.HTTPError as error:
            msg = "The Adanos API request could not be completed."
            raise AdanosError(msg) from error

    def _headers(self) -> dict[str, str]:
        return {"X-API-Key": self.api_key.resolve_value(), "Accept": "application/json"}

    def _prepare_request(
        self,
        *,
        operation: Operation,
        asset_type: AssetType,
        source: StockSource,
        symbol: str | None,
        symbols: list[str] | None,
        query: str | None,
        from_date: str | None,
        to_date: str | None,
        limit: int,
        offset: int,
    ) -> tuple[str, dict[str, str | int]]:
        if operation not in _OPERATIONS:
            msg = f"Unsupported operation: {operation}."
            raise ValueError(msg)
        if asset_type not in {"stock", "crypto"}:
            msg = "asset_type must be 'stock' or 'crypto'."
            raise ValueError(msg)
        if source not in _STOCK_SOURCES:
            msg = f"Unsupported stock source: {source}."
            raise ValueError(msg)
        if asset_type == "crypto" and source != "reddit":
            msg = "Crypto sentiment currently requires source='reddit'."
            raise ValueError(msg)

        prefix = "/reddit/crypto/v1" if asset_type == "crypto" else f"/{source}/stocks/v1"
        params = self._period_params(operation, from_date, to_date)

        if operation == "sentiment":
            normalized = self._normalize_symbol(symbol, asset_type)
            asset_segment = "token" if asset_type == "crypto" else "stock"
            return f"{prefix}/{asset_segment}/{quote(normalized, safe='.-')}", params
        if operation == "trending":
            self._validate_limit(limit, MAX_RESULT_LIMIT)
            if offset < 0:
                msg = "offset must be zero or greater."
                raise ValueError(msg)
            params.update({"limit": limit, "offset": offset})
            return f"{prefix}/trending", params
        if operation == "market_sentiment":
            return f"{prefix}/market-sentiment", params
        if operation == "compare":
            normalized_symbols = list(dict.fromkeys(self._normalize_symbol(item, asset_type) for item in symbols or []))
            if not MIN_COMPARE_ASSETS <= len(normalized_symbols) <= MAX_COMPARE_ASSETS:
                msg = "symbols must contain between 2 and 10 unique assets."
                raise ValueError(msg)
            param_name = "symbols" if asset_type == "crypto" else "tickers"
            params[param_name] = ",".join(normalized_symbols)
            return f"{prefix}/compare", params
        if operation == "search":
            normalized_query = (query or "").strip()
            if len(normalized_query.removeprefix("$")) < MIN_SEARCH_QUERY_LENGTH:
                msg = "query must contain at least two non-$ characters."
                raise ValueError(msg)
            self._validate_limit(limit, MAX_SEARCH_LIMIT)
            return f"{prefix}/search", {"q": normalized_query, "limit": limit}
        return f"{prefix}/stats", {}

    @staticmethod
    def _normalize_symbol(symbol: str | None, asset_type: AssetType) -> str:
        normalized = (symbol or "").strip().upper().removeprefix("$")
        if asset_type == "crypto":
            is_valid = bool(_CRYPTO_SYMBOL_PATTERN.fullmatch(normalized))
        else:
            is_valid = bool(
                _STOCK_SYMBOL_PATTERN.fullmatch(normalized)
                and (
                    any(character.isalpha() for character in normalized)
                    or len(normalized) >= MIN_NUMERIC_STOCK_SYMBOL_LENGTH
                )
            )
        if not is_valid:
            msg = "Enter a valid stock ticker or crypto symbol."
            raise ValueError(msg)
        return normalized

    @staticmethod
    def _period_params(operation: Operation, from_date: str | None, to_date: str | None) -> dict[str, str | int]:
        if operation not in _PERIOD_OPERATIONS:
            if from_date or to_date:
                msg = f"from_date and to_date are not supported for the {operation} operation."
                raise ValueError(msg)
            return {}

        normalized_from = AdanosMarketSentiment._normalize_date(from_date, "from_date")
        normalized_to = AdanosMarketSentiment._normalize_date(to_date, "to_date")
        if normalized_from and normalized_to and normalized_from > normalized_to:
            msg = "from_date cannot be after to_date."
            raise ValueError(msg)
        params: dict[str, str | int] = {}
        if normalized_from:
            params["from"] = normalized_from
        if normalized_to:
            params["to"] = normalized_to
        return params

    @staticmethod
    def _normalize_date(value: str | None, field_name: str) -> str | None:
        normalized = (value or "").strip()
        if not normalized:
            return None
        try:
            return date.fromisoformat(normalized).isoformat()
        except ValueError as error:
            msg = f"{field_name} must use YYYY-MM-DD format."
            raise ValueError(msg) from error

    @staticmethod
    def _validate_limit(limit: int, maximum: int) -> None:
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= maximum:
            msg = f"limit must be between 1 and {maximum}."
            raise ValueError(msg)

    @staticmethod
    def _response_data(response: httpx.Response) -> dict[str, Any]:
        response.raise_for_status()
        try:
            payload = response.json()
        except ValueError as error:
            msg = "The Adanos API returned an invalid JSON response."
            raise AdanosError(msg) from error
        return payload if isinstance(payload, dict) else {"results": payload}

    @staticmethod
    def _http_error(response: httpx.Response) -> AdanosError:
        request_id = response.headers.get("X-Request-ID")
        request_suffix = f" Request ID: {request_id}." if request_id else ""
        return AdanosError(f"The Adanos API request failed with HTTP {response.status_code}.{request_suffix}")

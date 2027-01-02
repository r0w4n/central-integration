"""Pinned, free-only controller catalogue for the real trial."""

import http.client
import json
from contextlib import closing
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit


class CatalogueError(Exception):
    pass


class Unavailable(Exception):
    """A verified infrastructure condition, before any model inference."""


@dataclass(frozen=True)
class Rung:
    name: str
    base: str
    catalog: str
    model: str
    identity: str
    secret: str
    context: int
    output: int
    max_field: str

    @property
    def endpoint(self):
        return urlsplit(self.base + "/chat/completions")

    @property
    def request_options(self):
        if self.name != "openrouter":
            return {}
        return {
            "provider": {
                "allow_fallbacks": False,
                "max_price": {"prompt": 0, "completion": 0, "request": 0, "image": 0},
            },
            "plugins": [
                {"id": plugin, "enabled": False}
                for plugin in ("web", "file-parser", "alignment", "armor")
            ],
        }


POOL = (
    Rung("xkiro", "https://api.xkiro.com/v1", "https://api.xkiro.com/v1/models",
         "qwen/qwen3.8-max:free", "qwen/qwen3.8-max:free", "XKIRO_API_KEY",
         1_000_000, 65_536, "max_tokens"),
    Rung("opencode", "https://opencode.ai/inference/openai/v1", "https://opencode.ai/inference/v1/models",
         "deepseek-v4.1-flash-free", "deepseek/deepseek-v4.1-flash-1214", "OPENCODE_GO_API_KEY",
         200_000, 32_000, "max_completion_tokens"),
    Rung("openrouter", "https://openrouter.ai/api/v1", "https://openrouter.ai/api/v1/models",
         "prime-intellect/intellect-4:free", "prime-intellect/intellect-4-20261218", "OPENROUTER_API_KEY",
         1_048_576, 131_072, "max_tokens"),
)


def require(value, reason):
    if not value:
        raise CatalogueError(reason)


def is_zero(value):
    try:
        return type(value) in (int, float, str) and Decimal(str(value)) == 0
    except InvalidOperation:
        return False


def infrastructure_status(status):
    if status in (401, 403):
        return "auth"
    if status in (402, 429):
        return "quota"
    if status in (408, 504):
        return "timeout"
    if 500 <= status <= 599:
        return "upstream_5xx"
    return None


def verify_record(rung, model):
    require(model.get("id") == rung.model, f"{rung.name}: pinned model ID changed.")
    if rung.name == "xkiro":
        require(model.get("access_tier") == "free" and model.get("owned_by") == "qwen"
                and model.get("modality") == "chat" and model.get("capabilities", {}).get("tools") is True
                and model.get("context_length") == rung.context and model.get("max_output_tokens") == rung.output
                and model.get("pricing") == {"currency": "USD", "unit": "per_1m_tokens", "input": 0, "output": 0}
                and not model.get("long_context_threshold_tokens"),
                "xKiro free-tier pricing, identity or limits changed.")
    elif rung.name == "opencode":
        require(model.get("canonical_id") == rung.identity and model.get("owned_by") == "opencode"
                and model.get("family") == "deepseek-flash-free"
                and model.get("api", {}).get("chat-completions", {}).get("base_url") == rung.base
                and model.get("limit") == {"context": rung.context, "output": rung.output}
                and model.get("cost") == {"text": {
                    "input": {"price": 0, "cache": {"read": 0}}, "output": {"price": 0},
                }}, "OpenCode free-tier pricing, route or limits changed.")
    else:
        prices = model.get("pricing", {})
        provider = model.get("top_provider", {})
        require(model.get("canonical_slug") == rung.identity and "tools" in model.get("supported_parameters", [])
                and model.get("context_length") == provider.get("context_length") == rung.context
                and provider.get("max_completion_tokens") == rung.output
                and {"prompt", "completion"} <= prices.keys() and all(is_zero(price) for price in prices.values()),
                "OpenRouter free-tier pricing, identity or limits changed.")


def fetch_json(rung, address, credential=None):
    url = urlsplit(address)
    require(url.scheme == "https" and url.hostname == rung.endpoint.hostname, "Catalogue origin mismatch.")
    headers = {"Accept": "application/json", "User-Agent": "issue-implementer-canary/1.0"}
    if credential is not None:
        headers["Authorization"] = f"Bearer {credential}"
    try:
        with closing(http.client.HTTPSConnection(url.hostname, timeout=15)) as connection:
            connection.request("GET", url.path, headers=headers)
            response = connection.getresponse()
            if credential is not None:
                reason = infrastructure_status(response.status)
                if reason:
                    raise Unavailable(reason)
            require(response.status == 200, f"{rung.name}: catalogue unavailable (HTTP {response.status}).")
            raw = response.read(2_000_001)
    except TimeoutError as error:
        if credential is not None:
            raise Unavailable("timeout") from error
        raise CatalogueError(f"{rung.name}: catalogue timed out.") from error
    require(len(raw) <= 2_000_000, f"{rung.name}: catalogue exceeds its bound.")
    return json.loads(raw)["data"]


def fetch_record(rung, credential=None):
    rows = [row for row in fetch_json(rung, rung.catalog, credential) if row.get("id") == rung.model]
    require(len(rows) == 1, f"{rung.name}: expected exactly one pinned free entry.")
    verify_record(rung, rows[0])
    return rows[0]


def verify_public_pool():
    for rung in POOL:
        fetch_record(rung)


def verify_key(rung, credential):
    if not credential:
        raise Unavailable("auth")
    if rung.name == "xkiro":
        row = fetch_record(rung, credential)
        # The public zero price is insufficient if this key would draw from
        # a plan or wallet. Do not send a request unless the key is free.
        require(row.get("billing") == "free", "xKiro key is not classified as free for the pinned model.")
        access = row.get("access", {})
        if access.get("available") is False:
            raise Unavailable("quota" if access.get("reason") in ("plan_limit_reached", "rate_limited") else "auth")
        require(access.get("available") is True, "xKiro did not confirm availability for this key.")
    elif rung.name == "openrouter":
        key = fetch_json(rung, rung.base + "/key", credential)
        require(is_zero(key.get("limit")) and is_zero(key.get("limit_remaining"))
                and "limit_reset" in key and key["limit_reset"] is None and key.get("include_byok_in_limit") is True,
                "OpenRouter needs a non-resetting zero paid cap including BYOK; account-enforced plugins can bill.")

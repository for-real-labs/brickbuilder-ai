"""Amazon Ergo through Bedrock's text-only Responses API."""

import os
import time

import httpx

from .openai_provider import from_response, to_function_tools, to_input_items
from .provider import ModelReply, ProviderError, with_retries

ERGO_MODEL = "amazon-ergo-1.0"
BEDROCK_KEY_ENV = "AWS_BEARER_TOKEN_BEDROCK"
ERGO_VISION_MODEL = "gpt-6.2-sol"


class ErgoClient:
    model = ERGO_MODEL

    def __init__(self, key: str, *, effort: str, http: httpx.Client | None = None, max_retries: int = 4):
        if not key:
            raise ProviderError(f"{BEDROCK_KEY_ENV} is not configured")
        region = os.getenv("BEDROCK_ERGO_REGION", "us-east-1")
        if region not in {"us-east-1", "us-east-2", "us-west-1", "us-west-2"}:
            raise ProviderError("Choose a US source region for Amazon Ergo")
        self._url = f"https://bedrock-runtime.{region}.amazonaws.com/openai/v1/responses"
        self._key = key
        self._effort = effort
        self._http = http or httpx.Client(timeout=httpx.Timeout(600, connect=20))
        self._max_retries = max_retries

    def send(self, system: str, tools: list[dict], messages: list[dict], *, max_tokens: int,
             on_delta=None) -> ModelReply:
        items = to_input_items(messages)
        if any(part["type"] != "input_text" for item in items for part in item.get("content", [])):
            raise ProviderError("Amazon Ergo accepts text input only")
        body = {"model": "us.amazon.ergo-1.0", "instructions": system, "input": items,
                "reasoning": {"effort": self._effort}, "max_output_tokens": max_tokens,
                "tools": to_function_tools(tools), "store": False}
        reply = with_retries(lambda: self._request(body), max_retries=self._max_retries, sleep=time.sleep)
        if on_delta:
            for block in reply.content:
                if block["type"] == "text" and block["text"]:
                    on_delta("text", block["text"])
        return reply

    def _request(self, body: dict) -> ModelReply:
        try:
            response = self._http.post(self._url, headers={"Authorization": f"Bearer {self._key}"}, json=body)
        except httpx.RequestError as exc:
            raise ProviderError("Amazon Bedrock was unreachable") from exc
        if response.is_error:
            raise ProviderError(f"Amazon Bedrock returned HTTP {response.status_code}", response.status_code)
        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderError("Amazon Bedrock returned invalid JSON") from exc
        if not isinstance(data, dict) or data.get("status") not in {"completed", "incomplete"}:
            raise ProviderError("Amazon Bedrock did not finish the response")
        return from_response(data, self.model)

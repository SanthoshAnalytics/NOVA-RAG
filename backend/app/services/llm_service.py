"""LLM access: OpenAI-compatible APIs, Ollama, or a no-LLM "extractive" test mode.

Error messages raised from here are user-facing and never contain API keys or raw
provider response bodies (OpenAI error bodies can echo part of a key).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from contextlib import aclosing
from typing import Any, AsyncIterator

import httpx

from app.config import OPENAI_DEFAULT_BASE_URL, Settings, get_settings

logger = logging.getLogger(__name__)

MAX_RETRIES = 2  # extra attempts for rate-limit / transient errors, only before any token streamed


class LLMError(RuntimeError):
    """Raised with a message that is safe to show in the UI."""


class LLMNotConfigured(LLMError):
    pass


def llm_status(s: Settings | None = None) -> dict[str, Any]:
    """Describe the LLM configuration without revealing secrets."""
    s = s or get_settings()
    provider = s.llm_provider
    if provider == "extractive":
        return {"provider": provider, "model": "none (local extractive mode)", "configured": True,
                "detail": "No language model is used. Answers are the most relevant passages from your documents."}
    if provider == "ollama":
        return {"provider": provider, "model": s.llm_model, "configured": True,
                "detail": f"Uses Ollama at {s.effective_llm_base_url}. Make sure Ollama is running and the model is pulled."}
    if provider == "openai":
        has_key = bool(s.llm_api_key.get_secret_value())
        custom_base = s.effective_llm_base_url != OPENAI_DEFAULT_BASE_URL
        configured = has_key or custom_base
        return {"provider": provider, "model": s.llm_model, "configured": configured,
                "detail": ("API key found." if has_key else
                           "Custom OpenAI-compatible endpoint (no key set)." if custom_base else
                           "No API key found. Set NOVA_LLM_API_KEY in backend/.env and restart the backend.")}
    return {"provider": provider, "model": s.llm_model, "configured": False,
            "detail": f"Unknown NOVA_LLM_PROVIDER '{provider}'. Use openai, ollama or extractive."}


class LLMService:
    def __init__(self, settings: Settings) -> None:
        self.s = settings

    # ------------------------------------------------------------------ public
    async def stream(self, messages: list[dict[str, str]], *, passages: list[str] | None = None,
                     question: str = "") -> AsyncIterator[str]:
        provider = self.s.llm_provider
        if provider == "extractive":
            async for piece in self._stream_extractive(passages or [], question):
                yield piece
            return
        status = llm_status(self.s)
        if not status["configured"]:
            # No key yet: still be useful by showing the matching passages (clearly labelled), not an error.
            async for piece in self._stream_extractive(passages or [], question):
                yield piece
            return
        if provider == "openai":
            async for piece in self._stream_openai(messages):
                yield piece
        elif provider == "ollama":
            async for piece in self._stream_ollama(messages):
                yield piece
        else:
            raise LLMNotConfigured(status["detail"])

    async def complete(self, messages: list[dict[str, str]]) -> str | None:
        """Short non-streaming completion (used for follow-up suggestions). None = unavailable."""
        if self.s.llm_provider == "extractive" or not llm_status(self.s)["configured"]:
            return None
        parts: list[str] = []
        async for piece in self.stream(messages):
            parts.append(piece)
        return "".join(parts)

    # ------------------------------------------------------------- extractive
    async def _stream_extractive(self, passages: list[str], question: str) -> AsyncIterator[str]:
        """No model: show only the sentences / list items that match the question, tagged with citation numbers."""
        from app.services.extractive import build_extractive_answer

        answer = build_extractive_answer(passages, question)
        yield ("*No AI model is connected, so this is taken word for word from your documents. "
               "Connect a model for a written answer.*\n\n")
        for line in answer.splitlines(keepends=True):
            yield line
            await asyncio.sleep(0)

    # ----------------------------------------------------------------- openai
    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        key = self.s.llm_api_key.get_secret_value()
        if key:
            headers["Authorization"] = f"Bearer {key}"
        return headers

    @staticmethod
    def _http_error(status: int, provider: str) -> LLMError:
        if status in (401, 403):
            return LLMError("The LLM provider rejected the API key. Check NOVA_LLM_API_KEY in backend/.env.")
        if status == 404:
            if provider == "ollama":
                return LLMError("Ollama does not have this model. Run `ollama pull <model>` and check NOVA_LLM_MODEL.")
            return LLMError("The LLM endpoint or model name was not found. Check NOVA_LLM_MODEL and NOVA_LLM_BASE_URL.")
        if status == 429:
            return LLMError("The LLM provider is rate limiting requests. Please wait a moment and try again.")
        if status == 400:
            return LLMError("The LLM provider rejected the request (invalid model name or the prompt is too long).")
        if status >= 500:
            return LLMError("The LLM provider had a temporary problem. Please try again shortly.")
        return LLMError(f"The LLM provider returned an unexpected error (HTTP {status}).")

    def _timeout(self) -> httpx.Timeout:
        return httpx.Timeout(self.s.llm_timeout_seconds, connect=10.0)

    async def _stream_openai(self, messages: list[dict[str, str]]) -> AsyncIterator[str]:
        url = f"{self.s.effective_llm_base_url}/chat/completions"
        payload = {"model": self.s.llm_model, "messages": messages, "stream": True,
                   "temperature": self.s.llm_temperature}
        attempt = 0
        while True:
            try:
                async with httpx.AsyncClient(timeout=self._timeout()) as client:
                    async with client.stream("POST", url, json=payload, headers=self._headers()) as resp:
                        if resp.status_code >= 400:
                            await resp.aread()
                            retryable = resp.status_code in (429, 500, 502, 503, 504)
                            if retryable and attempt < MAX_RETRIES:
                                delay = self._retry_delay(resp, attempt)
                                attempt += 1
                                await asyncio.sleep(delay)
                                continue
                            raise self._http_error(resp.status_code, "openai")
                        async with aclosing(resp.aiter_lines()) as lines:
                            async for line in lines:
                                if not line.startswith("data:"):
                                    continue
                                data = line[5:].strip()
                                if data == "[DONE]":
                                    return
                                try:
                                    delta = json.loads(data)["choices"][0].get("delta", {}).get("content")
                                except (json.JSONDecodeError, KeyError, IndexError):
                                    continue
                                if delta:
                                    yield delta
                        return
            except LLMError:
                raise
            except httpx.TimeoutException:
                raise LLMError("The LLM provider took too long to respond. Please try again.") from None
            except httpx.HTTPError as exc:
                logger.warning("LLM network error: %s", type(exc).__name__)
                raise LLMError("Could not reach the LLM provider. Check your internet connection and NOVA_LLM_BASE_URL.") from None

    @staticmethod
    def _retry_delay(resp: httpx.Response, attempt: int) -> float:
        header = resp.headers.get("retry-after", "")
        try:
            return min(float(header), 10.0)
        except ValueError:
            return min(2.0 * (attempt + 1), 10.0)

    # ----------------------------------------------------------------- ollama
    async def _stream_ollama(self, messages: list[dict[str, str]]) -> AsyncIterator[str]:
        url = f"{self.s.effective_llm_base_url}/api/chat"
        payload = {"model": self.s.llm_model, "messages": messages, "stream": True,
                   "options": {"temperature": self.s.llm_temperature}}
        try:
            async with httpx.AsyncClient(timeout=self._timeout()) as client:
                async with client.stream("POST", url, json=payload) as resp:
                    if resp.status_code >= 400:
                        await resp.aread()
                        raise self._http_error(resp.status_code, "ollama")
                    async with aclosing(resp.aiter_lines()) as lines:
                        async for line in lines:
                            if not line.strip():
                                continue
                            try:
                                obj = json.loads(line)
                            except json.JSONDecodeError:
                                continue
                            if obj.get("error"):
                                raise LLMError("Ollama reported an error. Check that the model is installed and Ollama is healthy.")
                            piece = obj.get("message", {}).get("content")
                            if piece:
                                yield piece
                            if obj.get("done"):
                                return
        except LLMError:
            raise
        except httpx.ConnectError:
            raise LLMError("Could not connect to Ollama. Start it (`ollama serve`) and check NOVA_LLM_BASE_URL.") from None
        except httpx.TimeoutException:
            raise LLMError("Ollama took too long to respond. Small local models can be slow on CPU; try again.") from None
        except httpx.HTTPError as exc:
            logger.warning("Ollama network error: %s", type(exc).__name__)
            raise LLMError("Lost connection to Ollama.") from None


def get_llm_service() -> LLMService:
    return LLMService(get_settings())

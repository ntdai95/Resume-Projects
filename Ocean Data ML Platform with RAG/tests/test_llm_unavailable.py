"""/ask has to stay useful on a machine with no Ollama install.

Retrieval is the measured half of the RAG pipeline and needs no LLM, so a
missing backend should degrade to "here are the sources" rather than a 500.
"""

import pytest
import requests

from app.rag.answerer import RAGAnswerer
from app.rag.llm_client import LLMClient, LLMUnavailableError


class _StubRetriever:
    def retrieve(self, question, top_k=5):
        return [{"id": "onc_temperature.nc", "text": "ONC temperature series", "score": 0.9}]


class _Unreachable:
    def generate(self, system_prompt, user_prompt):
        raise LLMUnavailableError("nothing listening")


class _Working:
    def generate(self, system_prompt, user_prompt):
        return "a generated answer"


def test_answer_degrades_when_no_llm_is_reachable():
    out = RAGAnswerer(_StubRetriever(), _Unreachable()).answer("how warm is it?")

    assert out["llm_available"] is False
    assert out["answer"] is None
    assert "nothing listening" in out["detail"]
    # The retrieved sources are the point: they must survive the LLM being down.
    assert out["retrieved"][0]["id"] == "onc_temperature.nc"


def test_answer_returns_generation_when_the_llm_works():
    out = RAGAnswerer(_StubRetriever(), _Working()).answer("how warm is it?")

    assert out["llm_available"] is True
    assert out["answer"] == "a generated answer"
    assert out["retrieved"][0]["id"] == "onc_temperature.nc"


def test_connection_error_becomes_an_actionable_message(monkeypatch):
    def boom(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(requests, "post", boom)

    with pytest.raises(LLMUnavailableError) as exc:
        LLMClient().generate("sys", "user")

    # The message has to tell a reader what to actually do about it.
    assert "ollama pull" in str(exc.value)


def test_available_is_false_when_nothing_is_listening(monkeypatch):
    def boom(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(requests, "get", boom)
    assert LLMClient().available() is False


def test_a_non_ollama_provider_is_rejected_up_front(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    with pytest.raises(ValueError, match="Only Ollama"):
        LLMClient()

import pytest
import requests

from app.rag.answerer import RAGAnswerer
from app.rag.llm_client import LLMClient, LLMUnavailableError


class DummyRetriever:
    def retrieve(self, question, top_k=5):
        return [{"id": "onc_temperature.nc", "text": "ONC temperature series", "score": 0.9}]


class UnreachableLLM:
    def generate(self, system_prompt, user_prompt):
        raise LLMUnavailableError("nothing listening")


class WorkingLLM:
    def generate(self, system_prompt, user_prompt):
        return "a generated answer"


def test_answer_degrades_without_an_llm():
    out = RAGAnswerer(DummyRetriever(), UnreachableLLM()).answer("how warm is it?")

    assert out["llm_available"] is False
    assert out["answer"] is None
    assert "nothing listening" in out["detail"]
    assert out["retrieved"][0]["id"] == "onc_temperature.nc"


def test_answer_returns_generation_when_the_llm_works():
    out = RAGAnswerer(DummyRetriever(), WorkingLLM()).answer("how warm is it?")

    assert out["llm_available"] is True
    assert out["answer"] == "a generated answer"
    assert out["retrieved"][0]["id"] == "onc_temperature.nc"


def test_connection_error_becomes_an_actionable_message(monkeypatch):
    def refuse(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(requests, "post", refuse)

    with pytest.raises(LLMUnavailableError) as exc:
        LLMClient().generate("sys", "user")

    assert "ollama pull" in str(exc.value)


def test_available_is_false_when_nothing_is_listening(monkeypatch):
    def refuse(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(requests, "get", refuse)

    assert LLMClient().available() is False


def test_a_non_ollama_provider_is_rejected(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")

    with pytest.raises(ValueError, match="Only Ollama"):
        LLMClient()

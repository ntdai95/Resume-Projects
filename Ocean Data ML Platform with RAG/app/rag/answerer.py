from app.rag.llm_client import LLMUnavailableError
from app.rag.prompt_templates import SYSTEM_PROMPT, build_prompt
from app.rag.provenance_formatter import format_context


class RAGAnswerer:
    def __init__(self, retriever, llm_client):
        self.retriever = retriever
        self.llm_client = llm_client

    def answer(self, question, top_k=5):
        results = self.retriever.retrieve(question, top_k=top_k)
        prompt = build_prompt(question, format_context(results))

        # Retrieval is the half of this pipeline that is actually measured and
        # it needs no LLM. When no backend is reachable, hand back the
        # retrieved sources with an explanation rather than failing the whole
        # request, so a fresh clone still gets something useful from /ask.
        try:
            answer = self.llm_client.generate(SYSTEM_PROMPT, prompt)
        except LLMUnavailableError as exc:
            return {
                "answer": None,
                "retrieved": results,
                "llm_available": False,
                "detail": str(exc),
            }

        return {"answer": answer, "retrieved": results, "llm_available": True}

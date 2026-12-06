import os

import requests

OLLAMA_SETUP_HINT = (
    "No LLM backend is reachable. /ask generates answers through a local Ollama "
    "server, which is not bundled with this repo. Install Ollama, run "
    "`ollama pull llama3`, and make sure it is listening (default "
    "http://localhost:11434), or point OLLAMA_BASE_URL at your own instance. "
    "Retrieval needs no LLM: /search and /eval/retrieval work without one, and "
    "the retrieval benchmark in the README was measured without one."
)


class LLMUnavailableError(RuntimeError):
    """Raised when the configured LLM backend cannot be reached.

    Distinct from a generation failure: this means the service is absent or
    unreachable, which is the normal state for anyone who has just cloned the
    repo and has no Ollama install.
    """


class LLMClient:
    def __init__(self):
        self.provider = os.getenv("LLM_PROVIDER", "ollama")
        self.model = os.getenv("LLM_MODEL", "llama3")
        self.base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
        if self.provider != "ollama":
            raise ValueError(
                f"Only Ollama is supported in this configuration. Got LLM_PROVIDER={self.provider}"
            )

    def available(self):
        """Cheap reachability probe, so a caller can degrade up front instead
        of waiting out the 600 second generation timeout."""
        try:
            return requests.get(f"{self.base_url}/api/tags", timeout=2).ok
        except requests.RequestException:
            return False

    def generate(self, system_prompt, user_prompt):
        try:
            resp = requests.post(
                f"{self.base_url}/api/generate",
                json={
                    "model": self.model,
                    "prompt": system_prompt + "\n\n" + user_prompt,
                    "stream": False,
                },
                timeout=600,
            )
            resp.raise_for_status()
        except requests.ConnectionError as exc:
            raise LLMUnavailableError(OLLAMA_SETUP_HINT) from exc
        except requests.Timeout as exc:
            raise LLMUnavailableError(
                f"The LLM at {self.base_url} did not respond within 600s."
            ) from exc
        except requests.HTTPError as exc:
            # A 404 from Ollama almost always means the model was never pulled.
            if exc.response is not None and exc.response.status_code == 404:
                raise LLMUnavailableError(
                    f"Ollama is running but has no model named '{self.model}'. "
                    f"Run `ollama pull {self.model}` or set LLM_MODEL."
                ) from exc
            raise

        return resp.json().get("response", "")

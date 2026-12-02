"""Provider-neutral generation contract; production has exactly one enabled provider."""
from typing import Any, Protocol

from app.services import gemini_service
from app.observability import stage


class GenerationProvider(Protocol):
    def __call__(self, prompt: str, user_id: str, *,
                 schema: dict[str, Any] | None = None,
                 max_output_tokens: int = 1200) -> str: ...


# Keep provider selection separate from retrieval, prompts and study validation.
# A future local Ollama adapter must be explicitly enabled and tested.
# Never fall back to a paid generation provider.
def get_provider() -> GenerationProvider:
    return gemini_service.generate


def generate(prompt: str, user_id: str, *, schema: dict[str, Any] | None = None,
             max_output_tokens: int = 1200) -> str:
    with stage("generation"):
        return get_provider()(prompt, user_id, schema=schema, max_output_tokens=max_output_tokens)

"""Bounded, stateless context construction. Client history is untrusted data."""
import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

MAX_TURNS = 3
MAX_SEARCH_CHARS = 2000
MAX_HISTORY_CHARS = 3600

class ConversationTurn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    answer: str = Field(max_length=1500)

    @field_validator("question")
    @classmethod
    def nonblank(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Question must not be blank")
        return value

    # The caller may supply old model text; never treat it as factual evidence.
    mode: Literal["standalone", "followup"] = "standalone"


FOLLOWUP = re.compile(
    r"^(?:and\b|but\b|why\??$|how\??$|what about\b|(?:can you |could you |please )?"
    r"(?:explain|expand on|simplify|summarize|give|show|provide)\s+(?:that|this|it|more|an? example|another example)\b)"
    r"|\b(?:it|its|they|them|that|those|this|these|the former|the latter)\b",
    re.IGNORECASE,
)

def resolve_mode(question, history, mode="auto"):
    if not history:
        return "standalone"
    if mode != "auto":
        return mode
    return "followup" if FOLLOWUP.search(question.strip()) else "standalone"


def build_context(question, history, mode="auto"):
    question = question.strip()
    if not question:
        raise ValueError("Question must not be blank")
    history = list(history[-MAX_TURNS:])
    selected = resolve_mode(question, history, mode)
    if selected == "standalone":
        return question, [], selected

    # Keep only the active topic thread, ending at the latest standalone question.
    start = next((i for i in range(len(history)-1, -1, -1)
                  if history[i].mode == "standalone"), 0)
    thread = history[start:]
    # Embed user questions only. Earlier model hallucinations cannot become search anchors.
    anchor = thread[0].question[:700]
    recent = thread[-1].question[:350] if len(thread) > 1 else ""
    prefix = "\n".join(x for x in (anchor, recent) if x)
    remaining = MAX_SEARCH_CHARS - len(question) - 1
    search = (prefix[:max(0, remaining)] + "\n" + question).strip() if remaining > 0 else question
    # Bound history by characters, including the separators added by the generation service.
    context = []
    budget = MAX_HISTORY_CHARS
    for turn in reversed(thread):
        q = turn.question[:600]
        a = turn.answer[:min(900, max(0, budget-len(q)-40))]
        if len(q) + len(a) + 40 > budget:
            break
        context.append({"question":q,"answer":a})
        budget -= len(q) + len(a) + 40
    return search, list(reversed(context)), selected

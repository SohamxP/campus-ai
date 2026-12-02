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


def select_saved_history(question, saved_turns):
    """Choose anchor, latest turn and lexically related earlier turn from active thread."""
    if not saved_turns:
        return []
    root = next((i for i in range(len(saved_turns)-1,-1,-1)
                 if saved_turns[i]["context_mode"] == "standalone"),0)
    thread = saved_turns[root:]
    if len(thread) > MAX_TURNS:
        def terms(text):
            return set(re.findall(r"[a-z0-9_]+",text.casefold())) - {
                "what","which","where","why","how","does","can","the","and","this","that","its","with","about","from","for","are","was","you","explain"}
        query = terms(question)
        middle = max(range(1,len(thread)-1),
                     key=lambda i:(len(query & terms(thread[i]["question"])),i))
        thread = [thread[0],thread[middle],thread[-1]]
    return [ConversationTurn(question=t["question"][:2000],answer=t["answer"][:1500],
                             mode=t["context_mode"]) for t in thread]


# Accept common grouped forms, but reject entire malformed or out-of-range groups.
CITATION = re.compile(r"\[\s*sources?\s+([^\]\r\n]{1,80})\]",re.IGNORECASE)
CITATION_GROUP = re.compile(r"[0-9]+(?:\s*[,;]\s*(?:sources?\s+)?[0-9]+)*",re.IGNORECASE)


def validate_citations(answer, source_count):
    """Check marker references only; this does not establish factual entailment."""
    cited = set()
    invalid = False
    def replace(match):
        nonlocal invalid
        raw = match.group(1).strip()
        if CITATION_GROUP.fullmatch(raw):
            numbers = [int(n) for n in re.findall(r"[0-9]+",raw)]
            if all(1 <= n <= source_count for n in numbers):
                cited.update(numbers)
                return " ".join(f"[Source {n}]" for n in dict.fromkeys(numbers))
        invalid = True
        return "[unverified citation]"
    cleaned = CITATION.sub(replace,answer)
    status = "invalid_markers" if invalid else "references_valid" if cited else "no_citations"
    return {"answer":cleaned,"citation_status":status,"cited_source_numbers":sorted(cited)}

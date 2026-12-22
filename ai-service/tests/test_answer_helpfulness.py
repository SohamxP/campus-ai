from unittest.mock import Mock
from app.services import generation_service
from app.services.conversation_service import ConversationTurn,build_context,validate_citations


def test_cnn_followup_prompt_uses_topic_not_prior_refusal(monkeypatch):
    turns=[
        ConversationTurn(question="What does CNN stand for?",answer="There is insufficient evidence to state what CNN stands for."),
        ConversationTurn(question="What is CNN?",answer="The material discusses CNN layers.",mode="followup"),
    ]
    search,history,mode=build_context("Explain it in brief",turns)
    assert mode=="followup" and "CNN" in search
    provider=Mock(return_value="General academic background: CNN means convolutional neural network.")
    monkeypatch.setattr(generation_service,"generate",provider)
    chunks=[{"filename":"synthetic lecture.pdf","page_number":4,"content":"CNN architecture uses convolutional layers and filters."}]
    answer=generation_service.generate_grounded_answer("Explain it in brief",chunks,"owner",history)
    prompt=provider.call_args.args[0]
    assert "What does CNN stand for?" in prompt and "What is CNN?" in prompt
    assert "There is insufficient evidence to state what CNN stands for" not in prompt
    assert "General academic background:" in prompt
    assert "course-specific facts, use only evidence" in prompt
    assert "source numbers 1 through 1" in prompt
    assert "Explain it in brief" in prompt
    assert answer.startswith("General academic background:")
    provider.assert_called_once()


def test_grouped_citations_normalize_only_valid_groups():
    result=validate_citations("A [Source 1, 2] B [Sources 2; Source 3].",3)
    assert result["citation_status"]=="references_valid"
    assert result["cited_source_numbers"]==[1,2,3]
    assert result["answer"]=="A [Source 1] [Source 2] B [Source 2] [Source 3]."
    for marker in ("[Sources 1, 9]","[Source 1, xyz]","[Source 0]"):
        result=validate_citations(marker,3)
        assert result["citation_status"]=="invalid_markers"
        assert result["cited_source_numbers"]==[]


def test_no_material_does_not_call_provider(monkeypatch):
    provider=Mock()
    monkeypatch.setattr(generation_service,"generate",provider)
    assert "could not find" in generation_service.generate_grounded_answer("What is CNN?",[],"owner")
    provider.assert_not_called()

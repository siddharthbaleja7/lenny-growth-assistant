# Integration tests against the real Postgres + pgvector instance and the real embedding model,
# using the committed data/sample/ corpus (ingested by scripts/ingest.py — see README). No
# mocking: these confirm retrieval actually works against real data, not just that our code calls
# the right functions.

from app.services.retrieval import build_retrieval_query, retrieve


def test_retrieve_returns_relevant_chunks_for_known_topic():
    results = retrieve("How should I think about building a growth model for a marketplace business?")

    assert len(results) > 0
    assert all(r.relevance_score >= 0.35 for r in results)
    # Scores must be sorted descending — nearest match first.
    scores = [r.relevance_score for r in results]
    assert scores == sorted(scores, reverse=True)
    # The sample corpus's Dan Hockenmaier episode is specifically about marketplace growth
    # models — it should dominate the top results for this exact topic.
    assert any("Hockenmaier" in (r.guest_name or "") for r in results[:3])


def test_retrieve_returns_empty_for_unrelated_query():
    # Nothing in the sample corpus (product/growth podcast transcripts) should score above
    # threshold for a query about an unrelated technical domain.
    results = retrieve("What's the best way to design a distributed database's consensus protocol?")
    assert results == []


def test_retrieve_respects_top_k():
    results = retrieve("growth model", top_k=2, min_score=0.0)
    assert len(results) <= 2


def test_retrieve_respects_min_score_threshold():
    # A very high threshold should filter out everything, even for an on-topic query.
    results = retrieve("How should I think about building a growth model for a marketplace business?", min_score=0.99)
    assert results == []


def test_retrieved_chunks_carry_citation_metadata():
    results = retrieve("How should I think about building a growth model for a marketplace business?")
    assert len(results) > 0
    chunk = results[0]
    assert chunk.episode_title
    assert chunk.guest_name
    assert chunk.source_file
    assert chunk.content
    assert chunk.chunk_id


def test_build_retrieval_query_uses_message_alone_with_no_history():
    assert build_retrieval_query("what about pricing?", None) == "what about pricing?"
    assert build_retrieval_query("what about pricing?", []) == "what about pricing?"


def test_build_retrieval_query_prepends_last_user_turn_for_followups():
    history = [
        {"role": "user", "content": "How should I think about marketplace growth models?"},
        {"role": "assistant", "content": "Here's a grounded answer..."},
    ]
    query = build_retrieval_query("turn this into an essay", history)
    assert "How should I think about marketplace growth models?" in query
    assert "turn this into an essay" in query


def test_build_retrieval_query_ignores_assistant_only_history():
    history = [{"role": "assistant", "content": "some prior answer"}]
    assert build_retrieval_query("make a doc", history) == "make a doc"


def test_build_retrieval_query_survives_non_topical_turns_between_topic_and_followup():
    # Regression for the v1 fix (build_retrieval_query using only prior_user_turns[-1]): that
    # version broke as soon as ANY non-topical turn came between the real topic and a follow-up.
    # Reproduces the exact live sequence that failed: growth-model question -> off-topic question
    # -> two greetings -> essay request. The real topic is the OLDEST of 4 prior user turns here —
    # a "last 3" window (a smaller candidate considered for this fix) would still miss it and
    # still fail the same way.
    history = [
        {"role": "user", "content": "How should I think about building a growth model for a marketplace business?"},
        {"role": "assistant", "content": "Here's a grounded answer about marketplace growth models..."},
        {"role": "user", "content": "capital of France?"},
        {"role": "assistant", "content": "I don't have enough information in Lenny's Podcast transcripts to answer that."},
        {"role": "user", "content": "hey"},
        {"role": "assistant", "content": "Hey! I'm the Lenny Growth Assistant..."},
        {"role": "user", "content": "how are you"},
        {"role": "assistant", "content": "Hey! I'm the Lenny Growth Assistant..."},
    ]
    query = build_retrieval_query("turn this into an essay", history)
    assert "How should I think about building a growth model for a marketplace business?" in query
    assert "turn this into an essay" in query


def test_unrelated_followup_does_not_inherit_prior_topic_context():
    # Regression found while live-verifying the fix above: augmenting EVERY message with history
    # (not just ones that need it) let an unrelated question inherit a prior topical turn's
    # embedding and retrieve/cite that topic's chunks — the model would then answer from its own
    # knowledge while a wrong citation got attached, strictly worse than "not enough information".
    history = [
        {"role": "user", "content": "How should I think about building a growth model for a marketplace business?"},
        {"role": "assistant", "content": "Here's a grounded answer about marketplace growth models..."},
    ]
    query = build_retrieval_query("capital of France?", history)
    # No reference marker in "capital of France?" -> treated as self-contained, NOT augmented.
    assert query == "capital of France?"
    results = retrieve(query)
    assert results == []


def test_what_about_followup_still_gets_augmented():
    # "what about" is PRD.md Flow C's own stated example of a legitimate context-dependent
    # follow-up ("what about for B2B?") — confirms the reference-marker gate doesn't overcorrect
    # into blocking real follow-ups, only genuinely unrelated new questions.
    history = [
        {"role": "user", "content": "How should I think about building a growth model for a marketplace business?"},
        {"role": "assistant", "content": "Here's a grounded answer about marketplace growth models..."},
    ]
    query = build_retrieval_query("what about for B2B?", history)
    assert "How should I think about building a growth model for a marketplace business?" in query


def test_essay_request_after_interruptions_still_retrieves_and_grounds():
    # End-to-end version of the above: confirms retrieve() itself (not just the query string)
    # surfaces real chunks for the essay request once the interruption sequence has happened.
    history = [
        {"role": "user", "content": "How should I think about building a growth model for a marketplace business?"},
        {"role": "assistant", "content": "Here's a grounded answer about marketplace growth models..."},
        {"role": "user", "content": "capital of France?"},
        {"role": "assistant", "content": "I don't have enough information in Lenny's Podcast transcripts to answer that."},
        {"role": "user", "content": "hey"},
        {"role": "assistant", "content": "Hey! I'm the Lenny Growth Assistant..."},
        {"role": "user", "content": "how are you"},
        {"role": "assistant", "content": "Hey! I'm the Lenny Growth Assistant..."},
    ]
    query = build_retrieval_query("turn this into an essay", history)
    results = retrieve(query)
    assert len(results) > 0
    assert any("Hockenmaier" in (r.guest_name or "") for r in results[:3])

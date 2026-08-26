from app.agent.router import classify_intent


def test_classifies_short_greetings():
    for message in ["hello", "hi", "hey there", "hi!", "thanks", "thank you!", "who are you?"]:
        decision = classify_intent(message)
        assert decision.intent == "greeting", f"{message!r} should classify as greeting, got {decision.intent}"


def test_classifies_what_can_you_do():
    decision = classify_intent("what can you do?")
    assert decision.intent == "greeting"
    assert decision.matched_keyword == "what can you do"


def test_long_message_containing_greeting_word_is_not_a_greeting():
    # "hey" appears mid-sentence, but this is a real, substantive question — length gate should
    # prevent it from being misclassified as small talk.
    decision = classify_intent(
        "hey, I've been thinking about this for a while — how should I actually think about "
        "building a growth model for a two-sided marketplace business from scratch?"
    )
    assert decision.intent == "answer_question"


def test_classifies_additional_small_talk_phrases():
    for message in ["how are you?", "how's it going?", "how are you doing today?", "what's up", "sup"]:
        decision = classify_intent(message)
        assert decision.intent == "greeting", f"{message!r} should classify as greeting, got {decision.intent}"


def test_sup_does_not_collide_with_real_words_containing_it():
    # Word-boundary regression check: "sup" is a substring of "support"/"supply"/"suppose" —
    # confirms the word-boundary fix (added for "hi" in "this") also holds for this new keyword.
    for message in [
        "Can you support multiple marketplace supply chains?",
        "What's the best supply incentive here?",
        "I suppose the retention curve matters most here",
    ]:
        decision = classify_intent(message)
        assert decision.intent == "answer_question", f"{message!r} incorrectly classified as {decision.intent}"


def test_classifies_plain_question_as_answer_question():
    decision = classify_intent("How should I think about marketplace liquidity?")
    assert decision.intent == "answer_question"
    assert decision.matched_keyword is None


def test_classifies_essay_request():
    decision = classify_intent("Turn this into an essay about growth loops")
    assert decision.intent == "write_essay"
    assert decision.matched_keyword == "turn this into an essay"


def test_classifies_ship30_keyword():
    decision = classify_intent("Write this Ship 30 for 30 style")
    assert decision.intent == "write_essay"
    assert decision.matched_keyword == "ship 30"


def test_classifies_html_artifact_request():
    decision = classify_intent("Make an HTML one-pager summarizing this")
    assert decision.intent == "generate_artifact"
    assert decision.matched_keyword == "one-pager"


def test_classifies_markdown_doc_request():
    decision = classify_intent("Create a document with the key takeaways")
    assert decision.intent == "generate_artifact"
    assert decision.matched_keyword == "create a document"


def test_essay_keywords_checked_before_artifact_keywords():
    # A message that could plausibly match both lists should resolve to write_essay, since the
    # essay list is checked first — this pins the documented precedence in router.py.
    decision = classify_intent("turn this into an essay and make a document out of it")
    assert decision.intent == "write_essay"


def test_is_case_insensitive():
    decision = classify_intent("TURN THIS INTO AN ESSAY")
    assert decision.intent == "write_essay"


def test_unrecognized_phrasing_falls_back_to_answer_question():
    # Documented trade-off in router.py: phrasing outside the keyword lists always falls through
    # to the default rather than raising or guessing.
    decision = classify_intent("could you write something up for our newsletter based on this?")
    assert decision.intent == "answer_question"
    assert decision.matched_keyword is None

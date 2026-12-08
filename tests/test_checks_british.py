"""British spelling for model-written text, with quotations left exactly as recorded (wts_core.checks.british).

Where MPs Stand's tests/test_british.py; the other two sites have the same code and no test of it by name.
"""

from __future__ import annotations

from wts_core.checks import Segment, britishise_segments, outside_quotes, to_british


def test_converts_american_spelling_in_the_models_own_words():
    text = "Ministers emphasized the program and its defense, analyzing labor costs of 5 percent toward the center."
    assert to_british(text) == (
        "Ministers emphasised the programme and its defence, analysing labour costs of 5 per cent towards the centre.")


def test_quotations_are_never_changed():
    text = 'She said "we will prioritize the program" and he criticized it.'
    assert to_british(text) == 'She said "we will prioritize the program" and he criticised it.'
    assert to_british("He called it “a modernization program” and organized a vote.") == (
        "He called it “a modernization program” and organised a vote.")


def test_quotation_spanning_segments_stays_verbatim():
    segs = [Segment('Ministers said "', status="connective"),
            Segment("we will organize the center", status="cited"),
            Segment('" and then organized a review.', status="connective")]
    britishise_segments(segs)
    assert [s.text for s in segs] == ['Ministers said "', "we will organize the center",
                                      '" and then organised a review.']


def test_names_and_lookalikes_are_left_alone():
    assert to_british("The World Health Organization and the Australian Labor Party were cited.") == (
        "The World Health Organization and the Australian Labor Party were cited.")
    assert to_british("The size of the prize was seized on; citizens noticed an oversized bill.") == (
        "The size of the prize was seized on; citizens noticed an oversized bill.")
    assert to_british("It was a computer program.") == "It was a computer program."


def test_capitals_are_kept_at_the_start_of_sentences_lines_and_labels():
    assert to_british("Labor shortages grew. Organizations objected.") == (
        "Labour shortages grew. Organisations objected.")
    assert to_british("**Center-right MPs**\n- Defense ministers said") == (
        "**Centre-right MPs**\n- Defence ministers said")


def test_british_text_is_unchanged():
    text = "Ministers recognised the programme's behaviour and travelled to the centre; 4 per cent of councils."
    assert to_british(text) == text


# Cases no site tests


def test_the_models_own_words_are_found_between_quotations_and_across_segments():
    segs = [Segment('He said "no'), Segment(' more" and “never” again.'), Segment(""), Segment("‘One’ mark")]
    assert outside_quotes(segs) == [(0, 0, "He said "), (1, 6, " and "), (1, 18, " again."), (3, 0, "‘One’ mark")]


def test_single_curly_marks_are_quotations_and_capitals_are_kept():
    # until 0.4.2, as in all three sites, text in single marks was respelt, though the quotation check reads ‘…’ as a
    # quotation; straight single marks are still not read as one (they are apostrophes as often as not)
    assert to_british("He called it ‘a modernization program’.") == "He called it ‘a modernization program’."
    assert to_british("He called it 'a modernization program'.") == "He called it 'a modernisation programme'."
    assert to_british("COLOR matters. Color too, but not the Color Party's.") == (
        "COLOUR matters. Colour too, but not the Color Party's.")
    assert to_british("") == ""


def test_a_name_ending_in_ize_is_kept_where_it_opens_a_sentence():
    """Where Countries Stand wrote "Belise" for Belize at the start of a sentence (0.4.2)."""
    assert to_british("Belize voted in favour. Belize organized a vote.") == (
        "Belize voted in favour. Belize organised a vote.")
    assert to_british("- Belize abstained.\nBrize Norton is a base.") == "- Belize abstained.\nBrize Norton is a base."
    assert to_british("Organize it. Prize money.") == "Organise it. Prize money."


def test_a_quotation_in_single_curly_marks_is_never_changed():
    """The quotation check reads ‘…’ as a quotation, so the spelling check does too (0.4.2)."""
    assert to_british("The Holy See called for ‘the modernization of arsenals to stop’ and organized talks.") == (
        "The Holy See called for ‘the modernization of arsenals to stop’ and organised talks.")
    # an apostrophe closes nothing, and one before a word opens nothing
    assert to_british("The Holy See’s call for ‘modernization of the world’s arsenals’ was organized.") == (
        "The Holy See’s call for ‘modernization of the world’s arsenals’ was organised.")
    assert to_british("It was the ’90s. They organized it.") == "It was the ’90s. They organised it."


def test_a_word_the_record_cited_for_a_passage_is_kept_in_it():
    """Where Countries Stand printed the Holy See's "modernization" as "modernisation" (/b/IEnr5xal5wM, 8 December
    2026): a word the cited passage of the record spells as it is, is the record's word, with or without quotation
    marks around it."""
    record = "It condemned the modernization of nuclear arsenals."
    segs = [Segment("The Holy See condemned the modernization of nuclear arsenals", status="cited",
                    cited=[{"source": 1, "cited_text": record}]),
            Segment(" and urged states to prioritize disarmament.", status="unsupported")]
    britishise_segments(segs)
    assert segs[0].text == "The Holy See condemned the modernization of nuclear arsenals"
    assert segs[1].text == " and urged states to prioritise disarmament."
    # the same words with no citation are the model's own, and made British
    alone = [Segment("The Holy See condemned the modernization of nuclear arsenals.", status="unsupported")]
    britishise_segments(alone)
    assert alone[0].text == "The Holy See condemned the modernisation of nuclear arsenals."


def test_text_the_quotation_check_reads_as_a_quotation_is_never_respelled():
    """Over generated text: every quotation the quotation check would look for in the record is left exactly as
    written, whatever its marks."""
    import random

    from wts_core.checks.verify import _QUOTE

    rng = random.Random(8)
    words = ["organize", "the", "center", "of", "modernization", "labor", "color", "program", "is", "Belize", "it"]
    marks = [("“", "”"), ('"', '"'), ("‘", "’")]
    for _ in range(500):
        parts = []
        for _ in range(rng.randint(1, 4)):
            opening, closing = rng.choice(marks)
            parts.append(" ".join(rng.choice(words) for _ in range(rng.randint(0, 4))))
            parts.append(opening + " ".join(rng.choice(words) for _ in range(rng.randint(2, 6))) + closing)
        text = " ".join(parts) + "."
        out = to_british(text)
        for m in _QUOTE.finditer(text):
            assert m.group(0) in out, (text, out)

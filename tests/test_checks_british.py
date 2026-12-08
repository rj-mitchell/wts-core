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


def test_single_quotation_marks_are_not_quotations_here_and_capitals_are_kept():
    # as in all three sites: text in single marks is respelt (the quotation check does read ‘…’ as a quotation)
    assert to_british("He called it ‘a modernization program’.") == "He called it ‘a modernisation programme’."
    assert to_british("COLOR matters. Color too, but not the Color Party's.") == (
        "COLOUR matters. Colour too, but not the Color Party's.")
    assert to_british("") == ""


def test_a_name_ending_in_ize_is_kept_where_it_opens_a_sentence():
    """Where Countries Stand wrote "Belise" for Belize at the start of a sentence (0.4.2)."""
    assert to_british("Belize voted in favour. Belize organized a vote.") == (
        "Belize voted in favour. Belize organised a vote.")
    assert to_british("- Belize abstained.\nBrize Norton is a base.") == "- Belize abstained.\nBrize Norton is a base."
    assert to_british("Organize it. Prize money.") == "Organise it. Prize money."

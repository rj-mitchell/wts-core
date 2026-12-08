"""The citation verifier (wts_core.checks.verify): every test the three sites have for their copies, run with each
site's own inputs, and the tests of what the package adds (the stamp of the rules' version).

Where a site's inputs change the answer (Where Councils Stand's honorifics, and its strict form of the "note about
the evidence" rule), the test says so for each site: that is the behaviour its readers have today.
"""

from __future__ import annotations

from itertools import product

import pytest

from checks_sites import (
    CITED,
    CLAIMS,
    COUNCILS,
    COUNTRIES,
    JOINS,
    LEAD_INS,
    MPS,
    NOTES,
    RECORDS,
    SITES,
    WIDE,
    SiteChecks,
    Source,
    briefings,
    src,
    use_rules_before,
)
from wts_core.checks import (
    COMMON_HONORIFICS,
    EVIDENCE_NOTES_STRICT,
    EVIDENCE_NOTES_WIDE,
    RULES_VERSION,
    Segment,
    SourceText,
    TitledSource,
    Verification,
    Verifier,
    curl_answer,
    curl_events,
)
from wts_core.checks import verify as our_verify
from wts_core.checks.verify import _found, _words


@pytest.fixture(params=SITES, ids=lambda s: s.name)
def site(request: pytest.FixtureRequest) -> SiteChecks:
    return request.param


@pytest.fixture
def v(site: SiteChecks) -> Verifier:
    return site.verifier


def statuses(segments) -> list[str]:
    return [s.status for s in segments]


# From Where MPs Stand's tests/test_rag.py


def test_verify_marks_cited_unsupported_and_invalid(v):
    sources = [src(1, "The line to Crewe is delayed by two years.", "Costs rose sharply."), src(2, "We oppose it.")]
    blocks = [
        {"text": "Ministers said ", "citations": []},
        {"text": "the Crewe line is delayed by two years", "citations": [
            {"search_result_index": 0, "cited_text": "The line to Crewe is delayed by two years."}]},
        {"text": ". The project was also cancelled in 2023 because of a scandal.", "citations": []},
        {"text": "Opponents disagreed", "citations": [{"search_result_index": 1, "cited_text": "Text not in source"}]},
    ]
    report = v.verify(blocks, sources)
    assert statuses(report.segments) == ["connective", "cited", "unsupported", "invalid"]
    assert report.citations_total == 2 and report.citations_invalid == 1
    assert "[Source 1]" in report.markdown() and "[Source 2]" not in report.markdown()
    assert 0 < report.grounded_ratio < 1
    assert not report.no_records


def test_verify_separates_lead_ins_and_evidence_notes_from_uncited_claims(v):
    sources = [src(1, "We will deliver the line to Manchester.")]
    cite = {"search_result_index": 0, "cited_text": "We will deliver the line to Manchester."}
    blocks = [
        {"text": "## Labour MPs\n\n**Shadow ministers**\n\n"
                 "Shadow ministers attacked the decision to cancel the northern legs.\n"
                 "- Louise Haigh (Sheffield Heeley, Lab), 4 October 2023, said ", "citations": []},
        {"text": "the line to Manchester would be delivered", "citations": [cite]},
        {"text": ".\n\nNo division records were supplied, so votes cannot be reported.\n"
                 "- The retrieved records contain no revised opening date.\n"
                 "- Two results on prison building were not relevant and have been excluded.\n"
                 "- The records are dominated by compensation. Little was found on the system itself.", "citations": []},
    ]
    report = v.verify(blocks, sources)
    by_status: dict[str, list[str]] = {}
    for s in report.segments:
        by_status.setdefault(s.status, []).append(s.text)
    unsupported = "".join(by_status["unsupported"])
    assert "attacked the decision" in unsupported
    assert "Louise Haigh" not in unsupported and "Labour MPs" not in unsupported
    assert "No division records" not in unsupported
    assert "opening date" not in unsupported and "prison" not in unsupported and "dominated" not in unsupported
    assert report.to_dict()["unsupported_segments"] == 1


def test_verify_detects_no_records_answer(site, v):
    report = v.verify([{"text": f"{site.no_records} The records cover only fisheries.", "citations": []}], [src(1, "x")])
    assert report.no_records


def test_the_no_records_words_are_the_sites_own():
    v = Verifier(no_records="Nothing was found.", evidence_notes=EVIDENCE_NOTES_STRICT)
    assert v.verify([{"text": "\nNothing was found. The minutes cover only fisheries."}], []).no_records
    assert not v.verify([{"text": "No records found. The minutes cover only fisheries."}], []).no_records


def test_quotations_are_checked_word_for_word(v):
    sources = [Source(1, "record", "t", "u", ["I very much support renewable energy, but we now have our fair share of "
                                              "onshore wind. I warmly welcome the hon. and learned Gentleman's point."], {})]
    segs = [Segment('Lamont said "I very much support renewable energy" ', [], status="connective"),
            Segment('and "we now have our fair share … onshore wind."', [1]),
            Segment(' He "warmly welcome[d] the hon. and learned Gentleman".', [1]),
            Segment(' He also said "wind farms are a blight on the landscape".', [1]),
            Segment(' The term "net zero" is not a quotation.', [], status="connective")]
    report = Verification(segs, False, 3, 0, 0, 10)
    assert v.check_quotes(report, sources) == 1
    assert (report.quotes_total, report.quotes_unverified) == (4, 1)
    assert segs[3].misquotes == [{"start": 14, "end": 56, "text": "wind farms are a blight on the landscape"}]
    assert report.to_dict()["quotes_unverified"] == 1


def test_a_word_printed_twice_in_the_record_does_not_make_a_misquote():
    record = _words("but more with the positioning of of that company, where its profits are made")
    assert _found("more with the positioning of that company", record)
    assert not _found("the positioning of the company", record)


def test_the_closing_note_about_the_evidence_is_not_a_claim(v):
    note = v._classify_uncited("\n**About the evidence:** the records span 2013 to 2026 and include no divisions.\n", False)
    assert statuses(note) == ["connective"]
    note = v._classify_uncited("\nAbout the evidence: the records show what was said, but nothing said by Hilary Benn "
                               "before 2026.\n", False)
    assert statuses(note) == ["connective"]
    claim = v._classify_uncited("\nAbout the evidence: Jane Smith said the policy had failed families across the "
                                "country.\n", False)
    assert "unsupported" in statuses(claim)  # a claim about what someone said still needs a citation


def test_a_lead_in_after_an_uncited_sentence_is_not_flagged_but_the_sentence_is(v):
    segs = v._classify_uncited("Labour MPs criticised the government. Jane Smith said on 4 May that ", True)
    assert [(s.status, s.text) for s in segs] == [("unsupported", "Labour MPs criticised the government. "),
                                                   ("connective", "Jane Smith said on 4 May that ")]
    assert statuses(v._classify_uncited("- Keir Mather (Selby), 10 August 2026, said ", True)) == ["connective"]


def test_the_date_after_a_citation_is_not_flagged(v):
    for when in (" (16 September 2025).\n", " (March 2024)", " (2019),\n", " on 12 November 2025.\n",
                 " (written answer, 12 October 2026).\n"):
        assert statuses(v._classify_uncited(when, False)) == ["connective"], when
    assert statuses(v._classify_uncited(" (16 September 2025), when it rose by 4%.\n", False)) == ["unsupported"]


def test_openers_about_the_records_are_dropped(v):
    segs = [Segment("Across the records retrieved, ministers defended the policy."),
            Segment("**In brief**\n- In the records supplied, Labour MPs criticised it."),
            Segment("In 2019 the minister said so.")]
    assert v.drop_preambles(segs) == 2
    assert [s.text for s in segs] == ["Ministers defended the policy.", "**In brief**\n- Labour MPs criticised it.",
                                      "In 2019 the minister said so."]


def test_saved_briefings_are_rechecked_by_the_current_rules(v):
    answer = {"segments": [{"text": "X said it worked", "status": "cited"},
                           {"text": " (16 September 2025).\n", "status": "unsupported"},
                           {"text": "Prices rose by 4% in the year to March, the fastest rise since 1992.",
                            "status": "unsupported"}],
              "unsupported_segments": 2, "grounded_ratio": 0.3}
    out = v.recheck(answer)
    assert [s["status"] for s in out["segments"]] == ["cited", "connective", "unsupported"]
    assert out["unsupported_segments"] == 1 and out["grounded_ratio"] == round(16 / (16 + 68), 3)
    assert v.recheck({"segments": []}) == {"segments": []} and v.recheck(None) is None


def test_the_devolution_note_is_not_a_point_to_check(v):
    for note in ("These bodies decide many of these subjects for their own nations. ",
                 "These bodies decide many matters for their own nations and are not the UK Parliament. ",
                 "The Senedd is a separate parliament that decides education for Wales. ",
                 "These bodies decide different matters from Westminster. ",
                 "The Senedd decides many subjects for Wales, so this was a decision on consent. "):
        assert statuses(v._classify_uncited(note, False)) == ["connective"], note
    # the full stop closing one citation, before the lead-in to the next
    assert statuses(v._classify_uncited(". Jane Smith said that ", True)) == ["connective"]


def test_a_citation_across_two_paragraphs_is_accepted(v):
    source = Source(1, "record", "A member", "u", ["(3) The assessment must estimate the cost of—",
                                                   "(a) implementation of this Act, and", "(b) the cap."])
    block = {"text": "It sought a cost estimate", "citations": [{"search_result_index": 0, "cited_text":
             "the cost of—(a) implementation of this Act, and(b) the cap."}]}
    report = v.verify([block], [source])
    assert report.citations_invalid == 0 and report.segments[0].status == "cited"
    wrong = {"text": "x", "citations": [{"search_result_index": 0, "cited_text": "the costs of—(a) implementation"}]}
    assert v.verify([wrong], [source]).citations_invalid == 1


def test_an_honorifics_full_stop_ends_no_sentence(v):
    # "Mr. " no longer reads as the end of a sentence, so the whole line leads in to the quotation after it
    segs = v._classify_uncited("- Giving evidence to the Transport Committee on the northern legs, Mr. Smith said ", True)
    assert statuses(segs) == ["connective"]
    # a claim before the lead-in is still split off and flagged, and the text kept is the original
    segs = v._classify_uncited("Witnesses doubted the figures. Dr. Jones told the committee that ", True)
    assert [(s.status, s.text) for s in segs] == [("unsupported", "Witnesses doubted the figures. "),
                                                   ("connective", "Dr. Jones told the committee that ")]


def test_a_lead_in_written_in_pieces_is_not_a_claim(v):
    sources = [src(1, "The line to Manchester will be delivered in full.")]
    blocks = [{"text": "- Witnesses from the industry differed sharply on the timetable, as when its chief executive, "
                       "Mr. "}, {"text": "Stephens said "},
              {"text": '"The line to Manchester will be delivered in full."', "citations": [
                  {"search_result_index": 0, "cited_text": "The line to Manchester will be delivered in full."}]},
              {"text": " The project was then cancelled in 2023 because of a scandal. "}]
    assert statuses(v.verify(blocks, sources).segments) == ["connective", "connective", "cited", "unsupported"]
    # a whole sentence in between is a claim, and the piece before it leads in to nothing
    blocks[1] = {"text": "The company had overspent on the northern section by more than a billion pounds. "}
    assert statuses(v.verify(blocks, sources).segments)[:3] == ["unsupported", "unsupported", "cited"]


VOTE_DATA_NOTES = ("No recorded-vote data was available for any of the debates on this subject. ",
                   "Division lists for the debates in the Lords in this period were not supplied. ",
                   "The votes on the second reading were not supplied, so how members voted is unknown. ")


@pytest.mark.parametrize("site", WIDE, ids=lambda s: s.name)
def test_notes_that_data_was_not_supplied_are_not_claims(site):
    for note in VOTE_DATA_NOTES:
        assert statuses(site.verifier._classify_uncited(note, False)) == ["connective"], note


def test_the_strict_form_of_the_rule_takes_those_notes_for_claims_as_where_councils_stand_does_today():
    """The price of the strict form: real notes about missing vote data are points to check."""
    for note in VOTE_DATA_NOTES:
        assert statuses(COUNCILS.verifier._classify_uncited(note, False)) == ["unsupported"], note


def test_only_the_wide_form_of_the_rule_lets_a_claim_about_something_supplied_pass():
    """What the strict form is for: "was supplied" in an ordinary claim is no note about the evidence. A site given
    the strict form must flag it, case for case; the wide form is what the other two sites have today."""
    claim = "Gas was supplied to two million homes by the company in that year alone, they found. "
    assert statuses(COUNCILS.verifier._classify_uncited(claim, False)) == ["unsupported"]
    for site in WIDE:
        assert statuses(site.verifier._classify_uncited(claim, False)) == ["connective"], site.name
    # everything the strict form takes for a note, the wide form does too: the wide form only ever clears more
    assert EVIDENCE_NOTES_WIDE.pattern != EVIDENCE_NOTES_STRICT.pattern
    for note in ("No division records were supplied, so votes cannot be reported.", "There are gaps in the minutes.",
                 "Votes cannot be attributed to members.", "Notes: the records cover two meetings."):
        assert EVIDENCE_NOTES_STRICT.search(note) and EVIDENCE_NOTES_WIDE.search(note), note


def test_saved_briefings_with_a_lead_in_in_pieces_are_cleared(v):
    answer = {"segments": [{"text": "- Witnesses from the industry differed sharply on the timetable, as when Mr. ",
                            "status": "unsupported"},
                           {"text": "Stephens said ", "status": "connective"},
                           {"text": "\"it will be delivered\"", "status": "cited"}],
              "unsupported_segments": 1, "grounded_ratio": 0.5}
    out = v.recheck(answer)
    assert [s["status"] for s in out["segments"]] == ["connective", "connective", "cited"]
    assert out["unsupported_segments"] == 0 and out["grounded_ratio"] == 1.0


# each site's own wording of the next two tests (tests/test_rag.py in two, tests/test_verify.py in the third)
SHORT_CLAIMS = ("Labour MPs criticised the government. Jane Smith said on 4 May that ",
                "Several delegations criticised the draft. France's representative said on 4 May that ",
                "Opposition councillors criticised the budget. Cllr Jones said on 4 May that ")
CLAIMS_ABOVE = tuple(block + who for who in ("Jane Smith said ", "France's representative said ", "Cllr Jones said ")
                     for block in ("- Spending on the scheme rose by 40% under the last administration\n- ",
                                   "Was the funding cut by 40% in real terms? ",
                                   "The scheme was cut by 40% in real terms! "))


@pytest.mark.parametrize("block", SHORT_CLAIMS)
def test_a_short_claim_stays_a_point_to_check_when_a_saved_briefing_is_shown_again(v, block):
    # verify() splits a whole sentence off a lead-in and marks it as a claim, however short it is
    parts = v._classify_uncited(block, True)
    assert statuses(parts) == ["unsupported", "connective"]
    answer = {"segments": [*({"text": p.text, "status": p.status} for p in parts),
                           {"text": "\"it has failed\"", "status": "cited"}],
              "unsupported_segments": 1, "grounded_ratio": 0.3}
    # shown again, it is judged without that knowledge: being short must not clear it
    assert v.recheck(answer) is answer


@pytest.mark.parametrize("block", CLAIMS_ABOVE)
def test_a_claim_above_a_lead_in_stays_a_point_to_check_when_shown_again(v, block):
    parts = v._classify_uncited(block, True)
    assert statuses(parts) == ["unsupported", "connective"], block
    answer = {"segments": [*({"text": p.text, "status": p.status} for p in parts),
                           {"text": "\"it has failed\"", "status": "cited"}],
              "unsupported_segments": 1, "grounded_ratio": 0.3}
    # judged again without the block it was written in, it must not pass for the opening of the quotation
    assert v.recheck(answer) is answer, block


# From Where Countries Stand's tests/test_rag.py and tests/test_api.py


def test_a_valid_citation_names_its_source(v):
    blocks = [{"text": "France said its action was self-defence", "citations": [
        {"search_result_index": 0, "cited_text": "Our action is self-defence."}]},
        {"text": ", while the regime in question ignored the West.", "citations": []}]
    report = v.verify(blocks, [src(1, "Our action is self-defence.")])
    assert report.citations_invalid == 0 and report.segments[0].sources == [1]


def test_lead_ins_in_pieces_are_not_claims(v):
    """Found in real briefings: the model writes a lead-in in pieces, and an honorific's full stop ends no sentence."""
    sources = [Source(1, "record", "t", "u", ["The use of force is not justified at this time."])]
    blocks = [{"text": "- Members differed, as when France's Mr. "}, {"text": "Galouzeau De Villepin said "},
              {"text": '"The use of force is not justified at this time."',
               "citations": [{"search_result_index": 0, "cited_text": "The use of force is not justified at this time."}]},
              {"text": " The United States then voted against every resolution on the subject since 1992. "}]
    assert statuses(v.verify(blocks, sources).segments) == ["connective", "connective", "cited", "unsupported"]


def test_saved_briefings_are_shown_with_flags_judged_again(site):
    """A mark made by an older rule that has since been corrected (a lead-in taken for an unsupported claim, a
    neutral "claimed" taken for a loaded word) is not shown on a briefing saved before the correction."""
    answer = {"markdown": "Kenya said climate finance is slow. The savings claimed were large.",
              "segments": [{"text": "Kenya said ", "status": "unsupported"},
                           {"text": "climate finance is slow.", "status": "cited", "sources": [1]},
                           {"text": " The savings claimed were large.", "status": "cited", "sources": [1],
                            "loaded": [{"start": 13, "end": 20, "word": "claimed"}]}],
              "unsupported_segments": 1, "grounded_ratio": 0.5, "loaded_words": 1}
    shown = site.shown_again(answer)
    assert shown["segments"][0]["status"] == "connective" and shown["unsupported_segments"] == 0
    assert shown["loaded_words"] == 0 and shown["segments"][2]["loaded"] == []


def test_saved_briefings_are_shown_with_curly_quotes():
    """A briefing saved before quotes were curled is shown with them curled, its marks where they were."""
    text = 'Kenya called it "too slow" and the Council\'s regime was mentioned.'
    mark = {"start": text.index("regime"), "end": text.index("regime") + 6, "word": "regime"}
    answer = {"segments": [{"text": text, "status": "cited", "sources": [1], "loaded": [mark]}], "loaded_words": 1}
    events = curl_events([{"type": "final", "answer": COUNTRIES.shown_again(answer)}])
    shown = events[-1]["answer"]["segments"][0]
    assert shown["text"] == "Kenya called it “too slow” and the Council’s regime was mentioned."
    assert shown["loaded"] == [mark] and shown["text"][mark["start"]:mark["end"]] == "regime"


def test_a_saved_curled_briefing_keeps_its_points_to_check(site):
    """The recheck reads a briefing saved with curly quotes as it read the straight ones: a sentence that ends in a
    closing quote is still a claim of its own, not a lead-in to the quotation after it."""
    answer = {"segments": [{"text": 'He said "no." Mr Smith said ', "status": "unsupported"},
                           {"text": "we will act", "status": "cited", "sources": [1]}],
              "unsupported_segments": 1}
    for saved in (answer, curl_answer(answer)):
        shown = curl_answer(site.verifier.recheck(saved, curled=True))["segments"][0]
        assert shown["status"] == "unsupported"
        assert shown["text"] == "He said “no.” Mr Smith said "


def test_read_with_straight_quotes_a_curled_briefing_gets_its_statuses_and_keeps_its_text(v):
    saved = {"segments": [{"text": "Kenya’s delegate said “", "status": "unsupported"},
                          {"text": "climate finance is slow", "status": "cited"},
                          {"text": "” (16 September 2025).\n", "status": "connective"}, {"status": "connective"}],
             "unsupported_segments": 1, "grounded_ratio": 0.5}
    out = v.recheck(saved, curled=True)
    assert [s.get("status") for s in out["segments"]] == ["connective", "cited", "connective", "connective"]
    assert [s.get("text") for s in out["segments"]] == [s.get("text") for s in saved["segments"]]
    assert out["unsupported_segments"] == 0 and out["grounded_ratio"] == 1.0
    kept = {"segments": [{"text": "It’s cut by 40% in real terms.", "status": "unsupported"}]}
    assert v.recheck(kept, curled=True) is kept and v.recheck({"segments": []}, curled=True) == {"segments": []}


# From Where Councils Stand's tests/test_verify.py

QUOTE = "The council agreed to restore weekly bin collections from April."
SRC = [Source(1, "minutes", "Full Council", "https://example/1", [QUOTE])]


def cited(text: str) -> dict:
    return {"text": text, "citations": [{"search_result_index": 0, "cited_text": QUOTE}]}


def test_a_lead_in_in_pieces_after_a_councillors_title_is_not_a_claim_where_the_title_is_an_honorific(site, v):
    """Found in real briefings: the model writes a lead-in in pieces, and an honorific's full stop ends no sentence.
    "Cllr." is one of Where Councils Stand's honorifics only: the other two sites cut the line at it, as today."""
    blocks = [{"text": "- Members differed on how often bins should be collected, as when the Leader, Cllr. "},
              {"text": "Jones said "}, cited(f'"{QUOTE}"'),
              {"text": " The opposition then voted against every budget since 2019. "}]
    first = "connective" if site is COUNCILS else "unsupported"
    assert statuses(v.verify(blocks, SRC).segments) == [first, "connective", "cited", "unsupported"]


def test_an_honorific_does_not_split_a_lead_in_into_a_claim(v):
    segs = v._classify_uncited("Mr. Smith, the portfolio holder, said ", next_is_cited=True)
    assert statuses(segs) == ["connective"]
    # a real sentence before the lead-in is still a claim, and the text is kept as written
    segs = v._classify_uncited("The vote was close. Mr. Smith said ", next_is_cited=True)
    assert statuses(segs) == ["unsupported", "connective"]
    assert "".join(s.text for s in segs) == "The vote was close. Mr. Smith said "


def test_a_long_uncited_piece_still_breaks_the_lead_in(v):
    blocks = [{"text": "Cllr. "}, {"text": "The council has cut every library budget since 2019 and closed six branches. "},
              cited(f'"{QUOTE}"')]
    found = statuses(v.verify(blocks, SRC).segments)
    assert found[-1] == "cited" and "unsupported" in found[:-1]


def test_a_saved_lead_in_ending_in_a_councillors_title_is_cleared_only_where_the_title_is_an_honorific(site, v):
    answer = {"segments": [{"text": "- Members differed sharply on the timetable, as when Cllr. ", "status": "unsupported"},
                           {"text": "Jones said ", "status": "connective"},
                           {"text": "\"it will be delivered\"", "status": "cited"}],
              "unsupported_segments": 1, "grounded_ratio": 0.5}
    out = v.recheck(answer)
    if site is not COUNCILS:
        assert out is answer
        return
    assert [s["status"] for s in out["segments"]] == ["connective", "connective", "cited"]
    assert out["unsupported_segments"] == 0 and out["grounded_ratio"] == 1.0


def test_a_sites_honorifics_are_added_to_the_common_ones():
    assert MPS.honorifics == COUNTRIES.honorifics == COMMON_HONORIFICS
    assert COUNCILS.honorifics == (*COMMON_HONORIFICS, "Cllr", "Rev", "Revd", "Hon")
    lead_in = "- Speaking for the administration at the budget meeting in February, Cllr. Jones said "
    assert statuses(COUNCILS.verifier._classify_uncited(lead_in, True)) == ["connective"]
    for site in (MPS, COUNTRIES):  # cut at "Cllr.", so the line before it is taken for a claim
        assert statuses(site.verifier._classify_uncited(lead_in, True)) == ["unsupported", "connective"]
    for title in ("Rev", "Revd", "Hon"):
        assert statuses(COUNCILS.verifier._classify_uncited(f"The vote was close. {title}. Green said ", True)) == [
            "unsupported", "connective"]
    # as written, capital letter and all: Hansard's "the hon. Member" is cut at "hon." in every site
    assert all("unsupported" in statuses(s.verifier._classify_uncited(
        "- Replying to the debate on the northern legs for the Opposition, the hon. Member said ", True)) for s in SITES)


# Cases no site tests


def test_an_invalid_citation_counts_against_the_ratio_but_is_not_an_unsupported_segment(v):
    sources = [src(1, "Costs rose sharply.")]
    blocks = [{"text": "Costs rose", "citations": [{"search_result_index": 0, "cited_text": "Costs rose sharply."}]},
              {"text": "Costs fell", "citations": [{"search_result_index": 0, "cited_text": "Costs fell sharply."}]},
              {"text": "Costs rose", "citations": [{"search_result_index": 7, "cited_text": "Costs rose sharply."}]}]
    answer = v.verify(blocks, sources).to_dict()
    assert [s["status"] for s in answer["segments"]] == ["cited", "invalid", "invalid"]
    assert answer["citations_invalid"] == 2 and answer["unsupported_segments"] == 0
    assert answer["grounded_ratio"] == round(10 / 30, 3)


def test_a_block_is_cited_when_one_of_its_citations_holds_and_names_each_source_once(v):
    sources = [src(1, "Costs rose sharply.", "The line is late."), src(2, "We oppose it.")]
    block = {"text": "Costs rose and the line is late", "citations": [
        {"search_result_index": 0, "cited_text": "Costs rose sharply."},
        {"search_result_index": 0, "cited_text": "The line is late."},
        {"search_result_index": 1, "cited_text": "We support it."},
        {"document_index": 1, "cited_text": "We oppose it."}]}  # the older key is read when the newer is absent
    report = v.verify([block], sources)
    seg = report.segments[0]
    assert seg.status == "cited" and seg.sources == [1, 2] and report.markdown().endswith(" [Source 1][Source 2]")
    assert (report.citations_total, report.citations_invalid) == (4, 1)
    assert seg.cited == [{"source": 1, "cited_text": "Costs rose sharply."},
                         {"source": 1, "cited_text": "The line is late."}, {"source": 2, "cited_text": "We oppose it."}]


def test_a_citation_is_checked_whatever_its_quote_marks_capitals_or_spacing(v):
    sources = [src(1, "He said: “It’s  not\njustified.”")]
    good = {"text": "x", "citations": [{"search_result_index": 0, "cited_text": "he said: \"it's not justified.\""}]}
    assert v.verify([good], sources).citations_invalid == 0


def test_quotations_in_single_curly_marks_are_checked_and_a_possessive_is_not_taken_for_one(v):
    sources = [src(1, "Climate finance is slow, and we know it.")]
    segs = [Segment("Kenya said ‘climate finance is slow’ ", [1]),
            Segment("and ‘finance will never arrive’. ", [1]),
            Segment("The ministers’ view of the councils’s budget was not given.", status="unsupported")]
    report = Verification(segs, False, 2, 0, 0, 0)
    assert v.check_quotes(report, sources) == 1 and report.quotes_total == 2
    assert [m["text"] for s in segs for m in s.misquotes] == ["finance will never arrive"]


def test_a_quotation_is_looked_for_in_the_sources_cited_for_it_and_in_headings(v):
    sources = [src(1, "We oppose the cap.", title="Jane Smith (Selby)", heading="Two child benefit cap"),
               src(2, "The cap must go at once.")]
    # cited to source 1, which does not say it, though source 2 does
    segs = [Segment('She said "the cap must go at once"', [1])]
    report = Verification(segs, False, 1, 0, 0, 0)
    assert v.check_quotes(report, sources) == 1
    # the citation straight after a quotation is the one it is checked against
    for cited_after, not_found in ((2, 0), (1, 1)):
        segs = [Segment('In the "Two child benefit cap" debate she said "the cap must go at once"', status="connective"),
                Segment(" [as recorded]", [cited_after])]
        report = Verification(segs, False, 1, 0, 0, 0)
        assert v.check_quotes(report, sources) == not_found and report.quotes_total == 2
    # with no citation near it, a quotation is looked for in every source
    segs = [Segment('In the "Two child benefit cap" debate she said "the cap must go at once".', status="unsupported")]
    report = Verification(segs, False, 0, 0, 0, 0)
    assert v.check_quotes(report, sources) == 0 and report.quotes_total == 2


def test_a_misquotation_across_segments_is_marked_on_each(v):
    segs = [Segment('He said "wind farms are ', status="connective"), Segment('a blight on us" then.', [1])]
    report = Verification(segs, False, 1, 0, 0, 0)
    assert v.check_quotes(report, [src(1, "Wind farms are welcome.")]) == 1
    assert segs[0].misquotes == [{"start": 8, "end": 24, "text": "wind farms are a blight on us"}]
    assert segs[1].misquotes == [{"start": 0, "end": 15, "text": "wind farms are a blight on us"}]


# What a site passes in


def test_each_sites_source_fits_what_the_checks_ask_of_it(v):
    source: SourceText = src(1, "Costs rose sharply.")
    titled: TitledSource = src(1, "Costs rose sharply.", heading="Rail costs")

    class Bare:  # the two fields are all verify() reads
        n, blocks = 1, ("Costs rose sharply.",)

    block = {"text": "Costs rose", "citations": [{"search_result_index": 0, "cited_text": "costs rose sharply"}]}
    assert v.verify([block], [source]).citations_invalid == v.verify([block], [Bare()]).citations_invalid == 0
    report = Verification([Segment('the "Rail costs" debate was "one of the longest"', [1])], False, 1, 0, 0, 0)
    assert v.check_quotes(report, [titled]) == 1 and report.quotes_total == 1  # two words are a term, not a quotation


def test_the_verifier_needs_its_sites_words_and_rule():
    with pytest.raises(TypeError):
        Verifier(no_records="No records found.")  # type: ignore[call-arg]  # no default for the rule
    with pytest.raises(TypeError):
        Verifier(evidence_notes=EVIDENCE_NOTES_STRICT)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        Verifier("No records found.", EVIDENCE_NOTES_STRICT)  # type: ignore[misc]  # by name only


# The version of the rules

OLD_FLAG = {"segments": [{"text": "X said it worked", "status": "cited"},
                         {"text": " (16 September 2025).\n", "status": "unsupported"}],
            "unsupported_segments": 1, "grounded_ratio": 0.432}


def test_every_report_is_stamped_with_the_version_of_the_rules_that_wrote_it(v):
    # 3: a person's initial ends no sentence (0.4.1); 4: citations on an empty block, and no quotation checked in a
    # "no records" answer (0.4.2)
    assert v.rules_version == RULES_VERSION == 4
    answer = v.verify([{"text": "Ministers said "}], []).to_dict()
    assert answer["rules"] == 4 and list(answer)[-1] == "rules"
    assert set(answer) - {"rules"} == {"segments", "markdown", "no_records", "citations_total", "citations_invalid",
                                       "grounded_ratio", "unsupported_segments", "loaded_words", "quotes_total",
                                       "quotes_unverified"}  # today's keys, exactly


def test_an_answer_written_under_the_current_rules_is_left_alone(v):
    for stamp in (v.rules_version, v.rules_version + 1):  # a later one: the package was rolled back
        stamped = {**OLD_FLAG, "rules": stamp}
        assert v.recheck(stamped) is stamped and v.recheck(stamped, curled=True) is stamped


def test_an_answer_with_no_stamp_or_an_older_one_is_judged_again(v):
    for saved in (OLD_FLAG, {**OLD_FLAG, "rules": 0}, {**OLD_FLAG, "rules": None}, {**OLD_FLAG, "rules": "1"},
                  {**OLD_FLAG, "rules": True}):
        out = v.recheck(saved)
        assert [s["status"] for s in out["segments"]] == ["cited", "connective"], saved.get("rules")
        assert out["unsupported_segments"] == 0 and out["grounded_ratio"] == 1.0
        assert out.get("rules") == saved.get("rules")  # judged again is not written again: the stamp is not renewed
        assert saved["segments"][1]["status"] == "unsupported"  # and the saved answer itself is not changed


def test_when_the_rules_change_answers_stamped_before_are_judged_again(v):
    stamped = {**OLD_FLAG, "rules": v.rules_version}
    v.rules_version += 1
    assert v.verify([], []).to_dict()["rules"] == RULES_VERSION + 1
    assert v.recheck(stamped) is not stamped and v.recheck(stamped)["unsupported_segments"] == 0


# Version 2 of the rules (0.3.2): a short claim is a claim, and a note about the evidence is about the records

SHORT_CLAIMS = ("The minister took bribes.", "Labour voted against the bill.", "The council broke the law.",
                "- The minister took bribes.\n", " The council broke the law. ", "Mr. Smith agreed.",
                '" The minister admitted that the organisation was at fault.', "in May. The council broke the law.")
# no full stop, and nothing cited after them to lead in to
UNCLOSED_CLAIMS = ("Labour voted against the bill", "- The minister took bribes\n",
                   "The evidence is clear that the minister lied to the House", "Note: the council broke the law")
LOOSE_CLAIMS = ("The evidence is clear that the minister lied to the House.", "Note: the council broke the law.",
                "There are serious gaps in the council's accounts, which have widened every year.",
                "Caveat: the minister was never honest with the House about what the scheme would cost.",
                "\nAbout the evidence: the minister was never honest with the House about the scheme.\n")
STILL_JOINS = ("By contrast,", "Meanwhile, ", "In the Lords:", "In the Lords", " and ", ", while ", "in September.",
               "at earlier stages.\n", "and that \"the borough was united behind it\".", "**In brief**\n",
               "On the other hand, ", "No records found.", "Labour MPs\n", " (16 September 2025).\n", "with Mr. Smith.")
STILL_NOTES = ("The sources provided contain no relevant records.", "There are gaps in the records retrieved.",
               "Note: the records retrieved cover only the Commons.", "Caveat: no records from the Lords were supplied.",
               "The evidence base is thin on rural councils.", "Notes: the records cover two meetings.",
               "There are gaps in the minutes.", "No division records were supplied, so votes cannot be reported.")


def test_a_short_sentence_that_says_something_is_a_claim(v):
    for claim in SHORT_CLAIMS:
        for next_is_cited in (False, True):
            assert "unsupported" in statuses(v._classify_uncited(claim, next_is_cited)), (claim, next_is_cited)
    for claim in UNCLOSED_CLAIMS:
        assert "unsupported" in statuses(v._classify_uncited(claim, False)), claim


def test_a_short_claim_between_citations_lowers_the_grounded_ratio(v):
    sources = [src(1, "The line to Crewe is delayed by two years."), src(2, "Costs rose sharply.")]
    blocks = [{"text": "the Crewe line is delayed by two years", "citations": [
                  {"search_result_index": 0, "cited_text": "The line to Crewe is delayed by two years."}]},
              {"text": ". The minister took bribes. "},
              {"text": "Costs rose sharply.", "citations": [{"search_result_index": 1,
                                                              "cited_text": "Costs rose sharply."}]}]
    report = v.verify(blocks, sources)
    assert statuses(report.segments) == ["cited", "unsupported", "cited"]
    assert report.to_dict()["unsupported_segments"] == 1 and report.grounded_ratio < 1


def test_the_loose_signs_of_a_note_make_one_only_about_the_records(v):
    for claim in LOOSE_CLAIMS:
        assert statuses(v._classify_uncited(claim, False)) != ["connective"], claim
    for note in STILL_NOTES:
        if v is not COUNCILS.verifier or "supplied" not in note or "division" in note:
            assert statuses(v._classify_uncited(note, False)) == ["connective"], note


def test_joins_transitions_and_the_close_of_a_cited_sentence_are_still_joins(v):
    for join in STILL_JOINS:
        for next_is_cited in (False, True):
            assert statuses(v._classify_uncited(join, next_is_cited)) == ["connective"], (join, next_is_cited)


# what is left of a line once its label, an opener about the records, bullets and stray full stops are set aside:
# nothing, a date or a heading (found by Where Councils Stand's own tests of 0.3.2 before its release)
SAYS_NOTHING = ("- ## Councils controlled by Labour\n", ". ## Councils controlled by Labour\n",
                "She said ## Councils controlled by Labour\n", ".\n", "1. ", "Based on the evidence, .\n",
                "According to the sources, .\n", "Based on the evidence, 1. ")
EMPTY_NOTES = ("Notes:  (26 February 2025). ", "Notes: ", "Notes: Based on the evidence, ",
               "Notes: ## Councils controlled by Labour\n")
STILL_SAYS_SOMETHING = ("She said the council broke the law ## Councils", "Notes: Labour lied.",
                        "Based on the evidence, the minister took bribes.", "1. The council broke the law.")


def test_a_line_with_no_words_of_its_own_is_no_claim(v):
    for line in SAYS_NOTHING:
        for next_is_cited in (False, True):
            assert statuses(v._classify_uncited(line, next_is_cited)) == ["connective"], (line, next_is_cited)
    for note in EMPTY_NOTES:
        assert statuses(v._classify_uncited(note, False)) == ["connective"], note
    for claim in STILL_SAYS_SOMETHING:
        assert "unsupported" in statuses(v._classify_uncited(claim, False)), claim


def test_the_regression_cases_were_all_cleared_by_version_1(site, monkeypatch):
    """What version 2 is for: each of these passed as a join or a note before."""
    with monkeypatch.context() as before:
        use_rules_before(before)
        for claim in (*SHORT_CLAIMS[:3], *UNCLOSED_CLAIMS, *LOOSE_CLAIMS[:2]):
            assert statuses(site.verifier._classify_uncited(claim, False)) == ["connective"], claim


def by_character(segments) -> str:
    """Each character's status, as one letter: what two classifications are compared on, however they merge."""
    return "".join(s.status[0] * len(s.text) for s in segments)


def test_version_2_only_ever_flags_more_than_version_1(site, monkeypatch):
    """The property the rules promise (CONTRIBUTING, "the checks never get weaker"), over every fragment the sites'
    tests use, their pairings with a lead-in, the cases above, and a few hundred generated briefings: a character
    version 1 flagged, version 2 flags too, and only "connective" ever becomes "unsupported"."""
    v = site.verifier
    pieces = [*LEAD_INS, *CLAIMS, *NOTES, *JOINS, *RECORDS, *(said for said, _ in CITED), *SHORT_CLAIMS,
              *UNCLOSED_CLAIMS, *LOOSE_CLAIMS, *STILL_JOINS, *STILL_NOTES,
              *(a + b for a, b in product(CLAIMS[:12] + NOTES + JOINS, LEAD_INS))]
    generated = briefings(300)

    def classify() -> tuple[list[str], list[tuple[str, float]]]:
        pieces_now = [by_character(v._classify_uncited(text, next_is_cited, flagged))
                      for text, next_is_cited, flagged in product(pieces, (False, True), (False, True))]
        reports = [v.verify(blocks, sources) for blocks, sources in generated]
        return pieces_now, [(by_character(r.segments), r.grounded_ratio) for r in reports]

    after_pieces, after_reports = classify()
    with monkeypatch.context() as before:
        use_rules_before(before)
        before_pieces, before_reports = classify()
    flagged = 0
    for was, now in [*zip(before_pieces, after_pieces, strict=True),
                     *((w[0], n[0]) for w, n in zip(before_reports, after_reports, strict=True))]:
        assert len(was) == len(now)
        changed = {(a, b) for a, b in zip(was, now, strict=True) if a != b}
        assert changed <= {("c", "u")}, changed
        flagged += bool(changed)
    assert all(n[1] <= w[1] for w, n in zip(before_reports, after_reports, strict=True))
    assert flagged > 50  # and it does flag more: the claims among the fragments are short


# Version 3 of the rules (0.4.1): a person's initial ends no sentence

NAMED_LEAD_INS = ("Councillor P. Maginnis said ", "Cllr P. J. Maginnis said ", "Mr J. Smith said ",
                  "P. J. Maginnis said ", "Mr. P. Smith said ", "At the meeting, Councillor P. Maginnis said ",
                  "The motion was moved by P. Maginnis, who said ",
                  "Sir J. Smith told the House that ", "Baroness A. B. Jones said ")
# a single capital letter that does end a sentence: the claim before it is still split off and flagged
ENDS_AFTER_A_LETTER = (("They voted for Plan B. The council said ", "They voted for Plan B. "),
                       ("They backed Plan B. Councillor Smith said ", "They backed Plan B. "),
                       ("They backed Plan B. J. Smith said ", "They backed Plan B. "),
                       ("The council chose option B. In the debate, Mr Smith said ", "The council chose option B. "),
                       ("It was rated grade A. However, Councillor P. Maginnis said ", "It was rated grade A. "))
QUOTED = "we will act"


def _lead_in(v: Verifier, *pieces: str) -> list[tuple[str, str]]:
    blocks = [*({"text": p} for p in pieces),
              {"text": QUOTED, "citations": [{"cited_text": QUOTED, "search_result_index": 0}]}]
    return [(s.text, s.status) for s in v.verify(blocks, [src(1, QUOTED)]).segments]


def test_a_persons_initial_ends_no_sentence(v):
    """Where Councils Stand's topic pages flagged "Councillor P." as a sentence with no source: the full stop after
    the initial was read as a sentence's end, so the name was split from the lead-in to the quotation after it."""
    for lead_in in NAMED_LEAD_INS:
        assert _lead_in(v, lead_in) == [(lead_in, "connective"), (QUOTED, "cited")], lead_in
    # a lead-in in pieces, the initial at the end of one of them
    assert _lead_in(v, "As Councillor P. ", "Maginnis said ") == [
        ("As Councillor P. ", "connective"), ("Maginnis said ", "connective"), (QUOTED, "cited")]
    # and a claim before a named lead-in is still a claim
    for named in ("Councillor P. Maginnis said ", "J. Smith said "):
        out = _lead_in(v, "The council broke the law. " + named)
        assert out == [("The council broke the law. ", "unsupported"), (named, "connective"), (QUOTED, "cited")], out


def test_a_single_capital_letter_can_still_end_a_sentence(v):
    for text, claim in ENDS_AFTER_A_LETTER:
        out = _lead_in(v, text)
        assert out[0] == (claim, "unsupported") and out[-1] == (QUOTED, "cited"), out
    for text in ("They voted for Plan B.", "The council chose option B. It was cheaper."):
        assert "unsupported" in statuses(v._classify_uncited(text, False)), text


def test_initials_are_read_without_changing_the_text(v):
    for text in (*NAMED_LEAD_INS, *(t for t, _ in ENDS_AFTER_A_LETTER), "the U.K. Government", "E. coli"):
        masked = v._mask(text)
        assert len(masked) == len(text)
        assert masked.replace("\u2024", ".") == text
    assert v._mask("the U.K. Government and Plan B. The end") == "the U.K. Government and Plan B. The end"


def test_a_saved_false_flag_on_an_initial_is_cleared_when_shown(v):
    saved = {"segments": [{"text": "Councillor P. ", "status": "unsupported"},
                          {"text": "Maginnis said ", "status": "connective"},
                          {"text": QUOTED, "status": "cited", "sources": [1]}],
             "unsupported_segments": 1, "grounded_ratio": 0.4, "rules": 2}
    out = v.recheck(saved)
    assert [s["status"] for s in out["segments"]] == ["connective", "connective", "cited"]
    assert out["unsupported_segments"] == 0


def test_version_3_changes_nothing_but_initials(site, monkeypatch):
    """Over every fragment the tests use and a few hundred generated briefings, reading initials as names changes
    nothing; over the lead-ins with initials, it only ever clears a flag."""
    v = site.verifier
    pieces = [*LEAD_INS, *CLAIMS, *NOTES, *JOINS, *RECORDS, *SHORT_CLAIMS, *UNCLOSED_CLAIMS, *LOOSE_CLAIMS,
              *STILL_JOINS, *STILL_NOTES]
    named = [*NAMED_LEAD_INS, *(t for t, _ in ENDS_AFTER_A_LETTER)]
    generated = briefings(200)

    def classify(texts: list[str]) -> list[str]:
        return [by_character(v._classify_uncited(text, next_is_cited, flagged))
                for text, next_is_cited, flagged in product(texts, (False, True), (False, True))]

    now = classify(pieces), [by_character(v.verify(b, s).segments) for b, s in generated], classify(named)
    with monkeypatch.context() as before:
        before.setattr(our_verify, "_mask_initials", lambda text, titles: text)
        was = classify(pieces), [by_character(v.verify(b, s).segments) for b, s in generated], classify(named)
    assert now[0] == was[0] and now[1] == was[1]
    changed = {(a, b) for w, n in zip(was[2], now[2], strict=True) for a, b in zip(w, n, strict=True) if a != b}
    assert changed == {("u", "c")}


# Version 4 of the rules (0.4.2): citations on an empty block count for the sentence before them, and a "no records"
# answer has no quotation checked

VOTE = "The United Kingdom voted in favour of the resolution."
ABSTAINED = "France abstained in the vote."
VOTES = [src(1, VOTE), src(2, ABSTAINED)]


def hung(text: str = "", n: int = 1, words: str | None = None) -> dict:
    """A block with no words of its own, carrying the citations the model meant for the sentence before it."""
    return {"text": text, "citations": [{"cited_text": words or (VOTE if n == 1 else ABSTAINED),
                                         "search_result_index": n - 1}]}


def shown(report_or_answer) -> list[tuple[str, str, list[int]]]:
    segs = report_or_answer["segments"] if isinstance(report_or_answer, dict) else \
        [s.to_dict() for s in report_or_answer.segments]
    return [(s["text"], s["status"], s["sources"]) for s in segs]


def test_citations_on_an_empty_block_count_for_the_sentence_before_them(v):
    """Where Countries Stand showed "16 without a source" on two briefings whose citations were each sent on an
    empty block after the sentence they were for."""
    for empty in ("", " ", "."):
        report = v.verify([{"text": "The UK voted in favour"}, hung(empty)], VOTES)
        assert shown(report)[0] == ("The UK voted in favour" + empty.strip(), "cited", [1]), empty
        assert report.to_dict()["unsupported_segments"] == 0 and report.citations_total == 1
    # only the last sentence of the passage: a sentence before it is judged as it was
    report = v.verify([{"text": "- The vote was close. The UK voted in favour.\n"}, hung(),
                       {"text": "- France abstained."}, hung(" ", 2), hung("", 2)], VOTES)
    assert shown(report) == [("- The vote was close. ", "unsupported", []), ("The UK voted in favour.", "cited", [1]),
                             ("\n", "connective", []), ("- ", "connective", []),
                             ("France abstained.", "cited", [2]), (" ", "connective", [])]
    assert report.citations_total == 3 and report.markdown() == (
        "- The vote was close. The UK voted in favour. [Source 1]\n- France abstained. [Source 2] ")
    # an initial's full stop ends no sentence here either, and a heading or a label takes no citation
    assert shown(v.verify([{"text": "Councillor P. Maginnis voted in favour."}, hung()], VOTES))[0][1] == "cited"
    for label in ("## Votes\n", "**Votes**", "- "):
        assert shown(v.verify([{"text": label}, hung()], VOTES))[0] == (label, "connective", []), label


def test_citations_on_an_empty_block_after_a_cited_one_change_nothing(v):
    blocks = [{"text": "The UK voted in favour.", "citations": hung()["citations"]}, hung("", 2),
              {"text": " It was adopted."}]
    assert shown(v.verify(blocks, VOTES)) == [("The UK voted in favour.", "cited", [1]), ("", "cited", [2]),
                                               (" It was adopted.", "unsupported", [])]


def test_a_sentence_before_a_moved_citation_is_no_lead_in(v):
    """What comes before the sentence that took the citations ends where a sentence does: it never leads in to
    them, so a short question or exclamation before it is still a point to check."""
    report = v.verify([{"text": "Did the UK back it? The UK voted in favour."}, hung()], VOTES)
    assert shown(report)[0] == ("Did the UK back it? ", "unsupported", [])
    # and a lead-in to a quotation in pieces still leads in to the quotation that took the citations
    report = v.verify([{"text": "The record says "}, {"text": '"The United Kingdom voted in favour."'}, hung()],
                      VOTES)
    assert [status for _, status, _ in shown(report)] == ["connective", "cited"]


def _without_hanging(monkeypatch: pytest.MonkeyPatch) -> None:
    """Version 3's verifier: citations on an empty block stayed there."""
    monkeypatch.setattr(our_verify, "_hang_citations", lambda blocks, mask: list(blocks))
    monkeypatch.setattr(Verifier, "rules_version", 3)


def with_empty_blocks(count: int, seed: int = 20261208) -> list[tuple[list[dict], list[Source]]]:
    """Generated briefings with the citations of some cited blocks sent on an empty block after them, as the model
    sometimes does."""
    import random
    rng = random.Random(seed)
    out = []
    for blocks, sources in briefings(count, seed):
        moved: list[dict] = []
        for b in blocks:
            if b.get("citations") and rng.random() < 0.5:
                moved.append({"text": b["text"]})
                moved.extend({"text": rng.choice(("", " ", ".", "\n")), "citations": [c]}
                             for c in (b["citations"] if rng.random() < 0.7 else b["citations"][:1]))
            else:
                moved.append(b)
        out.append((moved, sources))
    return out


def test_version_4_changes_nothing_but_the_sentence_before_an_empty_cited_block(site, monkeypatch):
    """Over a few hundred generated briefings: with no empty cited block nothing changes; with them the text read
    in order is the same and the citations are the same, and the passages that change are those the citations
    moved to."""
    v = site.verifier
    plain = briefings(200)
    moved = with_empty_blocks(300)
    now = [v.verify(b, s) for b, s in (*plain, *moved)]
    with monkeypatch.context() as before:
        _without_hanging(before)
        was = [v.verify(b, s) for b, s in (*plain, *moved)]
    assert [shown(r) for r in now[:200]] == [shown(r) for r in was[:200]]
    gained = 0
    for w, n in zip(was[200:], now[200:], strict=True):
        assert {x for seg in n.segments for x in seg.sources} == {x for seg in w.segments for x in seg.sources}
        assert (n.citations_total, n.citations_invalid) == (w.citations_total, w.citations_invalid)
        assert "".join(s.text for s in n.segments) == "".join(s.text for s in w.segments)
        assert n.cited_chars >= w.cited_chars
        gained += n.cited_chars > w.cited_chars
    assert gained > 100


def test_a_saved_briefing_with_citations_on_an_empty_passage_is_cleared_when_shown(v):
    saved = {"segments": [{"text": "**In brief**\n", "status": "connective", "sources": []},
                          {"text": "- The vote was close. The UK voted in favour. ", "status": "unsupported",
                           "sources": [], "cited": [], "misquotes": [],
                           "loaded": [{"start": 6, "end": 10, "word": "vote"}, {"start": 26, "end": 28,
                                                                                 "word": "UK"}]},
                          {"text": "", "status": "cited", "sources": [1], "cited": [{"source": 1,
                                                                                    "cited_text": VOTE}],
                           "misquotes": [], "loaded": []},
                          {"text": "\n- Nobody voted against.\n", "status": "unsupported", "sources": []}],
             "unsupported_segments": 2, "grounded_ratio": 0.0, "citations_total": 1, "rules": 3}
    for curled in (False, True):
        out = v.recheck(saved, curled=curled)
        assert shown(out) == [("**In brief**\n", "connective", []), ("- The vote was close. ", "unsupported", []),
                              ("The UK voted in favour.", "cited", [1]), (" ", "connective", []),
                              ("\n- Nobody voted against.\n", "unsupported", [])]
        assert out["segments"][1]["loaded"] == [{"start": 6, "end": 10, "word": "vote"}]
        assert out["segments"][2]["loaded"] == [{"start": 4, "end": 6, "word": "UK"}]
        assert out["segments"][2]["cited"] == [{"source": 1, "cited_text": VOTE}]
        assert out["unsupported_segments"] == 2 and out["grounded_ratio"] > 0.3
        assert "".join(s["text"] for s in out["segments"]) == "".join(s["text"] for s in saved["segments"])
    assert saved["segments"][1]["status"] == "unsupported"  # the saved answer itself is not changed
    # stamped with version 4, it is left alone
    assert v.recheck({**saved, "rules": 4}) == {**saved, "rules": 4}


def test_the_recheck_of_empty_cited_passages_never_adds_a_flag(site, monkeypatch):
    """Saved under version 3 and shown under version 4: every character flagged now was flagged then, and the
    rechecked answer agrees with what version 4 writes about the sentences the citations moved to."""
    v = site.verifier
    moved = with_empty_blocks(300, seed=8)
    with monkeypatch.context() as before:
        _without_hanging(before)
        saved = [v.verify(b, s).to_dict() for b, s in moved]
    cleared = 0
    for answer in saved:
        out = v.recheck(answer, curled=site.curled)
        assert "".join(s["text"] for s in out["segments"]) == "".join(s["text"] for s in answer["segments"])
        flags_were = "".join(("u" if s["status"] in ("unsupported", "invalid") else "-") * len(s["text"])
                             for s in answer["segments"])
        flags_now = "".join(("u" if s["status"] in ("unsupported", "invalid") else "-") * len(s["text"])
                            for s in out["segments"])
        assert all(not (now == "u" and was != "u") for was, now in zip(flags_were, flags_now, strict=True))
        assert out["unsupported_segments"] <= answer["unsupported_segments"] + sum(
            s["status"] == "unsupported" for s in answer["segments"])  # a flagged passage may be split in two
        cleared += flags_now != flags_were
    assert cleared > 15  # most generated cited blocks are fragments, which were no point to check


def test_a_no_records_answer_has_no_quotation_checked(site, v):
    """A "no records" answer quotes nothing from the record: the made-up title it echoes from the question was
    marked as not found word for word."""
    blocks = [{"text": f'{site.no_records} Nothing in the records is about "the Clean Seas Act of 2021".'}]
    answer = site.check(blocks, VOTES)
    assert answer["no_records"] and answer["quotes_total"] == answer["quotes_unverified"] == 0
    assert not any(s["misquotes"] for s in answer["segments"])
    # one saved before is shown without the mark
    saved = {**answer, "rules": 3, "quotes_total": 1, "quotes_unverified": 1,
             "segments": [{**answer["segments"][0], "misquotes": [{"start": 40, "end": 60, "text": "x"}]}]}
    out = v.recheck(saved, curled=site.curled)
    assert out["quotes_total"] == out["quotes_unverified"] == 0 and out["segments"][0]["misquotes"] == []
    # and an answer with records still has its quotations checked
    answer = site.check([{"text": 'Ministers said "the Clean Seas Act of 2021 is law".'}], VOTES)
    assert answer["quotes_total"] == answer["quotes_unverified"] == 1


# Version 4 of the rules (0.4.2), also: the venue and date of the words just cited, after their citation, is no
# point to check (Where MPs Stand's MPS-10, the overnight audit of 7–8 December 2026; the charity's research plan of
# 8 December 2026, M8)

PLAN = [src(1, "The plan will fail and the House knows it.")]
SAID = {"text": "Jane Smith said the plan would fail",
        "citations": [{"search_result_index": 0, "cited_text": "The plan will fail"}]}
VENUES = (" in the House of Commons on 14 October 2025.", " in the House of Lords on 3 March 2024.",
          " in Westminster Hall on 3 March 2024.", ", at Prime Minister’s Questions on 3 March 2024.",
          " in a Westminster Hall debate on 3 March 2024.", " (House of Commons, 14 October 2025).",
          " in the Commons in October 2025.\n", " at the Full Council meeting on 12 March 2026.",
          " in the General Assembly on 3 March 2024.")
# a claim after the venue and date, or in place of a venue, is still a point to check
NOT_VENUES = (" in the House of Commons on 3 March 2024, and the bill was defeated.",
              " in the House of Commons on 3 March 2024. The bill was defeated.",
              " in Labour's manifesto on 3 March 2024.", " and the bill was defeated on 3 March 2024.",
              " after the vote on 3 March 2024.", " in the House of Commons on 3 March 2024 and lost the vote.",
              " in the House of Commons, which then rejected it on 3 March 2024.")


def test_the_venue_and_date_of_the_words_just_cited_is_no_point_to_check(v):
    for tail in VENUES:
        report = v.verify([SAID, {"text": tail}], PLAN)
        assert statuses(report.segments) == ["cited", "connective"], tail
        assert report.to_dict()["unsupported_segments"] == 0
    # before a lead-in to the next quotation, too: the venue and date are not a sentence split off it
    report = v.verify([SAID, {"text": VENUES[0] + " Bob Jones said "}, {**SAID, "text": '"The plan will fail"'}], PLAN)
    assert statuses(report.segments) == ["cited", "connective", "cited"]


def test_a_claim_with_a_venue_and_date_is_still_a_point_to_check(v):
    for tail in NOT_VENUES:
        report = v.verify([SAID, {"text": tail}], PLAN)
        assert statuses(report.segments)[-1] == "unsupported", tail
    # a venue and date not straight after a citation is judged as before: on its own it is a claim
    for blocks in ([{"text": "In the House of Commons on 14 October 2025."}],
                   [{"text": "Labour voted against it"}, {"text": VENUES[0]}],
                   [{**SAID, "citations": [{"search_result_index": 0, "cited_text": "Not in the record"}]},
                    {"text": VENUES[0]}]):
        assert statuses(v.verify(blocks, PLAN).segments)[-1] in ("unsupported", "invalid"), blocks
    # and only the first line of the passage: a venue and date on a later line is no tail of the citation
    report = v.verify([SAID, {"text": ".\nThe bill was defeated.\n" + VENUES[0].strip()}], PLAN)
    assert statuses(report.segments)[-1] == "unsupported"


def test_a_saved_flag_on_the_venue_and_date_is_cleared_when_shown(site, v):
    cited = {"text": "Jane Smith said the plan would fail", "status": "cited", "sources": [1]}
    for tail in VENUES:
        saved = {"segments": [cited, {"text": tail, "status": "unsupported", "sources": []}],
                 "unsupported_segments": 1, "grounded_ratio": 0.5, "rules": 3}
        out = v.recheck(saved, curled=site.curled)
        assert [s["status"] for s in out["segments"]] == ["cited", "connective"], tail
        assert out["unsupported_segments"] == 0
    for tail in NOT_VENUES:
        saved = {"segments": [cited, {"text": tail, "status": "unsupported", "sources": []}],
                 "unsupported_segments": 1, "grounded_ratio": 0.5, "rules": 3}
        assert v.recheck(saved, curled=site.curled)["segments"][1]["status"] == "unsupported", tail
    # not after a cited passage, it stays flagged
    saved = {"segments": [{"text": "Labour voted against it", "status": "unsupported", "sources": []},
                          {"text": VENUES[0], "status": "unsupported", "sources": []}],
             "unsupported_segments": 2, "grounded_ratio": 0.0, "rules": 3}
    assert [s["status"] for s in v.recheck(saved, curled=site.curled)["segments"]] == ["unsupported"] * 2


def test_the_venue_rule_changes_nothing_but_venues_after_a_citation(site, monkeypatch):
    """Over every fragment the tests use, read as straight after a citation or not, and a few hundred generated
    briefings: without the venue rule, the same; with it, only a line that is a venue and a date, straight after a
    citation, ever changes, and only from a point to check to a join."""
    v = site.verifier
    pieces = [*LEAD_INS, *CLAIMS, *NOTES, *JOINS, *RECORDS, *SHORT_CLAIMS, *UNCLOSED_CLAIMS, *LOOSE_CLAIMS,
              *STILL_JOINS, *STILL_NOTES, *VENUES, *NOT_VENUES, *(a + b for a, b in product(VENUES, LEAD_INS))]
    generated = briefings(200)

    def classify() -> tuple[list[str], list[str]]:
        return ([by_character(v._classify_uncited(text, nxt, flagged, after_cited=after))
                 for text, nxt, flagged, after in product(pieces, (False, True), (False, True), (False, True))],
                [by_character(v.verify(b, s).segments) for b, s in generated])

    now = classify()
    with monkeypatch.context() as before:
        before.setattr(our_verify, "_VENUE_DATE", __import__("re").compile(r"(?!)"))
        was = classify()
    assert now[1] == was[1]
    changed = {(a, b) for w, n in zip(was[0], now[0], strict=True) for a, b in zip(w, n, strict=True) if a != b}
    assert changed == {("u", "c")}
    keys = list(product(pieces, (False, True), (False, True), (False, True)))
    for (text, _, _, after), w, n in zip(keys, was[0], now[0], strict=True):
        if w != n:
            assert after and text in VENUES or any(text.startswith(x) for x in VENUES), text

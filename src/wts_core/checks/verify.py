"""The citation verifier: what is and is not supported in a cited briefing.

The model's citations give, for each cited span, the exact ``cited_text`` and the number of the source it came from.
The verifier checks every citation again against the site's own copy of the source text and classifies every uncited
span, so the page can show the reader exactly what is and is not supported. Unsupported text is never silently
passed off as sourced.

This is Where MPs Stand's copy (``hansard/rag/verify.py``), which is now the fullest: it has everything Where
Countries Stand's has, and both fixes to the recheck of saved briefings made to every copy before the package
(ADR 0011). The three sites' copies differ in three inputs, and a site passes each to ``Verifier``:

* the opening words of a "no records" answer (each site's ``NO_RECORDS``);
* the honorifics whose full stop ends no sentence (Where Councils Stand adds ``Cllr``, ``Rev``, ``Revd``, ``Hon``);
* its form of the "note about the evidence" rule: ``EVIDENCE_NOTES_WIDE`` is what Where MPs Stand and Where
  Countries Stand have today, ``EVIDENCE_NOTES_STRICT`` what Where Councils Stand has. The package has no default
  for it.

Every report is stamped with the version of the checking rules that wrote it (``rules``), and ``Verifier.recheck``
leaves alone an answer written under the current rules: a saved briefing keeps its segments but not the blocks the
model wrote, so judging it again can never repeat exactly what ``verify`` did the first time, and only a briefing
saved under older rules needs it.

Version 2 of the rules is stricter than every site's copy in two places, each of which let a short claim through:

* a short uncited line is a join or a transition ("By contrast,", " and ", "In the Lords", or the close of a cited
  sentence: "in September.") only if it is not a sentence of its own. "The minister took bribes." is a claim,
  however short;
* the looser signs of a note about the evidence ("the evidence is", "gaps", "caveats", a line opening "Note:")
  make a note only when the line is about the records themselves ("the records retrieved", "the sources
  supplied", "no records", "the evidence base"). "Note: the council broke the law" is a claim.

Version 3 flags less in one place: the full stop after a person's initial ("Councillor P. Maginnis", "Mr J. Smith")
ends no sentence, as an honorific's does not, so "Councillor P." is no longer split off as a sentence of its own and
flagged. Where it is unclear whether an initial is a name's or a sentence's end ("Plan B. The council"), it is read as
a sentence's end, as before (``_mask_initials``).

Version 4 flags less in three places, each a false flag the overnight audit of December 2026 found in saved briefings:

* citations on a block with no words of its own (the model sometimes ends a sentence, then sends its citations in an
  empty block after it) count for the sentence just before them, which is no longer flagged as having no source
  (``_hang_citations``; Where Countries Stand showed "16 without a source" on two briefings for it). Only that last
  sentence: any sentence before it in the same block is judged as before;
* the venue and date of the words just cited, straight after their citation and closing their sentence ("… [Source
  1] in the House of Commons on 14 October 2025."), are no point to check (``_VENUE_DATE``; Where MPs Stand's
  MPS-10). Only the first line of a passage straight after a cited one, and only a name and a date with nothing
  after it: a claim after the date, or the same words anywhere else, is judged as before;
* a "no records" answer has no quotation checked: it quotes nothing from the record, and the words it echoes from
  the question (a made-up title) were marked as not found word for word.

Version 2's changes only ever flag more: a line version 1 flagged, version 2 flags too. A line with no words of its
own (once its label, an opener about the records, bullets and stray full stops are set aside, nothing but a date or a
heading is left: "- ## Councils controlled by Labour", "Based on the evidence, .", "Notes: (26 February 2025).") is
no claim under any.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, cast, final

from wts_core.events import Answer

__all__ = [
    "COMMON_HONORIFICS",
    "EVIDENCE_NOTES_STRICT",
    "EVIDENCE_NOTES_WIDE",
    "RULES_VERSION",
    "Segment",
    "SourceText",
    "Status",
    "TitledSource",
    "Verification",
    "Verifier",
]

# The version of the checking rules: stamped on every report as ``rules``. It goes up by one whenever a rule here
# changes what is flagged or cleared, so that briefings saved before the change are judged again when shown.
RULES_VERSION = 4

# an honorific's full stop ("Mr. Smith") ends no sentence; the part every site shares
COMMON_HONORIFICS: tuple[str, ...] = ("Mr", "Mrs", "Ms", "Dr", "Prof", "Sr", "Jr", "St")

# A full stop after a person's initial ends no sentence either ("Councillor P. Maginnis", "Mr J. Smith", "P. J.
# Maginnis"; version 3 of the rules). An initial is a single capital letter and its full stop, standing alone; a run
# of them is read together. A run ends no sentence when a title stands before it ("Councillor", "Cllr", "Mr", and the
# site's honorifics), or when a name follows it (a capitalised word that is neither a title nor a word that opens
# sentences: "The", "In", ...) and no capitalised word stands straight before it. So "Plan B. The council" and "voted
# for Plan B. Councillor Smith said" still end a sentence after "B.", and only the first initial of "Plan B. J. Smith"
# does. An initial misread as a sentence's end makes a false flag; one misread as a name could hide a sentence's end
# before a quotation, so where it is unclear the full stop ends a sentence, as before.
_TITLES: tuple[str, ...] = ("Councillor", "Cllr", "Mr", "Mrs", "Ms", "Miss", "Mx", "Dr", "Prof", "Professor", "Sir",
                            "Dame", "Lord", "Lady", "Baron", "Baroness", "Rev", "Revd", "Hon")
_OPENERS: frozenset[str] = frozenset(
    ["A", "After", "All", "An", "And", "As", "At", "Before", "Both", "But", "By", "Each", "For", "From", "He", "Her", "His", "However", "I", "If", "In", "It", "Its", "Many", "Most", "No", "Not", "Of", "On", "Or", "Our", "She", "So", "Some", "That", "The", "Their", "There", "These", "They", "This", "Those", "To", "Under", "We", "When", "Where", "While", "With"])
_INITIALS = re.compile(r"(?<![\w.\u2024'\u2019-])((?:[A-Z]\.[ \t]+)*[A-Z]\.)(?=[ \t]+([A-Z][\w'\u2019-]*)|[ \t]*\Z)")
_WORD_BEFORE = re.compile(r"([^\W\d_][\w'\u2019-]*)([.\u2024]?)[ \t]+$")


def _mask_initials(text: str, titles: frozenset[str]) -> str:
    """``text`` with the full stop of each initial that ends no sentence written as a one-dot leader, which is not a
    full stop to the checks: the same length, so positions carry over. ``titles``: the words a name follows."""

    def mask(m: re.Match[str]) -> str:
        run, after = m.group(1), m.group(2)
        word = _WORD_BEFORE.search(text[max(0, m.start() - 40):m.start()])
        before, stop = (word.group(1), word.group(2)) if word else ("", "")
        if before in titles:
            return run.replace(".", "\u2024")
        if after is None or after in _OPENERS or after in titles:
            return run
        if before[:1].isupper() and not stop:
            # "Plan B. J. Smith": the first full stop may end a sentence; the initials after it are a name's
            first, rest = run.split(".", 1)
            return first + "." + rest.replace(".", "\u2024")
        return run.replace(".", "\u2024")

    return _INITIALS.sub(mask, text)


# statements about the evidence itself (what was or was not retrieved), not about what anyone said
_NOTES_BEFORE = (r"\b(records? (retrieved|supplied|shown)|(retrieved|supplied) (records|results|sources)|"
                 r"in the records|")
_NOTES_AFTER = (
    r"(were|was) not relevant|been excluded|the records (are|were|contain|include|cover)|little (was|is) (found|said)|"
    r"nothing (was|is) found|no stated position|written questions only|"
    r"decides? (many|most|some)? ?(of )?(these |the |such )?(subjects|matters|areas|policies) for ((its|their) own "
    r"nations?|wales|scotland|northern ireland)|(is|are) (a )?separate (parliament|legislature)s?\b|"
    r"decides? (different|separate|their own) (matters|subjects|policies)\b|"
    r"^\W*(about the evidence|notes?)\b\W*:)")
# The wide form, as Where MPs Stand and Where Countries Stand have it: it also takes for a note anything said to be
# (or not to be) "supplied" or "retrieved", and notes that vote data was missing. It clears real notes ("The votes
# on the second reading were not supplied") and, with them, ordinary claims ("Gas was supplied to two million
# homes").
EVIDENCE_NOTES_WIDE: re.Pattern[str] = re.compile(
    _NOTES_BEFORE
    + r"no (division|voting) records|no (recorded[- ]vote|vote|voting) (data|records|tables)|"
    r"(votes?|data) (were|was) (not )?supplied|\b(are|were|is|was) (not )?(supplied|retrieved)\b|"
    r"evidence (base|is|set)|gaps?\b|caveats?\b|cannot be (reported|attributed)|"
    + _NOTES_AFTER, re.I)
# The strict form, as Where Councils Stand has it: without those alternatives, so both of the sentences above are
# points to check.
EVIDENCE_NOTES_STRICT: re.Pattern[str] = re.compile(
    _NOTES_BEFORE
    + r"no (division|voting) records|evidence (base|is|set)|gaps?\b|caveats?\b|cannot be (reported|attributed)|"
    + _NOTES_AFTER, re.I)

# The looser signs of a note about the evidence, in either form above. Alone they say nothing of the records ("The
# evidence is clear that ...", "Note: the council ..."), so a line they match is a note only if it is also about the
# records themselves (``_ABOUT_THE_RECORDS``). The other signs of a note name the records already.
_NOTE_LABEL = re.compile(r"^\W*(about the evidence|notes?)\b\W*:\s*", re.I)
_LOOSE_NOTE = re.compile(r"evidence (base|is|set)|gaps?\b|caveats?\b|^\W*(about the evidence|notes?)\b\W*:", re.I)
_ABOUT_THE_RECORDS = re.compile(
    r"\b(the|these|those|this|no|any|retrieved|supplied)\s+(\w+\s+)?(records?|sources?|results|contributions|"
    r"documents|minutes)\b|\bevidence (base|set)\b|\b(records?|sources?|results) (retrieved|supplied|shown|provided|"
    r"available|here)\b", re.I)
# what a short note on the records says of them: what they do not hold, or hold only a little of
_ABSENCE = re.compile(r"\b(no|not|none|nothing|only|little|few)\b", re.I)

type Status = Literal["cited", "connective", "unsupported", "invalid"]

_WS = re.compile(r"\s+")
_CONNECTIVE_MAX = 60


class SourceText(Protocol):
    """What the verifier needs of a site's source: its number and its text. Each site's ``Source`` already fits."""

    @property
    def n(self) -> int: ...  # its number, from 1, shown as [Source n]

    @property
    def blocks(self) -> Sequence[str]: ...  # its citable text, in passages, word for word from the record


class TitledSource(Protocol):
    """What the quotation check needs of a site's source: the two fields above, and its title line and its ``meta``
    (whose ``heading``, where there is one, is the debate's heading), since headings are quoted too."""

    @property
    def n(self) -> int: ...

    @property
    def blocks(self) -> Sequence[str]: ...

    @property
    def title(self) -> str: ...

    @property
    def meta(self) -> Mapping[str, Any]: ...


def _norm(text: str) -> str:
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return _WS.sub(" ", text).strip().lower()


def _compact(text: str) -> str:
    """For checking a citation: the characters without any spacing. A citation that runs across two paragraphs of
    a source comes back with them joined directly ("and(b) implementation"), not with the space between them."""
    return _WS.sub("", _norm(text))


@dataclass
class Segment:
    text: str
    sources: list[int] = field(default_factory=list)       # 1-based source numbers
    cited: list[dict[str, Any]] = field(default_factory=list)
    status: Status = "cited"
    loaded: list[dict[str, Any]] = field(default_factory=list)  # judgemental words outside quotes (neutral.py)
    misquotes: list[dict[str, Any]] = field(default_factory=list)  # quotations not found in their sources

    def to_dict(self) -> dict[str, Any]:
        return {"text": self.text, "sources": self.sources, "cited": self.cited, "status": self.status,
                "loaded": self.loaded, "misquotes": self.misquotes}


@dataclass
class Verification:
    segments: list[Segment]
    no_records: bool
    citations_total: int
    citations_invalid: int
    unsupported_chars: int
    cited_chars: int
    quotes_total: int = 0
    quotes_unverified: int = 0
    rules: int = RULES_VERSION  # the version of the checking rules that wrote this report

    @property
    def grounded_ratio(self) -> float:
        total = self.cited_chars + self.unsupported_chars
        return 1.0 if total == 0 else self.cited_chars / total

    def markdown(self) -> str:
        """Answer text with [Source n] markers after each cited span."""
        out = []
        for s in self.segments:
            out.append(s.text)
            if s.sources:
                out.append(" " + "".join(f"[Source {n}]" for n in s.sources))
        return "".join(out)

    def to_dict(self) -> Answer:
        """The report as every site sends and saves it: today's keys, exactly, and ``rules``."""
        return {
            "segments": [s.to_dict() for s in self.segments],
            "markdown": self.markdown(),
            "no_records": self.no_records,
            "citations_total": self.citations_total,
            "citations_invalid": self.citations_invalid,
            "grounded_ratio": round(self.grounded_ratio, 3),
            "unsupported_segments": sum(1 for s in self.segments if s.status == "unsupported"),
            "loaded_words": sum(len(s.loaded) for s in self.segments),
            "quotes_total": self.quotes_total,
            "quotes_unverified": self.quotes_unverified,
            "rules": self.rules,
        }


# the date of the contribution just cited, after its citation: "[Source 2] (16 September 2025).",
# "on 12 November 2025.", "(written answer, 12 October 2026)."
_DATE_ONLY = re.compile(r"^\W*(?:on\s+)?\(?\s*(?:(?:written|oral)\s+(?:answer|question|statement)s?,?\s*)?"
                        r"(?:\d{1,2}\s+)?(?:[A-Z][a-z]+\s+)?\d{4}\s*\)?\W*$")

# version 4: the venue and date of the contribution just cited, straight after its citation and closing its sentence:
# "[Source 1] in the House of Commons on 14 October 2025.", "at Prime Minister's Questions on 3 March 2024.",
# "(Westminster Hall, 3 March 2024)." A venue is a name (capitalised words, joined by "of", "the", "and" or "for",
# and one of a few words for a sitting after it, such as "debate"), never a description, and the date is required.
# A month is no venue (a bare date is ``_DATE_ONLY``'s). It says no more than where and when the cited words were
# said; anything after the date makes the line a claim.
_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_VENUE = (rf"(?:the\s+|a\s+)?(?!(?:{_MONTHS})\b)[A-Z][\w\u2019'-]*"
          r"(?:\s+(?:of|the|and|for|[A-Z][\w\u2019'-]*)){0,7}"
          r"(?:\s+(?:debate|committee|sitting|meeting|session|hearing))?")
_WHEN = r"(?:\d{1,2}(?:st|nd|rd|th)?\s+)?(?:[A-Z][a-z]+\s+)?\d{4}"
_VENUE_DATE = re.compile(rf"^\s*,?\s*(?:(?:in|at|during)\s+{_VENUE}|\(\s*{_VENUE})\s*,?\s+(?:(?:on|in)\s+)?{_WHEN}"
                         r"\s*\)?\s*[.;]?\s*$")


def _is_connective(text: str, short: bool = True, *, no_records: str = "") -> bool:
    """A date, a heading, a line ending in a colon or, with ``short``, a join or short transition ("By contrast,",
    " and ", "In the Lords", "in September."). A short sentence of its own ("The minister took bribes.") says
    something, and is no join (``_says_something``); ``no_records`` is the site's words for an answer with none.
    ``text`` is read with any honorific's full stop masked, so that "Mr. Smith" ends no sentence."""
    t = text.strip()
    if not t or _DATE_ONLY.match(t):
        return True
    if t.startswith("#") or t.endswith(":"):
        return True
    # bullet markers, joins between cited spans, short transitions
    stripped = re.sub(r"^[\s\-*•\d.)]+", "", t)
    if not (short and len(stripped) <= _CONNECTIVE_MAX and not re.search(r"\d{4}|£|%", stripped)):
        return False
    return _says_nothing(t) or not _says_something(stripped, no_records)


def _says_nothing(text: str) -> bool:
    """Whether a line holds no words of its own: once a label ("Notes:"), an opener about the records ("Based on
    the evidence,"), bullet markers, list numbers and stray full stops are set aside, nothing is left but a date or
    a heading, or a heading after a lead-in of a word or three ("- ## Councils controlled by Labour", ".\n", "1. ",
    "Notes: (26 February 2025)."). Such a line is no claim, however it begins or ends."""
    t = _NOTE_LABEL.sub("", text.strip(), count=1)
    opener = _PREAMBLE.match(t)
    if opener:
        t = t[opener.start(3):]
    t = re.sub(r"^[\s\-*•\d.)]+", "", t).strip()
    if not re.search(r"[^\W_]", t) or _DATE_ONLY.match(t):
        return True
    heading = re.search(r"(?:^|\s)#{1,6}\s", t)
    if heading is None:
        return False
    before = t[:heading.start()].strip()
    return not before or (len(before.split()) < _TRANSITION_WORDS and not _SENTENCE_END.search(before)
                           and not _CLOSED.search(before))


def _says_something(line: str, no_records: str) -> bool:
    """Whether a short uncited line is a sentence of its own, and so a claim: it begins a sentence (a capital
    letter or a figure first) or holds the end of one before its last words, and either closes as a sentence does
    ("The minister took bribes.") or runs to a few words without doing so ("Labour voted against the bill").

    A line that ends in a comma, a semicolon or a dash leads on to something, and is a join. So is a line that
    carries a cited sentence on to its close ("in September.", "and that it was late."), and a transition or a
    label of a word or three ("By contrast", "In the Lords"), as they always were. So are the site's own words for
    an answer with no records, and a short note on what the records do not hold ("The sources provided contain no
    relevant records.")."""
    if _LEADS_ON.search(line):
        return False
    first = re.search(r"[^\W_]", line)
    begins = first is not None and (first.group(0).isupper() or first.group(0).isdigit())
    if not begins and not _SENTENCE_END.search(line):
        return False
    if not _CLOSED.search(line) and len(line.split()) < _TRANSITION_WORDS:
        return False
    if line == no_records.strip():
        return False
    return not (_ABOUT_THE_RECORDS.search(line) and _ABSENCE.search(line))


def _is_note(pattern: re.Pattern[str], body: str) -> bool:
    """Whether a line is a note about the evidence itself (``pattern`` is the site's form of the rule) and not a
    claim: it names no one as saying something, and a looser sign of a note (``_LOOSE_NOTE``) counts only in a line
    about the records."""
    if _SOMEONE_SAID.search(body):
        return False
    if _NOTE_LABEL.match(body) and _says_nothing(body):  # a label with nothing after it but a date or a heading
        return True
    signs = [m.group(0) for m in pattern.finditer(body)]
    return bool(signs) and (any(not _LOOSE_NOTE.fullmatch(sign.strip()) for sign in signs)
                            or bool(_ABOUT_THE_RECORDS.search(body)))


_LABEL = re.compile(r"^\s*(#+ .*|\*\*[^*]+\*\*:?)\s*$")
# a note about the evidence that reports what someone said ("Smith said", "he argued") is a claim, not a note;
# "what was said" or "nothing said by Benn" is not
_SOMEONE_SAID = re.compile(r"\b(?:[A-Z][\w'-]+|[Hh]e|[Ss]he|[Tt]hey)\s+(?:also\s+)?"
                           r"(?:said|argued|claimed|stated|told|described|called)\b")
_SENTENCE_END = re.compile(r"[.!?][\"')\]]*\s+\S")
_CLOSED = re.compile(r"[.!?][\"')\]]*$")  # the text ends where a sentence does
_LEADS_ON = re.compile(r"[,;:(\u2013\u2014-]$")  # the text leads on to what follows it
_TRANSITION_WORDS = 4  # a line of fewer words that does not close as a sentence is a transition or a label
_ATTRIBUTION_MAX = 220

# "Across the records retrieved, ..." and the like: an opener about the records rather than the substance
_PREAMBLE = re.compile(
    r"(^|\n|[.!?] )([-*•]\s+)?(?:across|in|from|based on|on the basis of|according to|within)\s+"
    r"(?:all\s+)?(?:the\s+|these\s+)?(?:retrieved\s+|supplied\s+)?(?:records?|evidence|search results|results|"
    r"sources|contributions)(?:\s+(?:retrieved|supplied|provided|shown|available|here|above))?\s*[,:]\s*"
    r"([a-z]?)", re.I)

# Quotations
# Words the briefing puts in quotation marks must appear, word for word, in the record it attributes them to.
# A citation proves its own cited passage exists; this also checks the quotation written around it.

_QUOTE = re.compile(r'["\u201c]([^"\u201c\u201d\n]{6,}?)["\u201d]|\u2018([^\u2018\u2019\n]{6,}?)\u2019(?![a-z])')
# gaps a quotation may contain: an ellipsis, or an editorial insertion in square brackets ("welcome[d]")
_ELLIPSIS = re.compile(r"\s*(?:\.\.\.|\u2026|\[[^\]]{0,40}\])\s*")
_WORDS = re.compile(r"[^a-z0-9]+")
_REPEATED = re.compile(r"\b(\w+)(?: \1\b)+")


def _words(text: str) -> str:
    """Lower-case words only: punctuation, quote marks and spacing are not what a quotation is checked on, nor a
    word printed twice in a row in the record ("the positioning of of that company")."""
    words = _WORDS.sub(" ", text.lower().replace("\u2019", "'").replace("'", "")).strip()
    return " " + _REPEATED.sub(r"\1", words) + " "


def _found(quote: str, haystack: str) -> bool:
    parts = [p for p in _ELLIPSIS.split(quote) if len(_words(p).split()) >= 2]
    # the last word may run on in the record ("Gentleman" quoted from "Gentleman's")
    return all(_words(p).rstrip() in haystack for p in parts) if parts else True


# Citations on a block with no words of their own (version 4 of the rules)

_HAS_WORDS = re.compile(r"[^\W_]")
_LIST_MARK = re.compile(r"[ \t]*(?:[-*\u2022]|\d{1,3}[.)])?[ \t]*")


def _no_words(text: str) -> bool:
    return not _HAS_WORDS.search(text)


def _last_sentence(masked: str) -> int | None:
    """Where the last sentence of an uncited passage begins (after any bullet or list number), read on ``masked``
    (the text with honorifics' and initials' full stops masked); None when its last line is no sentence (a heading,
    a bold label, nothing but marks)."""
    core = masked.rstrip()
    line_start = core.rfind("\n") + 1
    line = core[line_start:]
    if _no_words(line) or line.lstrip().startswith("#") or _LABEL.match(line):
        return None
    ends = list(_SENTENCE_END.finditer(line))
    start = line_start + (ends[-1].end() - 1 if ends else 0)
    mark = _LIST_MARK.match(masked, start)
    return mark.end() if mark else start


def _split_marks(marks: Sequence[Mapping[str, Any]], cut: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Marks with ``start`` and ``end`` offsets, shared between the text before ``cut`` and the text from it: each
    goes with the piece it starts in, at that piece's offsets."""
    before: list[dict[str, Any]] = []
    after: list[dict[str, Any]] = []
    for m in marks:
        a, b = m.get("start"), m.get("end")
        if not isinstance(a, int) or not isinstance(b, int):
            before.append(dict(m))
        elif a < cut:
            before.append({**m, "end": min(b, cut)})
        else:
            after.append({**m, "start": a - cut, "end": b - cut})
    return before, after


# the mark on the part of a passage before its last sentence, once that sentence has taken the citations after it:
# it ends where a sentence does, so it leads in to nothing
_ENDED = "_ends_a_sentence"


def _with_close(said: str, after: str) -> tuple[str, str]:
    """A sentence that takes the citations after it, and what follows it up to the next passage: anything but
    spacing on the same line ("." sent with the citations) is part of the sentence, so the citations' marker goes
    where the model put it; the spacing and any later line follow it on their own."""
    close = after.rstrip()
    if not close or "\n" in close:
        return said, after
    return said + close, after[len(close):]


def _hang_citations(blocks: Sequence[Mapping[str, Any]], mask: Callable[[str], str]) -> list[Mapping[str, Any]]:
    """The model's blocks with the citations of each block that has no words of its own ("", " ", ".") moved onto
    the last sentence of the uncited passage just before it: that sentence becomes a cited block of its own, and
    what came before it in the passage stays uncited, judged as before. Several such blocks in a row give their
    citations together. Nothing changes after a cited block, or when the passage's last line is no sentence."""
    out: list[Mapping[str, Any]] = []
    i = 0
    while i < len(blocks):
        b = blocks[i]
        text = b.get("text") or ""
        k = i + 1
        while k < len(blocks) and blocks[k].get("citations") and _no_words(blocks[k].get("text") or ""):
            k += 1
        start = None if b.get("citations") or k == i + 1 else _last_sentence(mask(text))
        if start is None:
            out.append(b)
            i += 1
            continue
        core = len(text.rstrip())
        said, tail = _with_close(text[start:core], text[core:] + "".join(blocks[j].get("text") or ""
                                                                         for j in range(i + 1, k)))
        if text[:start]:
            out.append({"text": text[:start], _ENDED: True})
        out.append({"text": said, "citations": [c for j in range(i + 1, k) for c in blocks[j]["citations"]]})
        if tail:
            out.append({"text": tail})
        i = k
    return out


def _hang_saved(segments: Sequence[Mapping[str, Any]], mask: Callable[[str], str]) -> list[dict[str, Any]] | None:
    """``_hang_citations`` for a saved briefing, whose segments are all that is kept: a cited passage with no words
    of its own, straight after a passage marked as having no source, gives its sources to that passage's last
    sentence. The rest of the flagged passage stays flagged (only once there are words in it). The text and its
    marks are kept, at the pieces' own offsets. None when nothing changes."""
    out: list[dict[str, Any]] = []
    changed = False
    i = 0
    while i < len(segments):
        seg = segments[i]
        text = str(seg.get("text") or "")
        k = i + 1
        while k < len(segments) and segments[k].get("status") == "cited" and segments[k].get("sources") and \
                _no_words(str(segments[k].get("text") or "")):
            k += 1
        start = None if seg.get("status") != "unsupported" or k == i + 1 else _last_sentence(mask(text))
        if start is None:
            out.append(dict(seg))
            i += 1
            continue
        changed = True
        core = len(text.rstrip())
        run = segments[i + 1:k]
        said, rest = _with_close(text[start:core], text[core:] + "".join(str(r.get("text") or "") for r in run))
        end = core
        loaded_head, loaded_rest = _split_marks(seg.get("loaded") or [], start)
        quotes_head, quotes_rest = _split_marks(seg.get("misquotes") or [], start)
        if text[:start]:
            out.append({**seg, "text": text[:start], "loaded": loaded_head, "misquotes": quotes_head,
                        "status": "unsupported" if not _no_words(text[:start]) else "connective"})
        sources: list[int] = []
        for r in run:
            sources.extend(n for n in r.get("sources") or [] if n not in sources)
        loaded_said, loaded_tail = _split_marks(loaded_rest, end - start)
        quotes_said, quotes_tail = _split_marks(quotes_rest, end - start)
        out.append({**seg, "text": said, "sources": sources,
                    "cited": [c for r in run for c in r.get("cited") or []], "status": "cited",
                    "loaded": loaded_said, "misquotes": quotes_said})
        if rest:
            out.append({"text": rest, "sources": [], "cited": [], "status": "connective", "loaded": loaded_tail,
                        "misquotes": quotes_tail})
        i = k
    return out if changed else None


def _recount(segs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The counts of a saved briefing whose passages were judged again."""
    cited = sum(len(x["text"]) for x in segs if x.get("status") == "cited")
    unsupported = sum(len(x["text"]) for x in segs if x.get("status") in ("unsupported", "invalid"))
    return {"unsupported_segments": sum(1 for x in segs if x.get("status") == "unsupported"),
            "grounded_ratio": round(1.0 if not cited + unsupported else cited / (cited + unsupported), 3)}


# a briefing shown with curly quotes is judged again on the text as the checks first read it
_STRAIGHT = str.maketrans("“”‘’", "\"\"''")


@final
class Verifier:
    """The checks on a cited briefing, with what is a site's own passed in. Not for subclassing.

    ``no_records``: the words a "no records" answer opens with (the site's instructions tell the model to use them).
    ``honorifics``: the abbreviations whose full stop ends no sentence, as written, capital letter and all.
    ``evidence_notes``: what makes a sentence a note about the evidence rather than a claim; ``EVIDENCE_NOTES_WIDE``
    or ``EVIDENCE_NOTES_STRICT`` is what each site has today.
    """

    # stamped on every report as ``rules``; ``recheck`` leaves alone an answer that carries it
    rules_version: int = RULES_VERSION

    def __init__(self, *, no_records: str, evidence_notes: re.Pattern[str],
                 honorifics: Sequence[str] = COMMON_HONORIFICS) -> None:
        if not no_records.strip():
            # with no words to look for, every briefing would open with them: each would be "no records"
            raise ValueError("no_records must be the words a \"no records\" answer opens with")
        if not isinstance(evidence_notes, re.Pattern):
            raise TypeError("evidence_notes must be a compiled pattern: EVIDENCE_NOTES_WIDE or EVIDENCE_NOTES_STRICT")
        named = [h for h in honorifics if h.strip()]
        self._no_records = no_records
        self._evidence_note = evidence_notes
        # with no honorifics the pattern must match nothing: an empty alternative would match the full stop after
        # any word, and so hide where sentences end
        self._honorific_dot = re.compile(r"\b(" + "|".join(re.escape(h) for h in named) + r")\." if named else r"(?!)")
        self._titles = frozenset((*_TITLES, *named))

    # A new briefing

    def verify(self, blocks: Sequence[Mapping[str, Any]], sources: Sequence[SourceText]) -> Verification:
        """``blocks``: text blocks as returned by the model (``text`` and optional ``citations``)."""
        by_index = {s.n - 1: s for s in sources}
        segments: list[Segment] = []
        total = invalid = 0
        blocks = _hang_citations(blocks, self._mask)  # version 4: citations sent on an empty block after a sentence
        for i, b in enumerate(blocks):
            text = b.get("text") or ""
            cites = b.get("citations") or []
            if not cites and b.get(_ENDED):
                # what came before a sentence that took the citations after it: it ends where a sentence does
                segments.extend(self._classify_uncited(text, False))
                continue
            if not cites:
                after_cited = bool(segments) and segments[-1].status == "cited"
                # a lead-in can come in pieces ("..., as when France's Mr. " + "Delattre said " + the quotation):
                # short uncited pieces in between do not stop it leading in to the citation after them
                j = i + 1
                while j < len(blocks) and not blocks[j].get("citations") and \
                        self._is_lead_in_piece(blocks[j].get("text") or ""):
                    j += 1
                next_is_cited = j < len(blocks) and bool(blocks[j].get("citations"))
                segments.extend(self._classify_uncited(text, next_is_cited, after_cited=after_cited))
                continue
            nums: list[int] = []
            kept: list[dict[str, Any]] = []
            for c in cites:
                total += 1
                idx = c.get("search_result_index", c.get("document_index"))
                src = by_index.get(idx)
                cited_text = c.get("cited_text") or ""
                if src is None or _compact(cited_text) not in _compact("\n\n".join(src.blocks)):
                    invalid += 1
                    continue
                if src.n not in nums:
                    nums.append(src.n)
                kept.append({"source": src.n, "cited_text": cited_text})
            segments.append(Segment(text, nums, kept, "cited" if nums else "invalid"))
        full = "".join(s.text for s in segments).strip()
        unsupported = sum(len(s.text) for s in segments if s.status in ("unsupported", "invalid"))
        cited = sum(len(s.text) for s in segments if s.status == "cited")
        return Verification(segments, full.startswith(self._no_records), total, invalid, unsupported, cited,
                            rules=self.rules_version)

    def drop_preambles(self, segments: list[Segment]) -> int:
        """Remove openers that talk about the records instead of the substance ("Across the records retrieved, most
        ..." becomes "Most ..."); returns how many were removed."""
        removed = 0
        for seg in segments:
            new, n = _PREAMBLE.subn(lambda m: m.group(1) + (m.group(2) or "") + m.group(3).upper(), seg.text)
            if n:
                seg.text, removed = new, removed + n
        return removed

    def check_quotes(self, report: Verification, sources: Sequence[TitledSource]) -> int:
        """Mark quotations that cannot be found in the sources cited for them; returns how many were not found."""
        if report.no_records:
            # version 4: a "no records" answer quotes nothing from the record; what it echoes from the question (a
            # made-up title) is no misquotation
            report.quotes_total = report.quotes_unverified = 0
            return 0
        # the speech and its title line (debate headings are quoted too)
        texts = {s.n: _words("\n\n".join([s.title, str(s.meta.get("heading") or ""), *s.blocks])) for s in sources}
        everything = " ".join(texts.values())
        starts, pos = [], 0
        for seg in report.segments:
            starts.append(pos)
            pos += len(seg.text)
        full = "".join(seg.text for seg in report.segments)
        total = bad = 0
        for m in _QUOTE.finditer(full):
            quote = m.group(1) or m.group(2)
            if len(_words(quote).split()) < 3:  # a word or two in quotes is a term, not a quotation
                continue
            total += 1
            a, b = m.span()
            # the sources cited for the quotation: segments it overlaps, or the citation straight after it
            cited: set[int] = set()
            for i, seg in enumerate(report.segments):
                s0, s1 = starts[i], starts[i] + len(seg.text)
                if s0 < b and a < s1 or (s0 >= b and s0 - b <= 3 and seg.sources):
                    cited.update(seg.sources)
            haystack = " ".join(texts[n] for n in cited if n in texts) or everything
            if _found(quote, haystack):
                continue
            bad += 1
            for i, seg in enumerate(report.segments):
                s0, s1 = starts[i], starts[i] + len(seg.text)
                if s0 < b and a < s1:
                    seg.misquotes.append({"start": max(a, s0) - s0, "end": min(b, s1) - s0, "text": quote})
        report.quotes_total, report.quotes_unverified = total, bad
        return bad

    # A saved briefing, shown again

    def recheck(self, answer: Answer | None, *, curled: bool = False) -> Answer | None:
        """A saved briefing's points to check, judged again by the current rules: a passage since recognised as a
        date, a label, a lead-in or a note about the evidence is no longer one. Being short is never reason enough:
        a flagged sentence may be a claim that verify() split off a lead-in. Nor is standing before a lead-in: a
        passage is judged here without the block it was written in, so a whole line, or a sentence that closed, is
        not taken for the opening of the quotation after it. Nothing is ever newly flagged.

        Only a briefing written under older rules is judged: one stamped with the current ``rules_version`` (or a
        later one) comes back as it is, the same object. One with no stamp was written before the package.

        ``curled``: for a site that shows its briefings with curly quotes (``typography``). The text is read with
        straight quotes, as the checks first read it: a briefing saved since quotes were curled would otherwise not
        show a sentence ending in a closing quote (He said “no.” Smith said …) and could lose a point to check.
        Only the statuses come back; the saved text is kept.

        Version 4 also splits one kind of passage: sources sent on an empty passage after a flagged one go to the
        flagged passage's last sentence, which becomes a cited passage of its own (``_recheck_version_4``). The text
        read in order is the same, and so are its marks.
        """
        if not answer:
            return answer
        stamp = answer.get("rules")
        if isinstance(stamp, int) and not isinstance(stamp, bool) and stamp >= self.rules_version:
            return answer
        answer = self._recheck_version_4(answer, curled)
        if not curled:
            return self._recheck_flags(answer)
        segs = answer.get("segments")
        if not segs:
            return answer
        straight = cast(Answer, {**answer, "segments": [{**s, "text": s["text"].translate(_STRAIGHT)}
                                                         if isinstance(s.get("text"), str) else s for s in segs]})
        out = self._recheck_flags(straight)
        if out is straight:
            return answer
        return cast(Answer, {**out, "segments": [{**o, "text": s["text"]} if "text" in s else o
                                                 for o, s in zip(out["segments"], segs, strict=True)]})

    def _recheck_version_4(self, answer: Answer, curled: bool) -> Answer:
        """What version 4 clears in a saved briefing, the one change that splits a passage: the sources of a cited
        passage with no words, after a flagged one, go to the flagged passage's last sentence (``_hang_saved``); and
        a "no records" answer has no quotation marked as not found. Nothing is newly flagged."""
        found = answer.get("segments")
        if not found:
            return answer
        segs: list[dict[str, Any]] = found
        out = answer
        if answer.get("no_records") and (answer.get("quotes_total") or any(s.get("misquotes") for s in segs)):
            segs = [{**s, "misquotes": []} if s.get("misquotes") else s for s in segs]
            out = cast(Answer, {**answer, "segments": segs, "quotes_total": 0, "quotes_unverified": 0})

        def mask(text: str) -> str:
            return self._mask(text.translate(_STRAIGHT) if curled else text)

        hung = _hang_saved(segs, mask)
        if hung is None:
            return out
        return cast(Answer, {**out, "segments": hung, **_recount(hung)})

    def _recheck_flags(self, answer: Answer) -> Answer:
        """The sites' ``recheck_flags``, whatever rules the answer was written under."""
        found = answer.get("segments")
        if not found:
            return answer
        segs: list[dict[str, Any]] = found

        def cleared(i: int) -> bool:
            # as in verify(): short uncited pieces of a lead-in do not stop it leading in to the citation after them
            j = i + 1
            while j < len(segs) and segs[j].get("status") != "cited" and \
                    self._is_lead_in_piece(segs[j].get("text") or ""):
                j += 1
            nxt = j < len(segs) and segs[j].get("status") == "cited"
            # flagged=True: verify() marks a whole sentence split off a lead-in as a claim however short it is, and
            # that is not known here, so a point to check is never cleared only for being short
            after = i > 0 and segs[i - 1].get("status") == "cited"
            return all(x.status == "connective"
                       for x in self._classify_uncited(segs[i]["text"], nxt, flagged=True, after_cited=after))

        fixed = {i for i, x in enumerate(segs) if x.get("status") == "unsupported" and cleared(i)}
        if not fixed:
            return answer
        segs = [{**x, "status": "connective"} if i in fixed else x for i, x in enumerate(segs)]
        return cast(Answer, {**answer, "segments": segs, **_recount(segs)})

    # What is uncited

    def _mask(self, text: str) -> str:
        """``text`` as the checks read it: with the full stop of an honorific ("Mr. Delattre") and of a person's
        initials ("Councillor P. Maginnis") written as a one-dot leader, which ends no sentence. The same length, so
        positions carry over; the text kept is always the original."""
        return _mask_initials(self._honorific_dot.sub(lambda m: m.group(1) + "\u2024", text), self._titles)

    def _is_lead_in_piece(self, text: str) -> bool:
        """A short piece of a lead-in ("Delattre said "): no sentence ends in it."""
        t = self._mask(text).strip()
        return bool(t) and len(t) <= 80 and "\n" not in t and not re.search(r"[.!?][\"')\]]*$", t) and \
            not _SENTENCE_END.search(t)

    def _classify_uncited(self, text: str, next_is_cited: bool, flagged: bool = False, *,
                          after_cited: bool = False) -> list[Segment]:
        """Split an uncited block into lines and label each one.

        * headings, bold group labels, bullets and joins are ``connective``;
        * the lead-in to a cited quotation ("- Keir Mather (Selby), 10 August 2026, said ") is ``connective``
          when the very next span is cited and the lead-in states nothing on its own;
        * notes about the evidence itself ("No division records were supplied") are ``connective``;
        * with ``after_cited`` (the passage comes straight after a cited one), a first line that is only the venue
          and date of the words just cited, closing their sentence (" in the House of Commons on 14 October 2025."),
          is ``connective`` (version 4): it is never a sentence of its own, so the rules for claims do not apply;
        * anything else (a claim with no citation) is ``unsupported``.

        ``flagged`` is for judging again a passage already marked as a point to check (``recheck``): there, being
        short does not make it a join, and a line that ended or a sentence that closed is no lead-in.
        """
        # an honorific's full stop ("Mr. Delattre") ends no sentence: the checks read a copy with it masked (the
        # same length, so positions carry over), and the text kept is the original
        masked = self._mask(text)
        lines = text.splitlines(keepends=True)
        mlines = masked.splitlines(keepends=True)
        claims: set[int] = set()  # whole sentences split off a lead-in: never a mere transition, however short
        if next_is_cited and lines:
            # "Some answers said the data was not held. Stephen Kinnock said on 24 March that " + quotation: the
            # last sentence leads in to the citation that follows; only the sentence before it is a claim
            ends = list(_SENTENCE_END.finditer(mlines[-1]))
            if ends:
                cut = ends[-1].end() - 1
                tail = mlines[-1][cut:]
                if len(tail.strip()) <= _ATTRIBUTION_MAX and not tail.rstrip().endswith("."):
                    lines[-1:] = [lines[-1][:cut], lines[-1][cut:]]
                    mlines[-1:] = [mlines[-1][:cut], tail]
                    if re.search(r"\w", lines[-2]):  # a bare full stop closing the citation before is no claim
                        claims.add(len(lines) - 2)
        out: list[Segment] = []
        for i, line in enumerate(lines):
            last = i == len(lines) - 1
            body = re.sub(r"^[\s\-*•\d.)]+", "", mlines[i]).strip()
            lead_in = (last and next_is_cited and len(body) <= _ATTRIBUTION_MAX
                       and not _SENTENCE_END.search(body.rstrip()) and not body.endswith("."))
            if flagged and (line.endswith("\n") or _CLOSED.search(body)):
                # judged again on its own, a flagged passage is the last line of nothing: a line that ended, or a
                # sentence that closed ("... in real terms?"), led in to no quotation when verify() read it
                lead_in = False
            # judged again, a passage that does not end its line may be a sentence verify() split off a lead-in,
            # which it counts as a claim whatever it looks like (a date, a heading, something short)
            claim = i in claims or (flagged and not line.endswith("\n"))
            status: Status
            # the venue and date of the words just cited is never a sentence of its own, so not a claim (version 4)
            venue = i == 0 and after_cited and bool(_VENUE_DATE.match(mlines[0]))
            if (venue or (_is_connective(mlines[i], short=not flagged, no_records=self._no_records) and not claim)
                    or _LABEL.match(line) or lead_in
                    or _is_note(self._evidence_note, body)):
                status = "connective"
            else:
                status = "unsupported"
            if out and out[-1].status == status:
                out[-1].text += line
            else:
                out.append(Segment(line, status=status))
        return out or [Segment(text, status="connective")]

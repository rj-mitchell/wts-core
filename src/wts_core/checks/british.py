"""British spelling for model-written text: a deterministic safety net behind the prompt rule.

Only the model's own words are changed. Text inside quotation marks is quoted from the record and is never
touched, even when a quotation runs across several answer segments: in double marks, straight or curly, and in
single curly marks (‘…’), as the quotation check reads them; an apostrophe (’ before a letter) closes nothing. A
word the record itself uses in a cited passage (its ``cited_text``) is the record's spelling and is kept there too,
so a quotation whose marks are missing or unmatched is not respelled (0.4.2: Where Countries Stand printed the Holy
See's "modernization" as "modernisation"). The word list is deliberately
conservative: only spellings that are unambiguous in British English are converted (``practice``/``practise``,
``license``/``licence``, ``meter``/``metre``, ``draft``, ``judgment`` and similar are left alone). Capitalised
words in mid-sentence are treated as proper names (World Health Organization, Australian Labor Party) and kept.

The same code in all three sites; there is nothing of a site's own to pass in.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wts_core.checks.verify import Segment

__all__ = ["britishise_segments", "outside_quotes", "to_british"]

# -ize words that must not become -ise: words built on size, seize or prize, and a few others. An explicit
# list, because endings mislead ("emphasized" ends in "sized").
_IZE_KEEP = {
    f"{stem}{ending}"
    for stem in ("size", "oversize", "outsize", "downsize", "resize", "upsize", "supersize", "capsize")
    for ending in ("", "s", "d")
} | {"sizing", "downsizing", "resizing", "capsizing", "seize", "seizes", "seized", "seizing", "seizure", "prize",
     "prizes", "prized", "prizing", "maize", "baize",
     # names that end in -ize, kept even where they open a sentence and so are not read as names
     "belize", "brize"}

_WORDS = {
    # -our
    "color": "colour", "colors": "colours", "colored": "coloured", "favor": "favour", "favors": "favours",
    "favored": "favoured", "favorable": "favourable", "favorably": "favourably", "favorite": "favourite",
    "honor": "honour", "honors": "honours", "honored": "honoured", "honorable": "honourable",
    "labor": "labour", "labors": "labours", "neighbor": "neighbour", "neighbors": "neighbours",
    "neighborhood": "neighbourhood", "neighborhoods": "neighbourhoods", "neighboring": "neighbouring",
    "behavior": "behaviour", "behaviors": "behaviours", "behavioral": "behavioural", "harbor": "harbour",
    "harbors": "harbours", "rumor": "rumour", "rumors": "rumours", "humor": "humour", "vigor": "vigour",
    "endeavor": "endeavour", "endeavors": "endeavours", "endeavored": "endeavoured",
    # -re, -ence
    "center": "centre", "centers": "centres", "centered": "centred", "theater": "theatre", "theaters": "theatres",
    "fiber": "fibre", "fibers": "fibres", "liter": "litre", "liters": "litres", "caliber": "calibre",
    "defense": "defence", "defenses": "defences", "offense": "offence", "offenses": "offences",
    "pretense": "pretence",
    # doubled l, single l
    "traveled": "travelled", "traveling": "travelling", "traveler": "traveller", "travelers": "travellers",
    "canceled": "cancelled", "canceling": "cancelling", "labeled": "labelled", "labeling": "labelling",
    "modeled": "modelled", "modeling": "modelling", "fueled": "fuelled", "fueling": "fuelling",
    "signaled": "signalled", "signaling": "signalling", "totaled": "totalled", "counseling": "counselling",
    "counselor": "counsellor", "fulfill": "fulfil", "fulfills": "fulfils", "fulfillment": "fulfilment",
    "enrollment": "enrolment", "installment": "instalment", "installments": "instalments",
    "skillful": "skilful", "willful": "wilful",
    # other
    "program": "programme", "programs": "programmes", "percent": "per cent", "toward": "towards",
    "aging": "ageing", "gray": "grey", "catalog": "catalogue", "dialog": "dialogue", "maneuver": "manoeuvre",
    "maneuvers": "manoeuvres", "pediatric": "paediatric", "orthopedic": "orthopaedic", "jewelry": "jewellery",
    "mold": "mould", "airplane": "aeroplane", "airplanes": "aeroplanes", "aluminum": "aluminium",
}

_WORD = re.compile(r"[A-Za-z]+")
_IZE = re.compile(r"^([a-z]{2,}?)(i|y)z(e|es|ed|ing|ation|ations|er|ers)$")


def _at_sentence_start(before: str) -> bool:
    """True when the text before a word ends a sentence, a line, a heading marker or a bullet."""
    stripped = before.rstrip(" \t*#-•>")
    return not stripped or stripped[-1] in ".!?:\n"


def _british(word: str) -> str | None:
    lower = word.lower()
    if lower in _WORDS:
        new = _WORDS[lower]
    elif lower not in _IZE_KEEP and (m := _IZE.match(lower)):
        new = f"{m.group(1)}{m.group(2)}s{m.group(3)}"
    else:
        return None
    if word.isupper() and len(word) > 1:
        return new.upper()
    return new[0].upper() + new[1:] if word[0].isupper() else new


def _convert_run(text: str, prefix: str, keep: frozenset[str] = frozenset()) -> str:
    """Convert words in a stretch of the model's own words. ``prefix`` is the text just before it; ``keep``, the
    words (lower case) that the record cited for this passage spells as they are."""
    out, last = [], 0
    for m in _WORD.finditer(text):
        word = m.group(0)
        new = _british(word)
        if new is None or word.lower() in keep:
            continue
        before = prefix + text[:m.start()]
        if word[0].isupper() and not word.isupper() and not _at_sentence_start(before[-80:]):
            continue  # a capitalised word mid-sentence is a name: leave it
        if word.lower() == "program" and before.lower().endswith("computer "):
            continue
        out.append(text[last:m.start()])
        out.append(new)
        last = m.end()
    out.append(text[last:])
    return "".join(out)


class _QuoteState:
    """Tracks whether the next character is inside a quotation, across consecutive pieces of text: ``inside`` names
    the mark that will close it ('"', "”" or "’"), or is empty."""

    def __init__(self) -> None:
        self.inside = ""
        self.seen = ""

    def convert(self, text: str, keep: frozenset[str] = frozenset()) -> str:
        out: list[str] = []
        run: list[str] = []

        def flush() -> None:
            if run:
                chunk = "".join(run)
                out.append(_convert_run(chunk, self.seen, keep))
                self.seen = (self.seen + chunk)[-80:]
                run.clear()

        for i, ch in enumerate(text):
            before = text[i - 1] if i else self.seen[-1:]
            after = text[i + 1:i + 2]
            if self.inside:
                out.append(ch)
                self.seen = (self.seen + ch)[-80:]
                if (self.inside in '"”' and ch in '"”') or (self.inside == "’" and ch == "’"
                                                            and not after[:1].isalpha()):
                    self.inside = ""
            elif ch in '"“' or (ch == "‘" and not before[:1].isalnum()):
                flush()
                out.append(ch)
                self.seen = (self.seen + ch)[-80:]
                self.inside = "’" if ch == "‘" else "”"
            else:
                run.append(ch)
        flush()
        return "".join(out)


def outside_quotes(segments: Sequence[Segment]) -> list[tuple[int, int, str]]:
    """(segment index, offset, text) for every stretch of the model's own words, outside quotation marks."""
    out: list[tuple[int, int, str]] = []
    inside = False
    for i, seg in enumerate(segments):
        start = None
        for j, ch in enumerate(seg.text):
            opening = ch == "“" or (ch == '"' and not inside)
            closing = ch == "”" or (ch == '"' and inside)
            if inside:
                if closing:
                    inside = False
                continue
            if opening:
                if start is not None:
                    out.append((i, start, seg.text[start:j]))
                    start = None
                inside = True
            elif start is None:
                start = j
        if start is not None:
            out.append((i, start, seg.text[start:]))
    return out


def to_british(text: str) -> str:
    """British spelling for one piece of model-written text (quotations untouched)."""
    return _QuoteState().convert(text) if text else text


def _record_words(segment: Segment) -> frozenset[str]:
    """The words, in lower case, of the record's passages cited for a segment."""
    return frozenset(w.lower() for c in segment.cited for w in _WORD.findall(str(c.get("cited_text") or "")))


def britishise_segments(segments: Sequence[Segment]) -> None:
    """Convert verified answer segments in place, carrying quotation state from one segment to the next. A word the
    record cited for a segment spells as it is, is kept in that segment."""
    state = _QuoteState()
    for s in segments:
        s.text = state.convert(s.text, _record_words(s))

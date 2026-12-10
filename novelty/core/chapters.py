"""Finds where each chapter starts in a book's text (used by Ask-the-Book's spoiler guard).

In Project Gutenberg books a chapter heading is a short paragraph on its own, like "CHAPTER IV",
"Chapter 12", "Letter 3" or "CHAPTER 1. Loomings.". A few books only write a number ("1" or "IV").
"""
import re

NAMED = re.compile(r"(chapter|letter|stave)\s+([ivxlc]+|\d+)\b.*", re.I)
NUMBER = re.compile(r"([ivxlc]+|\d{1,3})\.?", re.I)
PART = re.compile(r"(part|volume|book)\s+([ivxlc]+|\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b", re.I)


def find(text):
    """Returns [(position, name), ...] in reading order, e.g. [(3071, "Chapter 1"), (9416, "Chapter 2")]."""
    paragraphs = []
    for m in re.finditer(r"[^\n]+(?:\n[^\n]+)*", text):  # paragraphs are separated by blank lines
        para = " ".join(m.group().split())
        if para and len(para) < 160:  # headings are short
            paragraphs.append((m.start(), para))
    uses_words = sum(1 for _, p in paragraphs if NAMED.fullmatch(p)) >= 3

    found = {}
    part = ""  # e.g. "Volume II, ": chapter numbers start again in each part
    for pos, para in paragraphs:
        m = PART.match(para)
        if m and len(para) < 80:
            part = f"{m.group(1).title()} {number(m.group(2))}, "
            continue
        m = NAMED.fullmatch(para) if uses_words else NUMBER.fullmatch(para)
        if m:
            name = f"{m.group(1).title()} {number(m.group(2))}" if uses_words else f"Chapter {number(m.group(1))}"
            found[part + name] = pos  # the contents page lists each chapter first; the later one is the real one
    return sorted((pos, name) for name, pos in found.items())


def number(n):
    """"iv" -> "IV", "ONE" -> "One", "12" -> "12"."""
    return n.upper() if re.fullmatch(r"[ivxlc]+|\d+", n, re.I) else n.title()

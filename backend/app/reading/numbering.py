"""Reconhece numerações e decide se cabem na sequência do documento.

Uma linha quebrada pode começar com "1.1.3 deste anexo" ou "24 de fevereiro".
Por isso a forma não basta: o número precisa continuar a sequência.
"""

import re
from dataclasses import dataclass

# "11. 6 O candidato": espaço digitado por engano no meio do número.
_SPLIT_DECIMAL = re.compile(r"^(\d{1,2})\. (\d{1,2})\.?\s+(?=[A-ZÀ-Ú])")
_DECIMAL = re.compile(r"^(\d{1,3}(?:\.\d{1,3})*)\.?(?:\s*[-–—])?\s+(?=\S)")
_LETTER = re.compile(r"^([a-z](?:\.\d{1,2})*)\)\s*(?=\S)")
_NUMBER_PAREN = re.compile(r"^(\d{1,2})\)\s*(?=\S)")
_ROMAN = re.compile(r"^([IVXLC]+)\s*[-–—.)]\s*(?=\S)")
_PARAGRAPH = re.compile(r"^§\s*(\d{1,2})\s*[º°o]?\s*[-–—.]?\s*(?=\S)")
_ANNEX = re.compile(
    r"^(?:ANEXO|Anexo)\s+((?:[IVXLC]+|\d{1,2})(?:\.\d+)*|[A-Z]|ÚNICO|Único)(?![\w])\s*[-–—:.]?\s*(.*)$"
)
_REFERENCE_END = re.compile(
    r"(?:\b(?:sub)?ite(?:m|ns)|\bal[ií]neas?|\bart(?:igo|igos|s)?\.?|\bn[º°o]s?\.?|\banexos?|\bincisos?"
    r"|\bcap[ií]tulos?|\bse[çc](?:ão|ões)|\blei|\bdecreto|\b(?:e|ou|a|ao|de|do|da|dos|das|no|na)|,|§|R\$)$",
    re.I,
)
_REFERENCE_START = re.compile(r"^(?:dest[ea]s?|dess[ea]s?|d[aeo]s?|e|ou|a|ao|à|até|acima|abaixo|horas?|dias?)\b")


@dataclass(frozen=True)
class Numbering:
    kind: str  # decimal, letter, number, roman, section (§)
    value: tuple[int, ...]
    label: str
    rest: str


def roman_value(text: str) -> int | None:
    values = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
    total = 0
    for current, following in zip(text, [*text[1:], None]):
        value = values[current]
        total += -value if following and values[following] > value else value
    return total if 0 < total < 100 else None


def parse(text: str) -> Numbering | None:
    if m := _SPLIT_DECIMAL.match(text):
        label = f"{m[1]}.{m[2]}"
        return Numbering("decimal", (int(m[1]), int(m[2])), label, text[m.end():])
    if m := _DECIMAL.match(text):
        return Numbering("decimal", tuple(map(int, m[1].split("."))), m[1], text[m.end():])
    if m := _LETTER.match(text):
        head, *tail = m[1].split(".")
        return Numbering("letter", (ord(head) - 96, *map(int, tail)), m[1], text[m.end():])
    if m := _NUMBER_PAREN.match(text):
        return Numbering("number", (int(m[1]),), m[1], text[m.end():])
    if (m := _ROMAN.match(text)) and (value := roman_value(m[1])):
        return Numbering("roman", (value,), m[1], text[m.end():])
    if m := _PARAGRAPH.match(text):
        return Numbering("section", (int(m[1]),), f"§ {m[1]}", text[m.end():])
    return None


def parse_annex(text: str) -> str | None:
    m = _ANNEX.match(text)
    if not m:
        return None
    rest = m[2]
    # "Anexo I deste edital" é remissão, não título.
    if rest and (rest[0].islower() or rest[0] in ",;)"):
        return None
    if text.startswith("Anexo") and rest and not re.match(r"^\S+\s+\S+\s*[-–—:]", text):
        return None
    return m[1].upper()


def ends_in_reference(text: str) -> bool:
    """A frase parou em "conforme o subitem", "nº", "e": continua na linha seguinte."""
    return bool(_REFERENCE_END.search(text.rstrip()))


def looks_like_reference(previous: str, numbering: Numbering) -> bool:
    if ends_in_reference(previous):
        return True
    unfinished = not re.search(r"[.;:!?]$", previous.rstrip())
    return unfinished and bool(_REFERENCE_START.match(numbering.rest))


def follows(previous: tuple[int, ...] | None, value: tuple[int, ...], max_jump: int = 5) -> bool:
    """Diz se `value` pode vir depois de `previous`, tolerando números pulados."""
    if previous is None:
        return value[0] == 1 and all(v == 1 for v in value[1:])
    if value <= previous:
        return False
    common = 0
    while common < min(len(previous), len(value)) and previous[common] == value[common]:
        common += 1
    if common == len(previous):  # filho
        return len(value) - common <= 2 and all(v <= 2 for v in value[common:])
    if value[common] - previous[common] > max_jump:
        return False
    return len(value) - common <= 3 and all(v <= 2 for v in value[common + 1:])


def skipped(previous: tuple[int, ...] | None, value: tuple[int, ...]) -> list[str]:
    """Números que faltam entre um e outro, para avisar o usuário."""
    if previous is None:
        return []
    common = 0
    while common < min(len(previous), len(value)) and previous[common] == value[common]:
        common += 1
    before = previous[common] if common < len(previous) else 0
    missing = [(*value[:common], n) for n in range(before + 1, value[common])]
    for depth in range(common + 1, len(value)):
        missing.append(value[:depth])
        missing += [(*value[:depth], n) for n in range(1, value[depth])]
    return [".".join(map(str, m)) for m in missing]

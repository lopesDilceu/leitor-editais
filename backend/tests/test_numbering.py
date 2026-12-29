import pytest

from app.reading.numbering import follows, looks_like_reference, parse, parse_annex, skipped


@pytest.mark.parametrize(
    ("text", "kind", "label"),
    [
        ("1 DAS DISPOSIÇÕES", "decimal", "1"),
        ("1. DAS DISPOSIÇÕES", "decimal", "1"),
        ("1.1 O concurso", "decimal", "1.1"),
        ("5.2.1 As vagas", "decimal", "5.2.1"),
        ("5.2.1. As vagas", "decimal", "5.2.1"),
        ("11. 6 O candidato", "decimal", "11.6"),
        ("a) provas", "letter", "a"),
        ("b.1) laudo", "letter", "b.1"),
        ("I – Prova", "roman", "I"),
        ("IV - Títulos", "roman", "IV"),
        ("2) nome", "number", "2"),
        ("§ 1º Os recursos", "section", "§ 1"),
    ],
)
def test_recognizes_numbering(text, kind, label):
    numbering = parse(text)
    assert (numbering.kind, numbering.label) == (kind, label)


@pytest.mark.parametrize("text", ["O candidato", "9.650, de 27 de maio", "R$ 20,00", "(a) nada"])
def test_ignores_plain_text(text):
    assert parse(text) is None


@pytest.mark.parametrize(
    ("text", "label"),
    [
        ("ANEXO II", "II"),
        ("ANEXO I – CRONOGRAMA", "I"),
        ("Anexo III - Modelo", "III"),
        ("ANEXO III.2", "III.2"),
        ("ANEXO A", "A"),
        ("ANEXO ÚNICO", "ÚNICO"),
        ("Anexo I deste edital.", None),
        ("Anexo II, observado o prazo", None),
        ("ANEXOS DO EDITAL", None),
    ],
)
def test_tells_annex_from_reference(text, label):
    assert parse_annex(text) == label


@pytest.mark.parametrize(
    ("previous", "value", "expected"),
    [
        (None, (1,), True),
        ((1,), (1, 1), True),
        ((1, 9), (1, 10), True),
        ((1, 2, 3), (2,), True),
        ((5, 5), (5, 7), True),
        ((5, 1, 3), (5, 1, 3), False),
        ((5, 1, 3), (5, 1, 2), False),
        ((5, 1, 4), (6, 4, 9), False),
        ((17,), (24,), False),
        (None, (24,), False),
    ],
)
def test_sequence(previous, value, expected):
    assert follows(previous, value) is expected


def test_lists_skipped_numbers():
    assert skipped((5, 5), (5, 7)) == ["5.6"]
    assert skipped((5, 5), (5, 6)) == []
    assert skipped((5, 5), (6, 1)) == ["6"]


def test_recognizes_reference_split_across_lines():
    assert looks_like_reference("conforme o subitem", parse("5.1.2 deste edital"))
    assert looks_like_reference("nos termos previstos", parse("5.1.2 deste edital"))
    assert not looks_like_reference("fim da frase.", parse("5.1.2 O candidato"))

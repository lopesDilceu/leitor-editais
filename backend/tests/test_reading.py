import re
import subprocess
import sys

import pikepdf
import pypdfium2
import pytest

from app.reading.fidelity import compare
from app.reading.models import ReadingError
from app.reading.pipeline import read_pdf
from tests.pdfs import LONG, Edital


def find(reading, start):
    return next(b for b in reading.blocks if b.text.startswith(start))


def assert_complete(reading):
    assert reading.report.percent == 100
    assert not any(p.lost or p.extra for p in reading.report.pages)


def test_hierarchy_and_lettered_items(tmp_path):
    pdf = Edital()
    pdf.add_page()
    pdf.text_block("1 DAS PROVAS", bold=True)
    pdf.text_block("1.1 As provas serão:")
    pdf.text_block("a) objetiva;")
    pdf.text_block("b) discursiva.")
    pdf.text_block("b.1) a discursiva terá uma redação.")
    pdf.text_block("c) de títulos.")
    pdf.text_block("1.1.1 " + LONG * 3)
    pdf.text_block("2 DOS RECURSOS", bold=True)
    reading = read_pdf(pdf.save(tmp_path / "a.pdf"))

    assert_complete(reading)
    ids = {b.id: b for b in reading.blocks}
    parent = {b.number: ids[b.parent_id].number for b in reading.blocks if b.parent_id}
    assert parent == {"1.1": "1", "a": "1.1", "b": "1.1", "b.1": "b", "c": "1.1", "1.1.1": "1.1"}
    assert [b.number for b in reading.blocks if b.type == "title"] == ["1", "2"]
    assert find(reading, "1.1.1").text == ("1.1.1 " + LONG * 3).strip()


def test_reference_at_line_start_is_not_an_item(tmp_path):
    pdf = Edital()
    pdf.add_page()
    pdf.text_block("1 DAS REGRAS", bold=True)
    pdf.text_block("1.1 Primeira regra.")
    pdf.text_block("1.2 O recurso seguirá, nos prazos previstos, o disposto no subitem\n"
                   "1.3 deste edital e no\nAnexo I deste edital.")
    pdf.text_block("1.3 Terceira regra.")
    reading = read_pdf(pdf.save(tmp_path / "a.pdf"))
    assert [b.number for b in reading.blocks] == ["1", "1.1", "1.2", "1.3"]
    assert not reading.report.notices


def test_reports_skipped_number(tmp_path):
    pdf = Edital()
    pdf.add_page()
    for text in ("1 DAS REGRAS", "1.1 Uma.", "1.2 Duas.", "1.4 Quatro."):
        pdf.text_block(text)
    notices = read_pdf(pdf.save(tmp_path / "a.pdf")).report.notices
    assert [n.message for n in notices] == ["O item 1.3 não foi encontrado antes do 1.4."]


def test_title_glued_to_text_and_numbering_restart_in_annex(tmp_path):
    pdf = Edital()
    pdf.add_page()
    pdf.text_block("1 DAS REGRAS", bold=True)
    pdf.text_block("ANEXO I - CONTEÚDO", bold=True)
    pdf.text_block("PERFIL 1 - SUPERVISÃO", bold=True)
    pdf.text_block("1. Contabilidade.")
    pdf.text_block("2. " + LONG * 2 + "Fim do conteudo programatico do perfil de supervisao.", gap=0)
    pdf.text_block("PERFIL 2 - SEGURANÇA", bold=True, gap=0)
    pdf.text_block("1. Redes.")
    reading = read_pdf(pdf.save(tmp_path / "a.pdf"))
    assert_complete(reading)
    second = find(reading, "PERFIL 2")
    assert second.type == "title"
    assert find(reading, "1. Redes").parent_id == second.id
    assert find(reading, "1. Contabilidade").parent_id == find(reading, "PERFIL 1").id


def test_item_and_table_continue_on_next_page_despite_footer(tmp_path):
    pdf = Edital(header="CONCURSO PÚBLICO", footer="Página {page}")
    pdf.add_page()
    pdf.text_block("1 DAS REGRAS", bold=True)
    pdf.text_block("1.1 " + LONG * 60)
    pdf.set_y(pdf.h - 60 - 3 * 18 - 2)
    header, widths = ["Cargo", "Vagas"], [200, 80]
    pdf.grid([header, ["Analista", "10"], ["Auditor", "20"]], widths)
    pdf.add_page()
    pdf.grid([header, ["Tecnico", "30"]], widths)
    pdf.add_page()
    pdf.text_block("1.2 Fim.")
    reading = read_pdf(pdf.save(tmp_path / "a.pdf"))

    assert_complete(reading)
    item = find(reading, "1.1")
    assert item.page_end == item.page_start + 1
    assert item.text == ("1.1 " + LONG * 60).strip()
    assert "Página" not in item.text
    assert "".join(f.text + " " for f in item.fragments).strip() == item.text

    [table] = [b for b in reading.blocks if b.type == "table"]
    assert table.page_end == table.page_start + 1
    assert table.parent_id == item.id
    assert [c.text for c in table.table.cells] == [
        "Cargo", "Vagas", "Analista", "10", "Auditor", "20", "Tecnico", "30",
    ]
    # O cabeçalho repetido sai da tabela unida, mas continua no texto da página.
    assert table.fragments[1].text.startswith("Cargo | Vagas")

    noise = [b for b in reading.blocks if b.is_noise]
    assert len(noise) == 2 * len(reading.pages)
    assert {re.sub(r"\d+", "#", b.text) for b in noise} == {"CONCURSO PÚBLICO", "Página #"}


def test_merged_cells(tmp_path):
    pdf = Edital()
    pdf.add_page()
    pdf.rect(50, 100, 100, 40)
    pdf.text(55, 122, "Perfil 1")
    for i, city in enumerate(["Brasilia", "Recife"]):
        pdf.rect(150, 100 + 20 * i, 100, 20)
        pdf.text(155, 114 + 20 * i, city)
    pdf.rect(50, 140, 200, 20)
    pdf.text(55, 154, "Total 2")
    [block] = read_pdf(pdf.save(tmp_path / "a.pdf")).blocks
    spans = {c.text: (c.row, c.col, c.rowspan, c.colspan) for c in block.table.cells}
    assert spans == {
        "Perfil 1": (0, 0, 2, 1), "Brasilia": (0, 1, 1, 1),
        "Recife": (1, 1, 1, 1), "Total 2": (2, 0, 1, 2),
    }


@pytest.mark.parametrize("columns", [2, 3])
def test_reads_one_column_at_a_time(tmp_path, columns):
    pdf = Edital()
    pdf.add_page()
    pdf.text_block("EDITAL DE ABERTURA DO CONCURSO PÚBLICO PARA O CARGO DE ANALISTA", bold=True)
    pdf.set_auto_page_break(False)
    top, gap = pdf.get_y(), 20
    width = (pdf.epw - gap * (columns - 1)) / columns
    expected = []
    for column in range(columns):
        x = 50 + column * (width + gap)
        pdf.set_y(top + 3 * column)  # colunas raramente ficam alinhadas
        for n in range(1, 4):
            text = f"{column + 1}.{n} " + LONG * 2 if column or n > 1 else "1 INTRODUCAO " + LONG
            expected.append(text.strip())
            pdf.set_x(x)
            pdf.multi_cell(width, 14, text, align="L", new_x="LEFT", new_y="NEXT")
    reading = read_pdf(pdf.save(tmp_path / "a.pdf"))
    assert_complete(reading)
    text = " ".join(b.text for b in reading.blocks[1:])
    assert text == " ".join(expected)


def test_borderless_table_keeps_rows_together(tmp_path):
    pdf = Edital()
    pdf.add_page()
    for n in range(12):
        pdf.cell(300, 16, f"Cargo numero {n}")
        pdf.cell(100, 16, f"{n * 10} vagas", new_x="LMARGIN", new_y="NEXT")
    reading = read_pdf(pdf.save(tmp_path / "a.pdf"))
    assert_complete(reading)
    assert "Cargo numero 7 70 vagas" in " ".join(b.text for b in reading.blocks)


def scanned(source, path):
    """Transforma cada página em imagem, como um scanner faria."""
    with pypdfium2.PdfDocument(source) as pdf:
        images = [page.render(scale=200 / 72).to_pil().convert("RGB") for page in pdf]
    images[0].save(path, save_all=True, append_images=images[1:], resolution=200)
    return path


def test_ocr_only_on_pages_without_text(tmp_path):
    scan = Edital()
    scan.add_page()
    scan.set_font("Helvetica", size=14)
    scan.multi_cell(0, 20, "1 DAS INSCRIÇÕES\n\n1.1 A taxa de inscrição será de R$ 160,00.")
    scan.add_page()
    scanned(scan.save(tmp_path / "s.pdf"), tmp_path / "scan.pdf")
    digital = Edital()
    digital.add_page()
    digital.text_block("Este texto digital não precisa de reconhecimento de imagem.")
    digital.save(tmp_path / "d.pdf")
    with pikepdf.open(tmp_path / "d.pdf") as pdf, pikepdf.open(tmp_path / "scan.pdf") as other:
        pdf.pages.extend(other.pages)
        pdf.save(tmp_path / "mixed.pdf")

    reading = read_pdf(tmp_path / "mixed.pdf")
    assert [p.ocr for p in reading.pages] == [False, True, False]
    assert "R$ 160,00" in find(reading, "1.1").text
    assert find(reading, "1.1").page_start == 2
    assert [(n.kind, n.page) for n in reading.report.notices] == [("ocr", 2), ("blank_page", 3)]


def test_ocr_on_scanned_page_with_digital_stamp(tmp_path):
    scan = Edital()
    scan.add_page()
    scan.set_font("Helvetica", size=14)
    scan.multi_cell(0, 20, "1.1 A taxa de inscrição será de R$ 160,00.")
    scan.save(tmp_path / "s.pdf")
    image = pypdfium2.PdfDocument(tmp_path / "s.pdf")[0].render(scale=200 / 72).to_pil()
    pdf = Edital()
    pdf.add_page()
    pdf.image(image, x=0, y=0, w=pdf.w)
    pdf.set_y(700)
    pdf.text_block("Documento assinado eletronicamente por Fulano de Tal.")
    reading = read_pdf(pdf.save(tmp_path / "a.pdf"))
    assert reading.pages[0].ocr
    assert "R$ 160,00" in find(reading, "1.1").text
    assert "assinado eletronicamente" in " ".join(b.text for b in reading.blocks)


def test_short_digital_page_skips_ocr(tmp_path):
    pdf = Edital()
    pdf.add_page()
    pdf.text_block("ANEXO I")
    reading = read_pdf(pdf.save(tmp_path / "a.pdf"))
    assert not reading.pages[0].ocr
    assert reading.blocks[0].type == "annex"


def test_report_shows_text_missing_from_blocks(tmp_path):
    pdf = Edital()
    pdf.add_page()
    pdf.text_block("1.1 A prova será em 18/4/2027.")
    pdf.text_block("1.2 A taxa é de R$ 160,00.")
    path = pdf.save(tmp_path / "a.pdf")
    raw = pypdfium2.PdfDocument(path)[0].get_textpage().get_text_bounded()
    [page] = compare([raw], read_pdf(path).blocks[:1])
    assert page.lost == ["1.2", "A", "taxa", "é", "de", "R$", "160,00."]
    [page] = compare(["1.1A prova será em 18/4/2027."], read_pdf(path).blocks[:1])
    assert (page.lost, page.extra, page.respaced) == ([], [], ["1.1A"])
    [page] = compare(["A prova"], read_pdf(path).blocks[:1])
    assert "18/4/2027." in page.extra


def test_reports_hidden_link_and_image(tmp_path):
    from PIL import Image

    pdf = Edital()
    pdf.add_page()
    pdf.cell(0, 14, "Clique aqui para fazer a sua inscrição.", link="https://exemplo.org/inscricao")
    pdf.image(Image.new("RGB", (200, 200), "red"), x=100, y=200, w=200)
    notices = read_pdf(pdf.save(tmp_path / "a.pdf")).report.notices
    assert {n.kind for n in notices} == {"link", "image"}
    assert any("https://exemplo.org/inscricao" in n.message for n in notices)


def test_clear_errors(tmp_path):
    pdf = Edital()
    pdf.add_page()
    pdf.text_block(LONG)
    path = pdf.save(tmp_path / "ok.pdf")
    with pikepdf.open(path) as document:
        document.save(tmp_path / "password.pdf", encryption=pikepdf.Encryption(user="x", owner="y"))
        document.save(tmp_path / "restricted.pdf", encryption=pikepdf.Encryption(user="", owner="y"))
    (tmp_path / "corrupt.pdf").write_bytes(b"%PDF-1.7\nlixo")
    (tmp_path / "note.pdf").write_text("texto")

    for name, message in [("password", "senha"), ("corrupt", "corrompido"), ("note", "não é um PDF")]:
        with pytest.raises(ReadingError, match=message):
            read_pdf(tmp_path / f"{name}.pdf")
    # Só proibir impressão ou cópia não impede a leitura.
    assert_complete(read_pdf(tmp_path / "restricted.pdf"))


def test_truncated_pdf_is_refused_and_damaged_pdf_is_reported(tmp_path):
    pdf = Edital()
    for _ in range(5):
        pdf.add_page()
        pdf.text_block(LONG * 5)
    content = pdf.save(tmp_path / "ok.pdf").read_bytes()
    (tmp_path / "cut.pdf").write_bytes(content[: len(content) * 2 // 3])
    with pytest.raises(ReadingError, match="incompleto|corrompido"):
        read_pdf(tmp_path / "cut.pdf")

    broken = re.sub(rb"startxref\s+\d+", b"startxref\n7", content)
    (tmp_path / "broken.pdf").write_bytes(broken)
    reading = read_pdf(tmp_path / "broken.pdf")
    assert len(reading.pages) == 5
    assert_complete(reading)
    assert "damaged" in {n.kind for n in reading.report.notices}


def test_command_writes_json_and_report(tmp_path):
    pdf = Edital()
    pdf.add_page()
    pdf.text_block("1 DAS REGRAS DO CONCURSO PÚBLICO", bold=True)
    path = pdf.save(tmp_path / "a.pdf")
    command = [sys.executable, "-m", "app.read", "-", "--name", "edital.pdf", "--out", str(tmp_path / "out")]
    with path.open("rb") as file:
        done = subprocess.run(command, stdin=file, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert "DAS REGRAS" in (tmp_path / "out/edital.json").read_text()
    assert "100.000%" in (tmp_path / "out/edital.report.md").read_text()

    failed = subprocess.run([*command[:3], str(tmp_path / "missing.pdf")], capture_output=True, text=True)
    assert failed.returncode == 1
    assert "não encontrado" in failed.stderr

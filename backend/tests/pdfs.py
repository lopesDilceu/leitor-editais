"""PDFs sintéticos para os testes. Texto só com caracteres Latin-1."""

from pathlib import Path

from fpdf import FPDF

LONG = "O candidato deve observar todas as regras deste edital durante o certame publico. "


class Edital(FPDF):
    def __init__(self, header: str = "", footer: str = ""):
        super().__init__(unit="pt", format="A4")
        self.header_text, self.footer_text = header, footer
        self.set_margins(50, 60, 50)
        self.set_auto_page_break(True, 60)
        self.set_font("Helvetica", size=11)

    def header(self):
        if self.header_text:
            self.set_font("Helvetica", size=11)
            self.set_y(25)
            self.cell(0, 14, self.header_text, new_x="LMARGIN", new_y="NEXT")
            self.set_y(60)

    def footer(self):
        if self.footer_text:
            self.set_y(-35)
            self.cell(0, 14, self.footer_text.format(page=self.page_no()))

    def text_block(self, text: str, bold: bool = False, gap: float = 6):
        self.set_font("Helvetica", style="B" if bold else "", size=11)
        self.multi_cell(0, 14, text, new_x="LMARGIN", new_y="NEXT")
        self.set_font("Helvetica", size=11)
        self.ln(gap)

    def grid(self, rows: list[list[str]], widths: list[float], height: float = 18):
        for row in rows:
            for text, width in zip(row, widths):
                self.cell(width, height, text, border=1)
            self.ln(height)

    def save(self, path: Path) -> Path:
        self.output(str(path))
        return path

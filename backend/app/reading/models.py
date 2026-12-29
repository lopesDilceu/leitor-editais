from typing import Literal

from pydantic import BaseModel

BlockType = Literal["title", "item", "paragraph", "table", "annex"]
BBox = tuple[float, float, float, float]  # x0, top, x1, bottom; em pontos


class Cell(BaseModel):
    row: int
    col: int
    rowspan: int = 1
    colspan: int = 1
    text: str


class Table(BaseModel):
    n_rows: int
    n_cols: int
    cells: list[Cell]


class Fragment(BaseModel):
    """A parte de um bloco que está em uma página."""

    page: int
    bbox: BBox
    text: str


class Block(BaseModel):
    id: str
    order: int
    type: BlockType
    # Numeração como identificador: "5.2.1", "a", "I", "II" (em anexos).
    number: str | None = None
    # Texto integral, com a numeração original no início.
    text: str
    page_start: int
    page_end: int
    parent_id: str | None = None
    # Cabeçalho ou rodapé repetido: marcado, nunca apagado.
    is_noise: bool = False
    fragments: list[Fragment]
    table: Table | None = None


class Page(BaseModel):
    number: int
    width: float
    height: float
    ocr: bool = False


class PageFidelity(BaseModel):
    page: int
    raw_chars: int
    lost_chars: int
    lost: list[str]
    extra: list[str]
    # Mesmos caracteres, mas com espaços em outro lugar: "P 1" no lugar de "P1".
    respaced: list[str] = []


class Notice(BaseModel):
    """Algo que o leitor não resolveu sozinho e o usuário deve poder conferir."""

    kind: Literal["numbering", "image", "ocr", "blank_page", "link", "damaged"]
    page: int | None = None
    message: str


class FidelityReport(BaseModel):
    percent: float
    pages: list[PageFidelity]
    notices: list[Notice]


class Reading(BaseModel):
    filename: str
    sha256: str
    pages: list[Page]
    blocks: list[Block]
    report: FidelityReport


class ReadingError(Exception):
    """Erro com mensagem pronta para mostrar ao usuário."""

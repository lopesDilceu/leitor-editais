"""De uma página do PDF para linhas e tabelas, em ordem de leitura.

Nenhuma palavra é descartada aqui: o que não cabe em uma célula de tabela
volta a ser linha comum.
"""

import re
from collections import Counter
from dataclasses import dataclass, field

import pdfplumber.page

from app.reading.models import Cell, Table


@dataclass
class Line:
    page: int
    text: str
    x0: float
    x1: float
    top: float
    bottom: float
    size: float
    bold: bool
    # Limite direito da coluna de texto; serve para saber se a linha foi quebrada.
    right: float
    # Muda a cada coluna: entre regiões, a distância vertical não diz nada.
    region: int
    first_word_width: float
    is_noise: bool = False


@dataclass
class TableItem:
    page: int
    table: Table
    x0: float
    x1: float
    top: float
    bottom: float
    col_edges: list[float]


@dataclass
class PageLayout:
    number: int
    width: float
    height: float
    items: list[Line | TableItem] = field(default_factory=list)


def _center(obj) -> tuple[float, float]:
    return (obj["x0"] + obj["x1"]) / 2, (obj["top"] + obj["bottom"]) / 2


def _inside(point, bbox) -> bool:
    return bbox[0] <= point[0] <= bbox[2] and bbox[1] <= point[1] <= bbox[3]


def group_rows(words: list[dict]) -> list[list[dict]]:
    """Agrupa por sobreposição vertical, para manter sub e sobrescritos na linha."""
    rows: list[dict] = []
    for word in sorted(words, key=lambda w: (w["top"], w["x0"])):
        height = word["bottom"] - word["top"]
        best, best_overlap = None, 0.0
        for row in rows[-4:]:
            overlap = min(word["bottom"], row["bottom"]) - max(word["top"], row["top"])
            smaller = max(min(height, row["bottom"] - row["top"]), 0.1)
            if overlap / smaller >= 0.5 and overlap > best_overlap:
                best, best_overlap = row, overlap
        if best is None:
            rows.append({"top": word["top"], "bottom": word["bottom"], "words": [word]})
            continue
        best["words"].append(word)
        # A palavra mais alta define a faixa da linha.
        if height > best["bottom"] - best["top"]:
            best["top"], best["bottom"] = word["top"], word["bottom"]
    rows.sort(key=lambda r: r["top"])
    return [sorted(row["words"], key=lambda w: w["x0"]) for row in rows]


def row_text(words: list[dict]) -> str:
    text = words[0]["text"]
    for previous, word in zip(words, words[1:]):
        # Sem espaço real entre eles (ex.: "P" e o subscrito "1").
        glued = word["x0"] - previous["x1"] < 0.08 * previous["size"]
        text += ("" if glued else " ") + word["text"]
    return text


def _split_columns(words: list[dict], x0: float, x1: float) -> list[list[dict]]:
    """Divide as palavras em regiões de leitura (faixas inteiras e colunas)."""
    width = x1 - x0
    rows = group_rows(words)
    if width < 150 or len(rows) < 8:
        return [words]

    def crosses(row: list[dict], x: float) -> bool:
        left = max((w["x1"] for w in row if w["x0"] < x), default=None)
        right = min((w["x0"] for w in row if w["x0"] >= x), default=None)
        if left is None or right is None:
            return False
        return left > x or right - left < 9

    def fills(side: list[dict], start: float, end: float) -> bool:
        """Coluna de texto corrido, e não de rótulos ou valores curtos."""
        lines = group_rows(side)
        if len(side) / len(lines) < 3:
            return False
        filled = sum(row[-1]["x1"] - row[0]["x0"] > 0.7 * (end - start) for row in lines)
        return len(lines) >= 6 and filled / len(lines) >= 0.5

    best = None
    for step in range(20, 81, 2):
        x = x0 + width * step / 100
        start = 0
        for i in range(len(rows) + 1):
            if i < len(rows) and not crosses(rows[i], x):
                continue
            band = rows[start:i]
            if len(band) >= 6 and (best is None or len(band) > best[0]):
                flat = [w for row in band for w in row]
                left = [w for w in flat if w["x0"] < x]
                right = [w for w in flat if w["x0"] >= x]
                if left and right:
                    left_end = max(w["x1"] for w in left)
                    right_start = min(w["x0"] for w in right)
                    if right_start - left_end > 45:  # largo demais: quadro sem bordas
                        continue
                    if fills(left, x0, left_end) and fills(right, right_start, x1):
                        best = (len(band), start, i, left, right, left_end, right_start)
            start = i + 1
    if best is None:
        return [words]
    _, start, end, left, right, left_end, right_start = best
    regions = []
    above = [w for row in rows[:start] for w in row]
    below = [w for row in rows[end:] for w in row]
    if above:
        regions += _split_columns(above, x0, x1)
    regions += _split_columns(left, x0, left_end)
    regions += _split_columns(right, right_start, x1)
    if below:
        regions += _split_columns(below, x0, x1)
    return regions


def _cluster(values: list[float], tolerance: float) -> list[float]:
    edges: list[float] = []
    for value in sorted(values):
        if not edges or value - edges[-1] > tolerance:
            edges.append(value)
    return edges


def _index(edges: list[float], value: float) -> int:
    return min(range(len(edges)), key=lambda i: abs(edges[i] - value))


def _is_border_or_text(obj) -> bool:
    """Tira o sombreado: só bordas finas e linhas definem células."""
    if obj["object_type"] != "rect":
        return True
    thin = obj["width"] <= 3 or obj["height"] <= 3
    return thin or bool(obj.get("stroke"))


def _find_tables(page, words: list[dict], number: int) -> tuple[list[TableItem], list[dict]]:
    found = page.filter(_is_border_or_text).find_tables()
    found.sort(key=lambda t: (t.bbox[2] - t.bbox[0]) * (t.bbox[3] - t.bbox[1]), reverse=True)
    items: list[TableItem] = []
    for candidate in found:
        x0, top, x1, bottom = candidate.bbox
        if any(_inside(((x0 + x1) / 2, (top + bottom) / 2), (t.x0, t.top, t.x1, t.bottom)) for t in items):
            continue
        cols = _cluster([c[0] for c in candidate.cells], 3)
        tops = _cluster([c[1] for c in candidate.cells], 3)
        # Uma coluna só é moldura em volta de texto comum.
        if len(cols) < 2:
            continue
        # Se palavras atravessam as divisões, não é uma tabela de verdade.
        verticals = {(c[0], c[1], c[3]) for c in candidate.cells if c[0] - x0 > 3}
        if any(
            w["x0"] + 2 < x < w["x1"] - 2 and t < _center(w)[1] < b
            for w in words
            for x, t, b in verticals
        ):
            continue
        content: dict[tuple, list[dict]] = {cell: [] for cell in candidate.cells}
        rest = []
        for word in words:
            point = _center(word)
            home = [c for c in candidate.cells if _inside(point, c)]
            if home:
                content[min(home, key=lambda c: (c[2] - c[0]) * (c[3] - c[1]))].append(word)
            else:
                rest.append(word)
        if not any(content.values()):
            continue
        words = rest
        cells = []
        for (cx0, ctop, cx1, cbottom), inner in content.items():
            row, col = _index(tops, ctop), _index(cols, cx0)
            cells.append(
                Cell(
                    row=row,
                    col=col,
                    rowspan=max(1, sum(ctop + 3 < t < cbottom - 3 for t in tops) + 1),
                    colspan=max(1, sum(cx0 + 3 < x < cx1 - 3 for x in cols) + 1),
                    text="\n".join(row_text(r) for r in group_rows(inner)),
                )
            )
        cells.sort(key=lambda c: (c.row, c.col))
        items.append(
            TableItem(
                page=number,
                table=Table(n_rows=len(tops), n_cols=len(cols), cells=cells),
                x0=x0, x1=x1, top=top, bottom=bottom,
                col_edges=[*cols, x1],
            )
        )
    return items, words


def _is_bold(words: list[dict]) -> bool:
    chars = [c for w in words for c in w["chars"] if not c["text"].isspace()]
    bold = sum(bool(re.search(r"bold|black|heavy", c["fontname"], re.I)) for c in chars)
    return bool(chars) and bold / len(chars) >= 0.9


def read_layout(page: pdfplumber.page.Page, number: int) -> PageLayout:
    words = page.extract_words(return_chars=True, x_tolerance_ratio=0.15)
    for word in words:
        word["size"] = max(c["size"] for c in word["chars"])
    layout = PageLayout(number=number, width=float(page.width), height=float(page.height))
    tables, words = _find_tables(page, words, number)

    lines: list[Line] = []
    if words:
        regions = _split_columns(words, min(w["x0"] for w in words), max(w["x1"] for w in words))
        for region, region_words in enumerate(regions):
            right = max(w["x1"] for w in region_words)
            for row in group_rows(region_words):
                tallest = max(row, key=lambda w: w["bottom"] - w["top"])
                lines.append(
                    Line(
                        page=number,
                        text=row_text(row),
                        x0=row[0]["x0"],
                        x1=max(w["x1"] for w in row),
                        top=tallest["top"],
                        bottom=tallest["bottom"],
                        size=Counter(round(w["size"], 1) for w in row).most_common(1)[0][0],
                        bold=_is_bold(row),
                        right=right,
                        region=region,
                        first_word_width=row[0]["x1"] - row[0]["x0"],
                    )
                )

    layout.items = list(lines)
    for table in sorted(tables, key=lambda t: t.top):
        position = next(
            (
                i
                for i, item in enumerate(layout.items)
                if item.top >= table.top and item.x0 < table.x1 and item.x1 > table.x0
            ),
            len(layout.items),
        )
        layout.items.insert(position, table)
    return layout


def mark_noise(layouts: list[PageLayout]) -> None:
    """Marca linhas que se repetem na mesma altura, no topo ou no pé das páginas."""

    def key(line: Line, height: float):
        if line.top > 0.12 * height and line.bottom < 0.88 * height:
            return None
        if re.match(r"\s*anexo\b", line.text, re.I):
            return None
        return re.sub(r"\d+", "#", line.text), round(line.top / 4)

    seen: Counter = Counter()
    for layout in layouts:
        keys = {key(i, layout.height) for i in layout.items if isinstance(i, Line)}
        seen.update(k for k in keys if k)
    minimum = max(3, 0.3 * len(layouts))
    for layout in layouts:
        for item in layout.items:
            if not isinstance(item, Line) or not (k := key(item, layout.height)):
                continue
            # Vizinhas de arredondamento contam juntas.
            if sum(seen[(k[0], k[1] + d)] for d in (-1, 0, 1)) >= minimum:
                item.is_noise = True

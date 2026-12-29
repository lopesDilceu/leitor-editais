"""De linhas e tabelas para blocos com numeração, hierarquia e continuação."""

import re
from collections import Counter
from dataclasses import dataclass, field

from app.reading.layout import Line, PageLayout, TableItem
from app.reading.models import Block, BlockType, Cell, Fragment, Notice, Table
from app.reading.numbering import (
    Numbering,
    ends_in_reference,
    follows,
    looks_like_reference,
    parse,
    parse_annex,
    skipped,
)


@dataclass
class _Draft:
    type: BlockType
    parent: "_Draft | None" = None
    number: str | None = None
    is_noise: bool = False
    lines: list[Line] = field(default_factory=list)
    tables: list[TableItem] = field(default_factory=list)
    table: Table | None = None
    block_id: str = ""


@dataclass
class _Open:
    """Enumeração aberta dentro do item atual: alíneas, incisos etc."""

    kind: str
    value: tuple[int, ...]
    draft: _Draft


def _is_upper(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 3 and sum(c.isupper() for c in letters) / len(letters) >= 0.9


def _is_title_shape(text: str) -> bool:
    """Exclui lacunas de formulário, fórmulas e frases em destaque."""
    return "__" not in text and "=" not in text and not _ends_sentence(text.rstrip(": "))


def _is_title(text: str) -> bool:
    return _is_upper(text) and _is_title_shape(text)


def _ends_sentence(text: str) -> bool:
    return bool(re.search(r"[.;:!?][\"”’)]*$", text.rstrip()))


def join_lines(texts: list[str]) -> str:
    result = ""
    for text in texts:
        # "pós-" + "graduação": mantém o hífen e não cria espaço.
        glue = "" if not result or re.search(r"\w-$", result) else " "
        result += glue + text
    return result


def table_text(table: Table) -> str:
    rows: list[list[str]] = [[] for _ in range(table.n_rows)]
    for cell in table.cells:
        if cell.text:
            rows[cell.row].append(cell.text.replace("\n", " "))
    return "\n".join(" | ".join(row) for row in rows if row)


class _Builder:
    def __init__(self, layouts: list[PageLayout]):
        self.layouts = layouts
        self.drafts: list[_Draft] = []
        self.notices: list[Notice] = []
        self.annex: _Draft | None = None
        self.annexes: dict[str, _Draft] = {}
        self.heading: _Draft | None = None  # título sem número
        self.decimals: dict[tuple[int, ...], _Draft] = {}
        self.last_decimal: tuple[int, ...] | None = None
        self.open: list[_Open] = []
        self.anchor: _Draft | None = None  # dono dos parágrafos e tabelas seguintes
        self.current: _Draft | None = None  # bloco que ainda pode receber linhas
        self.leading, self.right = self._measure()

    def _measure(self) -> tuple[float, float]:
        leadings: Counter = Counter()
        rights: Counter = Counter()
        for layout in self.layouts:
            lines = [i for i in layout.items if isinstance(i, Line) and not i.is_noise]
            rights.update(round(line.x1) for line in lines if line.region == 0)
            for a, b in zip(lines, lines[1:]):
                if a.region == b.region and b.top > a.top:
                    leadings[round(b.top - a.top, 1)] += 1
        return (
            leadings.most_common(1)[0][0] if leadings else 14.0,
            float(rights.most_common(1)[0][0]) if rights else 0.0,
        )

    # --- continuidade ---------------------------------------------------

    def _is_short(self, previous: Line, line: Line) -> bool:
        """A linha anterior tinha espaço para a próxima palavra: o parágrafo acabou."""
        right = previous.right
        if self.right <= right and previous.x1 <= self.right + 3:
            right = self.right  # ignora linhas que vazam a margem
        return right - previous.x1 > line.first_word_width + 0.5 * line.size

    def _breaks(self, previous: Line, line: Line) -> bool:
        near = previous.page == line.page and line.top - previous.top <= 1.25 * self.leading
        if near and not _is_upper(previous.text) and ends_in_reference(previous.text):
            return False
        if self._is_short(previous, line):
            return True
        if previous.page != line.page or previous.region != line.region:
            return False
        distance = line.top - previous.top
        if distance > 2 * self.leading:
            return True
        return distance > 1.25 * self.leading and _ends_sentence(previous.text)

    # --- blocos ---------------------------------------------------------

    def _add(self, draft: _Draft) -> _Draft:
        self.drafts.append(draft)
        self.current = draft
        return draft

    def _scope(self) -> _Draft | None:
        """Título numerado ou anexo em vigor, dono dos títulos sem número."""
        if self.last_decimal:
            for depth in range(len(self.last_decimal), 0, -1):
                draft = self.decimals.get(self.last_decimal[:depth])
                if draft and draft.type == "title":
                    return draft
        return self.annex

    def _start_annex(self, label: str, line: Line) -> None:
        parent = self.annexes.get(label.rpartition(".")[0])
        self.annex = self._add(_Draft("annex", parent=parent, number=label, lines=[line]))
        self.annexes[label] = self.annex
        self.heading = None
        self.decimals, self.last_decimal, self.open = {}, None, []
        self.anchor = self.annex

    def _start_decimal(self, numbering: Numbering, line: Line, in_sequence: bool) -> None:
        value = numbering.value
        if in_sequence and value == (1,) and self.last_decimal:
            self.decimals, self.last_decimal = {}, None
        parent = self.annex if in_sequence else self._scope()
        if self.annex and self.heading and len(value) == 1:
            parent = self.heading
        for depth in range(len(value) - 1, 0, -1):
            if value[:depth] in self.decimals:
                parent = self.decimals[value[:depth]]
                break
        if in_sequence:
            for number in skipped(self.last_decimal, value):
                self.notices.append(
                    Notice(
                        kind="numbering",
                        page=line.page,
                        message=f"O item {number} não foi encontrado antes do {numbering.label}.",
                    )
                )
        # "6.1 TAXA DE INSCRIÇÃO: R$ 160,00." é conteúdo, não título.
        is_title = _is_title(numbering.rest) or (line.bold and len(value) == 1)
        draft = _Draft(
            "title" if is_title else "item", parent=parent, number=numbering.label, lines=[line]
        )
        self._add(draft)
        if in_sequence:
            self.decimals[value] = draft
            self.last_decimal = value
            # Nos anexos, o título sem número (um perfil, por exemplo) é dono dos itens.
            if not self.annex:
                self.heading = None
        else:
            self.notices.append(
                Notice(
                    kind="numbering",
                    page=line.page,
                    message=f"O item {numbering.label} está fora da sequência do edital "
                    f"(“{line.text[:70]}”).",
                )
            )
        self.open = []
        self.anchor = draft

    def _accept_decimal(self, numbering: Numbering, line: Line, starts: bool) -> bool | None:
        """True: na sequência. False: fora dela, mas é item. None: é texto corrido."""
        previous = self.current.lines[-1].text if self.current and self.current.lines else ""
        strong = line.bold or _is_upper(numbering.rest)
        if not starts and looks_like_reference(previous, numbering):
            return None
        in_sequence = follows(self.last_decimal, numbering.value)
        if self.last_decimal is None and starts and numbering.rest[:1].isupper():
            # Trecho de edital, ou início ilegível: a sequência começa daqui.
            in_sequence = in_sequence or strong or len(numbering.value) > 1
        if len(numbering.value) == 1:
            # "14 Lei nº 13.874" no meio do conteúdo programático não é seção.
            if self.annex:
                # A numeração recomeça a cada título: "PERFIL 4", item 1.
                if numbering.value == (1,) and starts and self.heading is self.anchor:
                    return True
                following = self.last_decimal and numbering.value[0] == self.last_decimal[0] + 1
                if following and _ends_sentence(previous) and numbering.rest[:1].isupper():
                    return True
            return True if in_sequence and (strong or starts) else None
        if in_sequence:
            return True
        return False if starts and numbering.rest[:1].isupper() else None

    def _start_enumerated(self, numbering: Numbering, line: Line, starts: bool) -> bool:
        previous = self.current.lines[-1].text if self.current and self.current.lines else ""
        for i in range(len(self.open) - 1, -1, -1):
            entry = self.open[i]
            if entry.kind == numbering.kind and follows(entry.value, numbering.value, max_jump=1):
                child = len(numbering.value) > len(entry.value)
                parent = entry.draft if child else self._enumeration_parent(i, numbering)
                self.open = self.open[: i + 1] if child else self.open[:i]
                break
        else:
            if numbering.value != (1,) or not (starts or _ends_sentence(previous)):
                return False
            parent = self.open[-1].draft if self.open else self.anchor
            # Um segundo "a)" sob o mesmo item recomeça a lista.
            for i, entry in enumerate(self.open):
                if entry.kind == numbering.kind:
                    parent, self.open = entry.draft.parent, self.open[:i]
                    break
        draft = self._add(_Draft("item", parent=parent, number=numbering.label, lines=[line]))
        self.open.append(_Open(numbering.kind, numbering.value, draft))
        return True

    def _enumeration_parent(self, index: int, numbering: Numbering) -> _Draft | None:
        entry = self.open[index]
        # De "b.2" para "c": sobe até o dono da letra.
        if len(numbering.value) < len(entry.value) and entry.draft.parent:
            return entry.draft.parent.parent
        return entry.draft.parent

    def _add_line(self, line: Line) -> None:
        previous = self.current.lines[-1] if self.current and self.current.lines else None
        starts = previous is None or self._breaks(previous, line)
        # Título em negrito e maiúsculas logo após texto comum, sem espaço entre eles.
        if previous and line.bold and not previous.bold and _is_title(line.text):
            starts = True

        label = parse_annex(line.text)
        if label and (starts or line.bold):
            self._start_annex(label, line)
            return

        numbering = parse(line.text)
        if numbering:
            if numbering.kind == "decimal":
                accepted = self._accept_decimal(numbering, line, starts)
                if accepted is not None:
                    self._start_decimal(numbering, line, accepted)
                    return
            elif self._start_enumerated(numbering, line, starts):
                return

        title_style = starts and (line.bold or _is_upper(line.text)) and _is_title_shape(line.text)
        if self.current and previous:
            current_is_title = self.current.type in ("title", "annex")
            if not starts and not (current_is_title and not self._same_title(previous, line)):
                self.current.lines.append(line)
                return
            if current_is_title and title_style and self._wraps_title(previous, line):
                self.current.lines.append(line)
                return

        if title_style:
            self.heading = self._add(_Draft("title", parent=self._scope(), lines=[line]))
            self.anchor, self.open = self.heading, []
            return
        self._add(_Draft("paragraph", parent=self.anchor, lines=[line]))

    def _same_title(self, previous: Line, line: Line) -> bool:
        return line.bold == previous.bold and _is_upper(line.text) == _is_upper(previous.text)

    def _wraps_title(self, previous: Line, line: Line) -> bool:
        """Título centralizado em várias linhas, sem espaço extra entre elas."""
        return (
            self.current.type == "title"
            and self._same_title(previous, line)
            and previous.page == line.page
            and abs(line.size - previous.size) < 0.6
            and line.top - previous.top <= 1.25 * self.leading
            and abs((line.x0 + line.x1) - (previous.x0 + previous.x1)) < 6
        )

    # --- tabelas --------------------------------------------------------

    def _add_table(self, item: TableItem) -> None:
        last = self.current
        if last and last.type == "table" and last.table and self._continues(last.tables[-1], item):
            last.table = _merge_tables(last.table, item.table)
            last.tables.append(item)
            return
        self._add(_Draft("table", parent=self._table_owner(), tables=[item], table=item.table))

    def _table_owner(self) -> _Draft | None:
        return self.open[-1].draft if self.open else self.anchor

    @staticmethod
    def _continues(previous: TableItem, item: TableItem) -> bool:
        return (
            item.page == previous.page + 1
            and abs(previous.x0 - item.x0) < 4
            and abs(previous.x1 - item.x1) < 4
            and all(min(abs(e - p) for p in previous.col_edges) < 4 for e in item.col_edges)
        ) or (
            item.page == previous.page + 1
            and abs(previous.x0 - item.x0) < 4
            and abs(previous.x1 - item.x1) < 4
            and all(min(abs(e - p) for p in item.col_edges) < 4 for e in previous.col_edges)
        )

    # --- resultado ------------------------------------------------------

    def build(self) -> tuple[list[Block], list[Notice]]:
        for layout in self.layouts:
            for item in layout.items:
                if isinstance(item, TableItem):
                    self._add_table(item)
                elif item.is_noise:
                    self.drafts.append(_Draft("paragraph", is_noise=True, lines=[item]))
                else:
                    self._add_line(item)
        for order, draft in enumerate(self.drafts, start=1):
            draft.block_id = f"b{order:04d}"
        return [self._finish(i, d) for i, d in enumerate(self.drafts, 1)], self.notices

    @staticmethod
    def _finish(order: int, draft: _Draft) -> Block:
        fragments = [
            Fragment(
                page=t.page, bbox=_round((t.x0, t.top, t.x1, t.bottom)), text=table_text(t.table)
            )
            for t in draft.tables
        ]
        for page in dict.fromkeys(line.page for line in draft.lines):
            lines = [line for line in draft.lines if line.page == page]
            box = (
                min(line.x0 for line in lines),
                min(line.top for line in lines),
                max(line.x1 for line in lines),
                max(line.bottom for line in lines),
            )
            fragments.append(
                Fragment(page=page, bbox=_round(box), text=join_lines([x.text for x in lines]))
            )
        text = table_text(draft.table) if draft.table else join_lines([x.text for x in draft.lines])
        return Block(
            id=draft.block_id,
            order=order,
            type=draft.type,
            number=draft.number,
            text=text,
            page_start=fragments[0].page,
            page_end=fragments[-1].page,
            parent_id=draft.parent.block_id if draft.parent else None,
            is_noise=draft.is_noise,
            fragments=fragments,
            table=draft.table,
        )


def _round(box):
    return tuple(round(v, 1) for v in box)


def _row(table: Table, row: int) -> list[Cell]:
    return [c for c in table.cells if c.row == row]


def _merge_tables(first: Table, second: Table) -> Table:
    """Une a continuação da página seguinte. O texto original fica nos fragmentos."""

    def signature(table: Table, row: int):
        return [(c.col, " ".join(c.text.split())) for c in _row(table, row) if c.text]

    # Cabeçalho repetido no alto da página.
    repeated = 0
    while (
        repeated < min(first.n_rows, second.n_rows)
        and signature(second, repeated)
        and signature(first, repeated) == signature(second, repeated)
    ):
        repeated += 1

    cells = [c.model_copy() for c in first.cells]
    rest = [c.model_copy(update={"row": c.row - repeated}) for c in second.cells if c.row >= repeated]
    offset = first.n_rows
    head = [c for c in rest if c.row == 0]

    def above(col: int) -> Cell | None:
        ending = [c for c in cells if c.col == col and c.row + c.rowspan == first.n_rows]
        return ending[-1] if ending else None

    filled = [c for c in head if c.text]
    # A quebra de página partiu a linha: sobra texto só em parte das colunas.
    split_row = (
        bool(filled)
        and len(filled) < len(head)
        and all(c.text[0].islower() and (a := above(c.col)) and a.text for c in filled)
    )
    if split_row:
        for cell in filled:
            above(cell.col).text += "\n" + cell.text
        rest = [c for c in rest if c.row > 0]
        offset -= 1
    elif filled and head[0].col == 0 and not head[0].text and (owner := above(0)) and owner.text:
        # Célula mesclada que continua, como o perfil de várias praças.
        owner.rowspan += head[0].rowspan
        rest.remove(head[0])

    cells += [c.model_copy(update={"row": c.row + offset}) for c in rest]
    return Table(
        n_rows=offset + second.n_rows - repeated,
        n_cols=max(first.n_cols, second.n_cols),
        cells=cells,
    )


def build_blocks(layouts: list[PageLayout]) -> tuple[list[Block], list[Notice]]:
    return _Builder(layouts).build()

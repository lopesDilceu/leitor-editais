import { memo, type ReactNode } from "react";
import type { Block, Table } from "../api/client";
import type { Match } from "./search";

const NO_MATCHES: Match[] = [];

function Marked({
  text,
  matches,
  current,
}: {
  text: string;
  matches: Match[];
  current: number | null;
}) {
  if (!matches.length) return text;
  const parts: ReactNode[] = [];
  let position = 0;
  for (const { start, end, index } of matches) {
    parts.push(
      text.slice(position, start),
      <mark
        key={index}
        id={`match-${index}`}
        className={index === current ? "outline-2 outline-pen" : ""}
      >
        {text.slice(start, end)}
      </mark>,
    );
    position = end;
  }
  parts.push(text.slice(position));
  return parts;
}

/**
 * Quantas linhas do alto são cabeçalho. O PDF não informa; conta a primeira
 * linha, se não tiver números nem lacunas, e as que as células dela alcançam.
 */
function countHeaderRows(table: Table): number {
  const first = table.cells.filter((cell) => cell.row === 0);
  if (first.some((cell) => /^\d|__/.test(cell.text))) return 0;
  const height = Math.max(1, ...first.map((cell) => cell.rowspan));
  // Uma célula só, de fora a fora, é o título do quadro; o cabeçalho vem depois.
  return Math.min(first.length === 1 ? height + 1 : height, table.n_rows - 1);
}

function TableView({
  table,
  matches,
  current,
}: {
  table: Table;
  matches: Match[];
  current: number | null;
}) {
  const rows = Array.from({ length: table.n_rows }, (_, row) =>
    table.cells
      .map((cell, segment) => ({ cell, segment }))
      .filter(({ cell }) => cell.row === row),
  );
  const headerRows = countHeaderRows(table);
  return (
    // Rola sozinha em telas estreitas; tabIndex deixa rolar pelo teclado.
    <div
      className="overflow-x-auto rounded-md border border-fold bg-sheet"
      tabIndex={0}
      role="region"
      aria-label="Tabela do edital"
    >
      <table className="w-full border-collapse text-[0.9375rem] leading-snug tabular-nums">
        <tbody>
          {rows.map((cells, row) => (
            <tr key={row}>
              {cells.map(({ cell, segment }) => {
                const isHeader = row < headerRows;
                const Tag = isHeader ? "th" : "td";
                return (
                  <Tag
                    key={cell.col}
                    scope={isHeader ? (cell.colspan > 1 ? "colgroup" : "col") : undefined}
                    rowSpan={cell.rowspan}
                    colSpan={cell.colspan}
                    className={`min-w-10 border border-fold px-2 py-1.5 text-left align-top whitespace-pre-line ${isHeader ? "bg-desk font-semibold" : ""}`}
                  >
                    <Marked
                      text={cell.text}
                      matches={matches.filter((match) => match.segment === segment)}
                      current={current}
                    />
                  </Tag>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const indents = ["", "ml-4 sm:ml-7", "ml-7 sm:ml-14", "ml-9 sm:ml-20"];

export interface BlockViewProps {
  block: Block;
  /** Nível do título, ou quantos itens estão acima deste. */
  depth: number;
  matches?: Match[];
  currentMatch: number | null;
  active: boolean;
  /** O texto veio de reconhecimento de imagem e pode ter erros. */
  scanned: boolean;
  onOpenSource: (block: Block) => void;
}

export const BlockView = memo(function BlockView({
  block,
  depth,
  matches = NO_MATCHES,
  currentMatch,
  active,
  scanned,
  onOpenSource,
}: BlockViewProps) {
  const pages =
    block.page_start === block.page_end
      ? `${block.page_start}`
      : `${block.page_start}–${block.page_end}`;
  const isHeading = block.type === "title" || block.type === "annex";
  const Heading = depth === 0 ? "h2" : depth === 1 ? "h3" : "h4";
  const headingSize = depth === 0 ? "text-2xl" : depth === 1 ? "text-xl" : "text-lg";
  const text = <Marked text={block.text} matches={matches} current={currentMatch} />;

  return (
    <div
      id={block.id}
      className={`grid scroll-mt-4 grid-cols-[minmax(0,1fr)_3.5rem] items-start gap-x-2 rounded-md px-2 py-1.5 sm:gap-x-4 sm:px-3 ${
        active ? "bg-marker-wash shadow-[inset_4px_0_0_var(--color-marker)]" : ""
      } ${isHeading ? (depth === 0 ? "mt-9" : "mt-5") : ""}`}
    >
      <div className={isHeading || block.table ? "" : indents[Math.min(depth, 3)]}>
        {block.table ? (
          <TableView table={block.table} matches={matches} current={currentMatch} />
        ) : isHeading ? (
          <Heading className={`font-serif leading-snug font-bold wrap-anywhere ${headingSize}`}>
            {text}
          </Heading>
        ) : (
          <p
            className={`font-serif wrap-anywhere ${block.is_noise ? "text-sm text-ink-faint" : "text-[1.0625rem] leading-relaxed"}`}
          >
            {block.is_noise && (
              <span className="mr-2 font-sans">Cabeçalho ou rodapé repetido:</span>
            )}
            {text}
          </p>
        )}
      </div>
      <button
        type="button"
        id={`source-${block.id}`}
        onClick={() => onOpenSource(block)}
        aria-label={`p. ${pages}${scanned ? " OCR, texto reconhecido de imagem" : ""}, ver no PDF`}
        aria-pressed={active}
        className={`min-h-8 rounded px-1 text-right text-sm tabular-nums underline decoration-transparent underline-offset-2 hover:bg-pen-wash hover:text-pen hover:decoration-current ${
          active ? "font-semibold text-pen" : "text-ink-faint"
        }`}
      >
        p. {pages}
        {scanned && <span className="block font-semibold text-stamp">OCR</span>}
      </button>
    </div>
  );
});

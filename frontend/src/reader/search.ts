import type { Block } from "../api/client";

export interface Match {
  blockId: string;
  /** Posição do trecho no bloco: célula da tabela, ou 0 nos demais. */
  segment: number;
  start: number;
  end: number;
  /** Posição entre todos os resultados do documento. */
  index: number;
}

/**
 * Tira acentos e maiúsculas sem mudar o tamanho do texto, para as posições
 * encontradas valerem também no original.
 */
export function fold(text: string): string {
  let result = "";
  for (let i = 0; i < text.length; i++) {
    const char = text[i]!;
    const base = char.normalize("NFD")[0]!.toLowerCase();
    result += /\s/.test(char) ? " " : base.length === 1 ? base : char;
  }
  return result;
}

export function segmentsOf(block: Block): string[] {
  return block.table ? block.table.cells.map((cell) => cell.text) : [block.text];
}

export interface SearchEntry {
  blockId: string;
  segments: string[];
}

export const buildSearchIndex = (blocks: Block[]): SearchEntry[] =>
  blocks.map((block) => ({ blockId: block.id, segments: segmentsOf(block).map(fold) }));

export function findMatches(entries: SearchEntry[], query: string): Match[] {
  const needle = fold(query).trim().replace(/ +/g, " ");
  if (needle.length < 2) return [];
  const matches: Match[] = [];
  for (const { blockId, segments } of entries) {
    segments.forEach((text, segment) => {
      let start = text.indexOf(needle);
      while (start !== -1) {
        const end = start + needle.length;
        matches.push({ blockId, segment, start, end, index: matches.length });
        start = text.indexOf(needle, end);
      }
    });
  }
  return matches;
}

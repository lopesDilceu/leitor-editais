import assert from "node:assert/strict";
import { test } from "node:test";
import { buildSearchIndex, findMatches, fold } from "./search.ts";

const block = (id: string, text: string, cells?: string[]) =>
  ({
    id,
    text,
    table: cells && { cells: cells.map((cell) => ({ text: cell })) },
  }) as unknown as Parameters<typeof buildSearchIndex>[0][number];

const search = (query: string, ...blocks: ReturnType<typeof block>[]) =>
  findMatches(buildSearchIndex(blocks), query);

test("folding keeps the text length, so positions stay valid", () => {
  for (const text of ["Ação Nº 1 – ﬁm", "İstanbul", "a\u0301 ½ ª º 😀", "linha\nquebrada"]) {
    assert.equal(fold(text).length, text.length);
  }
  assert.equal(fold("INSCRIÇÃO"), "inscricao");
});

test("ignores accents and case, and returns positions in the original", () => {
  const text = "A Inscrição e a INSCRICAO";
  const found = search("inscrição", block("b1", text));
  assert.deepEqual(
    found.map(({ start, end }) => text.slice(start, end)),
    ["Inscrição", "INSCRICAO"],
  );
  assert.deepEqual(found.map((match) => match.index), [0, 1]);
});

test("finds text inside table cells, even across a line break", () => {
  const [match] = search("sao paulo", block("b1", "ignored", ["Brasília", "São\nPaulo"]));
  assert.equal(match?.segment, 1);
});

test("needs at least two characters", () => {
  assert.equal(search("a", block("b1", "aaa")).length, 0);
  assert.equal(search("  ", block("b1", "a  b")).length, 0);
});

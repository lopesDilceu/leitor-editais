import { useEffect, useRef } from "react";
import type { Block } from "../api/client";

export interface Heading {
  block: Block;
  depth: number;
}

export function IndexPanel({
  headings,
  currentId,
  onSelect,
}: {
  headings: Heading[];
  currentId: string | null;
  onSelect: (blockId: string) => void;
}) {
  const list = useRef<HTMLOListElement>(null);

  // Mantém a seção atual visível enquanto a leitura avança.
  useEffect(() => {
    const current = list.current?.querySelector('[aria-current="true"]');
    current?.scrollIntoView({ block: "nearest" });
  }, [currentId]);

  if (!headings.length) {
    return <p className="p-4 text-ink-soft">Nenhum título foi reconhecido neste edital.</p>;
  }
  return (
    <ol ref={list} className="p-2">
      {headings.map(({ block, depth }) => (
        <li key={block.id}>
          <button
            type="button"
            title={block.text}
            aria-current={block.id === currentId}
            onClick={() => onSelect(block.id)}
            style={{ paddingLeft: `${0.75 + Math.min(depth, 4) * 0.875}rem` }}
            className={`flex min-h-11 w-full items-baseline justify-between gap-3 rounded-md py-2 pr-3 text-left text-[0.9375rem] leading-snug hover:bg-pen-wash lg:min-h-9 ${
              block.id === currentId ? "bg-pen-wash text-pen" : ""
            } ${depth === 0 ? "font-semibold" : "text-ink-soft"}`}
          >
            <span className="line-clamp-3 min-w-0 wrap-anywhere">{block.text}</span>
            <span className="shrink-0 text-sm font-normal text-ink-faint tabular-nums">
              {block.page_start}
            </span>
          </button>
        </li>
      ))}
    </ol>
  );
}

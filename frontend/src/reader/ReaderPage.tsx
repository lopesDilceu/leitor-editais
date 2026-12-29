import { useQuery } from "@tanstack/react-query";
import {
  lazy,
  Suspense,
  useCallback,
  useDeferredValue,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { Link, useParams, useSearchParams } from "react-router";
import {
  type Block,
  type EditalDocument,
  getDocument,
  getReading,
  isActive,
  pdfUrl,
  type Reading,
} from "../api/client";
import { Button } from "../components/Button";
import { Modal } from "../components/Modal";
import { useMediaQuery } from "../components/useMediaQuery";
import { JobProgress } from "../library/JobProgress";
import { BlockView } from "./BlockView";
import { IndexPanel } from "./IndexPanel";
import { ReportDialog } from "./ReportDialog";
import { buildSearchIndex, findMatches, type Match } from "./search";

const PdfPanel = lazy(() => import("./PdfPanel"));

const isHeading = (block: Block) => block.type === "title" || block.type === "annex";

/** Nível de cada bloco: títulos contam títulos acima; itens contam itens acima. */
function computeDepths(blocks: Block[]): Map<string, number> {
  const byId = new Map(blocks.map((block) => [block.id, block]));
  return new Map(
    blocks.map((block) => {
      let depth = 0;
      let parent = block.parent_id ? byId.get(block.parent_id) : undefined;
      while (parent) {
        if (isHeading(parent) === isHeading(block)) depth++;
        parent = parent.parent_id ? byId.get(parent.parent_id) : undefined;
      }
      return [block.id, depth];
    }),
  );
}

function ReaderView({ document: edital, reading }: { document: EditalDocument; reading: Reading }) {
  const [params, setParams] = useSearchParams();
  const wide = useMediaQuery("(min-width: 64rem)");
  const spacious = useMediaQuery("(min-width: 96rem)");
  const scroller = useRef<HTMLDivElement>(null);
  const searchInput = useRef<HTMLInputElement>(null);
  const [indexOpen, setIndexOpen] = useState(false);
  const [reportOpen, setReportOpen] = useState(false);
  const [showNoise, setShowNoise] = useState(false);
  const [sectionId, setSectionId] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [current, setCurrent] = useState(0);
  const deferredQuery = useDeferredValue(query);

  const depths = useMemo(() => computeDepths(reading.blocks), [reading]);
  const headings = useMemo(
    () =>
      reading.blocks
        .filter((block) => isHeading(block) && !block.is_noise)
        .map((block) => ({ block, depth: depths.get(block.id)! })),
    [reading, depths],
  );
  const blocks = useMemo(
    () => reading.blocks.filter((block) => showNoise || !block.is_noise),
    [reading, showNoise],
  );
  const noiseCount = reading.blocks.filter((block) => block.is_noise).length;

  // O que está aberto no PDF fica no endereço: recarregar mantém e "voltar" fecha.
  const requestedPage = Number(params.get("page"));
  const pdfPage = reading.pages.some((page) => page.number === requestedPage)
    ? requestedPage
    : null;
  // Índice, texto e PDF lado a lado só cabem em telas largas.
  const indexDocked = spacious || (wide && !pdfPage);
  const activeId = pdfPage ? params.get("block") : null;
  const activeBlock = reading.blocks.find((block) => block.id === activeId);

  const openPdf = useCallback(
    (page: number, blockId?: string) =>
      setParams(
        { page: `${page}`, ...(blockId && { block: blockId }) },
        { replace: new URLSearchParams(window.location.search).has("page"), preventScrollReset: true },
      ),
    [setParams],
  );
  const openSource = useCallback(
    (block: Block) => openPdf(block.page_start, block.id),
    [openPdf],
  );
  const closePdf = useCallback(() => {
    setParams({}, { replace: true, preventScrollReset: true });
    if (activeId) {
      requestAnimationFrame(() =>
        document.getElementById(`source-${activeId}`)?.focus({ preventScroll: true }),
      );
    }
  }, [setParams, activeId]);

  // Ao abrir um endereço com bloco, mostra o bloco também no texto.
  useEffect(() => {
    if (activeId) document.getElementById(activeId)?.scrollIntoView({ block: "center" });
    // Só na chegada: depois disso quem escolhe o bloco já está olhando para ele.
  }, []);

  const searchIndex = useMemo(() => buildSearchIndex(blocks), [blocks]);
  const matches = useMemo(
    () => findMatches(searchIndex, deferredQuery),
    [searchIndex, deferredQuery],
  );
  const matchesByBlock = useMemo(() => {
    const grouped = new Map<string, Match[]>();
    for (const match of matches) {
      const list = grouped.get(match.blockId);
      if (list) list.push(match);
      else grouped.set(match.blockId, [match]);
    }
    return grouped;
  }, [matches]);
  const currentMatch = matches[current];

  useEffect(() => setCurrent(0), [deferredQuery, showNoise]);
  useEffect(() => {
    if (currentMatch) {
      document
        .getElementById(`match-${currentMatch.index}`)
        ?.scrollIntoView({ block: "center", inline: "nearest" });
    }
  }, [currentMatch]);

  const step = (direction: 1 | -1) => {
    if (matches.length) setCurrent((current + direction + matches.length) % matches.length);
  };

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const typing = event.target instanceof HTMLInputElement;
      if (document.querySelector("dialog[open]")) return;
      if (event.key === "/" && !typing) {
        event.preventDefault();
        searchInput.current?.focus();
      }
      if (event.key === "Escape" && !typing && pdfPage) closePdf();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [pdfPage, closePdf]);

  // Seção em leitura: o último título que passou pelo alto da tela.
  useEffect(() => {
    const element = scroller.current;
    if (!element) return;
    let frame = 0;
    const update = () => {
      frame = 0;
      const limit = element.getBoundingClientRect().top + 96;
      let found: string | null = null;
      for (const { block } of headings) {
        const node = document.getElementById(block.id);
        if (!node || node.getBoundingClientRect().top > limit) break;
        found = block.id;
      }
      setSectionId(found);
    };
    const onScroll = () => {
      frame ||= requestAnimationFrame(update);
    };
    update();
    element.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      element.removeEventListener("scroll", onScroll);
    };
  }, [headings]);

  const goTo = (blockId: string) => {
    setIndexOpen(false);
    // Depois que o índice em tela cheia fecha e devolve o foco.
    requestAnimationFrame(() => document.getElementById(blockId)?.scrollIntoView());
  };

  const index = (
    <nav aria-label="Índice do edital">
      <IndexPanel headings={headings} currentId={sectionId} onSelect={goTo} />
      {noiseCount > 0 && (
        <label className="flex min-h-11 items-center gap-3 border-t border-fold px-5 py-3 text-[0.9375rem]">
          <input
            type="checkbox"
            checked={showNoise}
            onChange={(event) => setShowNoise(event.target.checked)}
            className="size-5 shrink-0 accent-pen"
          />
          Mostrar cabeçalhos e rodapés repetidos ({noiseCount})
        </label>
      )}
    </nav>
  );
  const pdf = pdfPage && (
    <Suspense fallback={<p className="p-4">Abrindo o PDF…</p>}>
      <PdfPanel
        url={pdfUrl(edital.id)}
        pages={reading.pages}
        page={pdfPage}
        block={activeBlock}
        onPageChange={(page) => openPdf(page, activeId ?? undefined)}
        onClose={closePdf}
      />
    </Suspense>
  );
  const scannedPages = useMemo(
    () => new Set(reading.pages.filter((page) => page.ocr).map((page) => page.number)),
    [reading],
  );
  const warnings = [
    reading.report.notices.some((notice) => notice.kind === "damaged") &&
      "O arquivo está danificado e pode faltar conteúdo.",
    reading.report.pages.some((page) => page.lost.length) &&
      "Parte do texto do PDF não entrou na leitura.",
    scannedPages.size > 0 &&
      `${scannedPages.size === 1 ? "Uma página é escaneada" : `${scannedPages.size} páginas são escaneadas`} e o texto marcado com OCR pode ter erros ou lacunas. Confira números e tabelas no PDF.`,
  ].filter((warning) => warning !== false);
  const attention = reading.report.notices.length + reading.report.pages.filter((p) => p.lost.length).length;

  return (
    <div className="flex h-dvh flex-col">
      <title>{`${edital.filename} | Leitor de Editais`}</title>
      <header className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-fold bg-sheet px-3 py-2 sm:px-5">
        <Link
          to="/"
          className="mr-auto inline-flex min-h-11 items-center text-pen sm:mr-0 underline underline-offset-4"
        >
          Editais
        </Link>
        <h1
          className="order-first w-full truncate text-sm font-semibold sm:order-none sm:w-auto sm:min-w-0 sm:flex-1 sm:text-lg"
          title={edital.filename}>
          {edital.filename}
        </h1>
        {!indexDocked && (
          <Button
            variant="quiet"
            className="px-3"
            aria-haspopup="dialog"
            onClick={() => setIndexOpen(true)}
          >
            Índice
          </Button>
        )}
        <Button
          variant="quiet"
          className="px-3"
          aria-haspopup="dialog"
          onClick={() => setReportOpen(true)}
        >
          Conferência{attention > 0 && ` (${attention})`}
        </Button>
        <search className="flex w-full items-center gap-1 sm:w-auto">
          <input
            ref={searchInput}
            type="search"
            name="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                step(event.shiftKey ? -1 : 1);
              }
            }}
            aria-label="Buscar no edital"
            placeholder="Buscar no edital"
            className="min-h-11 min-w-0 flex-1 rounded-md border border-edge bg-white px-3 placeholder:text-ink-faint sm:w-56"
          />
          <span
            role="status"
            className="text-center text-sm text-ink-soft tabular-nums sm:min-w-20"
          >
            {deferredQuery.trim().length < 2
              ? ""
              : matches.length
                ? `${current + 1} de ${matches.length}`
                : "Nada achado"}
          </span>
          <Button
            variant="quiet"
            className={`px-3 ${matches.length ? "" : "max-sm:hidden"}`}
            aria-label="Resultado anterior"
            disabled={!matches.length}
            onClick={() => step(-1)}
          >
            ↑
          </Button>
          <Button
            variant="quiet"
            className={`px-3 ${matches.length ? "" : "max-sm:hidden"}`}
            aria-label="Próximo resultado"
            disabled={!matches.length}
            onClick={() => step(1)}
          >
            ↓
          </Button>
        </search>
      </header>
      <div className="flex min-h-0 flex-1">
        {indexDocked && (
          <aside className="w-72 shrink-0 overflow-y-auto border-r border-fold xl:w-80">{index}</aside>
        )}
        <div
          ref={scroller}
          role="region"
          aria-label="Texto integral"
          tabIndex={0}
          className="min-w-0 flex-1 overflow-y-auto bg-sheet"
        >
          <main className="mx-auto max-w-[50rem] px-1 pt-2 pb-24 sm:px-6">
            {warnings.length > 0 && (
              <div className="mx-2 mt-4 rounded-md bg-stamp-wash px-4 py-3 text-stamp sm:mx-3">
                {warnings.map((warning) => (
                  <p key={warning}>{warning}</p>
                ))}
              </div>
            )}
            {blocks.map((block) => (
              <BlockView
                key={block.id}
                block={block}
                depth={depths.get(block.id)!}
                matches={matchesByBlock.get(block.id)}
                currentMatch={currentMatch?.blockId === block.id ? currentMatch.index : null}
                active={block.id === activeId}
                scanned={scannedPages.has(block.page_start) || scannedPages.has(block.page_end)}
                onOpenSource={openSource}
              />
            ))}
          </main>
        </div>
        {wide && pdf && (
          <aside aria-label="PDF original" className="w-[44%] shrink-0 border-l border-fold">
            {pdf}
          </aside>
        )}
      </div>
      {!indexDocked && indexOpen && (
        <Modal
          label="Índice do edital"
          onClose={() => setIndexOpen(false)}
          className="m-0 h-dvh max-h-none w-[min(24rem,88vw)] max-w-none overflow-y-auto bg-desk"
        >
          <div className="flex items-center justify-between border-b border-fold px-5 py-2">
            <h2 className="text-lg font-bold">Índice</h2>
            <Button variant="quiet" className="px-3" onClick={() => setIndexOpen(false)}>
              Fechar
            </Button>
          </div>
          {index}
        </Modal>
      )}
      {!wide && pdf && (
        <Modal
          label="PDF original"
          onClose={closePdf}
          className="m-0 h-dvh max-h-none w-screen max-w-none"
        >
          {pdf}
        </Modal>
      )}
      {reportOpen && (
        <ReportDialog
          report={reading.report}
          onClose={() => setReportOpen(false)}
          onOpenPage={(page) => {
            setReportOpen(false);
            openPdf(page);
          }}
        />
      )}
    </div>
  );
}

export function ReaderPage() {
  const id = Number(useParams().id);
  const document = useQuery({
    queryKey: ["documents", id],
    queryFn: () => getDocument(id),
    refetchInterval: (query) => (query.state.data && isActive(query.state.data) ? 700 : false),
  });
  const done = document.data?.job.status === "done";
  const reading = useQuery({
    queryKey: ["reading", id],
    queryFn: () => getReading(id),
    enabled: done,
    staleTime: Infinity,
  });

  if (document.data && reading.data) {
    return <ReaderView key={id} document={document.data} reading={reading.data} />;
  }
  const error = document.error ?? reading.error;
  return (
    <main className="mx-auto max-w-2xl px-4 py-12">
      <Link to="/" className="text-pen underline underline-offset-4">
        Editais
      </Link>
      <h1 className="mt-4 text-2xl font-bold wrap-anywhere">
        {document.data?.filename ?? "Edital"}
      </h1>
      <div className="mt-4">
        {error ? (
          <p role="alert" className="text-stamp">
            {error.message}
          </p>
        ) : document.data?.job.status === "failed" ? (
          <p className="text-stamp">
            A leitura falhou. {document.data.job.error} Volte para a lista para tentar de novo.
          </p>
        ) : document.data && !done ? (
          <JobProgress job={document.data.job} />
        ) : (
          <p role="status">Carregando o edital…</p>
        )}
      </div>
    </main>
  );
}

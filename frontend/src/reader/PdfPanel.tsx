import { useEffect, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/TextLayer.css";
import type { Block, Reading } from "../api/client";
import { Button } from "../components/Button";

// Precisa ficar no mesmo módulo que usa o react-pdf.
pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url,
).toString();

const OPTIONS = {
  cMapUrl: "/pdfjs/cmaps/",
  iccUrl: "/pdfjs/iccs/",
  standardFontDataUrl: "/pdfjs/standard_fonts/",
  wasmUrl: "/pdfjs/wasm/",
};
const ZOOMS = [1, 1.25, 1.5, 2, 3];

export default function PdfPanel({
  url,
  pages,
  page,
  block,
  onPageChange,
  onClose,
}: {
  url: string;
  pages: Reading["pages"];
  page: number;
  block: Block | undefined;
  onPageChange: (page: number) => void;
  onClose: () => void;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const [width, setWidth] = useState(0);
  const [zoom, setZoom] = useState(0);
  const [renderedPage, setRenderedPage] = useState<number | null>(null);
  const size = pages[page - 1];
  const fragments = block?.fragments.filter((fragment) => fragment.page === page) ?? [];

  useEffect(() => heading.current?.focus({ preventScroll: true }), []);

  useEffect(() => {
    const element = scroller.current;
    if (!element) return;
    let timer: number;
    const observer = new ResizeObserver(() => {
      clearTimeout(timer);
      timer = window.setTimeout(() => setWidth(element.clientWidth - 24), width ? 150 : 0);
    });
    observer.observe(element);
    return () => {
      clearTimeout(timer);
      observer.disconnect();
    };
  }, [width]);

  useEffect(() => {
    if (renderedPage !== page) return;
    const target = scroller.current?.querySelector("[data-highlight]");
    if (target) target.scrollIntoView({ block: "center", inline: "nearest" });
    else scroller.current?.scrollTo({ top: 0 });
  }, [renderedPage, page, block, zoom]);

  return (
    <div className="flex h-full flex-col bg-desk">
      <div className="flex items-center border-b sm:gap-1 border-fold bg-sheet px-3 py-1.5">
        <h2
          ref={heading}
          tabIndex={-1}
          className="mr-auto whitespace-nowrap font-semibold tabular-nums outline-none"
          aria-live="polite"
        >
          Página {page} de {pages.length}
        </h2>
        <Button
          variant="quiet"
          className="min-w-10 px-2 sm:px-3"
          aria-label="Página anterior"
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
        >
          ←
        </Button>
        <Button
          variant="quiet"
          className="min-w-10 px-2 sm:px-3"
          aria-label="Próxima página"
          disabled={page >= pages.length}
          onClick={() => onPageChange(page + 1)}
        >
          →
        </Button>
        <Button
          variant="quiet"
          className="min-w-10 px-2 sm:px-3"
          aria-label="Diminuir o PDF"
          disabled={zoom === 0}
          onClick={() => setZoom(zoom - 1)}
        >
          −
        </Button>
        <Button
          variant="quiet"
          className="min-w-10 px-2 sm:px-3"
          aria-label="Aumentar o PDF"
          disabled={zoom === ZOOMS.length - 1}
          onClick={() => setZoom(zoom + 1)}
        >
          +
        </Button>
        <Button variant="quiet" className="min-w-10 px-2 sm:px-3" onClick={onClose}>
          Fechar
        </Button>
      </div>
      <div
        ref={scroller}
        tabIndex={0}
        role="region"
        aria-label="Página do PDF"
        className="min-h-0 flex-1 overflow-auto p-3"
      >
        {width > 0 && (
          <Document
            file={url}
            options={OPTIONS}
            suspense={false}
            loading={<p role="status">Abrindo o PDF…</p>}
            error={
              <p role="alert" className="text-stamp">
                Não foi possível abrir o PDF.
              </p>
            }
          >
            <div
              className="relative w-fit bg-white shadow-[0_0_0_1px_var(--color-fold)]"
              style={size && { aspectRatio: `${size.width} / ${size.height}` }}
            >
              <Page
                pageNumber={page}
                width={width * ZOOMS[zoom]!}
                renderAnnotationLayer={false}
                onRenderSuccess={() => setRenderedPage(page)}
                loading={<p className="p-4">Desenhando a página…</p>}
                error={<p className="p-4 text-stamp">Não foi possível mostrar esta página.</p>}
              />
              {size &&
                renderedPage === page &&
                fragments.map(({ bbox: [x0, top, x1, bottom] }, index) => (
                  <div
                    key={index}
                    data-highlight
                    className="pointer-events-none absolute z-10 rounded-sm bg-marker/45 mix-blend-multiply"
                    style={{
                      left: `${((x0 - 3) / size.width) * 100}%`,
                      top: `${((top - 2) / size.height) * 100}%`,
                      width: `${((x1 - x0 + 6) / size.width) * 100}%`,
                      height: `${((bottom - top + 4) / size.height) * 100}%`,
                    }}
                  />
                ))}
            </div>
          </Document>
        )}
      </div>
    </div>
  );
}

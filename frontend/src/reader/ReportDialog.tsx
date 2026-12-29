import type { Notice, Reading } from "../api/client";
import { Button } from "../components/Button";
import { Modal } from "../components/Modal";

const groups: { kind: Notice["kind"]; title: string }[] = [
  { kind: "damaged", title: "Arquivo danificado" },
  { kind: "ocr", title: "Páginas escaneadas" },
  { kind: "numbering", title: "Numeração" },
  { kind: "image", title: "Imagens" },
  { kind: "link", title: "Links que levam a outro endereço" },
  { kind: "blank_page", title: "Páginas em branco" },
];

function PageButton({ page, onOpen }: { page: number; onOpen: (page: number) => void }) {
  return (
    <button
      type="button"
      onClick={() => onOpen(page)}
      className="min-h-8 shrink-0 rounded px-1 font-semibold text-pen tabular-nums underline underline-offset-2 hover:bg-pen-wash"
    >
      Página {page}
    </button>
  );
}

export function ReportDialog({
  report,
  onOpenPage,
  onClose,
}: {
  report: Reading["report"];
  onOpenPage: (page: number) => void;
  onClose: () => void;
}) {
  const lost = report.pages.filter((page) => page.lost.length);
  return (
    <Modal
      label="Conferência da leitura"
      onClose={onClose}
      className="m-auto max-h-[calc(100dvh-2rem)] w-[min(42rem,calc(100vw-2rem))] overflow-y-auto rounded-xl bg-sheet p-5 sm:p-7"
    >
      <h2 className="text-2xl font-bold">Conferência da leitura</h2>
      <p className="mt-2 text-lg">
        {lost.length === 0
          ? "Todo o texto encontrado no PDF está na leitura."
          : `${report.percent.toLocaleString("pt-BR")}% do texto do PDF está na leitura. O que faltou aparece abaixo.`}
      </p>
      <p className="mt-1 text-ink-soft">
        A conferência é de texto: não garante que cada item foi separado no lugar certo. Na dúvida,
        vale o PDF.
      </p>
      {lost.length > 0 && (
        <section className="mt-6">
          <h3 className="text-lg font-semibold text-stamp">Texto que não entrou na leitura</h3>
          <ul className="mt-2 space-y-2">
            {lost.map((page) => (
              <li key={page.page} className="flex items-baseline gap-3">
                <PageButton page={page.page} onOpen={onOpenPage} />
                <span className="font-serif wrap-anywhere">{page.lost.join(" ")}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {groups.map(({ kind, title }) => {
        const notices = report.notices.filter((notice) => notice.kind === kind);
        if (!notices.length) return null;
        return (
          <section key={kind} className="mt-6">
            <h3 className="text-lg font-semibold">{title}</h3>
            <ul className="mt-2 space-y-2">
              {notices.map((notice, index) => (
                <li key={index} className="flex items-baseline gap-3">
                  {notice.page && <PageButton page={notice.page} onOpen={onOpenPage} />}
                  <span className="min-w-0 wrap-anywhere">{notice.message}</span>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
      <div className="mt-7 flex justify-end">
        <Button onClick={onClose}>Fechar</Button>
      </div>
    </Modal>
  );
}

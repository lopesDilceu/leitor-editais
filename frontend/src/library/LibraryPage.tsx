import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link } from "react-router";
import {
  deleteDocument,
  type EditalDocument,
  isActive,
  listDocuments,
  retryDocument,
  uploadDocument,
} from "../api/client";
import { Button } from "../components/Button";
import { Modal } from "../components/Modal";
import { JobProgress } from "./JobProgress";

const dateFormat = new Intl.DateTimeFormat("pt-BR", { dateStyle: "long" });

interface UploadNote {
  key: string;
  filename: string;
  text: string;
  tone: "error" | "info";
  documentId?: number;
}

function UploadArea() {
  const queryClient = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [notes, setNotes] = useState<UploadNote[]>([]);

  const upload = useMutation({
    mutationFn: async (files: File[]) => {
      setNotes([]);
      for (const [index, file] of files.entries()) {
        const note = { key: `${index}-${file.name}`, filename: file.name };
        try {
          const { document, duplicate } = await uploadDocument(file);
          if (duplicate) {
            const text = "já estava na lista e não foi lido de novo.";
            setNotes((all) => [...all, { ...note, text, tone: "info", documentId: document.id }]);
          }
        } catch (error) {
          setNotes((all) => [...all, { ...note, text: (error as Error).message, tone: "error" }]);
        }
        await queryClient.invalidateQueries({ queryKey: ["documents"] });
      }
    },
  });

  const send = (files: FileList | null) => {
    if (files?.length && !upload.isPending) upload.mutate([...files]);
  };

  return (
    <section aria-label="Enviar edital">
      <div
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          send(event.dataTransfer.files);
        }}
        className={`flex flex-col items-start gap-4 rounded-lg border border-dashed p-5 sm:flex-row sm:items-center sm:p-6 ${dragging ? "border-pen bg-pen-wash" : "border-edge bg-sheet"}`}
      >
        <Button
          variant="primary"
          className="min-h-12 px-6 text-lg"
          disabled={upload.isPending}
          onClick={() => input.current?.click()}
        >
          {upload.isPending ? "Enviando…" : "Enviar edital em PDF"}
        </Button>
        <p className="text-ink-soft">
          <span className="hidden sm:inline">Ou arraste o arquivo até aqui. </span>O PDF fica só
          neste computador.
        </p>
        <input
          ref={input}
          type="file"
          accept="application/pdf,.pdf"
          multiple
          hidden
          onChange={(event) => {
            send(event.target.files);
            event.target.value = "";
          }}
        />
      </div>
      <ul aria-live="polite" className="mt-3 space-y-2">
        {notes.map((note) => (
          <li
            key={note.key}
            className={`rounded-md px-4 py-3 wrap-anywhere ${note.tone === "error" ? "bg-stamp-wash text-stamp" : "bg-pen-wash text-ink"}`}
          >
            <strong>{note.filename}</strong>
            {note.tone === "error" ? ": " : " "}
            {note.text}{" "}
            {note.documentId && (
              <Link to={`/editais/${note.documentId}`} className="text-pen underline">
                Abrir
              </Link>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function DocumentRow({ document }: { document: EditalDocument }) {
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["documents"] });
  const remove = useMutation({ mutationFn: () => deleteDocument(document.id), onSuccess: refresh });
  const retry = useMutation({ mutationFn: () => retryDocument(document.id), onSuccess: refresh });
  const { job } = document;
  const error = remove.error ?? retry.error;

  return (
    <li className="py-5">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1 basis-64">
          <h2 className="text-xl font-semibold wrap-anywhere">
            {job.status === "done" ? (
              <Link
                to={`/editais/${document.id}`}
                className="text-pen underline decoration-1 underline-offset-4 hover:decoration-2"
              >
                {document.filename}
              </Link>
            ) : (
              document.filename
            )}
          </h2>
          <p className="mt-1 text-ink-faint tabular-nums">
            {document.page_count} {document.page_count === 1 ? "página" : "páginas"}, enviado em{" "}
            {dateFormat.format(new Date(document.created_at))}
          </p>
        </div>
        <div className="flex gap-2">
          {job.status === "failed" && (
            <Button disabled={retry.isPending} onClick={() => retry.mutate()}>
              Tentar de novo
            </Button>
          )}
          {job.status !== "processing" && (
            <Button
              variant="quiet"
              aria-label={`Excluir ${document.filename}`}
              onClick={() => setConfirming(true)}
            >
              Excluir
            </Button>
          )}
        </div>
      </div>
      {isActive(document) && (
        <div className="mt-3">
          <JobProgress job={job} />
        </div>
      )}
      {job.status === "failed" && (
        <p className="mt-2 text-stamp">A leitura falhou. {job.error}</p>
      )}
      {error && (
        <p role="alert" className="mt-2 text-stamp">
          {error.message}
        </p>
      )}
      {confirming && (
        <Modal
          label="Excluir edital"
          onClose={() => setConfirming(false)}
          className="m-auto w-[min(28rem,calc(100vw-2rem))] rounded-xl bg-sheet p-6"
        >
          <h2 className="text-xl font-bold">Excluir este edital?</h2>
          <p className="mt-2 wrap-anywhere">
            O PDF “{document.filename}” e a leitura dele serão apagados do aplicativo.
          </p>
          <div className="mt-6 flex flex-wrap justify-end gap-2">
            <Button onClick={() => setConfirming(false)}>Cancelar</Button>
            <Button
              variant="danger"
              onClick={() => {
                setConfirming(false);
                remove.mutate();
              }}
            >
              Excluir edital
            </Button>
          </div>
        </Modal>
      )}
    </li>
  );
}

export function LibraryPage() {
  const documents = useQuery({
    queryKey: ["documents"],
    queryFn: listDocuments,
    refetchInterval: (query) => (query.state.data?.some(isActive) ? 700 : false),
  });

  return (
    <main className="mx-auto max-w-3xl px-4 py-8 sm:py-14">
      <title>Leitor de Editais</title>
      <h1 className="text-3xl font-bold tracking-tight">Leitor de Editais</h1>
      <p className="mt-2 mb-8 max-w-prose text-lg text-ink-soft">
        O edital inteiro organizado por item, sempre ligado à página de onde veio.
      </p>
      <UploadArea />
      <div className="mt-8">
        {documents.isPending && <p role="status">Carregando os editais…</p>}
        {documents.isError && (
          <div role="alert" className="rounded-md bg-stamp-wash px-4 py-3 text-stamp">
            <p>{documents.error.message}</p>
            <Button className="mt-3" onClick={() => documents.refetch()}>
              Tentar de novo
            </Button>
          </div>
        )}
        {documents.data?.length === 0 && (
          <p className="text-ink-soft">Nenhum edital ainda. Envie o primeiro para começar.</p>
        )}
        {!!documents.data?.length && (
          <ul className="divide-y divide-fold border-t border-fold">
            {documents.data.map((document) => (
              <DocumentRow key={document.id} document={document} />
            ))}
          </ul>
        )}
      </div>
    </main>
  );
}

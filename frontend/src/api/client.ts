import createClient from "openapi-fetch";
import type { components, paths } from "./schema";

export type EditalDocument = components["schemas"]["DocumentOut"];
export type Reading = components["schemas"]["Reading"];
export type Block = components["schemas"]["Block"];
export type Table = components["schemas"]["Table"];
export type Notice = components["schemas"]["Notice"];

const api = createClient<paths>({ baseUrl: window.location.origin });

/** Devolve os dados ou lança um erro com a mensagem que veio do servidor. */
async function unwrap<T>(
  request: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  let result;
  try {
    result = await request;
  } catch {
    throw new Error("Não foi possível falar com o servidor. Confira se o container está rodando.");
  }
  if (result.response.ok) return result.data as T;
  const detail = (result.error as { detail?: unknown } | undefined)?.detail;
  throw new Error(
    typeof detail === "string"
      ? detail
      : `O servidor respondeu com erro ${result.response.status}.`,
  );
}

const byId = (id: number) => ({ params: { path: { document_id: id } } });

export const listDocuments = () => unwrap(api.GET("/api/documents"));
export const getDocument = (id: number) => unwrap(api.GET("/api/documents/{document_id}", byId(id)));
// O openapi-fetch perde o tipo de tupla de `bbox`; o formato é o mesmo.
export const getReading = (id: number) =>
  unwrap(api.GET("/api/documents/{document_id}/reading", byId(id))) as Promise<unknown> as Promise<Reading>;
export const deleteDocument = (id: number) =>
  unwrap(api.DELETE("/api/documents/{document_id}", byId(id)));
export const retryDocument = (id: number) =>
  unwrap(api.POST("/api/documents/{document_id}/retry", byId(id)));

export const uploadDocument = (file: File) =>
  unwrap(
    api.POST("/api/documents", {
      body: { file: file as unknown as string },
      bodySerializer: () => {
        const form = new FormData();
        form.append("file", file);
        return form;
      },
    }),
  );

export const pdfUrl = (id: number) => `/api/documents/${id}/pdf`;

export const isActive = (document: EditalDocument) =>
  document.job.status === "queued" || document.job.status === "processing";

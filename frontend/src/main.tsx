import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, Link, RouterProvider } from "react-router";
import "./index.css";
import { LibraryPage } from "./library/LibraryPage";
import { ReaderPage } from "./reader/ReaderPage";

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: 1 } } });

function NotFound() {
  return (
    <main className="mx-auto max-w-2xl px-4 py-16">
      <h1 className="text-2xl font-bold">Página não encontrada</h1>
      <Link to="/" className="mt-4 inline-block text-pen underline">
        Voltar para os editais
      </Link>
    </main>
  );
}

const router = createBrowserRouter([
  { path: "/", element: <LibraryPage /> },
  { path: "/editais/:id", element: <ReaderPage /> },
  { path: "*", element: <NotFound /> },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);

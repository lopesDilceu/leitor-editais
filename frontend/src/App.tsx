import { useQuery } from "@tanstack/react-query";
import { api } from "./api/client";

function ServerStatus() {
  const health = useQuery({
    queryKey: ["health"],
    queryFn: async () => {
      const { data, response } = await api.GET("/api/health");
      if (!data) throw new Error(`O servidor respondeu com erro ${response.status}.`);
      return data;
    },
    retry: 1,
  });

  if (health.isPending) return <p role="status">Verificando o servidor…</p>;

  if (health.isError) {
    return (
      <div role="alert" className="text-red-800">
        <p>Não foi possível falar com o servidor. Confira se o container está rodando.</p>
        <button
          type="button"
          onClick={() => health.refetch()}
          className="mt-3 min-h-11 rounded-md border border-red-800 px-4 font-medium hover:bg-red-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-red-800"
        >
          Tentar de novo
        </button>
      </div>
    );
  }

  return <p role="status">Servidor funcionando, versão {health.data.version}.</p>;
}

export function App() {
  return (
    <div className="min-h-dvh bg-stone-50 text-stone-900">
      <header className="border-b border-stone-300 bg-white">
        <div className="mx-auto max-w-4xl px-4 py-4">
          <h1 className="text-xl font-semibold text-teal-900">Leitor de Editais</h1>
        </div>
      </header>
      <main className="mx-auto max-w-4xl px-4 py-10">
        <h2 className="text-2xl font-semibold">Nenhum edital ainda</h2>
        <p className="mt-2 max-w-prose text-stone-700">
          O envio de PDFs ainda não está disponível nesta versão.
        </p>
        <div className="mt-8 border-t border-stone-300 pt-4 text-stone-700">
          <ServerStatus />
        </div>
      </main>
    </div>
  );
}

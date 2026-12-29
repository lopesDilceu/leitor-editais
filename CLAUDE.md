# Leitor de Editais

App pessoal, em português do Brasil, que lê PDFs de editais de concurso.

**Princípio central:** todo conteúdo do PDF vira um bloco com ID e página; todo dado
extraído aponta para os blocos de origem; o que não foi usado aparece para o usuário.
Na dúvida, mostrar o texto original em vez de adivinhar.

## Comandos

- Subir: `docker compose up --build -d --wait`
- Testes do backend: `docker build --target test .` (para rodar de novo sem mudanças, `--no-cache-filter test`)
- Tipos e build do frontend: `docker build --target frontend .`
- Frontend com recarga: com o container no ar na porta 8000, `cd frontend && npm install && npm run gen:api && npm run dev`

## Fases

1 base Docker; 2 leitura do PDF (sem IA); 3 tela de leitura, com upload e jobs; 4 IA;
5 cobertura e validação; 6 tela de resumo. Uma por vez: ao fim, testar, subir, verificar
e esperar o OK do usuário.

## Decisões

- Um só container e um só processo Uvicorn: o worker de jobs roda dentro dele.
- `src/api/schema.d.ts` é gerado do OpenAPI no build e não vai para o git.
- TypeScript 5: o `openapi-typescript` 7 não aceita versões maiores.
- `data/` e `samples/` têm `.gitkeep` porque o Docker criaria `data/` como root,
  e o usuário 1000 do container não conseguiria gravar.
- `DATA_DIR` é fixado no `compose.yaml`: é caminho interno, e um valor no `.env` impediria o app de subir.
- Rotas `/api/*` desconhecidas devolvem JSON 404; as demais devolvem o `index.html`.
- SQLite em modo WAL, para a API ler enquanto o worker grava.

## Regras

- Commits: nunca incluir linha de coautoria (`Co-Authored-By`) nem outra atribuição a IA.
- Não usar PyMuPDF, LangChain, banco vetorial, Redis nem serviço pago obrigatório.
- Testes automáticos nunca chamam IA real; usar um provedor falso.
- Nunca pedir chaves no chat. Avisar antes de qualquer chamada paga.
- Consultar a documentação oficial atual antes de integrar cada API de IA.
- Fora do escopo por ora: login, retificações, chat e deploy.
- Não ler nem alterar outros projetos em `~/code`, nem parar containers de outros projetos.

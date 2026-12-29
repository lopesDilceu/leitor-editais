# Leitor de Editais

App pessoal, em português do Brasil, que lê PDFs de editais de concurso.

**Princípio central:** todo conteúdo do PDF vira um bloco com ID e página; todo dado
extraído aponta para os blocos de origem; o que não foi usado aparece para o usuário.
Na dúvida, mostrar o texto original em vez de adivinhar.

## Comandos

- Subir: `docker compose up --build -d --wait`
- Testes do backend: `docker build --target test .` (para rodar de novo sem mudanças, `--no-cache-filter test`)
- Ler um PDF: `./read-edital samples/x.pdf` (com o container no ar; grava em `data/readings/`)
- Testes, tipos e build do frontend: `docker build --target frontend .`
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
- A leitura fica em `backend/app/reading`: `layout` (linhas, colunas, tabelas), `numbering`
  (forma e sequência dos números), `structure` (blocos), `fidelity` e `pipeline`.
- Um número só vira item se continuar a sequência: linhas quebradas começam com remissões
  como "1.1.3 deste anexo". Números pulados ou fora de ordem viram avisos no relatório.
- A fidelidade compara os blocos com o texto do PDFium, e não do pdfplumber que os gerou,
  para um erro de extração não se repetir nos dois lados. Ela mede texto, não estrutura:
  ao mexer na leitura, confira também títulos e tabelas dos PDFs de `samples/`.
- `Fragment` guarda o texto de cada bloco por página. O cabeçalho repetido de uma tabela
  sai da tabela unida, mas continua no fragmento.
- No OCR, o que o Tesseract não vê não aparece como perda; por isso toda página lida assim
  gera aviso. Tabelas escaneadas viram linhas de texto.
- Cada PDF é lido em um processo filho (`app/worker.py`): a API não trava e um PDF defeituoso
  não derruba o servidor. Job interrompido por reinício é retomado uma vez; na segunda, falha.
- O `Reading` fica como JSON em `documents.reading`. O PDF fica em `data/pdfs/<sha256>.pdf`.
- As tabelas do banco são criadas com `create_all`, sem migrações: mudar uma tabela que já
  existe exige escrever a alteração à mão.
- Na interface, fonte com serifa é texto do edital e sem serifa é texto do app; amarelo
  (`marker`) só marca trecho de origem ou resultado de busca. Cores em `src/index.css`.
- O trecho aberto no PDF fica no endereço (`?page=3&block=b0041`).
- `frontend/public/pdfjs` é copiado do `pdfjs-dist` no build; sem os decodificadores dali,
  páginas escaneadas podem aparecer em branco.
- SQLite em modo WAL, para a API ler enquanto o worker grava.

## Regras

- Código sempre em inglês: identificadores, valores internos, nomes de arquivos e de testes.
  Só os comentários ficam em português, assim como os textos que o usuário lê.
- Mensagens de commit em inglês.
- Commits: nunca incluir linha de coautoria (`Co-Authored-By`) nem outra atribuição a IA.
- Não usar PyMuPDF, LangChain, banco vetorial, Redis nem serviço pago obrigatório.
- Testes automáticos nunca chamam IA real; usar um provedor falso.
- Nunca pedir chaves no chat. Avisar antes de qualquer chamada paga.
- Consultar a documentação oficial atual antes de integrar cada API de IA.
- Fora do escopo por ora: login, retificações, chat e deploy.
- Não ler nem alterar outros projetos em `~/code`, nem parar containers de outros projetos.

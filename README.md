# Leitor de Editais

App web pessoal que recebe o PDF de um edital de concurso público e apresenta as
informações de forma prática, sempre ligadas à página de origem.

Em construção: já lê o PDF pelo terminal; a interface ainda mostra só a tela inicial.

## Usar

Requer Docker com Compose.

```bash
docker compose up --build
```

Abra http://localhost:8000. O app só aceita conexões deste computador.

Para trocar a porta, copie `.env.example` para `.env` e altere `APP_PORT`.

O banco de dados fica em `./data`. Para fazer backup, pare o app e copie essa pasta.

## Ler um edital pelo terminal

Com o app no ar:

```bash
./read-edital samples/edital.pdf
```

Mostra o relatório de fidelidade e grava em `data/readings/` o JSON com os blocos e o
relatório. Páginas escaneadas passam por OCR, que pode errar: confira números no PDF.

## Testar

```bash
docker build --target test .
```

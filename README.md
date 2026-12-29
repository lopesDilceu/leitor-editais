# Leitor de Editais

App web pessoal que recebe o PDF de um edital de concurso público e apresenta as
informações de forma prática, sempre ligadas à página de origem.

Em construção: por enquanto há só a base (API, interface inicial e Docker).

## Usar

Requer Docker com Compose.

```bash
docker compose up --build
```

Abra http://localhost:8000. O app só aceita conexões deste computador.

Para trocar a porta, copie `.env.example` para `.env` e altere `APP_PORT`.

O banco de dados fica em `./data`. Para fazer backup, pare o app e copie essa pasta.

## Testar

```bash
docker build --target test .
```

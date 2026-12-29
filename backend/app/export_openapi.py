"""Imprime o OpenAPI da API, usado para gerar os tipos TypeScript."""

import json

from app.main import create_app

if __name__ == "__main__":
    print(json.dumps(create_app().openapi(), ensure_ascii=False, indent=2))

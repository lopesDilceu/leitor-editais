"""Lê um PDF e grava o JSON dos blocos e o relatório de fidelidade.

Uso: python -m app.read edital.pdf [--out pasta]
     python -m app.read - --name edital.pdf < edital.pdf
"""

import argparse
import sys
import tempfile
from collections import Counter
from pathlib import Path

from app.config import Settings
from app.reading.models import Reading, ReadingError
from app.reading.pipeline import read_pdf


def render_report(reading: Reading) -> str:
    report = reading.report
    kinds = Counter(b.type for b in reading.blocks if not b.is_noise)
    noise = Counter(b.text for b in reading.blocks if b.is_noise)
    lost = [p for p in report.pages if p.lost]
    extra = [p for p in report.pages if p.extra]
    respaced = [p for p in report.pages if p.respaced]
    out = [
        f"# Relatório de fidelidade: {reading.filename}",
        "",
        f"- Texto preservado: {report.percent:.3f}%",
        f"- Páginas: {len(reading.pages)} ({sum(p.ocr for p in reading.pages)} por OCR)",
        f"- Caracteres no PDF: {sum(p.raw_chars for p in report.pages)}",
        f"- Caracteres perdidos: {sum(p.lost_chars for p in report.pages)}",
        "- Blocos: " + ", ".join(f"{n} {k}" for k, n in kinds.most_common()),
        "",
        "## Texto perdido",
        "",
        *([f"- Página {p.page}: {' '.join(p.lost)}" for p in lost] or ["Nada se perdeu."]),
        "",
        "## Texto a mais nos blocos",
        "",
        *([f"- Página {p.page}: {' '.join(p.extra)}" for p in extra] or ["Nada foi acrescentado."]),
        "",
        "## Palavras com espaçamento diferente (nenhum caractere perdido)",
        "",
        *([f"- Página {p.page}: {' '.join(p.respaced)}" for p in respaced] or ["Nenhuma."]),
        "",
        "## Cabeçalhos e rodapés marcados como ruído",
        "",
        *([f"- {n}x {text}" for text, n in noise.most_common()] or ["Nenhum."]),
        "",
        "## Pontos para conferir",
        "",
        *(
            [f"- {f'Página {n.page}: ' if n.page else ''}{n.message}" for n in report.notices]
            or ["Nenhum."]
        ),
        "",
    ]
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description="Lê um edital em PDF, sem IA.")
    parser.add_argument("pdf", help="caminho do PDF, ou - para ler da entrada padrão")
    parser.add_argument("--name", help="nome do arquivo quando a entrada é -")
    parser.add_argument("--out", type=Path, help="pasta de saída (padrão: readings/ nos dados)")
    args = parser.parse_args()
    out = args.out or Settings().data_dir / "readings"
    name = Path(args.name or (args.pdf if args.pdf != "-" else "edital.pdf")).name

    def progress(stage: str, done: int, total: int) -> None:
        if sys.stderr.isatty() or done == total:
            print(f"\r{stage}: {done}/{total}", end="\n" if done == total else "", file=sys.stderr)

    try:
        if args.pdf == "-":
            with tempfile.NamedTemporaryFile(suffix=".pdf") as file:
                file.write(sys.stdin.buffer.read())
                file.flush()
                reading = read_pdf(Path(file.name), name, progress)
        else:
            path = Path(args.pdf)
            if not path.is_file():
                raise ReadingError(f"Arquivo não encontrado: {path}")
            reading = read_pdf(path, name, progress)
    except ReadingError as error:
        print(f"Erro: {error}", file=sys.stderr)
        return 1

    out.mkdir(parents=True, exist_ok=True)
    stem = Path(name).stem
    (out / f"{stem}.json").write_text(reading.model_dump_json(indent=2), encoding="utf-8")
    report = render_report(reading)
    (out / f"{stem}.report.md").write_text(report, encoding="utf-8")
    print(report)
    print(f"Arquivos em {out}: {stem}.json e {stem}.report.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())

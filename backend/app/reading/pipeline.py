import hashlib
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pdfplumber
import pikepdf
import pypdfium2
import pypdfium2.raw as pdfium_c

from app.reading.fidelity import compare
from app.reading.layout import mark_noise, read_layout
from app.reading.models import FidelityReport, Notice, Page, Reading, ReadingError
from app.reading.structure import build_blocks

# Etapa, páginas feitas e total.
Progress = Callable[[str, int, int], None]

# Página coberta por imagem com menos texto que isto é tratada como escaneada:
# o texto costuma ser só o carimbo de assinatura eletrônica.
SCAN_MAX_CHARS = 300


@dataclass(frozen=True)
class PdfInfo:
    page_count: int
    # A estrutura do arquivo estava quebrada e foi reconstruída.
    damaged: bool


def _ends_properly(path: Path) -> bool:
    with path.open("rb") as file:
        file.seek(max(0, path.stat().st_size - 2048))
        return b"%%EOF" in file.read()


def inspect_pdf(path: Path) -> PdfInfo:
    """Confere se o PDF pode ser lido; levanta ReadingError com o motivo."""
    with path.open("rb") as file:
        if b"%PDF-" not in file.read(1024):
            raise ReadingError("O arquivo não é um PDF.")
    try:
        with pikepdf.open(path) as pdf:
            if not pdf.pages:
                raise ReadingError("O PDF não tem páginas.")
            # O pikepdf conserta o arquivo calado, mesmo que faltem páginas.
            damaged = any("damaged" in str(w) or "reconstruct" in str(w) for w in pdf.get_warnings())
            if damaged and not _ends_properly(path):
                raise ReadingError("O PDF está incompleto, falta o final. Baixe o arquivo de novo.")
            return PdfInfo(len(pdf.pages), damaged)
    except pikepdf.PasswordError as error:
        raise ReadingError("O PDF tem senha. Envie uma cópia sem senha.") from error
    except pikepdf.PdfError as error:
        raise ReadingError("O PDF está corrompido e não pôde ser aberto.") from error


def _raw_texts(path: Path) -> list[str]:
    with pypdfium2.PdfDocument(path) as pdf:
        texts = []
        for page in pdf:
            textpage = page.get_textpage()
            texts.append(textpage.get_text_bounded())
            textpage.close()
            page.close()
        return texts


def _is_covered_by_image(path: Path, number: int) -> bool:
    with pypdfium2.PdfDocument(path) as pdf:
        page = pdf[number - 1]
        area = page.get_width() * page.get_height()
        for image in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE]):
            left, bottom, right, top = image.get_bounds()
            if (right - left) * (top - bottom) > 0.5 * area:
                return True
    return False


def _needs_ocr(path: Path, number: int, text: str) -> bool:
    chars = [c for c in text if not c.isspace()]
    if not chars:
        return True
    # Fontes sem mapa de caracteres viram símbolos sem sentido.
    broken = sum(c == "\ufffd" or "\ue000" <= c <= "\uf8ff" or ord(c) < 32 for c in chars)
    if broken / len(chars) > 0.2:
        return True
    return len(chars) < SCAN_MAX_CHARS and _is_covered_by_image(path, number)


def _is_blank(path: Path, number: int) -> bool:
    with pypdfium2.PdfDocument(path) as pdf:
        low, high = pdf[number - 1].render(scale=0.5).to_pil().convert("L").getextrema()
        return high - low < 16


def _run_ocr(source: Path, pages: list[int], folder: Path) -> Path:
    plain = folder / "unrestricted.pdf"
    with pikepdf.open(source) as pdf:  # o OCRmyPDF recusa PDF com restrição de edição
        pdf.save(plain)
    output = folder / "ocr.pdf"
    command = [
        sys.executable, "-m", "ocrmypdf", "--quiet", "--language", "por", "--force-ocr",
        "--rotate-pages", "--output-type", "pdf", "--optimize", "0",
        "--pages", ",".join(map(str, pages)), str(plain), str(output),
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        detail = result.stderr.strip().splitlines()[-1:] or ["sem detalhes"]
        raise ReadingError(f"Falha ao reconhecer o texto das páginas escaneadas: {detail[0]}")
    return output


def _image_notices(images: list[list[tuple[int, int, int, int]]], sizes) -> list[Notice]:
    """O leitor não vê o que está dentro de imagens; o usuário precisa saber."""
    count = Counter(box for page in images for box in set(page))
    repeated = {b for b, n in count.items() if n >= max(3, 0.3 * len(images))}
    notices = []
    if repeated:
        notices.append(
            Notice(
                kind="image",
                message=f"{len(repeated)} imagem(ns) se repetem nas páginas, como logotipos. "
                "O conteúdo delas não foi lido.",
            )
        )
    for number, (page, (width, height)) in enumerate(zip(images, sizes), start=1):
        big = [b for b in page if b not in repeated
               and (b[2] - b[0]) * (b[3] - b[1]) > 0.01 * width * height]
        if big:
            notices.append(
                Notice(
                    kind="image", page=number,
                    message=f"{len(big)} imagem(ns) nesta página podem ter texto que não foi lido.",
                )
            )
    return notices


def read_pdf(path: Path, filename: str | None = None, progress: Progress | None = None) -> Reading:
    progress = progress or (lambda stage, done, total: None)
    info = inspect_pdf(path)
    notices: list[Notice] = []
    with tempfile.TemporaryDirectory() as temporary:
        original = path
        if info.damaged:
            notices.append(
                Notice(
                    kind="damaged",
                    message="O arquivo está danificado e foi recuperado. Pode faltar conteúdo: "
                    "compare com o edital publicado ou baixe o arquivo de novo.",
                )
            )
            path = Path(temporary) / "repaired.pdf"
            with pikepdf.open(original) as pdf:
                pdf.save(path)
        source = path
        raw = _raw_texts(path)
        total = len(raw)
        ocr_pages, blank_pages = [], []
        for number, text in enumerate(raw, start=1):
            if not _needs_ocr(path, number, text):
                continue
            if _is_blank(path, number):
                blank_pages.append(number)
                notices.append(Notice(kind="blank_page", page=number, message="Página em branco."))
            else:
                ocr_pages.append(number)
        if ocr_pages:
            progress("Reconhecendo páginas escaneadas", 0, len(ocr_pages))
            source = _run_ocr(path, ocr_pages, Path(temporary))
            raw = _raw_texts(source)
            for number in ocr_pages:
                found = bool(raw[number - 1].strip())
                notices.append(
                    Notice(
                        kind="ocr", page=number,
                        message="Página escaneada, lida por reconhecimento de imagem. Pode haver "
                        "caracteres trocados, texto que não foi reconhecido e tabelas sem divisão "
                        "de colunas: confira números e quadros no PDF."
                        if found else "Nenhum texto foi reconhecido nesta página; confira no PDF.",
                    )
                )

        layouts, pages, images = [], [], []
        with pdfplumber.open(source) as pdf:
            for number, page in enumerate(pdf.pages, start=1):
                layouts.append(read_layout(page, number))
                pages.append(
                    Page(number=number, width=page.width, height=page.height, ocr=number in ocr_pages)
                )
                images.append(
                    [] if number in ocr_pages or number in blank_pages else
                    [tuple(round(i[k]) for k in ("x0", "top", "x1", "bottom")) for i in page.images]
                )
                # Endereços escondidos atrás de textos como "clique aqui".
                compact = "".join(raw[number - 1].split())
                for uri in dict.fromkeys(h["uri"] for h in page.hyperlinks if h.get("uri")):
                    visible = uri.removeprefix("mailto:").split("://")[-1].rstrip("/")
                    if visible not in compact:
                        notices.append(
                            Notice(kind="link", page=number, message=f"Link que não aparece no texto: {uri}")
                        )
                page.close()
                progress("Lendo páginas", number, total)

    progress("Montando blocos", total, total)
    mark_noise(layouts)
    blocks, numbering_notices = build_blocks(layouts)
    fidelity = compare(raw, blocks)
    notices += numbering_notices
    notices += _image_notices(images, [(p.width, p.height) for p in pages])
    raw_chars = sum(p.raw_chars for p in fidelity)
    lost_chars = sum(p.lost_chars for p in fidelity)
    return Reading(
        filename=filename or original.name,
        sha256=hashlib.sha256(original.read_bytes()).hexdigest(),
        pages=pages,
        blocks=blocks,
        report=FidelityReport(
            percent=round(100 * (1 - lost_chars / raw_chars), 3) if raw_chars else 0.0,
            pages=fidelity,
            notices=sorted(notices, key=lambda n: n.page or 0),
        ),
    )

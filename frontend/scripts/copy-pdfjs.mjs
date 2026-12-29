// Fontes, mapas de caracteres e decodificadores que o PDF.js busca por URL.
// Sem os decodificadores, muitos editais escaneados aparecem em branco.
import { cpSync } from "node:fs";
import { dirname, join } from "node:path";
import { createRequire } from "node:module";

const source = dirname(createRequire(import.meta.url).resolve("pdfjs-dist/package.json"));
for (const folder of ["cmaps", "iccs", "standard_fonts", "wasm"]) {
  cpSync(join(source, folder), join("public", "pdfjs", folder), { recursive: true });
}

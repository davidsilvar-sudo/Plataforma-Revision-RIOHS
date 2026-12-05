from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Iterable

import pymupdf4llm

try:
    import mammoth
    from markdownify import markdownify as html_to_markdown
except ImportError:
    mammoth = None
    html_to_markdown = None

SUPPORTED_EXTENSIONS = {'.pdf', '.docx'}

KEYWORDS_AD = (
    'alcohol', 'droga', 'drogas', 'estupefaciente', 'estupefacientes',
    'psicotrópico', 'psicotrópicos', 'sicotrópico', 'sicotrópicos',
    'intemperancia', 'screening', 'confirmatorio', 'contramuestra',
    'contra muestra', 'orina', 'sangre', 'saliva', 'fluido oral',
    'aleatorio', 'aleatoriedad', 'confidencialidad', 'resultado positivo',
    'resultado no negativo', 'laboratorio', 'test', 'testeo', 'examen',
    'accidente', 'incidente', 'sospecha fundada',
)


def limpiar_markdown(texto: str) -> str:
    texto = texto.replace('\r\n', '\n').replace('\r', '\n')
    texto = re.sub(r'[ \t]+\n', '\n', texto)
    texto = re.sub(r'\n{4,}', '\n\n\n', texto)
    return texto.strip() + '\n'


def convertir_pdf(ruta: Path) -> tuple[str, list[tuple[int, str]]]:
    print('Convirtiendo PDF a Markdown...')
    bloques = pymupdf4llm.to_markdown(str(ruta), page_chunks=True, show_progress=True)

    if isinstance(bloques, str):
        markdown = limpiar_markdown(bloques)
        return markdown, [(1, markdown)]

    salida: list[str] = []
    paginas: list[tuple[int, str]] = []

    for indice, bloque in enumerate(bloques, start=1):
        if isinstance(bloque, dict):
            texto = str(bloque.get('text', ''))
            metadata = bloque.get('metadata', {}) or {}
            pagina = metadata.get('page') or metadata.get('page_number') or metadata.get('page_num') or indice
        else:
            texto = str(bloque)
            pagina = indice

        try:
            pagina = int(pagina)
        except (TypeError, ValueError):
            pagina = indice

        texto = limpiar_markdown(texto)
        paginas.append((pagina, texto))
        salida.append(f'<!-- PÁGINA ORIGINAL: {pagina} -->\n\n{texto}')

    return limpiar_markdown('\n\n'.join(salida)), paginas


def convertir_word(ruta: Path) -> tuple[str, list[tuple[int, str]]]:
    if mammoth is None or html_to_markdown is None:
        raise RuntimeError(
            'Faltan dependencias para Word. Ejecute:\n'
            'python -m pip install mammoth markdownify'
        )

    print('Convirtiendo Word a Markdown...')
    with ruta.open('rb') as archivo:
        resultado = mammoth.convert_to_html(archivo)

    if resultado.messages:
        print('Advertencias de conversión Word:')
        for mensaje in resultado.messages:
            print(f'- {mensaje}')

    markdown = html_to_markdown(resultado.value, heading_style='ATX', bullets='-')
    markdown = limpiar_markdown(markdown)

    if not markdown.strip():
        raise ValueError('El documento Word no contiene texto extraíble.')

    return markdown, [(1, markdown)]


def extraer_contenido_ad(secciones: Iterable[tuple[int, str]]) -> tuple[str, int]:
    patron = re.compile(
        r'\b(' + '|'.join(re.escape(p) for p in sorted(KEYWORDS_AD, key=len, reverse=True)) + r')\b',
        re.IGNORECASE,
    )

    resultado = [
        '# Extracto temático de alcohol y drogas\n\n',
        'Este archivo reúne páginas o secciones con términos asociados a alcohol, drogas, controles, resultados, privacidad y medidas disciplinarias.\n\n',
    ]
    coincidencias = 0

    for referencia, texto in secciones:
        encontrados = sorted({m.group(0).lower() for m in patron.finditer(texto)})
        if not encontrados:
            continue

        coincidencias += 1
        resultado.append(f'## Referencia {referencia}\n\n')
        resultado.append(f"**Palabras clave detectadas:** {', '.join(encontrados)}\n\n")
        resultado.append(texto.strip())
        resultado.append('\n\n---\n\n')

    if coincidencias == 0:
        resultado.append('No se encontraron coincidencias. Revise si el archivo contiene texto digital o requiere OCR.\n')

    return limpiar_markdown(''.join(resultado)), coincidencias


def seleccionar_archivo() -> Path | None:
    try:
        from tkinter import Tk, filedialog
    except ImportError:
        return None

    raiz = Tk()
    raiz.withdraw()
    raiz.attributes('-topmost', True)
    archivo = filedialog.askopenfilename(
        title='Seleccionar RIOHS, política o procedimiento',
        filetypes=[
            ('Documentos compatibles', '*.pdf *.docx'),
            ('Archivos PDF', '*.pdf'),
            ('Documentos Word', '*.docx'),
        ],
    )
    raiz.destroy()
    return Path(archivo) if archivo else None


def procesar_documento(entrada: Path, carpeta_salida: Path | None = None, generar_extracto: bool = True) -> tuple[Path, Path | None]:
    entrada = entrada.expanduser().resolve()

    if not entrada.exists():
        raise FileNotFoundError(f'No se encontró el archivo:\n{entrada}')

    extension = entrada.suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError(f'Formato no compatible: {extension}. Solo se admiten PDF y DOCX.')

    salida_dir = carpeta_salida.expanduser().resolve() if carpeta_salida else entrada.parent
    salida_dir.mkdir(parents=True, exist_ok=True)

    if extension == '.pdf':
        markdown, secciones = convertir_pdf(entrada)
    else:
        markdown, secciones = convertir_word(entrada)

    nombre_base = entrada.stem
    ruta_markdown = salida_dir / f'{nombre_base}.md'
    ruta_markdown.write_text(markdown, encoding='utf-8')

    ruta_extracto: Path | None = None
    if generar_extracto:
        extracto, cantidad = extraer_contenido_ad(secciones)
        ruta_extracto = salida_dir / f'{nombre_base}_Extracto_A_D.md'
        ruta_extracto.write_text(extracto, encoding='utf-8')
        print(f'Secciones relevantes detectadas: {cantidad}')

    print('\nConversión finalizada.')
    print(f'Markdown generado:\n{ruta_markdown}')
    if ruta_extracto:
        print(f'\nExtracto A&D generado:\n{ruta_extracto}')

    return ruta_markdown, ruta_extracto


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description='Convierte archivos PDF o DOCX a Markdown para revisión RIOHS/A&D.')
    parser.add_argument('archivo', nargs='?', help='Ruta del archivo PDF o DOCX. Si se omite, se abre un selector gráfico.')
    parser.add_argument('-o', '--salida', type=Path, help='Carpeta de salida. Por defecto usa la carpeta del archivo original.')
    parser.add_argument('--sin-extracto', action='store_true', help='No generar el extracto temático A&D.')
    return parser


def main() -> int:
    parser = construir_parser()
    argumentos = parser.parse_args()

    archivo = Path(argumentos.archivo) if argumentos.archivo else seleccionar_archivo()
    if archivo is None:
        print('No se seleccionó ningún archivo.')
        return 1

    try:
        procesar_documento(
            entrada=archivo,
            carpeta_salida=argumentos.salida,
            generar_extracto=not argumentos.sin_extracto,
        )
        return 0
    except Exception as error:
        print('\nERROR:')
        print(error)
        return 1


if __name__ == '__main__':
    sys.exit(main())

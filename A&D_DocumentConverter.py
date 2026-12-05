from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path

import pymupdf
from docling.document_converter import DocumentConverter


EXTENSIONES_COMPATIBLES = {
    ".pdf",
    ".docx",
    ".pptx",
    ".xlsx",
    ".html",
    ".htm",
    ".md",
    ".txt",
}

NOMBRE_CARPETA_SALIDA = "Markdown"


def limpiar_ruta(texto: str) -> Path:
    """
    Limpia comillas y espacios de una ruta pegada desde Windows.
    """
    return Path(texto.strip().strip('"').strip("'"))


def buscar_archivos(carpeta: Path, carpeta_salida: Path) -> list[Path]:
    """
    Busca archivos compatibles de forma recursiva.

    Excluye:
    - La carpeta de salida Markdown.
    - Archivos temporales de Microsoft Office.
    """
    archivos: list[Path] = []

    for archivo in carpeta.rglob("*"):
        if not archivo.is_file():
            continue

        if carpeta_salida in archivo.parents:
            continue

        if archivo.name.startswith("~$"):
            continue

        if archivo.suffix.lower() in EXTENSIONES_COMPATIBLES:
            archivos.append(archivo)

    return sorted(archivos, key=lambda x: str(x).lower())


def nombre_salida_unico(archivo: Path) -> str:
    """
    Conserva el nombre original y agrega la extensión de origen para evitar
    colisiones entre archivos con el mismo nombre.

    Ejemplo:
    documento.pdf  -> documento_pdf.md
    documento.docx -> documento_docx.md
    """
    extension = archivo.suffix.lower().replace(".", "")
    return f"{archivo.stem}_{extension}.md"


def normalizar_texto(texto: str) -> str:
    """
    Limpia problemas básicos producidos por la extracción de texto:
    - Espacios al final de las líneas.
    - Exceso de líneas vacías.
    - Caracteres nulos.
    """
    texto = texto.replace("\x00", "")
    texto = "\n".join(linea.rstrip() for linea in texto.splitlines())
    texto = re.sub(r"\n{4,}", "\n\n\n", texto)

    return texto.strip()


def escapar_titulo_markdown(texto: str) -> str:
    """
    Evita que ciertos caracteres del nombre del archivo alteren
    innecesariamente el encabezado Markdown.
    """
    return texto.replace("\n", " ").strip()


def convertir_pdf_con_pymupdf(archivo: Path) -> str:
    """
    Convierte un PDF digital a Markdown utilizando PyMuPDF.

    No utiliza Docling, OCR, Hugging Face ni modelos externos.
    Por lo tanto, no requiere conexión a internet.

    Cada página se identifica mediante un encabezado Markdown.
    """
    secciones: list[str] = []

    titulo = escapar_titulo_markdown(archivo.stem)

    secciones.extend(
        [
            f"# {titulo}",
            "",
            f"> Archivo original: `{archivo.name}`",
            "",
        ]
    )

    with pymupdf.open(archivo) as documento:
        total_paginas = documento.page_count

        if total_paginas == 0:
            raise ValueError("El archivo PDF no contiene páginas.")

        paginas_con_texto = 0

        for numero_pagina, pagina in enumerate(documento, start=1):
            # sort=True intenta ordenar el texto de arriba hacia abajo
            # y de izquierda a derecha.
            texto = pagina.get_text("text", sort=True)
            texto = normalizar_texto(texto)

            secciones.append(f"## Página {numero_pagina}")
            secciones.append("")

            if texto:
                paginas_con_texto += 1
                secciones.append(texto)
            else:
                secciones.append(
                    "*No se detectó texto digital extraíble en esta página.*"
                )

            secciones.append("")

        if paginas_con_texto == 0:
            raise ValueError(
                "El PDF no contiene texto digital extraíble. "
                "Probablemente corresponde a un documento escaneado "
                "y requiere OCR."
            )

    return "\n".join(secciones).strip() + "\n"


def convertir_archivo_texto(archivo: Path) -> str:
    """
    Lee directamente archivos TXT y Markdown sin utilizar Docling.
    """
    texto = archivo.read_text(encoding="utf-8-sig", errors="replace")
    return normalizar_texto(texto) + "\n"


def convertir_con_docling(
    archivo: Path,
    converter: DocumentConverter,
) -> str:
    """
    Convierte archivos Word, PowerPoint, Excel y HTML mediante Docling.
    """
    resultado = converter.convert(str(archivo))
    markdown = resultado.document.export_to_markdown()

    if not markdown or not markdown.strip():
        raise ValueError("Docling no generó contenido Markdown.")

    return normalizar_texto(markdown) + "\n"


def convertir_archivo(
    archivo: Path,
    converter: DocumentConverter,
) -> tuple[str, str]:
    """
    Selecciona automáticamente el motor de conversión.

    Retorna:
    - Markdown generado.
    - Nombre del motor utilizado.
    """
    extension = archivo.suffix.lower()

    if extension == ".pdf":
        return convertir_pdf_con_pymupdf(archivo), "PyMuPDF"

    if extension in {".md", ".txt"}:
        return convertir_archivo_texto(archivo), "Lectura directa"

    return convertir_con_docling(archivo, converter), "Docling"


def guardar_markdown(
    archivo: Path,
    carpeta_origen: Path,
    carpeta_salida: Path,
    markdown: str,
) -> Path:
    """
    Mantiene la estructura de subcarpetas dentro de la carpeta Markdown.
    """
    ruta_relativa = archivo.parent.relative_to(carpeta_origen)
    destino = carpeta_salida / ruta_relativa
    destino.mkdir(parents=True, exist_ok=True)

    archivo_salida = destino / nombre_salida_unico(archivo)
    archivo_salida.write_text(markdown, encoding="utf-8")

    return archivo_salida


def generar_readme(
    carpeta_origen: Path,
    carpeta_salida: Path,
    resultados: list[dict],
) -> None:
    """
    Genera un índice de los archivos convertidos y los errores registrados.
    """
    exitosos = [r for r in resultados if r["estado"] == "OK"]
    errores = [r for r in resultados if r["estado"] == "ERROR"]

    lineas = [
        "# Índice de documentos convertidos",
        "",
        f"- Carpeta de origen: `{carpeta_origen}`",
        f"- Fecha de conversión: "
        f"{datetime.now().strftime('%d-%m-%Y %H:%M:%S')}",
        f"- Archivos procesados: {len(resultados)}",
        f"- Conversiones exitosas: {len(exitosos)}",
        f"- Errores: {len(errores)}",
        "",
        "## Documentos convertidos",
        "",
    ]

    if exitosos:
        for item in exitosos:
            ruta_md = Path(item["salida"]).relative_to(carpeta_salida)

            lineas.append(
                f"- [{item['origen_nombre']}]"
                f"({ruta_md.as_posix()}) "
                f"— Motor: {item['motor']}"
            )
    else:
        lineas.append("- No se generaron documentos.")

    if errores:
        lineas.extend(
            [
                "",
                "## Archivos con error",
                "",
            ]
        )

        for item in errores:
            lineas.append(
                f"- `{item['origen']}`: {item['detalle']}"
            )

    archivo_readme = carpeta_salida / "README.md"
    archivo_readme.write_text(
        "\n".join(lineas),
        encoding="utf-8",
    )


def guardar_registro(
    carpeta_salida: Path,
    resultados: list[dict],
) -> None:
    """
    Genera un registro JSON para revisar errores y auditar el proceso.
    """
    registro = {
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "total": len(resultados),
        "exitosos": sum(
            r["estado"] == "OK"
            for r in resultados
        ),
        "errores": sum(
            r["estado"] == "ERROR"
            for r in resultados
        ),
        "resultados": resultados,
    }

    archivo_registro = carpeta_salida / "registro_conversion.json"

    archivo_registro.write_text(
        json.dumps(
            registro,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def convertir_carpeta(carpeta_origen: Path) -> None:
    """
    Ejecuta la conversión masiva de todos los archivos compatibles.
    """
    carpeta_salida = carpeta_origen / NOMBRE_CARPETA_SALIDA
    carpeta_salida.mkdir(parents=True, exist_ok=True)

    archivos = buscar_archivos(
        carpeta_origen,
        carpeta_salida,
    )

    print()
    print("=" * 70)
    print(" CONVERSOR HÍBRIDO DE DOCUMENTOS A MARKDOWN")
    print(" PDF: PyMuPDF | DOCX/PPTX/XLSX/HTML: Docling")
    print("=" * 70)
    print(f"Carpeta de origen  : {carpeta_origen}")
    print(f"Carpeta de salida  : {carpeta_salida}")
    print(f"Archivos encontrados: {len(archivos)}")
    print("=" * 70)
    print()

    if not archivos:
        print("No se encontraron archivos compatibles.")
        return

    # Docling se inicializa una sola vez.
    # No se utilizará para archivos PDF.
    converter = DocumentConverter()

    resultados: list[dict] = []
    total = len(archivos)

    for indice, archivo in enumerate(archivos, start=1):
        relativo = archivo.relative_to(carpeta_origen)

        print(f"[{indice}/{total}] Procesando: {relativo}")

        try:
            markdown, motor = convertir_archivo(
                archivo=archivo,
                converter=converter,
            )

            salida = guardar_markdown(
                archivo=archivo,
                carpeta_origen=carpeta_origen,
                carpeta_salida=carpeta_salida,
                markdown=markdown,
            )

            resultados.append(
                {
                    "estado": "OK",
                    "origen": str(archivo),
                    "origen_nombre": archivo.name,
                    "salida": str(salida),
                    "motor": motor,
                    "detalle": "",
                }
            )

            print(f"      MOTOR -> {motor}")
            print(
                f"      OK    -> "
                f"{salida.relative_to(carpeta_origen)}"
            )

        except Exception as error:
            resultados.append(
                {
                    "estado": "ERROR",
                    "origen": str(archivo),
                    "origen_nombre": archivo.name,
                    "salida": "",
                    "motor": "",
                    "detalle": str(error),
                }
            )

            print(f"      ERROR -> {error}")

        print()

    generar_readme(
        carpeta_origen=carpeta_origen,
        carpeta_salida=carpeta_salida,
        resultados=resultados,
    )

    guardar_registro(
        carpeta_salida=carpeta_salida,
        resultados=resultados,
    )

    exitosos = sum(
        r["estado"] == "OK"
        for r in resultados
    )

    errores = sum(
        r["estado"] == "ERROR"
        for r in resultados
    )

    pymupdf_exitosos = sum(
        r["estado"] == "OK" and r["motor"] == "PyMuPDF"
        for r in resultados
    )

    docling_exitosos = sum(
        r["estado"] == "OK" and r["motor"] == "Docling"
        for r in resultados
    )

    lectura_directa_exitosos = sum(
        r["estado"] == "OK" and r["motor"] == "Lectura directa"
        for r in resultados
    )

    print("=" * 70)
    print(" PROCESO FINALIZADO")
    print("=" * 70)
    print(f"Archivos convertidos       : {exitosos}")
    print(f"PDF convertidos con PyMuPDF: {pymupdf_exitosos}")
    print(f"Convertidos con Docling    : {docling_exitosos}")
    print(f"Archivos de texto directos : {lectura_directa_exitosos}")
    print(f"Archivos con error         : {errores}")
    print(f"Resultados guardados en    : {carpeta_salida}")
    print("=" * 70)


def main() -> None:
    print("Pegue la ruta de la carpeta que desea convertir.")
    print()

    entrada = input("Ruta: ")
    carpeta = limpiar_ruta(entrada)

    if not carpeta.exists():
        print()
        print("ERROR: La ruta indicada no existe.")
        sys.exit(1)

    if not carpeta.is_dir():
        print()
        print(
            "ERROR: La ruta indicada no corresponde a una carpeta."
        )
        sys.exit(1)

    try:
        convertir_carpeta(carpeta.resolve())

    except KeyboardInterrupt:
        print()
        print("Proceso cancelado por el usuario.")
        sys.exit(1)

    except ModuleNotFoundError as error:
        print()
        print(f"ERROR DE DEPENDENCIA: {error}")
        print()
        print("Instale las dependencias con:")
        print("python -m pip install pymupdf docling")
        sys.exit(1)

    except Exception as error:
        print()
        print(f"ERROR GENERAL: {error}")
        sys.exit(1)

    print()
    input("Presione Enter para cerrar...")


if __name__ == "__main__":
    main()
# Revisión de RIOHS – Programa A&D

Herramienta web para:

1. Subir un RIOHS en PDF (y documentos complementarios opcionales).
2. Convertirlo a Markdown.
3. Generar el **Instrumento Técnico de Verificación** según la pauta vigente de 21 criterios.

## Contenido

- `app/pauta/criterios.json`: pauta vigente (criterios, escalas, dimensiones).
- `app/plantillas/instrumento_ad.tex.j2`: plantilla LaTeX del instrumento.
- `app/generador/render_instrumento.py`: genera el `.tex` a partir de una evaluación.
- `app/ejemplos/evaluacion_ficticia.json`: caso ficticio de prueba.
- `convertir_riohs.py`, `A&D_DocumentConverter.py`: scripts de conversión a Markdown.

## Uso en Codespaces

Al abrir el Codespace se instalan Python, las dependencias y LaTeX automáticamente (`.devcontainer/`). Prueba:

```bash
python app/generador/render_instrumento.py app/ejemplos/evaluacion_ficticia.json demo.tex
latexmk -pdf demo.tex
```

> Los documentos de clientes **no** se versionan (ver `.gitignore`).

"""Genera el Instrumento Técnico de Verificación A&D (.tex) a partir de una evaluación.

Uso:
    python render_instrumento.py evaluacion.json salida.tex

La evaluación (JSON) contiene los datos del caso y, por cada uno de los 21
criterios, su resultado, evidencia, observación y recomendación. El resumen
de resultados (sección 7) y el resultado por dimensión (sección 9) se calculan
aquí a partir de la pauta en app/pauta/criterios.json.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

APP_DIR = Path(__file__).resolve().parent.parent
RUTA_PAUTA = APP_DIR / 'pauta' / 'criterios.json'
DIR_PLANTILLAS = APP_DIR / 'plantillas'
PLANTILLA = 'instrumento_ad.tex.j2'

_ESCAPES_TEX = {
    '\\': r'\textbackslash{}',
    '&': r'\&',
    '%': r'\%',
    '$': r'\$',
    '#': r'\#',
    '_': r'\_',
    '{': r'\{',
    '}': r'\}',
    '~': r'\textasciitilde{}',
    '^': r'\textasciicircum{}',
}


def escapar_tex(valor: object) -> str:
    """Escapa caracteres especiales de LaTeX en texto plano."""
    if valor is None:
        return ''
    return ''.join(_ESCAPES_TEX.get(c, c) for c in str(valor))


def cargar_pauta(ruta: Path = RUTA_PAUTA) -> dict:
    return json.loads(ruta.read_text(encoding='utf-8'))


def _formatear_porcentaje(cantidad: int, total: int) -> str:
    valor = (cantidad / total * 100) if total else 0.0
    return f'{valor:.2f}'.replace('.', ',') + '%'


def calcular_resumen(pauta: dict, resultados: dict[int, str]) -> dict:
    conteo = Counter(resultados.values())
    total = len(resultados)
    filas = [
        {
            'etiqueta': r['etiqueta'],
            'cantidad': conteo.get(r['codigo'], 0),
            'proporcion': _formatear_porcentaje(conteo.get(r['codigo'], 0), total),
        }
        for r in pauta['resultados']
    ]
    return {'filas': filas, 'total': total}


def resultado_dimension(pauta: dict, codigos: list[str]) -> str:
    """Resultado más desfavorable según regla_resultado_dimension."""
    orden = pauta['regla_resultado_dimension']['orden_severidad']
    relevantes = [c for c in codigos if c != 'NO_APLICA'] or codigos
    return min(relevantes, key=orden.index)


def calcular_dimensiones(pauta: dict, resultados: dict[int, str], niveles_brecha: dict[str, str]) -> list[dict]:
    etiquetas = {r['codigo']: r['etiqueta'] for r in pauta['resultados']}
    filas = []
    for dim in pauta['dimensiones']:
        codigos = [resultados[c['n']] for c in pauta['criterios'] if c['dimension'] == dim['codigo']]
        filas.append({
            'codigo': dim['codigo'],
            'nombre': dim['nombre'],
            'resultado': etiquetas[resultado_dimension(pauta, codigos)],
            'nivel_brecha': niveles_brecha.get(dim['codigo'], 'Por definir'),
        })
    return filas


def validar_evaluacion(pauta: dict, evaluacion: dict) -> None:
    esperados = {c['n'] for c in pauta['criterios']}
    recibidos = {int(c['n']) for c in evaluacion['criterios']}
    if esperados != recibidos:
        faltan = sorted(esperados - recibidos)
        sobran = sorted(recibidos - esperados)
        raise ValueError(f'La evaluación debe tener los 21 criterios. Faltan: {faltan}; sobran: {sobran}')

    codigos_validos = {r['codigo'] for r in pauta['resultados']}
    for c in evaluacion['criterios']:
        if c['resultado'] not in codigos_validos:
            raise ValueError(f"Criterio {c['n']}: resultado no válido '{c['resultado']}'")

    determinaciones = {d['codigo'] for d in pauta['determinaciones']}
    if evaluacion.get('determinacion') not in determinaciones:
        raise ValueError(f"Determinación no válida: {evaluacion.get('determinacion')!r}")


def construir_contexto(pauta: dict, evaluacion: dict) -> dict:
    validar_evaluacion(pauta, evaluacion)

    textos = {c['n']: c['texto'] for c in pauta['criterios']}
    etiquetas = {r['codigo']: r['etiqueta'] for r in pauta['resultados']}
    resultados = {int(c['n']): c['resultado'] for c in evaluacion['criterios']}

    matriz = [
        {
            'n': int(c['n']),
            'texto': textos[int(c['n'])],  # siempre el texto oficial de la pauta
            'resultado_etiqueta': etiquetas[c['resultado']],
            'evidencia': c.get('evidencia', ''),
            'observacion': c.get('observacion', ''),
            'recomendacion': c.get('recomendacion', ''),
        }
        for c in sorted(evaluacion['criterios'], key=lambda x: int(x['n']))
    ]

    determinacion = next(d for d in pauta['determinaciones'] if d['codigo'] == evaluacion['determinacion'])

    contexto = dict(evaluacion)
    contexto.update({
        'pauta': pauta,
        'matriz': matriz,
        'resumen': calcular_resumen(pauta, resultados),
        'dimensiones_eval': calcular_dimensiones(pauta, resultados, evaluacion.get('niveles_brecha', {})),
        'determinacion_etiqueta': evaluacion.get('determinacion_etiqueta', determinacion['etiqueta']),
    })
    return contexto


def crear_entorno() -> Environment:
    entorno = Environment(
        loader=FileSystemLoader(str(DIR_PLANTILLAS)),
        block_start_string='((*',
        block_end_string='*))',
        variable_start_string='(((',
        variable_end_string=')))',
        comment_start_string='((=',
        comment_end_string='=))',
        trim_blocks=True,
        lstrip_blocks=True,
        autoescape=False,
        undefined=StrictUndefined,
        keep_trailing_newline=True,
    )
    entorno.filters['tex'] = escapar_tex
    return entorno


OPCIONALES = (
    'subtitulo', 'area_revisora', 'documentos_complementarios', 'alcance_parrafos',
    'consideracion_especial', 'codigo_documental', 'reglamento_contratistas',
    'observaciones_generales', 'resumen_parrafos', 'brechas_criticas', 'brechas_mayores',
    'brechas_menores', 'no_verificables', 'no_verificables_intro', 'hallazgos',
    'determinacion_parrafos', 'conclusiones_intro', 'fortalezas', 'conclusiones_cierre',
    'resultado_parrafos', 'condicion_resultado', 'recomendaciones_complementarias',
    'limitaciones_adicionales',
)


def renderizar(evaluacion: dict, pauta: dict | None = None) -> str:
    pauta = pauta or cargar_pauta()
    contexto = construir_contexto(pauta, evaluacion)
    for clave in OPCIONALES:
        contexto.setdefault(clave, None)
    contexto.setdefault('incluir_redaccion_aleatoriedad', True)
    return crear_entorno().get_template(PLANTILLA).render(**contexto)


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 1
    evaluacion = json.loads(Path(argv[1]).read_text(encoding='utf-8'))
    Path(argv[2]).write_text(renderizar(evaluacion), encoding='utf-8')
    print(f'Instrumento generado: {argv[2]}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))

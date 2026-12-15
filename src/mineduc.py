"""
Planes de Estudio oficiales del Ministerio de Educación de Chile (MINEDUC) — Jornada Escolar Completa (JEC).
Horas expresadas en horas pedagógicas semanales de 45 minutos.
"""

from typing import Dict, List

# Cada entrada: (nombre_asignatura, horas_semanales, prioridad_manana, prefiere_bloque_doble)
MALLAS_MINEDUC: Dict[str, Dict] = {
    "1° a 4° Básico (JEC - Decreto 2960)": {
        "total_objetivo": 38,
        "asignaturas": [
            ("Lenguaje y Comunicación", 8, True, True),
            ("Matemática", 6, True, True),
            ("Historia, Geografía y Cs. Sociales", 3, False, True),
            ("Ciencias Naturales", 3, True, True),
            ("Artes Visuales", 2, False, True),
            ("Música", 2, False, True),
            ("Educación Física y Salud", 4, False, True),
            ("Tecnología", 1, False, False),
            ("Orientación", 1, False, False),
            ("Religión", 2, False, True),
            ("Libre Disposición / Talleres", 6, False, True),
        ],
    },
    "5° y 6° Básico (JEC - Decreto 2960)": {
        "total_objetivo": 38,
        "asignaturas": [
            ("Lenguaje y Comunicación", 6, True, True),
            ("Matemática", 6, True, True),
            ("Inglés", 3, True, False),
            ("Historia, Geografía y Cs. Sociales", 4, False, True),
            ("Ciencias Naturales", 4, True, True),
            ("Artes Visuales", 2, False, True),
            ("Música", 2, False, True),
            ("Educación Física y Salud", 2, False, True),
            ("Tecnología", 1, False, False),
            ("Orientación", 1, False, False),
            ("Religión", 2, False, True),
            ("Libre Disposición / Talleres", 5, False, True),
        ],
    },
    "7° y 8° Básico (JEC - Decreto 169)": {
        "total_objetivo": 38,
        "asignaturas": [
            ("Lengua y Literatura", 6, True, True),
            ("Matemática", 6, True, True),
            ("Inglés", 3, True, False),
            ("Historia, Geografía y Cs. Sociales", 4, False, True),
            ("Ciencias Naturales", 4, True, True),
            ("Artes Visuales y Música", 3, False, True),
            ("Educación Física y Salud", 2, False, True),
            ("Tecnología", 1, False, False),
            ("Orientación", 1, False, False),
            ("Religión", 2, False, True),
            ("Libre Disposición / Talleres", 6, False, True),
        ],
    },
    "1° y 2° Medio (JEC - Decreto 1264)": {
        "total_objetivo": 42,
        "asignaturas": [
            ("Lengua y Literatura", 6, True, True),
            ("Matemática", 7, True, True),
            ("Inglés", 4, True, True),
            ("Historia, Geografía y Cs. Sociales", 4, False, True),
            ("Ciencias Naturales (Biología)", 2, True, True),
            ("Ciencias Naturales (Física)", 2, True, True),
            ("Ciencias Naturales (Química)", 2, True, True),
            ("Artes Visuales / Música", 2, False, True),
            ("Educación Física y Salud", 2, False, True),
            ("Tecnología", 2, False, True),
            ("Orientación", 1, False, False),
            ("Religión", 2, False, True),
            ("Libre Disposición / Talleres", 6, False, True),
        ],
    },
    "3° y 4° Medio HC (JEC - Decreto 876)": {
        "total_objetivo": 42,
        "asignaturas": [
            ("Lengua y Literatura", 3, True, True),
            ("Matemática", 3, True, True),
            ("Inglés", 2, True, True),
            ("Educación Ciudadana", 2, False, True),
            ("Filosofía", 2, False, True),
            ("Ciencias para la Ciudadanía", 2, True, True),
            ("Plan Común Electivo (Artes / Ed. Física / Historia)", 2, False, True),
            ("Religión", 2, False, True),
            ("Electivo Diferenciado 1", 6, True, True),
            ("Electivo Diferenciado 2", 6, True, True),
            ("Electivo Diferenciado 3", 6, False, True),
            ("Libre Disposición / Talleres", 6, False, True),
        ],
    },
}


def obtener_niveles_mineduc() -> List[str]:
    return list(MALLAS_MINEDUC.keys())


def obtener_asignaturas_todas_mallas() -> List[tuple]:
    """Devuelve lista única de (nombre, prioridad_manana, prefiere_bloque_doble) de toda la malla MINEDUC."""
    vistas = {}
    for data in MALLAS_MINEDUC.values():
        for nombre, _horas, prio, doble in data["asignaturas"]:
            if nombre not in vistas:
                vistas[nombre] = (nombre, prio, doble)
    return list(vistas.values())

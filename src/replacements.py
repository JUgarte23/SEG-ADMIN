from collections import defaultdict
from typing import Dict, List, Optional, Tuple


def buscar_reemplazos_disponibles(
    dia: int,
    bloque: int,
    profesores: List[Dict],
    horario: List[Dict],
    indisponibilidades: List[Tuple[int, int, int]],
    asignatura_objetivo: Optional[str] = None,
    profesor_ausente_id: Optional[int] = None,
) -> List[Dict]:
    """
    Devuelve la lista de profesores disponibles en un (dia, bloque) específico,
    ordenados por conveniencia e incluyendo sus horas lectivas y no lectivas.
    """
    indisp_set = set(indisponibilidades)

    ocupados_en_bloque = set()
    horas_por_profe_ese_dia = defaultdict(int)
    horas_totales_semana = defaultdict(int)

    for h in horario:
        pid = h["profesor_id"]
        horas_totales_semana[pid] += 1
        if h["dia"] == dia:
            horas_por_profe_ese_dia[pid] += 1
            if h["bloque"] == bloque:
                ocupados_en_bloque.add(pid)

    candidatos = []
    asig_obj_norm = (asignatura_objetivo or "").strip().lower()

    for p in profesores:
        pid = p["id"]
        if profesor_ausente_id is not None and pid == profesor_ausente_id:
            continue
        if pid in ocupados_en_bloque:
            continue
        if (pid, dia, bloque) in indisp_set:
            continue

        especialidades_lista = [
            e.strip().lower() for e in p["especialidades"].split(",") if e.strip()
        ]
        misma_asignatura = bool(
            asig_obj_norm
            and any(
                asig_obj_norm == e or asig_obj_norm in e or e in asig_obj_norm
                for e in especialidades_lista
            )
        )
        horas_hoy = horas_por_profe_ese_dia[pid]
        en_colegio_hoy = horas_hoy > 0
        supera_tope_diario = horas_hoy >= p["max_horas_dia"]

        candidatos.append(
            {
                "profesor_id": pid,
                "nombre": p["nombre"],
                "especialidades": p["especialidades"],
                "misma_asignatura": misma_asignatura,
                "en_colegio_hoy": en_colegio_hoy,
                "horas_hoy": horas_hoy,
                "max_horas_dia": p["max_horas_dia"],
                "horas_semana": horas_totales_semana[pid],
                "horas_en_sala": p.get("horas_en_sala", 30),
                "horas_no_lectivas": p.get("horas_no_lectivas", 14),
                "supera_tope_diario": supera_tope_diario,
            }
        )

    candidatos.sort(
        key=lambda c: (
            not c["misma_asignatura"],
            c["supera_tope_diario"],
            not c["en_colegio_hoy"],
            c["horas_hoy"],
            c["horas_semana"],
            c["nombre"],
        )
    )
    return candidatos

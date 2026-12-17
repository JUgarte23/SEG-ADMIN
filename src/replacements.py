from collections import defaultdict
from typing import Dict, List, Optional, Tuple

from src.database import DIAS_SEMANA, hhmm_a_minutos


def _profesor_presente_en_bloque(
    profesor_id: int,
    dia: int,
    bloque: int,
    jornadas_profesores: Optional[Dict[int, Dict[int, Dict]]],
    bloques_tiempos: Dict[int, Tuple[Optional[int], Optional[int]]],
) -> Tuple[bool, str]:
    """Verifica si el docente está dentro de su horario de llegada/salida ese día y bloque."""
    if not jornadas_profesores or profesor_id not in jornadas_profesores:
        return True, "Jornada completa"
    j_dia = jornadas_profesores[profesor_id].get(dia)
    if not j_dia:
        return True, "Jornada completa"
    if not j_dia.get("asiste", True):
        return False, "No asiste"
    lleg_str = j_dia.get("hora_llegada", "08:00")
    sal_str = j_dia.get("hora_salida", "15:20")
    lleg = hhmm_a_minutos(lleg_str)
    sal = hhmm_a_minutos(sal_str)
    b_ini, b_fin = bloques_tiempos.get(bloque, (None, None))
    if b_ini is not None and b_fin is not None and lleg is not None and sal is not None:
        if b_ini < lleg or b_fin > sal:
            return False, f"{lleg_str} - {sal_str}"
    return True, f"{lleg_str} - {sal_str}"


def _extraer_tiempos_bloques(info_jornada: Optional[Dict]) -> Dict[int, Tuple[Optional[int], Optional[int]]]:
    tiempos = {}
    if not info_jornada:
        return tiempos
    for item in info_jornada.get("jornada", []):
        if item.get("tipo") == "clase" and item.get("numero_bloque") is not None:
            tiempos[item["numero_bloque"]] = (
                hhmm_a_minutos(item.get("hora_inicio", "")),
                hhmm_a_minutos(item.get("hora_fin", "")),
            )
    return tiempos


def buscar_reemplazos_disponibles(
    dia: int,
    bloque: int,
    profesores: List[Dict],
    horario: List[Dict],
    indisponibilidades: List[Tuple[int, int, int]],
    asignatura_objetivo: Optional[str] = None,
    profesor_ausente_id: Optional[int] = None,
    horario_electivos: Optional[List[Dict]] = None,
    jornadas_profesores: Optional[Dict[int, Dict[int, Dict]]] = None,
    info_jornada: Optional[Dict] = None,
) -> List[Dict]:
    """
    Devuelve la lista de profesores disponibles en un (dia, bloque) específico,
    considerando clases regulares, electivos compartidos, matriz docente y horario de llegada/salida.
    """
    indisp_set = set(indisponibilidades)
    bloques_tiempos = _extraer_tiempos_bloques(info_jornada)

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

    for he in (horario_electivos or []):
        for pid in he.get("profesor_ids", []):
            horas_totales_semana[pid] += 1
            if he["dia"] == dia:
                horas_por_profe_ese_dia[pid] += 1
                if he["bloque"] == bloque:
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

        presente, jornada_txt = _profesor_presente_en_bloque(
            pid, dia, bloque, jornadas_profesores, bloques_tiempos
        )
        if not presente:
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
        en_colegio_hoy = horas_hoy > 0 or presente
        supera_tope_diario = horas_hoy >= p["max_horas_dia"]

        candidatos.append(
            {
                "profesor_id": pid,
                "nombre": p["nombre"],
                "especialidades": p["especialidades"],
                "misma_asignatura": misma_asignatura,
                "en_colegio_hoy": en_colegio_hoy,
                "jornada_hoy": jornada_txt,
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


def construir_matriz_disponibles_reemplazos(
    profesores: List[Dict],
    horario: List[Dict],
    horario_electivos: List[Dict],
    indisponibilidades: List[Tuple[int, int, int]],
    jornadas_profesores: Dict[int, Dict[int, Dict]],
    info_jornada: Dict,
) -> Dict[int, Dict[int, List[Dict]]]:
    """
    Devuelve {dia_idx: {bloque: [lista de docentes disponibles en ese bloque]}}
    filtrando por clases regulares, electivos, matriz docente y horario llegada/salida.
    """
    bloques = info_jornada.get("bloques", [])
    resultado: Dict[int, Dict[int, List[Dict]]] = {
        d: {b: [] for b in bloques} for d in range(len(DIAS_SEMANA))
    }
    for d in range(len(DIAS_SEMANA)):
        for b in bloques:
            resultado[d][b] = buscar_reemplazos_disponibles(
                dia=d,
                bloque=b,
                profesores=profesores,
                horario=horario,
                indisponibilidades=indisponibilidades,
                horario_electivos=horario_electivos,
                jornadas_profesores=jornadas_profesores,
                info_jornada=info_jornada,
            )
    return resultado

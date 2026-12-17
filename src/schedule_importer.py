from datetime import datetime, time
from io import BytesIO
import re
from typing import Dict, List, Optional, Tuple
import unicodedata

import openpyxl

from src.database import (
    DIAS_SEMANA,
    aplicar_jornada_a_matriz_profesor,
    crear_profesor,
    guardar_jornada_profesor,
    hhmm_a_minutos,
    listar_profesores,
)

# Línea de tiempo referencial (en minutos desde 00:00) cuando la jornada está en modo genérico sin horas reloj.
# Calza con la estructura 2B-R-2B-R-2B-Alm(B7)-2B (Básica, 8B) / 2B-R-2B-R-3B-Alm(B8)-2B (Media, 9B) + B11..B13 post-clases.
REFERENCIA_BLOQUES_MIN: Dict[int, Tuple[int, int]] = {
    1: (8 * 60 + 0, 8 * 60 + 45),    # 08:00 - 08:45
    2: (8 * 60 + 45, 9 * 60 + 30),   # 08:45 - 09:30
    3: (9 * 60 + 45, 10 * 60 + 30),  # 09:45 - 10:30
    4: (10 * 60 + 30, 11 * 60 + 15), # 10:30 - 11:15
    5: (11 * 60 + 30, 12 * 60 + 15), # 11:30 - 12:15
    6: (12 * 60 + 25, 13 * 60 + 10), # 12:25 - 13:10
    7: (13 * 60 + 10, 13 * 60 + 55), # 13:10 - 13:55 (Alm. Básica / 3er B Media)
    8: (13 * 60 + 55, 14 * 60 + 40), # 13:55 - 14:40 (Alm. Media / 1er post-alm Básica)
    9: (14 * 60 + 40, 15 * 60 + 25), # 14:40 - 15:25 (2do post-alm Básica / 1er post-alm Media)
    10: (15 * 60 + 25, 16 * 60 + 15),# 15:25 - 16:15 (2do post-alm Media — Solo Media)
    11: (16 * 60 + 15, 17 * 60 + 10),# 16:15 - 17:10 (Post-clases 1)
    12: (17 * 60 + 10, 18 * 60 + 15),# 17:10 - 18:15 (Post-clases 2)
    13: (18 * 60 + 15, 19 * 60 + 0), # 18:15 - 19:00 (Post-clases 3)
}

DIAS_EXCEL_MAP = {
    "LUNES": 0,
    "MARTES": 1,
    "MIERCOLES": 2,
    "JUEVES": 3,
    "VIERNES": 4,
}


def _norm(txt: str) -> str:
    s = unicodedata.normalize("NFKD", str(txt or "")).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9\s]", " ", s).upper()
    return " ".join(s.split())


def _parse_hora_min(val) -> Optional[int]:
    """Convierte un valor de celda Excel (time, datetime, float fracción de día o string HH:MM) a minutos desde 00:00."""
    if val is None:
        return None
    if isinstance(val, datetime):
        t = val.time()
        return None if (t.hour == 0 and t.minute == 0) else (t.hour * 60 + t.minute)
    if isinstance(val, time):
        return None if (val.hour == 0 and val.minute == 0) else (val.hour * 60 + val.minute)
    if isinstance(val, (int, float)):
        if val <= 0:
            return None
        mins = int(round((float(val) % 1.0) * 24 * 60))
        return None if mins <= 0 else mins
    s = str(val).strip()
    if not s or s in ("0", "0.0", "00:00", "00:00:00", "-", "—"):
        return None
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            t = datetime.strptime(s, fmt).time()
            return None if (t.hour == 0 and t.minute == 0) else (t.hour * 60 + t.minute)
        except Exception:
            pass
    return None


def _min_a_hhmm(mins: Optional[int]) -> str:
    if mins is None:
        return ""
    h = int(mins) // 60
    m = int(mins) % 60
    return f"{h:02d}:{m:02d}"


def _construir_intervalos_bloques(info_jornada: Dict) -> List[Tuple[int, int, int]]:
    """
    Construye lista ordenada [(bloque, inicio_min, fin_min)] para todos los bloques del docente
    (clases + post-clases). Usa las horas de la jornada si están configuradas; si no, usa REFERENCIA_BLOQUES_MIN.
    """
    bloques_todos = info_jornada.get("bloques_todos_docente") or info_jornada.get("bloques") or list(range(1, 13))
    horas_reales: Dict[int, Tuple[int, int]] = {}
    for item in info_jornada.get("jornada", []):
        if item.get("tipo") == "clase" and item.get("numero_bloque") is not None:
            hi = hhmm_a_minutos(item.get("hora_inicio") or "")
            hf = hhmm_a_minutos(item.get("hora_fin") or "")
            if hi is not None and hf is not None and hf > hi:
                horas_reales[int(item["numero_bloque"])] = (hi, hf)

    intervalos: List[Tuple[int, int, int]] = []
    ultimo_fin = 8 * 60
    for b in sorted(bloques_todos):
        if b in horas_reales:
            ini, fin = horas_reales[b]
        elif b in REFERENCIA_BLOQUES_MIN:
            ini, fin = REFERENCIA_BLOQUES_MIN[b]
        else:
            ini = ultimo_fin
            fin = ultimo_fin + 50
        intervalos.append((b, ini, fin))
        ultimo_fin = fin
    return intervalos


def _mapear_horas_a_bloques(
    entrada_min: Optional[int],
    salida_min: Optional[int],
    intervalos: List[Tuple[int, int, int]],
) -> Tuple[int, int]:
    """Convierte (entrada_min, salida_min) al rango (bloque_llegada, bloque_salida)."""
    b_min = intervalos[0][0]
    b_max = intervalos[-1][0]

    # Primer bloque donde el docente ya está presente (tolerancia de 10 min al inicio)
    b_lleg = b_max
    if entrada_min is not None:
        for b, ini, _ in intervalos:
            if ini >= entrada_min - 10:
                b_lleg = b
                break
    else:
        b_lleg = b_min

    # Último bloque que alcanza a cubrir antes de irse (tolerancia de 15 min al cierre)
    b_sal = b_min
    if salida_min is not None:
        for b, _, fin in intervalos:
            if fin <= salida_min + 15:
                b_sal = b
    else:
        b_sal = b_max

    if b_sal < b_lleg:
        b_sal = b_lleg
    return b_lleg, b_sal


def _extraer_nombre_y_cargo(ws, sheet_name: str) -> Tuple[str, str]:
    """Busca FUNCIONARIO (priorizando A7, y escaneando filas 1..12 si está desplazado) y CARGO."""
    nombre_func = ""
    cargo = ""
    # Revisar A7 primero explícitamente, luego filas 1..12 por si la hoja está desplazada 1 fila
    orden_filas = [7] + [r for r in range(1, 13) if r != 7]
    for r in orden_filas:
        val_a = str(ws.cell(r, 1).value or "").strip()
        u_a = _norm(val_a)
        if not nombre_func and "FUNCIONARIO" in u_a and ":" in val_a:
            cand = val_a.split(":", 1)[1].strip()
            if cand:
                nombre_func = cand
        if not cargo and "CARGO" in u_a and ":" in val_a:
            cand_c = val_a.split(":", 1)[1].strip()
            if cand_c:
                cargo = cand_c
    if not nombre_func:
        nombre_func = sheet_name.strip()
    return nombre_func, cargo


def _emparejar_profesor_db(
    nombre_hoja: str,
    nombre_a7: str,
    profesores_db: List[Dict],
) -> Optional[Dict]:
    """Empareja una pestaña del Excel con un docente existente en la base de datos por coincidencia de tokens."""
    cands = [_norm(nombre_a7), _norm(nombre_hoja)]
    mejor = None
    mejor_score = 0.0

    for p in profesores_db:
        nt = _norm(p["nombre"])
        t_db = set(nt.split())
        if not t_db:
            continue
        for c in cands:
            if not c:
                continue
            if c == nt:
                return p
            t_c = set(c.split())
            inter = len(t_db & t_c)
            if inter >= 2 or (inter == 1 and len(t_db) == 1):
                score = (2.0 * inter) / (len(t_db) + len(t_c))
                if score > mejor_score:
                    mejor_score = score
                    mejor = p
    return mejor if mejor_score >= 0.55 else None


def _extraer_especialidad_de_cargo(cargo: str) -> str:
    """Extrae una especialidad limpia desde el texto CARGO si se crea un docente nuevo."""
    if not cargo:
        return ""
    c = cargo.strip()
    for pref in (
        "DOCENTE EDUCACIÓN MEDIA -",
        "DOCENTE EDUCACION MEDIA -",
        "DOCENTE ENSEÑANZA MEDIA -",
        "DOCENTE EDUCACIÓN BÁSICA -",
        "DOCENTE EDUCACION BASICA -",
        "DOCENTE DE ",
        "PROFESOR DE ",
        "PROFESORA DE ",
        "DOCENTE ",
    ):
        if c.upper().startswith(pref):
            c = c[len(pref):].strip()
    return c.title() if c else ""


def analizar_excel_horarios_docentes(
    file_bytes: bytes,
    info_jornada: Dict,
    profesores_db: Optional[List[Dict]] = None,
) -> Dict:
    """
    Lee un Excel de Distribución Horaria Docentes (1 pestaña por docente).
    Extrae nombre (pestaña y A7 / FUNCIONARIO) y los días LUNES..VIERNES (A13:H17 o desplazado 1 fila):
    - Entrada: Columna B (o F si solo trabaja en la tarde)
    - Salida: Columna G si existe jornada tarde; si no, Columna C.
    """
    wb = openpyxl.load_workbook(BytesIO(file_bytes), data_only=True)
    profs_db = profesores_db if profesores_db is not None else listar_profesores()
    intervalos = _construir_intervalos_bloques(info_jornada)
    hojas_norm_set = {_norm(s) for s in wb.sheetnames}

    docentes_leidos = []
    avisos = []

    for sname in wb.sheetnames:
        sn_norm = _norm(sname)
        # Evitar duplicar hojas "Copia de X" si ya existe "X"
        if sn_norm.startswith("COPIA DE "):
            base_norm = sn_norm[len("COPIA DE "):].strip()
            if base_norm in hojas_norm_set:
                avisos.append(f"Pestaña '{sname}' omitida porque es copia de una pestaña existente.")
                continue

        ws = wb[sname]
        nombre_a7, cargo = _extraer_nombre_y_cargo(ws, sname)

        dias_info: Dict[int, Dict] = {}
        # Escanear filas 10..22 para soportar tanto A13:H17 como hojas desplazadas en A12:H16
        for r in range(10, 23):
            d_raw = _norm(ws.cell(r, 1).value)
            if d_raw in DIAS_EXCEL_MAP:
                d_idx = DIAS_EXCEL_MAP[d_raw]
                if d_idx in dias_info:
                    continue
                ent_m = _parse_hora_min(ws.cell(r, 2).value)  # Col B
                sal_m = _parse_hora_min(ws.cell(r, 3).value)  # Col C
                ent_t = _parse_hora_min(ws.cell(r, 6).value)  # Col F
                sal_t = _parse_hora_min(ws.cell(r, 7).value)  # Col G

                entrada_min = ent_m if ent_m is not None else ent_t
                # Si no hay jornada de tarde (Col G vacía), el cierre está en Col C
                salida_min = sal_t if sal_t is not None else sal_m
                asiste = entrada_min is not None and salida_min is not None

                if asiste:
                    b_lleg, b_sal = _mapear_horas_a_bloques(entrada_min, salida_min, intervalos)
                else:
                    b_lleg, b_sal = intervalos[0][0], intervalos[-1][0]

                dias_info[d_idx] = {
                    "dia": d_idx,
                    "asiste": asiste,
                    "entrada_str": _min_a_hhmm(entrada_min),
                    "salida_str": _min_a_hhmm(salida_min),
                    "tiene_tarde": sal_t is not None,
                    "bloque_llegada": b_lleg,
                    "bloque_salida": b_sal,
                }

        if not dias_info:
            avisos.append(f"Pestaña '{sname}': no se encontraron filas de días (LUNES a VIERNES).")
            continue

        # Completar días faltantes como no asiste
        jornada_filas = []
        for d_idx in range(len(DIAS_SEMANA)):
            if d_idx in dias_info:
                jornada_filas.append(dias_info[d_idx])
            else:
                jornada_filas.append(
                    {
                        "dia": d_idx,
                        "asiste": False,
                        "entrada_str": "",
                        "salida_str": "",
                        "tiene_tarde": False,
                        "bloque_llegada": intervalos[0][0],
                        "bloque_salida": intervalos[-1][0],
                    }
                )

        match_db = _emparejar_profesor_db(sname, nombre_a7, profs_db)
        docentes_leidos.append(
            {
                "hoja": sname.strip(),
                "nombre_a7": nombre_a7,
                "cargo": cargo,
                "profesor_db_id": match_db["id"] if match_db else None,
                "profesor_db_nombre": match_db["nombre"] if match_db else None,
                "jornada": jornada_filas,
            }
        )

    return {
        "docentes": docentes_leidos,
        "avisos": avisos,
        "intervalos_referencia": [
            {"Bloque": f"B{b}", "Inicio": _min_a_hhmm(ini), "Fin": _min_a_hhmm(fin)}
            for (b, ini, fin) in intervalos
        ],
    }


def importar_horarios_docentes_a_db(
    analisis: Dict,
    info_jornada: Dict,
    aplicar_a_matriz: bool = True,
    crear_faltantes: bool = False,
) -> Dict:
    """
    Guarda las jornadas de llegada y salida de cada docente analizado en la base de datos.
    Si aplicar_a_matriz=True, también bloquea automáticamente los bloques fuera de su jornada.
    """
    actualizados = 0
    creados = 0
    omitidos = 0

    for doc in analisis.get("docentes", []):
        pid = doc.get("profesor_db_id")
        if pid is None:
            if not crear_faltantes:
                omitidos += 1
                continue
            nombre_nuevo = (doc.get("nombre_a7") or doc.get("hoja") or "").strip().title()
            esp = _extraer_especialidad_de_cargo(doc.get("cargo", ""))
            try:
                pid = crear_profesor(
                    nombre=nombre_nuevo,
                    especialidades=esp,
                    horas_contrato=44,
                    horas_en_sala=44,
                    horas_no_lectivas=0,
                    max_horas_dia=8,
                )
                creados += 1
            except Exception:
                # Si ya existía con nombre exacto
                profs = listar_profesores()
                match = next((p for p in profs if _norm(p["nombre"]) == _norm(nombre_nuevo)), None)
                if match:
                    pid = match["id"]
                else:
                    omitidos += 1
                    continue

        filas_save = [
            {
                "dia": int(d["dia"]),
                "asiste": bool(d["asiste"]),
                "bloque_llegada": int(d["bloque_llegada"]),
                "bloque_salida": int(d["bloque_salida"]),
            }
            for d in doc["jornada"]
        ]
        if aplicar_a_matriz:
            aplicar_jornada_a_matriz_profesor(pid, filas_save, info_jornada)
        else:
            guardar_jornada_profesor(pid, filas_save)
        actualizados += 1

    return {
        "actualizados": actualizados,
        "creados": creados,
        "omitidos": omitidos,
    }

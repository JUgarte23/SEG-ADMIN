from io import BytesIO
import re
from typing import Dict, List, Optional, Tuple
import unicodedata

import openpyxl

from src.database import DIAS_SEMANA, get_connection, limpiar_todo


def _norm(s: str) -> str:
    txt = str(s or "").replace("°", " ").replace("º", " ")
    txt = unicodedata.normalize("NFKD", txt).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", txt).strip().lower()


def _norm_curso_key(s: str) -> str:
    txt = str(s or "").replace("°", "").replace("º", "")
    txt = unicodedata.normalize("NFKD", txt).encode("ascii", "ignore").decode("ascii")
    n = re.sub(r"\s+", "", txt).strip().lower()
    n = n.replace("basico", "").replace("medio", "")
    mapping = {
        "pk": "pk",
        "prekinder": "pk",
        "pre-kinder": "pk",
        "kinder": "k",
        "k": "k",
        "1a": "ia",
        "1b": "ib",
        "1c": "ic",
        "2a": "iia",
        "2b": "iib",
        "2c": "iic",
        "3a": "iiia",
        "3b": "iiib",
        "3c": "iiic",
        "4a": "iva",
        "4b": "ivb",
        "4c": "ivc",
    }
    return mapping.get(n, n)


def _inferir_nivel_curso(nombre: str) -> str:
    n = _norm(nombre)
    n_compact = n.replace(" ", "")
    if n_compact in ("pk", "k", "prekinder", "kinder", "pre-kinder"):
        return "Parvulario"
    if re.match(r"^(i{1,3}|iv)[a-z]?$", n_compact) or "medio" in n:
        return "Enseñanza Media"
    if re.match(r"^[1-8][a-z]?$", n_compact) or "basic" in n:
        return "Enseñanza Básica"
    return ""


def _inferir_prioridad_asignatura(nombre: str) -> Tuple[str, int, bool]:
    """Devuelve (preferencia_franja, intensidad_franja, prefiere_bloque_doble) por defecto."""
    n = _norm(nombre)
    if any(k in n for k in ("matematica", "lenguaje", "lengua", "ciencias", "fisica", "quimica", "biologia", "ingles")):
        return "temprano", 2, True
    if any(k in n for k in ("arte", "music", "taller", "ed. fisica", "ed fisica", "educacion fisica", "tecnologia")):
        return "tarde", 1, True
    return "sin_preferencia", 2, False


def _get_fill_color(cell) -> Optional[str]:
    fill = cell.fill
    if not fill or fill.fill_type in (None, "none"):
        return None
    fg = fill.fgColor
    if not fg:
        return None
    if fg.type == "rgb" and fg.rgb not in (None, "00000000", "FFFFFFFF"):
        return f"rgb:{fg.rgb}"
    if fg.type == "theme":
        return f"theme:{fg.theme}:{round(fg.tint or 0.0, 3)}"
    if fg.type == "indexed" and fg.indexed not in (64, 65):
        return f"idx:{fg.indexed}"
    return None


def _expand_formula_refs(formula: str) -> List[Tuple[int, int]]:
    if not isinstance(formula, str) or not formula.startswith("="):
        return []
    refs: List[Tuple[int, int]] = []
    for tok in re.findall(r"\$?[A-Z]+\$?\d+(?::\$?[A-Z]+\$?\d+)?", formula.upper()):
        tok_clean = tok.replace("$", "")
        if ":" in tok_clean:
            a, b = tok_clean.split(":", 1)
            m1 = re.match(r"^([A-Z]+)(\d+)$", a)
            m2 = re.match(r"^([A-Z]+)(\d+)$", b)
            if m1 and m2:
                c1, r1 = openpyxl.utils.column_index_from_string(m1.group(1)), int(m1.group(2))
                c2, r2 = openpyxl.utils.column_index_from_string(m2.group(1)), int(m2.group(2))
                for rr in range(min(r1, r2), max(r1, r2) + 1):
                    for cc in range(min(c1, c2), max(c1, c2) + 1):
                        refs.append((rr, cc))
        else:
            m = re.match(r"^([A-Z]+)(\d+)$", tok_clean)
            if m:
                refs.append((int(m.group(2)), openpyxl.utils.column_index_from_string(m.group(1))))
    return refs


def _match_profesor(
    texto: str,
    profesores_nombres: List[str],
    prof_especialidades: Optional[Dict[str, set]] = None,
    pista_ramo: str = "",
) -> Optional[str]:
    t = _norm(re.sub(r"\(.*?\)", "", str(texto or "")))
    if not t:
        return None
    if t in ("nn", "n/n", "pendiente"):
        for p in profesores_nombres:
            if "pendiente" in _norm(p):
                return p
        return None

    for p in profesores_nombres:
        if _norm(p) == t:
            return p

    toks = t.split()
    cands = []
    for p in profesores_nombres:
        ptoks = _norm(p).split()
        if not ptoks:
            continue
        if len(toks) == 1:
            if ptoks[0] == toks[0] or ptoks[0].startswith(toks[0]):
                cands.append(p)
        else:
            if (ptoks[0] == toks[0] or ptoks[0].startswith(toks[0])) and len(ptoks) > 1 and ptoks[1].startswith(toks[1]):
                cands.append(p)

    if len(cands) == 1:
        return cands[0]

    if len(cands) > 1 and pista_ramo and prof_especialidades:
        pista_n = _norm(pista_ramo)
        filtrados = []
        for p in cands:
            esps = " ".join(_norm(e) for e in prof_especialidades.get(p, set()))
            if pista_n in esps or any(w in esps for w in pista_n.split() if len(w) >= 4):
                filtrados.append(p)
            elif any(k in pista_n for k in ("estilo", "vida", "ejercicio", "deporte")) and "fisica" in esps and "ed" in esps:
                filtrados.append(p)
        if len(filtrados) == 1:
            return filtrados[0]

    cands2 = [p for p in profesores_nombres if t in _norm(p) or _norm(p) in t]
    if len(cands2) == 1:
        return cands2[0]
    return None


def listar_hojas_excel(file_bytes: bytes) -> Tuple[List[str], int]:
    """Devuelve la lista de hojas del Excel y el índice sugerido para importar."""
    wb = openpyxl.load_workbook(BytesIO(file_bytes), read_only=True, data_only=True)
    nombres = list(wb.sheetnames)
    wb.close()
    idx_default = 0
    for i, nom in enumerate(nombres):
        nn = _norm(nom)
        if "plan" in nn and "pandemia" not in nn:
            idx_default = i
            break
    return nombres, idx_default


def _detectar_encabezados(ws_v) -> Dict:
    """Detecta fila de encabezados, columnas de cursos y columnas de profesores."""
    header_row = 1
    for r in range(1, min(8, ws_v.max_row + 1)):
        a_val = _norm(ws_v.cell(r, 1).value)
        if "asignatura" in a_val:
            header_row = r
            break

    col_nombre = None
    col_lectivas = None
    col_contrato_pref = None
    col_contrato_alt = None
    col_total_asig = None

    max_c = min(ws_v.max_column, 40)
    for c in range(2, max_c + 1):
        v = _norm(ws_v.cell(header_row, c).value)
        if not v:
            continue
        if v in ("hfc", "total", "suma") and col_total_asig is None:
            col_total_asig = c
        elif v in ("nombre", "docente", "profesor", "profesores") and col_nombre is None:
            col_nombre = c
        elif "lectiva" in v and col_lectivas is None:
            col_lectivas = c
        elif v == "cambio":
            col_contrato_pref = c
        elif "contrato" in v and col_contrato_alt is None:
            col_contrato_alt = c

    if col_nombre is None:
        col_nombre = 22  # Columna V por defecto
    if col_lectivas is None:
        col_lectivas = col_nombre + 1  # Columna W por defecto
    col_contrato = col_contrato_pref or col_contrato_alt

    limite_cursos = col_total_asig or (col_nombre - 1)
    cursos = []
    for c in range(2, limite_cursos):
        v = ws_v.cell(header_row, c).value
        if v is None:
            continue
        vs = str(v).strip()
        if not vs or _norm(vs) in ("hfc", "total", "suma"):
            continue
        cursos.append({"col": c, "nombre": vs, "nivel_mineduc": _inferir_nivel_curso(vs)})

    return {
        "header_row": header_row,
        "cursos": cursos,
        "col_nombre": col_nombre,
        "col_lectivas": col_lectivas,
        "col_contrato": col_contrato,
    }


def analizar_excel_carga(
    file_bytes: bytes,
    sheet_name: str,
    usar_jefatura_hoja: bool = True,
    separar_electivos: bool = True,
) -> Dict:
    """
    Analiza un Excel de carga horaria (como CARGA HORARIA 2027 V2.xlsx):
    - Extrae cursos (cols B..S), asignaturas (col A) y docentes (col V) con lectivas (col W) y contrato.
    - Lee las fórmulas en W (y colores de relleno + hoja JEFATURA como respaldo) para asignar qué docente dicta cada curso/asignatura.
    - Deduce automáticamente las asignaturas y los cursos semi-asignados de cada docente.
    - Opcionalmente separa los electivos compartidos usando la hoja ELECTIVOS.
    """
    wb_f = openpyxl.load_workbook(BytesIO(file_bytes), data_only=False)
    wb_v = openpyxl.load_workbook(BytesIO(file_bytes), data_only=True)

    ws_f = wb_f[sheet_name]
    ws_v = wb_v[sheet_name]

    meta = _detectar_encabezados(ws_v)
    header_row = meta["header_row"]
    cursos_meta = meta["cursos"]
    col_nombre = meta["col_nombre"]
    col_lectivas = meta["col_lectivas"]
    col_contrato = meta["col_contrato"]

    # 1. Leer profesores, fórmulas en Lectivas y colores
    profesores_raw = []
    color_to_profs: Dict[str, List[str]] = {}
    cell_to_profs: Dict[Tuple[int, int], List[str]] = {}

    for r in range(header_row + 1, min(ws_v.max_row + 1, header_row + 120)):
        nom_v = ws_v.cell(r, col_nombre).value
        if nom_v is None:
            continue
        nom = str(nom_v).strip()
        nn = _norm(nom)
        if not nom or nn in ("nombre", "docente", "total", "suma"):
            break

        lect_v = ws_v.cell(r, col_lectivas).value
        lect_f = ws_f.cell(r, col_lectivas).value
        cont_v = ws_v.cell(r, col_contrato).value if col_contrato else None
        if cont_v is None and col_contrato and col_contrato > 1:
            cont_v = ws_v.cell(r, col_contrato - 1).value

        horas_lect = int(round(float(lect_v))) if isinstance(lect_v, (int, float)) else 0
        horas_cont = int(round(float(cont_v))) if isinstance(cont_v, (int, float)) and cont_v > 0 else max(horas_lect, 44)
        col_fill = _get_fill_color(ws_f.cell(r, col_nombre))

        profesores_raw.append(
            {
                "nombre": nom,
                "horas_contrato": min(44, max(1, horas_cont)),
                "horas_en_sala": max(1, horas_lect) if horas_lect > 0 else 30,
                "color": col_fill,
            }
        )
        if col_fill:
            color_to_profs.setdefault(col_fill, []).append(nom)
        for rc in _expand_formula_refs(lect_f):
            cell_to_profs.setdefault(rc, []).append(nom)

    prof_names = [p["nombre"] for p in profesores_raw]

    # 2. Hoja JEFATURA (respaldo para Orientación, Consejo de Curso y Parvulario)
    jef_map: Dict[str, str] = {}
    if usar_jefatura_hoja:
        hoja_jef = next((s for s in wb_v.sheetnames if "jefatura" in _norm(s)), None)
        if hoja_jef:
            ws_j = wb_v[hoja_jef]
            for r in range(2, min(ws_j.max_row + 1, 80)):
                cn = ws_j.cell(r, 1).value
                dg = ws_j.cell(r, 2).value
                if cn and dg:
                    matched = _match_profesor(str(dg), prof_names)
                    if matched:
                        jef_map[_norm_curso_key(str(cn))] = matched

    # Detectar si existe hoja ELECTIVOS para separar filas de electivo
    hoja_el = next((s for s in wb_v.sheetnames if _norm(s) == "electivos"), None)
    tiene_hoja_electivos = bool(separar_electivos and hoja_el)

    # 3. Leer matriz de Asignaturas x Cursos
    asignaturas_dict: Dict[str, Dict] = {}
    cargas: List[Dict] = []
    sin_asignar: List[Dict] = []
    conflictos_formula: List[str] = []

    prof_asigs: Dict[str, set] = {p["nombre"]: set() for p in profesores_raw}
    prof_cursos: Dict[str, set] = {p["nombre"]: set() for p in profesores_raw}
    prof_horas_sum: Dict[str, int] = {p["nombre"]: 0 for p in profesores_raw}
    cursos_con_electivos: set = set()

    for r in range(header_row + 1, min(ws_v.max_row + 1, header_row + 120)):
        asig_v = ws_v.cell(r, 1).value
        if asig_v is None:
            continue
        asig_nom = str(asig_v).strip()
        an = _norm(asig_nom)
        if not asig_nom or an.startswith("total") or an == "asignatura":
            break

        es_fila_electivo_grande = (
            tiene_hoja_electivos
            and "electivo" in an
            and "2h" not in an
        )

        tiene_algun_valor = False
        for c_info in cursos_meta:
            c_idx = c_info["col"]
            c_nom = c_info["nombre"]
            val = ws_v.cell(r, c_idx).value
            if not isinstance(val, (int, float)) or val <= 0:
                continue
            horas = int(round(float(val)))
            if horas <= 0:
                continue

            if es_fila_electivo_grande:
                cursos_con_electivos.add(c_nom)
                # Igual registramos especialidad para ayudar a matchear docentes de ELECTIVOS
                for p_cand in cell_to_profs.get((r, c_idx), []):
                    prof_asigs[p_cand].add(asig_nom)
                continue

            tiene_algun_valor = True
            cands = cell_to_profs.get((r, c_idx), [])
            cell_col = _get_fill_color(ws_f.cell(r, c_idx))
            prof_elegido = None

            if len(cands) == 1:
                prof_elegido = cands[0]
            elif len(cands) > 1:
                by_col = [p for p in cands if cell_col and p in color_to_profs.get(cell_col, [])]
                prof_elegido = by_col[0] if by_col else cands[0]
                col_l = openpyxl.utils.get_column_letter(c_idx)
                conflictos_formula.append(
                    f"Celda {col_l}{r} ({asig_nom} en {c_nom}): referenciada por {', '.join(cands)} → asignada a {prof_elegido}."
                )
            else:
                if any(k in an for k in ("orientacion", "consejo", "parvulario")):
                    prof_elegido = jef_map.get(_norm_curso_key(c_nom))
                if not prof_elegido and cell_col and len(color_to_profs.get(cell_col, [])) == 1:
                    prof_elegido = color_to_profs[cell_col][0]

            if prof_elegido:
                cargas.append(
                    {
                        "curso": c_nom,
                        "asignatura": asig_nom,
                        "profesor": prof_elegido,
                        "horas": horas,
                    }
                )
                prof_asigs[prof_elegido].add(asig_nom)
                prof_cursos[prof_elegido].add(c_nom)
                prof_horas_sum[prof_elegido] += horas
            else:
                col_l = openpyxl.utils.get_column_letter(c_idx)
                sin_asignar.append(
                    {
                        "celda": f"{col_l}{r}",
                        "curso": c_nom,
                        "asignatura": asig_nom,
                        "horas": horas,
                    }
                )

        if tiene_algun_valor and asig_nom not in asignaturas_dict:
            franja, intens, doble = _inferir_prioridad_asignatura(asig_nom)
            asignaturas_dict[asig_nom] = {
                "nombre": asig_nom,
                "preferencia_franja": franja,
                "intensidad_franja": intens,
                "prefiere_bloque_doble": doble,
            }

    # 4. Parsear hoja ELECTIVOS si corresponde
    electivos_parsed: List[Dict] = []
    if tiene_hoja_electivos and hoja_el:
        ws_e = wb_v[hoja_el]
        cursos_el_lista = [c["nombre"] for c in cursos_meta if c["nombre"] in cursos_con_electivos]
        if not cursos_el_lista:
            cursos_el_lista = [c["nombre"] for c in cursos_meta if any(k in _norm(c["nombre"]) for k in ("iii", "iv"))]

        cur_el = None
        for r in range(1, ws_e.max_row + 1):
            a = ws_e.cell(r, 1).value
            b = ws_e.cell(r, 2).value
            c = ws_e.cell(r, 3).value
            if a and str(a).strip():
                cur_el = {
                    "nombre": str(a).strip().title(),
                    "horas_semanales": 6,
                    "cursos": cursos_el_lista,
                    "docentes": [],
                }
                electivos_parsed.append(cur_el)
            if cur_el and b and c:
                sec_nom = str(b).strip().title()
                pm = _match_profesor(str(c), prof_names, prof_asigs, sec_nom)
                if pm:
                    if not any(d[0] == pm for d in cur_el["docentes"]):
                        cur_el["docentes"].append((pm, sec_nom))
                        for cn in cursos_el_lista:
                            prof_cursos[pm].add(cn)
                        prof_asigs[pm].add(sec_nom)
                else:
                    conflictos_formula.append(
                        f"Electivo '{cur_el['nombre']}' ({sec_nom}): no se pudo identificar docente '{str(c).strip()}'."
                    )

    # 5. Armar lista final de profesores con especialidades y cursos semi-asignados
    orden_cursos = {c["nombre"]: idx for idx, c in enumerate(cursos_meta)}
    profesores_final = []
    for p in profesores_raw:
        nom = p["nombre"]
        esps = sorted(prof_asigs.get(nom, set()))
        cursos_p = sorted(prof_cursos.get(nom, set()), key=lambda x: orden_cursos.get(x, 999))
        h_sala = max(p["horas_en_sala"], prof_horas_sum.get(nom, 0))
        h_cont = max(p["horas_contrato"], min(44, h_sala))
        h_nolec = max(0, h_cont - min(h_cont, h_sala))
        profesores_final.append(
            {
                "nombre": nom,
                "especialidades": ", ".join(esps),
                "cursos_asignados": cursos_p,
                "horas_contrato": h_cont,
                "horas_en_sala": h_sala,
                "horas_no_lectivas": h_nolec,
                "max_horas_dia": 8,
            }
        )

    wb_f.close()
    wb_v.close()

    return {
        "hoja": sheet_name,
        "cursos": [{"nombre": c["nombre"], "nivel_mineduc": c["nivel_mineduc"]} for c in cursos_meta],
        "asignaturas": list(asignaturas_dict.values()),
        "profesores": profesores_final,
        "cargas": cargas,
        "electivos": [e for e in electivos_parsed if e["cursos"] and e["docentes"]],
        "sin_asignar": sin_asignar,
        "conflictos_formula": conflictos_formula,
    }


def importar_analisis_a_db(analisis: Dict, reemplazar_todo: bool = True) -> Dict:
    """Carga el resultado de analizar_excel_carga() en la base SQLite de SEG-Admin."""
    if reemplazar_todo:
        limpiar_todo()

    with get_connection() as conn:
        for c in analisis["cursos"]:
            conn.execute(
                """
                INSERT INTO cursos (nombre, nivel_mineduc) VALUES (?, ?)
                ON CONFLICT(nombre) DO UPDATE SET nivel_mineduc = excluded.nivel_mineduc
                """,
                (c["nombre"], c.get("nivel_mineduc", "")),
            )

        for a in analisis["asignaturas"]:
            prio_m = 1 if a["preferencia_franja"] == "temprano" else 0
            conn.execute(
                """
                INSERT INTO asignaturas (
                    nombre, prioridad_manana, prefiere_bloque_doble, preferencia_franja, intensidad_franja
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(nombre) DO UPDATE SET
                    prioridad_manana = excluded.prioridad_manana,
                    prefiere_bloque_doble = excluded.prefiere_bloque_doble,
                    preferencia_franja = excluded.preferencia_franja,
                    intensidad_franja = excluded.intensidad_franja
                """,
                (
                    a["nombre"],
                    prio_m,
                    int(bool(a["prefiere_bloque_doble"])),
                    a["preferencia_franja"],
                    int(a["intensidad_franja"]),
                ),
            )

        for p in analisis["profesores"]:
            conn.execute(
                """
                INSERT INTO profesores (
                    nombre, especialidades, horas_contrato, horas_en_sala, horas_no_lectivas, max_horas_dia
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(nombre) DO UPDATE SET
                    especialidades = excluded.especialidades,
                    horas_contrato = excluded.horas_contrato,
                    horas_en_sala = excluded.horas_en_sala,
                    horas_no_lectivas = excluded.horas_no_lectivas,
                    max_horas_dia = excluded.max_horas_dia
                """,
                (
                    p["nombre"],
                    p["especialidades"],
                    int(p["horas_contrato"]),
                    int(p["horas_en_sala"]),
                    int(p["horas_no_lectivas"]),
                    int(p["max_horas_dia"]),
                ),
            )

        curso_ids = {r["nombre"]: r["id"] for r in conn.execute("SELECT id, nombre FROM cursos")}
        asig_ids = {r["nombre"]: r["id"] for r in conn.execute("SELECT id, nombre FROM asignaturas")}
        prof_ids = {r["nombre"]: r["id"] for r in conn.execute("SELECT id, nombre FROM profesores")}

        # Guardar cursos semi-asignados y jornada genérica por defecto para cada docente
        for p in analisis["profesores"]:
            pid = prof_ids.get(p["nombre"])
            if not pid:
                continue
            if p.get("cursos_asignados"):
                conn.execute("DELETE FROM profesor_cursos WHERE profesor_id = ?", (pid,))
                for c_nom in p["cursos_asignados"]:
                    cid = curso_ids.get(c_nom)
                    if cid:
                        conn.execute(
                            "INSERT OR IGNORE INTO profesor_cursos (profesor_id, curso_id) VALUES (?, ?)",
                            (pid, cid),
                        )
            for d_idx in range(len(DIAS_SEMANA)):
                conn.execute(
                    """
                    INSERT OR IGNORE INTO jornada_profesor (
                        profesor_id, dia, asiste, hora_llegada, hora_salida, bloque_llegada, bloque_salida
                    ) VALUES (?, ?, 1, '', '', 1, 10)
                    """,
                    (pid, d_idx),
                )

        cargas_ok = 0
        for cg in analisis["cargas"]:
            cid = curso_ids.get(cg["curso"])
            aid = asig_ids.get(cg["asignatura"])
            pid = prof_ids.get(cg["profesor"])
            if cid and aid and pid:
                conn.execute(
                    """
                    INSERT INTO carga_academica (curso_id, asignatura_id, profesor_id, horas_semanales)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(curso_id, asignatura_id) DO UPDATE SET
                        profesor_id = excluded.profesor_id,
                        horas_semanales = excluded.horas_semanales
                    """,
                    (cid, aid, pid, int(cg["horas"])),
                )
                cargas_ok += 1

        electivos_ok = 0
        for el in analisis.get("electivos", []):
            cur_el = conn.execute(
                """
                INSERT INTO electivos (nombre, horas_semanales, preferencia_franja, intensidad_franja, prefiere_bloque_doble)
                VALUES (?, ?, 'sin_preferencia', 2, 1)
                ON CONFLICT(nombre) DO UPDATE SET horas_semanales = excluded.horas_semanales
                """,
                (el["nombre"], int(el["horas_semanales"])),
            )
            row_el = conn.execute("SELECT id FROM electivos WHERE nombre = ?", (el["nombre"],)).fetchone()
            el_id = row_el["id"] if row_el else cur_el.lastrowid
            conn.execute("DELETE FROM electivo_cursos WHERE electivo_id = ?", (el_id,))
            conn.execute("DELETE FROM electivo_docentes WHERE electivo_id = ?", (el_id,))
            for c_nom in el["cursos"]:
                cid = curso_ids.get(c_nom)
                if cid:
                    conn.execute(
                        "INSERT OR IGNORE INTO electivo_cursos (electivo_id, curso_id) VALUES (?, ?)",
                        (el_id, cid),
                    )
            for p_nom, sec in el["docentes"]:
                pid = prof_ids.get(p_nom)
                if pid:
                    conn.execute(
                        "INSERT OR IGNORE INTO electivo_docentes (electivo_id, profesor_id, etiqueta_seccion) VALUES (?, ?, ?)",
                        (el_id, pid, sec),
                    )
            electivos_ok += 1

    return {
        "cursos": len(analisis["cursos"]),
        "asignaturas": len(analisis["asignaturas"]),
        "profesores": len(analisis["profesores"]),
        "cargas": cargas_ok,
        "electivos": electivos_ok,
    }

from collections import defaultdict
from typing import Dict, List, Optional, Set, Tuple
import time

from ortools.sat.python import cp_model

from src.database import DIAS_SEMANA

# Pesos blandos según nivel de intensidad (1=Suave, 2=Media, 3=Alta; 4=Estricta es restricción dura)
PESOS_INTENSIDAD = {
    1: 5,
    2: 15,
    3: 35,
}


def _obtener_ventana_almuerzo(info_jornada: Optional[Dict], bloques: List[int]) -> List[int]:
    if not info_jornada:
        return []
    alm_dif = bool(info_jornada.get("almuerzo_diferenciado"))
    b_alm_b = info_jornada.get("bloque_almuerzo_basica")
    b_alm_m = info_jornada.get("bloque_almuerzo_media")
    tiene_pausa_fija = any(
        it.get("tipo") == "almuerzo" for it in info_jornada.get("jornada", [])
    )
    if alm_dif and b_alm_b in bloques and b_alm_m in bloques and b_alm_b != b_alm_m:
        return [b_alm_b, b_alm_m]
    if not tiene_pausa_fija and len(bloques) >= 2:
        cand = [b for b in (7, 8) if b in bloques]
        if len(cand) < 2:
            mitad = len(bloques) // 2
            cand = bloques[max(0, mitad - 1) : mitad + 1]
        return cand
    return []


def validar_factibilidad_previa(
    cargas: List[Dict],
    indisponibilidades: Set[Tuple[int, int, int]],
    bloqueos_curso: Set[Tuple[int, int, int]],
    bloques: List[int],
    electivos: Optional[List[Dict]] = None,
    info_jornada: Optional[Dict] = None,
) -> List[str]:
    """Detecta problemas obvios y cuellos de botella exactos antes de correr el solver."""
    errores = []
    total_bloques_semana = len(DIAS_SEMANA) * len(bloques)
    bloques_set = set(bloques)
    bloques_manana = set((info_jornada or {}).get("bloques_manana", set()))
    bloques_tarde = {b for b in bloques if b not in bloques_manana}
    ventana_alm = _obtener_ventana_almuerzo(info_jornada, bloques)

    horas_por_curso = defaultdict(int)
    horas_por_profe = defaultdict(int)
    max_dia_profe = {}
    nombre_curso = {}
    nombre_profe = {}

    for c in cargas:
        cid = c["curso_id"]
        pid = c["profesor_id"]
        h_c = int(c["horas_semanales"])
        horas_por_curso[cid] += h_c
        horas_por_profe[pid] += h_c
        max_dia_profe[pid] = int(c["max_horas_dia"])
        nombre_curso[cid] = c["curso_nombre"]
        nombre_profe[pid] = c["profesor_nombre"]

        # Revisar intersección Curso ∩ Docente + tope 2 bloques/día por asignatura + franja estricta
        franja = c.get("preferencia_franja") or (
            "temprano" if c.get("prioridad_manana") else "sin_preferencia"
        )
        intensidad = int(c.get("intensidad_franja", 2))
        bloques_validos_c = bloques
        if franja == "temprano" and intensidad >= 4 and bloques_manana:
            bloques_validos_c = [b for b in bloques if b in bloques_manana]
        elif franja == "tarde" and intensidad >= 4 and bloques_tarde:
            bloques_validos_c = [b for b in bloques if b in bloques_tarde]

        cap_carga = 0
        dias_con_espacio = 0
        for d in range(len(DIAS_SEMANA)):
            libres_d = [
                b for b in bloques_validos_c
                if (cid, d, b) not in bloqueos_curso and (pid, d, b) not in indisponibilidades
            ]
            if libres_d:
                dias_con_espacio += 1
                cap_carga += min(2, len(libres_d))
        if h_c > cap_carga:
            nota_est = f" (prioridad '{franja}' en modo Estricta)" if (intensidad >= 4 and franja != "sin_preferencia") else ""
            errores.append(
                f"[Carga imposible] {c['curso_nombre']} — {c['asignatura_nombre']} ({c['profesor_nombre']}): "
                f"pide {h_c} h/sem, pero con máximo 2 bloq/día y las matrices actuales solo caben {cap_carga} bloque(s) "
                f"en {dias_con_espacio} día(s) en común{nota_est}."
            )

    for el in (electivos or []):
        h_el = int(el.get("horas_semanales", 0))
        if h_el <= 0:
            continue
        cursos_el = el.get("cursos", [])
        docentes_el = el.get("docentes", [])
        if not cursos_el or not docentes_el:
            continue

        for c in cursos_el:
            horas_por_curso[c["curso_id"]] += h_el
            nombre_curso[c["curso_id"]] = c["curso_nombre"]
        for p in docentes_el:
            pid = p["profesor_id"]
            horas_por_profe[pid] += h_el
            max_dia_profe[pid] = int(p.get("max_horas_dia", 6))
            nombre_profe[pid] = p["profesor_nombre"]

        cap_el = 0
        bloques_comunes = 0
        for d in range(len(DIAS_SEMANA)):
            libres_d = 0
            for b in bloques:
                curso_bloq = any((c["curso_id"], d, b) in bloqueos_curso for c in cursos_el)
                prof_bloq = any((p["profesor_id"], d, b) in indisponibilidades for p in docentes_el)
                if not curso_bloq and not prof_bloq:
                    libres_d += 1
            bloques_comunes += libres_d
            cap_el += min(2, libres_d)
        if h_el > bloques_comunes or h_el > cap_el:
            errores.append(
                f"[Electivo sin espacio] '{el['nombre']}' pide {h_el} h/sem, pero sus cursos y docentes solo coinciden en "
                f"{bloques_comunes} bloques comunes (máx. {cap_el} respetando 2 bloq/día)."
            )

    for cid, h in horas_por_curso.items():
        bloq_c = sum(1 for (c_id, _, b) in bloqueos_curso if c_id == cid and b in bloques_set)
        disp_c = total_bloques_semana - bloq_c
        if h > disp_c:
            errores.append(
                f"[Curso sobrecargado] {nombre_curso[cid]} tiene {h} horas asignadas (incl. electivos), "
                f"pero solo {disp_c} bloques habilitados en su matriz semanal (faltan {h - disp_c})."
            )

    for pid, h in horas_por_profe.items():
        cap_real_semana = 0
        dias_habiles = 0
        total_disp_matriz = 0
        for d in range(len(DIAS_SEMANA)):
            disp_d = [b for b in bloques if (pid, d, b) not in indisponibilidades]
            total_disp_matriz += len(disp_d)
            if disp_d:
                dias_habiles += 1
            efectivo_d = len(disp_d)
            if len(ventana_alm) >= 2 and all(ba in disp_d for ba in ventana_alm):
                efectivo_d -= 1  # Al menos 1 bloque libre para almuerzo
            cap_real_semana += min(max_dia_profe[pid], efectivo_d)
        if h > total_disp_matriz:
            errores.append(
                f"[Docente sin disponibilidad] {nombre_profe[pid]} tiene {h} h/sem asignadas, pero solo "
                f"{total_disp_matriz} bloques de clase habilitados en su matriz/jornada (faltan {h - total_disp_matriz})."
            )
        elif h > cap_real_semana:
            errores.append(
                f"[Tope diario / almuerzo docente] {nombre_profe[pid]} tiene {h} h/sem asignadas, pero su capacidad real "
                f"es {cap_real_semana} bloq/sem ({dias_habiles} días habilitados, Máx/día = {max_dia_profe[pid]} y 1 bloque de almuerzo). "
                f"Sube su Máx/día en Docentes o amplía su matriz."
            )

    return errores


def _diagnosticar_infactibilidad_ortools(
    cargas: List[Dict],
    electivos_validos: List[Dict],
    indisp_set: Set[Tuple[int, int, int]],
    bloq_curso_set: Set[Tuple[int, int, int]],
    bloques: List[int],
    bloques_manana: Set[int],
    bloques_tarde: Set[int],
    ventana_almuerzo: List[int],
    cargas_por_curso: Dict[int, List[Dict]],
    cargas_por_profesor: Dict[int, List[Dict]],
    electivos_por_curso: Dict[int, List[Dict]],
    electivos_por_profesor: Dict[int, List[Dict]],
    max_horas_profesor: Dict[int, int],
    todos_cursos_ids: Set[int],
    todos_profes_ids: Set[int],
    reglas_activas: Optional[List[Dict]] = None,
) -> List[str]:
    """
    Ejecuta un modelo relajado rápido (~6s) para identificar exactamente qué restricciones
    (profesor, curso, asignatura, día o regla) están causando la infactibilidad.
    """
    dias = list(range(len(DIAS_SEMANA)))
    m = cp_model.CpModel()
    penalizaciones = []

    nombre_profe = {}
    nombre_curso = {}
    for c in cargas:
        nombre_profe[c["profesor_id"]] = c["profesor_nombre"]
        nombre_curso[c["curso_id"]] = c["curso_nombre"]
    for el in electivos_validos:
        for cu in el["cursos"]:
            nombre_curso[cu["curso_id"]] = cu["curso_nombre"]
        for pr in el["docentes"]:
            nombre_profe[pr["profesor_id"]] = pr["profesor_nombre"]

    x = {(c["id"], d, b): m.NewBoolVar(f"dx_{c['id']}_{d}_{b}") for c in cargas for d in dias for b in bloques}
    y = {(el["id"], d, b): m.NewBoolVar(f"dy_{el['id']}_{d}_{b}") for el in electivos_validos for d in dias for b in bloques}

    # 1. Cero topes por curso y por profesor (siempre duros)
    for cid in todos_cursos_ids:
        lc, le = cargas_por_curso[cid], electivos_por_curso[cid]
        for d in dias:
            for b in bloques:
                m.Add(sum(x[(c["id"], d, b)] for c in lc) + sum(y[(el["id"], d, b)] for el in le) <= 1)
    for pid in todos_profes_ids:
        lc, le = cargas_por_profesor[pid], electivos_por_profesor[pid]
        for d in dias:
            for b in bloques:
                m.Add(sum(x[(c["id"], d, b)] for c in lc) + sum(y[(el["id"], d, b)] for el in le) <= 1)

    # 2. Horas semanales con holgura muy cara (si no caben ni relajando lo demás)
    slack_horas_c = {}
    for c in cargas:
        sh = m.NewIntVar(0, int(c["horas_semanales"]), f"dsh_c{c['id']}")
        m.Add(sum(x[(c["id"], d, b)] for d in dias for b in bloques) + sh == int(c["horas_semanales"]))
        slack_horas_c[c["id"]] = (sh, c)
        penalizaciones.append(250 * sh)
    slack_horas_e = {}
    for el in electivos_validos:
        sh = m.NewIntVar(0, int(el["horas_semanales"]), f"dsh_e{el['id']}")
        m.Add(sum(y[(el["id"], d, b)] for d in dias for b in bloques) + sh == int(el["horas_semanales"]))
        slack_horas_e[el["id"]] = (sh, el)
        penalizaciones.append(250 * sh)

    # 3. Indisponibilidades docentes (peso 40) y bloqueos de curso (peso 60)
    viol_indisp = {}
    for pid in todos_profes_ids:
        lc, le = cargas_por_profesor[pid], electivos_por_profesor[pid]
        for d in dias:
            for b in bloques:
                if (pid, d, b) in indisp_set:
                    v = m.NewBoolVar(f"dvi_{pid}_{d}_{b}")
                    m.Add(sum(x[(c["id"], d, b)] for c in lc) + sum(y[(el["id"], d, b)] for el in le) <= v)
                    viol_indisp[(pid, d, b)] = v
                    penalizaciones.append(40 * v)

    viol_bloq_c = {}
    for cid in todos_cursos_ids:
        lc, le = cargas_por_curso[cid], electivos_por_curso[cid]
        for d in dias:
            for b in bloques:
                if (cid, d, b) in bloq_curso_set:
                    v = m.NewBoolVar(f"dvc_{cid}_{d}_{b}")
                    m.Add(sum(x[(c["id"], d, b)] for c in lc) + sum(y[(el["id"], d, b)] for el in le) <= v)
                    viol_bloq_c[(cid, d, b)] = v
                    penalizaciones.append(60 * v)

    # 4. Tope máximo diario docente (peso 10) y almuerzo docente (peso 25)
    slack_max_dia = {}
    slack_alm = {}
    for pid in todos_profes_ids:
        lc, le = cargas_por_profesor[pid], electivos_por_profesor[pid]
        for d in dias:
            sm = m.NewIntVar(0, len(bloques), f"dsm_{pid}_{d}")
            m.Add(
                sum(x[(c["id"], d, b)] for c in lc for b in bloques)
                + sum(y[(el["id"], d, b)] for el in le for b in bloques)
                <= max_horas_profesor[pid] + sm
            )
            slack_max_dia[(pid, d)] = sm
            penalizaciones.append(10 * sm)
            if len(ventana_almuerzo) >= 2:
                sa = m.NewBoolVar(f"dsa_{pid}_{d}")
                m.Add(
                    sum(x[(c["id"], d, ba)] for c in lc for ba in ventana_almuerzo)
                    + sum(y[(el["id"], d, ba)] for el in le for ba in ventana_almuerzo)
                    <= (len(ventana_almuerzo) - 1) + sa
                )
                slack_alm[(pid, d)] = sa
                penalizaciones.append(25 * sa)

    # 5. Máximo 2 bloques/día de la misma asignatura o electivo (peso 12)
    slack_max2_c = {}
    for c in cargas:
        for d in dias:
            s2 = m.NewIntVar(0, len(bloques), f"ds2_c{c['id']}_{d}")
            m.Add(sum(x[(c["id"], d, b)] for b in bloques) <= 2 + s2)
            slack_max2_c[(c["id"], d)] = (s2, c)
            penalizaciones.append(12 * s2)
    slack_max2_e = {}
    for el in electivos_validos:
        for d in dias:
            s2 = m.NewIntVar(0, len(bloques), f"ds2_e{el['id']}_{d}")
            m.Add(sum(y[(el["id"], d, b)] for b in bloques) <= 2 + s2)
            slack_max2_e[(el["id"], d)] = (s2, el)
            penalizaciones.append(12 * s2)

    # 6. Prioridades en modo Estricta (peso 15)
    viol_estricta = {}
    for c in cargas:
        franja = c.get("preferencia_franja") or ("temprano" if c.get("prioridad_manana") else "sin_preferencia")
        if int(c.get("intensidad_franja", 2)) >= 4 and franja in ("temprano", "tarde"):
            obj_b = bloques_manana if franja == "temprano" else bloques_tarde
            prohib = [b for b in bloques if b not in obj_b]
            if prohib:
                ve = m.NewIntVar(0, int(c["horas_semanales"]), f"dve_c{c['id']}")
                m.Add(sum(x[(c["id"], d, b)] for d in dias for b in prohib) == ve)
                viol_estricta[c["id"]] = (ve, c, franja)
                penalizaciones.append(15 * ve)

    m.Minimize(sum(penalizaciones))
    s_diag = cp_model.CpSolver()
    s_diag.parameters.max_time_in_seconds = 6.0
    s_diag.parameters.num_search_workers = 4
    st_diag = s_diag.Solve(m)

    hallazgos = []
    if st_diag not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return [
            "Incluso relajando restricciones secundarias no se pudo resolver el diagnóstico en 6s. "
            "Revisa si hay reglas IA duras contradictorias o exceso de horas en cursos/docentes."
        ]

    # Reportar violaciones encontradas
    for _, (sh, c) in slack_horas_c.items():
        val = s_diag.Value(sh)
        if val > 0:
            hallazgos.append(
                f"❌ **Horas sin cabida:** {c['curso_nombre']} — {c['asignatura_nombre']} ({c['profesor_nombre']}) "
                f"quedó con **{val}** bloque(s) sin poder asignarse."
            )
    for _, (sh, el) in slack_horas_e.items():
        val = s_diag.Value(sh)
        if val > 0:
            hallazgos.append(
                f"❌ **Electivo sin cabida:** '{el['nombre']}' quedó con **{val}** bloque(s) sin poder asignarse."
            )

    por_profe_maxd = defaultdict(list)
    for (pid, d), sm in slack_max_dia.items():
        val = s_diag.Value(sm)
        if val > 0:
            por_profe_maxd[pid].append(f"{DIAS_SEMANA[d]} ({max_horas_profesor[pid] + val} bloq)")
    for pid, det in por_profe_maxd.items():
        hallazgos.append(
            f"👩‍🏫 **Tope Máx/día muy bajo:** **{nombre_profe.get(pid, pid)}** (Máx/día = {max_horas_profesor[pid]}) "
            f"necesita más bloques el {', '.join(det)}. Sube su `Máx/día` en Docentes."
        )

    por_profe_alm = defaultdict(list)
    for (pid, d), sa in slack_alm.items():
        if s_diag.Value(sa) > 0:
            por_profe_alm[pid].append(DIAS_SEMANA[d])
    for pid, dias_a in por_profe_alm.items():
        hallazgos.append(
            f"🍽️ **Conflicto de almuerzo docente:** **{nombre_profe.get(pid, pid)}** necesita dictar en ambos turnos "
            f"de almuerzo ({', '.join(f'B{ba}' for ba in ventana_almuerzo)}) el {', '.join(dias_a)} para calzar su carga."
        )

    for (_, d), (s2, c) in slack_max2_c.items():
        val = s_diag.Value(s2)
        if val > 0:
            hallazgos.append(
                f"📚 **Tope 2 bloques/día por ramo:** {c['curso_nombre']} — {c['asignatura_nombre']} ({c['profesor_nombre']}) "
                f"necesitó {2 + val} bloques el {DIAS_SEMANA[d]}."
            )
    for (_, d), (s2, el) in slack_max2_e.items():
        val = s_diag.Value(s2)
        if val > 0:
            hallazgos.append(
                f"🔀 **Tope 2 bloques/día electivo:** '{el['nombre']}' necesitó {2 + val} bloques el {DIAS_SEMANA[d]}."
            )

    por_profe_ind = defaultdict(list)
    for (pid, d, b), v in viol_indisp.items():
        if s_diag.Value(v) > 0:
            por_profe_ind[pid].append(f"{DIAS_SEMANA[d][:3]} B{b}")
    for pid, celdas in por_profe_ind.items():
        hallazgos.append(
            f"🚫 **Matriz/jornada docente demasiado cerrada:** **{nombre_profe.get(pid, pid)}** requiere abrir "
            f"{len(celdas)} bloque(s): {', '.join(celdas[:8])}{'...' if len(celdas) > 8 else ''}."
        )

    por_curso_bloq = defaultdict(list)
    for (cid, d, b), v in viol_bloq_c.items():
        if s_diag.Value(v) > 0:
            por_curso_bloq[cid].append(f"{DIAS_SEMANA[d][:3]} B{b}")
    for cid, celdas in por_curso_bloq.items():
        hallazgos.append(
            f"🎓 **Matriz de curso demasiado cerrada:** **{nombre_curso.get(cid, cid)}** requiere abrir "
            f"{len(celdas)} bloque(s): {', '.join(celdas[:8])}{'...' if len(celdas) > 8 else ''}."
        )

    for _, (ve, c, franja) in viol_estricta.items():
        val = s_diag.Value(ve)
        if val > 0:
            hallazgos.append(
                f"⏰ **Prioridad Estricta conflictiva:** {c['asignatura_nombre']} en {c['curso_nombre']} tiene prioridad "
                f"'{franja}' en modo **Estricta**, pero {val} bloque(s) no cupieron en esa franja. Bájala a 'Alta' o 'Media'."
            )

    if not hallazgos and reglas_activas:
        n_duras = sum(1 for r in reglas_activas if r.get("activa") and r.get("es_dura"))
        hallazgos.append(
            f"🤖 **Reglas IA duras en conflicto:** Sin las reglas IA el horario sí es factible; revisa tus {n_duras} regla(s) IA en modo Obligatoria."
        )

    return hallazgos


def _aplicar_reglas_personalizadas(
    model: cp_model.CpModel,
    x: Dict,
    y: Dict,
    objetivo: List,
    cargas: List[Dict],
    electivos: List[Dict],
    reglas: List[Dict],
    bloques: List[int],
    cargas_por_profesor: Dict[int, List[Dict]],
    electivos_por_profesor: Dict[int, List[Dict]],
) -> List[str]:
    avisos = []
    dias_todos = list(range(len(DIAS_SEMANA)))
    bloques_set = set(bloques)
    prof_nombre_a_id = {c["profesor_nombre"].lower(): c["profesor_id"] for c in cargas}
    for el in electivos:
        for p in el.get("docentes", []):
            prof_nombre_a_id[p["profesor_nombre"].lower()] = p["profesor_id"]

    for r in reglas:
        tipo = r["tipo_regla"]
        params = r["parametros"]
        es_dura = bool(r["es_dura"])
        peso = int(r.get("peso", 15))
        rid = r["id"]

        if tipo == "profesor_no_disponible":
            p_nom = (params.get("profesor") or "").lower()
            pid = prof_nombre_a_id.get(p_nom)
            if pid is None:
                avisos.append(f"Regla #{rid} ignorada: profesor '{params.get('profesor')}' sin carga activa.")
                continue
            dias_r = [d for d in params.get("dias", dias_todos) if d in dias_todos]
            bloques_r = [b for b in params.get("bloques", bloques) if b in bloques_set]
            for c in cargas_por_profesor.get(pid, []):
                for d in dias_r:
                    for b in bloques_r:
                        if es_dura:
                            model.Add(x[(c["id"], d, b)] == 0)
                        else:
                            objetivo.append(-peso * x[(c["id"], d, b)])
            for el in electivos_por_profesor.get(pid, []):
                for d in dias_r:
                    for b in bloques_r:
                        if es_dura:
                            model.Add(y[(el["id"], d, b)] == 0)
                        else:
                            objetivo.append(-peso * y[(el["id"], d, b)])

        elif tipo == "asignatura_rango_bloques":
            a_nom = (params.get("asignatura") or "").lower()
            c_nom = (params.get("curso") or "").lower() or None
            dias_r = [d for d in params.get("dias", dias_todos) if d in dias_todos]
            permitidos = {b for b in params.get("bloques", bloques) if b in bloques_set}
            prohibidos = [b for b in bloques if b not in permitidos]
            for c in cargas:
                if c["asignatura_nombre"].lower() != a_nom:
                    continue
                if c_nom and c["curso_nombre"].lower() != c_nom:
                    continue
                for d in dias_r:
                    for b in prohibidos:
                        if es_dura:
                            model.Add(x[(c["id"], d, b)] == 0)
                        else:
                            objetivo.append(-peso * x[(c["id"], d, b)])

        elif tipo == "asignatura_evitar_bloques":
            a_nom = (params.get("asignatura") or "").lower()
            c_nom = (params.get("curso") or "").lower() or None
            dias_r = [d for d in params.get("dias", dias_todos) if d in dias_todos]
            evitar = [b for b in params.get("bloques", []) if b in bloques_set]
            for c in cargas:
                if c["asignatura_nombre"].lower() != a_nom:
                    continue
                if c_nom and c["curso_nombre"].lower() != c_nom:
                    continue
                for d in dias_r:
                    for b in evitar:
                        if es_dura:
                            model.Add(x[(c["id"], d, b)] == 0)
                        else:
                            objetivo.append(-peso * x[(c["id"], d, b)])

        elif tipo == "curso_evitar_dia":
            c_nom = (params.get("curso") or "").lower()
            a_nom = (params.get("asignatura") or "").lower() or None
            dias_r = [d for d in params.get("dias", []) if d in dias_todos]
            for c in cargas:
                if c["curso_nombre"].lower() != c_nom:
                    continue
                if a_nom and c["asignatura_nombre"].lower() != a_nom:
                    continue
                for d in dias_r:
                    for b in bloques:
                        if es_dura:
                            model.Add(x[(c["id"], d, b)] == 0)
                        else:
                            objetivo.append(-peso * x[(c["id"], d, b)])
            if not a_nom:
                for el in electivos:
                    if any(cu["curso_nombre"].lower() == c_nom for cu in el["cursos"]):
                        for d in dias_r:
                            for b in bloques:
                                if es_dura:
                                    model.Add(y[(el["id"], d, b)] == 0)
                                else:
                                    objetivo.append(-peso * y[(el["id"], d, b)])

        elif tipo == "bloque_fijo":
            c_nom = (params.get("curso") or "").lower()
            a_nom = (params.get("asignatura") or "").lower()
            d = params.get("dia")
            b = params.get("bloque")
            if d not in dias_todos or b not in bloques_set:
                continue
            for c in cargas:
                if c["curso_nombre"].lower() == c_nom and c["asignatura_nombre"].lower() == a_nom:
                    if es_dura:
                        model.Add(x[(c["id"], d, b)] == 1)
                    else:
                        objetivo.append(peso * x[(c["id"], d, b)])

        elif tipo == "profesor_max_horas_dia_especifico":
            p_nom = (params.get("profesor") or "").lower()
            pid = prof_nombre_a_id.get(p_nom)
            if pid is None:
                continue
            dias_r = [d for d in params.get("dias", dias_todos) if d in dias_todos]
            max_h = int(params.get("max_horas", 4))
            lista_cargas = cargas_por_profesor.get(pid, [])
            lista_el = electivos_por_profesor.get(pid, [])
            for d in dias_r:
                suma_dia = (
                    sum(x[(c["id"], d, b)] for c in lista_cargas for b in bloques)
                    + sum(y[(el["id"], d, b)] for el in lista_el for b in bloques)
                )
                if es_dura:
                    model.Add(suma_dia <= max_h)
                else:
                    exceso = model.NewIntVar(0, len(bloques), f"exc_r{rid}_d{d}")
                    model.Add(exceso >= suma_dia - max_h)
                    objetivo.append(-peso * exceso)

        elif tipo == "mismo_bloque_libre_profesores":
            nombres_p = [n.lower() for n in params.get("profesores", [])]
            pids = [prof_nombre_a_id[n] for n in nombres_p if n in prof_nombre_a_id]
            if len(pids) < 2:
                continue
            cant = int(params.get("cantidad_bloques_semana", 1))
            dias_r = [d for d in params.get("dias", dias_todos) if d in dias_todos]
            libres_vars = []
            for d in dias_r:
                for b in bloques:
                    v_libre = model.NewBoolVar(f"libre_r{rid}_d{d}_b{b}")
                    suma_ocup = (
                        sum(
                            x[(c["id"], d, b)]
                            for pid in pids
                            for c in cargas_por_profesor.get(pid, [])
                        )
                        + sum(
                            y[(el["id"], d, b)]
                            for pid in pids
                            for el in electivos_por_profesor.get(pid, [])
                        )
                    )
                    model.Add(suma_ocup == 0).OnlyEnforceIf(v_libre)
                    model.Add(suma_ocup >= 1).OnlyEnforceIf(v_libre.Not())
                    libres_vars.append(v_libre)
            if es_dura:
                model.Add(sum(libres_vars) >= cant)
            else:
                cumplidos = model.NewIntVar(0, cant, f"cump_r{rid}")
                model.Add(cumplidos <= sum(libres_vars))
                objetivo.append(peso * cumplidos)

    return avisos


def generar_horario_ortools(
    cargas: List[Dict],
    indisponibilidades: List[Tuple[int, int, int]],
    info_jornada: Dict,
    bloqueos_curso: Optional[List[Tuple[int, int, int]]] = None,
    reglas_activas: Optional[List[Dict]] = None,
    electivos: Optional[List[Dict]] = None,
    factor_prioridad_franja: float = 1.0,
    peso_bloque_doble: int = 6,
    peso_compacto_profesor: int = 3,
    tiempo_limite_seg: int = 15,
) -> Dict:
    electivos_validos = [
        el
        for el in (electivos or [])
        if el.get("cursos") and el.get("docentes") and int(el.get("horas_semanales", 0)) > 0
    ]
    if not cargas and not electivos_validos:
        return {"ok": False, "mensaje": "No hay carga académica ni electivos registrados."}

    bloques = info_jornada["bloques"]
    bloques_manana = info_jornada["bloques_manana"]
    bloques_tarde = {b for b in bloques if b not in bloques_manana}
    pares_sin_pausa = info_jornada["pares_consecutivos_sin_pausa"]

    if not bloques:
        return {"ok": False, "mensaje": "La jornada no tiene bloques de clase configurados."}

    indisp_set = set(indisponibilidades)
    bloq_curso_set = set(bloqueos_curso or [])

    errores_previos = validar_factibilidad_previa(
        cargas, indisp_set, bloq_curso_set, bloques, electivos_validos, info_jornada
    )
    if errores_previos:
        return {
            "ok": False,
            "estado_fallo": "previo",
            "mensaje": f"Se detectaron {len(errores_previos)} problema(s) de capacidad antes de optimizar:",
            "diagnostico": errores_previos,
            "duracion": 0.0,
        }

    inicio = time.time()
    model = cp_model.CpModel()
    dias = range(len(DIAS_SEMANA))

    # Variables para clases regulares: x[(carga_id, d, b)]
    x = {}
    for c in cargas:
        cid = c["id"]
        pid = c["profesor_id"]
        curso_id = c["curso_id"]
        for d in dias:
            for b in bloques:
                var = model.NewBoolVar(f"x_c{cid}_d{d}_b{b}")
                x[(cid, d, b)] = var
                if (pid, d, b) in indisp_set or (curso_id, d, b) in bloq_curso_set:
                    model.Add(var == 0)

    # Variables para electivos compartidos: y[(electivo_id, d, b)]
    # Todos los cursos y docentes del electivo quedan sincronizados en el mismo bloque
    y = {}
    for el in electivos_validos:
        eid = el["id"]
        c_ids = [c["curso_id"] for c in el["cursos"]]
        p_ids = [p["profesor_id"] for p in el["docentes"]]
        for d in dias:
            for b in bloques:
                var = model.NewBoolVar(f"y_e{eid}_d{d}_b{b}")
                y[(eid, d, b)] = var
                if any((cid, d, b) in bloq_curso_set for cid in c_ids) or any(
                    (pid, d, b) in indisp_set for pid in p_ids
                ):
                    model.Add(var == 0)

    # 1. Cumplir exactamente las horas semanales de cada carga regular y cada electivo
    for c in cargas:
        cid = c["id"]
        model.Add(
            sum(x[(cid, d, b)] for d in dias for b in bloques) == c["horas_semanales"]
        )
    for el in electivos_validos:
        eid = el["id"]
        model.Add(
            sum(y[(eid, d, b)] for d in dias for b in bloques) == int(el["horas_semanales"])
        )

    cargas_por_curso = defaultdict(list)
    cargas_por_profesor = defaultdict(list)
    electivos_por_curso = defaultdict(list)
    electivos_por_profesor = defaultdict(list)
    max_horas_profesor = {}
    todos_cursos_ids = set()
    todos_profes_ids = set()

    for c in cargas:
        cargas_por_curso[c["curso_id"]].append(c)
        cargas_por_profesor[c["profesor_id"]].append(c)
        max_horas_profesor[c["profesor_id"]] = c["max_horas_dia"]
        todos_cursos_ids.add(c["curso_id"])
        todos_profes_ids.add(c["profesor_id"])

    for el in electivos_validos:
        for cu in el["cursos"]:
            electivos_por_curso[cu["curso_id"]].append(el)
            todos_cursos_ids.add(cu["curso_id"])
        for pr in el["docentes"]:
            pid = pr["profesor_id"]
            electivos_por_profesor[pid].append(el)
            if pid not in max_horas_profesor:
                max_horas_profesor[pid] = pr.get("max_horas_dia", 6)
            todos_profes_ids.add(pid)

    # 2. Cero topes por curso (clases regulares + electivos donde participa)
    for curso_id in todos_cursos_ids:
        lista_cargas = cargas_por_curso[curso_id]
        lista_el = electivos_por_curso[curso_id]
        for d in dias:
            for b in bloques:
                model.Add(
                    sum(x[(c["id"], d, b)] for c in lista_cargas)
                    + sum(y[(el["id"], d, b)] for el in lista_el)
                    <= 1
                )

    # 3. Cero topes por profesor, tope máximo diario y al menos 1 bloque libre para almuerzo al día
    alm_dif = bool(info_jornada.get("almuerzo_diferenciado"))
    b_alm_b = info_jornada.get("bloque_almuerzo_basica")
    b_alm_m = info_jornada.get("bloque_almuerzo_media")
    tiene_pausa_almuerzo_fija = any(
        it.get("tipo") == "almuerzo" for it in info_jornada.get("jornada", [])
    )
    ventana_almuerzo: List[int] = []
    if alm_dif and b_alm_b in bloques and b_alm_m in bloques and b_alm_b != b_alm_m:
        ventana_almuerzo = [b_alm_b, b_alm_m]
    elif not tiene_pausa_almuerzo_fija and len(bloques) >= 2:
        cand_alm = [b for b in (7, 8) if b in bloques]
        if len(cand_alm) < 2:
            mitad = len(bloques) // 2
            cand_alm = bloques[max(0, mitad - 1) : mitad + 1]
        ventana_almuerzo = cand_alm

    for prof_id in todos_profes_ids:
        lista_cargas = cargas_por_profesor[prof_id]
        lista_el = electivos_por_profesor[prof_id]
        for d in dias:
            for b in bloques:
                model.Add(
                    sum(x[(c["id"], d, b)] for c in lista_cargas)
                    + sum(y[(el["id"], d, b)] for el in lista_el)
                    <= 1
                )
            model.Add(
                sum(x[(c["id"], d, b)] for c in lista_cargas for b in bloques)
                + sum(y[(el["id"], d, b)] for el in lista_el for b in bloques)
                <= max_horas_profesor[prof_id]
            )
            if len(ventana_almuerzo) >= 2:
                ocup_ventana = sum(
                    x[(c["id"], d, ba)] for c in lista_cargas for ba in ventana_almuerzo
                ) + sum(
                    y[(el["id"], d, ba)] for el in lista_el for ba in ventana_almuerzo
                )
                # Al menos 1 bloque libre dentro de la ventana de almuerzo cada día
                model.Add(ocup_ventana <= len(ventana_almuerzo) - 1)

    # 4. Máximo 2 bloques diarios de la misma asignatura o del mismo electivo
    for c in cargas:
        cid = c["id"]
        for d in dias:
            model.Add(sum(x[(cid, d, b)] for b in bloques) <= 2)
    for el in electivos_validos:
        eid = el["id"]
        for d in dias:
            model.Add(sum(y[(eid, d, b)] for b in bloques) <= 2)

    objetivo = []

    # Reglas personalizadas (IA o manuales)
    avisos = []
    if reglas_activas:
        avisos = _aplicar_reglas_personalizadas(
            model,
            x,
            y,
            objetivo,
            cargas,
            electivos_validos,
            reglas_activas,
            bloques,
            cargas_por_profesor,
            electivos_por_profesor,
        )

    # Preferencias flexibles por asignatura (temprano / tarde + qué tan estricta)
    for c in cargas:
        franja = c.get("preferencia_franja") or (
            "temprano" if c.get("prioridad_manana") else "sin_preferencia"
        )
        intensidad = int(c.get("intensidad_franja", 2))
        if franja == "sin_preferencia":
            continue
        cid = c["id"]
        bloques_objetivo = bloques_manana if franja == "temprano" else bloques_tarde
        if not bloques_objetivo:
            continue
        if intensidad >= 4:
            for d in dias:
                for b in bloques:
                    if b not in bloques_objetivo:
                        model.Add(x[(cid, d, b)] == 0)
        else:
            peso_base = PESOS_INTENSIDAD.get(intensidad, 15)
            peso_final = max(1, int(round(peso_base * factor_prioridad_franja)))
            for d in dias:
                for b in bloques_objetivo:
                    objetivo.append(peso_final * x[(cid, d, b)])

    # Preferencias flexibles por electivo
    for el in electivos_validos:
        franja = el.get("preferencia_franja") or "sin_preferencia"
        intensidad = int(el.get("intensidad_franja", 2))
        if franja == "sin_preferencia":
            continue
        eid = el["id"]
        bloques_objetivo = bloques_manana if franja == "temprano" else bloques_tarde
        if not bloques_objetivo:
            continue
        if intensidad >= 4:
            for d in dias:
                for b in bloques:
                    if b not in bloques_objetivo:
                        model.Add(y[(eid, d, b)] == 0)
        else:
            peso_base = PESOS_INTENSIDAD.get(intensidad, 15)
            peso_final = max(1, int(round(peso_base * factor_prioridad_franja)))
            for d in dias:
                for b in bloques_objetivo:
                    objetivo.append(peso_final * y[(eid, d, b)])

    # Preferencia: Bloques dobles consecutivos SIN recreo ni almuerzo entre medio
    if peso_bloque_doble > 0 and pares_sin_pausa:
        for c in cargas:
            if c["prefiere_bloque_doble"] and c["horas_semanales"] >= 2:
                cid = c["id"]
                for d in dias:
                    for b1, b2 in pares_sin_pausa:
                        par = model.NewBoolVar(f"par_c{cid}_d{d}_b{b1}_{b2}")
                        model.AddBoolAnd([x[(cid, d, b1)], x[(cid, d, b2)]]).OnlyEnforceIf(par)
                        model.AddBoolOr(
                            [x[(cid, d, b1)].Not(), x[(cid, d, b2)].Not()]
                        ).OnlyEnforceIf(par.Not())
                        objetivo.append(peso_bloque_doble * par)

        for el in electivos_validos:
            if el.get("prefiere_bloque_doble", 1) and int(el["horas_semanales"]) >= 2:
                eid = el["id"]
                for d in dias:
                    for b1, b2 in pares_sin_pausa:
                        par = model.NewBoolVar(f"par_e{eid}_d{d}_b{b1}_{b2}")
                        model.AddBoolAnd([y[(eid, d, b1)], y[(eid, d, b2)]]).OnlyEnforceIf(par)
                        model.AddBoolOr(
                            [y[(eid, d, b1)].Not(), y[(eid, d, b2)].Not()]
                        ).OnlyEnforceIf(par.Not())
                        objetivo.append(peso_bloque_doble * par)

    # Preferencia: Compactar horario docente (menos ventanas)
    if peso_compacto_profesor > 0 and len(bloques) >= 2:
        for prof_id in todos_profes_ids:
            lista_cargas = cargas_por_profesor[prof_id]
            lista_el = electivos_por_profesor[prof_id]
            for d in dias:
                ocupado = {}
                for b in bloques:
                    occ = model.NewBoolVar(f"occ_p{prof_id}_d{d}_b{b}")
                    model.Add(
                        occ
                        == sum(x[(c["id"], d, b)] for c in lista_cargas)
                        + sum(y[(el["id"], d, b)] for el in lista_el)
                    )
                    ocupado[b] = occ
                for idx in range(len(bloques) - 1):
                    b1, b2 = bloques[idx], bloques[idx + 1]
                    seg = model.NewBoolVar(f"seg_p{prof_id}_d{d}_b{b1}_{b2}")
                    model.AddBoolAnd([ocupado[b1], ocupado[b2]]).OnlyEnforceIf(seg)
                    model.AddBoolOr(
                        [ocupado[b1].Not(), ocupado[b2].Not()]
                    ).OnlyEnforceIf(seg.Not())
                    objetivo.append(peso_compacto_profesor * seg)

    if objetivo:
        model.Maximize(sum(objetivo))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(tiempo_limite_seg)
    solver.parameters.num_search_workers = 4

    status = solver.Solve(model)
    duracion = round(time.time() - inicio, 2)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        if status == cp_model.INFEASIBLE:
            diag = _diagnosticar_infactibilidad_ortools(
                cargas=cargas,
                electivos_validos=electivos_validos,
                indisp_set=indisp_set,
                bloq_curso_set=bloq_curso_set,
                bloques=bloques,
                bloques_manana=bloques_manana,
                bloques_tarde=bloques_tarde,
                ventana_almuerzo=ventana_almuerzo,
                cargas_por_curso=cargas_por_curso,
                cargas_por_profesor=cargas_por_profesor,
                electivos_por_curso=electivos_por_curso,
                electivos_por_profesor=electivos_por_profesor,
                max_horas_profesor=max_horas_profesor,
                todos_cursos_ids=todos_cursos_ids,
                todos_profes_ids=todos_profes_ids,
                reglas_activas=reglas_activas,
            )
            return {
                "ok": False,
                "estado_fallo": "infactible",
                "mensaje": (
                    f"El horario es matemáticamente INFACTIBLE ({duracion} s): existe al menos un conflicto entre "
                    "las restricciones actuales. Revisa el diagnóstico exacto abajo:"
                ),
                "diagnostico": diag,
                "duracion": duracion,
            }
        return {
            "ok": False,
            "estado_fallo": "timeout",
            "mensaje": (
                f"Se agotó el tiempo límite ({tiempo_limite_seg} s) sin alcanzar una solución factible todavía "
                "(no está demostrado que sea imposible). Prueba subir el tiempo límite de búsqueda a 45–90 s "
                "o bajar temporalmente el peso de compactación/bloques dobles."
            ),
            "diagnostico": [
                "⏱️ Con muchos cursos y docentes, un límite corto puede no alcanzar para encontrar la primera solución válida.",
                "💡 Aumenta el slider **Tiempo límite de búsqueda (seg)** a 45–90 s y vuelve a presionar Generar.",
            ],
            "duracion": duracion,
        }

    horario_resultado = []
    horario_electivos_resultado = []
    total_con_franja = 0
    cumplidas_franja = 0

    for c in cargas:
        cid = c["id"]
        franja = c.get("preferencia_franja") or (
            "temprano" if c.get("prioridad_manana") else "sin_preferencia"
        )
        for d in dias:
            for b in bloques:
                if solver.Value(x[(cid, d, b)]) == 1:
                    horario_resultado.append(
                        {
                            "curso_id": c["curso_id"],
                            "asignatura_id": c["asignatura_id"],
                            "profesor_id": c["profesor_id"],
                            "dia": d,
                            "bloque": b,
                        }
                    )
                    if franja in ("temprano", "tarde"):
                        total_con_franja += 1
                        if (franja == "temprano" and b in bloques_manana) or (
                            franja == "tarde" and b in bloques_tarde
                        ):
                            cumplidas_franja += 1

    for el in electivos_validos:
        eid = el["id"]
        franja = el.get("preferencia_franja") or "sin_preferencia"
        for d in dias:
            for b in bloques:
                if solver.Value(y[(eid, d, b)]) == 1:
                    horario_electivos_resultado.append(
                        {
                            "electivo_id": eid,
                            "dia": d,
                            "bloque": b,
                        }
                    )
                    if franja in ("temprano", "tarde"):
                        total_con_franja += 1
                        if (franja == "temprano" and b in bloques_manana) or (
                            franja == "tarde" and b in bloques_tarde
                        ):
                            cumplidas_franja += 1

    pct_franja = (
        round(100 * cumplidas_franja / total_con_franja, 1)
        if total_con_franja > 0
        else 100.0
    )

    return {
        "ok": True,
        "estado": "Óptimo" if status == cp_model.OPTIMAL else "Factible",
        "duracion": duracion,
        "horario": horario_resultado,
        "horario_electivos": horario_electivos_resultado,
        "avisos": avisos,
        "metricas": {
            "total_bloques": len(horario_resultado) + len(horario_electivos_resultado),
            "bloques_electivos": len(horario_electivos_resultado),
            "pct_franja": pct_franja,
            "cumplidas_franja": cumplidas_franja,
            "total_con_franja": total_con_franja,
            "reglas_aplicadas": len(reglas_activas or []),
        },
    }

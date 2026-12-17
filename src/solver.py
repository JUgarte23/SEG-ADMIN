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


def validar_factibilidad_previa(
    cargas: List[Dict],
    indisponibilidades: Set[Tuple[int, int, int]],
    bloqueos_curso: Set[Tuple[int, int, int]],
    bloques: List[int],
) -> List[str]:
    """Detecta problemas obvios antes de correr el solver para dar mensajes claros."""
    errores = []
    total_bloques_semana = len(DIAS_SEMANA) * len(bloques)
    bloques_set = set(bloques)

    horas_por_curso = defaultdict(int)
    horas_por_profe = defaultdict(int)
    max_dia_profe = {}
    tope_sala_profe = {}
    nombre_curso = {}
    nombre_profe = {}

    for c in cargas:
        horas_por_curso[c["curso_id"]] += c["horas_semanales"]
        horas_por_profe[c["profesor_id"]] += c["horas_semanales"]
        max_dia_profe[c["profesor_id"]] = c["max_horas_dia"]
        tope_sala_profe[c["profesor_id"]] = c.get("horas_en_sala", 40)
        nombre_curso[c["curso_id"]] = c["curso_nombre"]
        nombre_profe[c["profesor_id"]] = c["profesor_nombre"]

    for cid, h in horas_por_curso.items():
        bloq_c = sum(1 for (c_id, _, b) in bloqueos_curso if c_id == cid and b in bloques_set)
        disp_c = total_bloques_semana - bloq_c
        if h > disp_c:
            errores.append(
                f"El curso {nombre_curso[cid]} tiene {h} horas asignadas, pero solo tiene {disp_c} bloques habilitados en su matriz semanal."
            )

    for pid, h in horas_por_profe.items():
        if h > tope_sala_profe[pid]:
            errores.append(
                f"{nombre_profe[pid]} tiene {h} horas en sala asignadas, superando su tope contractual de {tope_sala_profe[pid]} horas en sala."
            )
        bloqueados = sum(
            1 for (p, _, b) in indisponibilidades if p == pid and b in bloques_set
        )
        disponibles = total_bloques_semana - bloqueados
        if h > disponibles:
            errores.append(
                f"{nombre_profe[pid]} tiene {h} horas asignadas, pero solo {disponibles} bloques habilitados en su matriz docente."
            )
        capacidad_max_diaria = max_dia_profe[pid] * len(DIAS_SEMANA)
        if h > capacidad_max_diaria:
            errores.append(
                f"{nombre_profe[pid]} tiene {h} horas asignadas, superando su máximo semanal según tope diario ({max_dia_profe[pid]} hrs/día × {len(DIAS_SEMANA)} días = {capacidad_max_diaria})."
            )

    return errores


def _aplicar_reglas_personalizadas(
    model: cp_model.CpModel,
    x: Dict,
    objetivo: List,
    cargas: List[Dict],
    reglas: List[Dict],
    bloques: List[int],
    cargas_por_profesor: Dict[int, List[Dict]],
) -> List[str]:
    avisos = []
    dias_todos = list(range(len(DIAS_SEMANA)))
    bloques_set = set(bloques)
    prof_nombre_a_id = {c["profesor_nombre"].lower(): c["profesor_id"] for c in cargas}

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
            for d in dias_r:
                suma_dia = sum(x[(c["id"], d, b)] for c in lista_cargas for b in bloques)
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
                    suma_ocup = sum(
                        x[(c["id"], d, b)]
                        for pid in pids
                        for c in cargas_por_profesor.get(pid, [])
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
    factor_prioridad_franja: float = 1.0,
    peso_bloque_doble: int = 6,
    peso_compacto_profesor: int = 3,
    tiempo_limite_seg: int = 15,
) -> Dict:
    if not cargas:
        return {"ok": False, "mensaje": "No hay carga académica registrada."}

    bloques = info_jornada["bloques"]
    bloques_manana = info_jornada["bloques_manana"]
    bloques_tarde = {b for b in bloques if b not in bloques_manana}
    pares_sin_pausa = info_jornada["pares_consecutivos_sin_pausa"]

    if not bloques:
        return {"ok": False, "mensaje": "La jornada no tiene bloques de clase configurados."}

    indisp_set = set(indisponibilidades)
    bloq_curso_set = set(bloqueos_curso or [])

    errores_previos = validar_factibilidad_previa(cargas, indisp_set, bloq_curso_set, bloques)
    if errores_previos:
        return {"ok": False, "mensaje": "\n".join(errores_previos)}

    inicio = time.time()
    model = cp_model.CpModel()
    dias = range(len(DIAS_SEMANA))

    x = {}
    for c in cargas:
        cid = c["id"]
        pid = c["profesor_id"]
        curso_id = c["curso_id"]
        for d in dias:
            for b in bloques:
                var = model.NewBoolVar(f"x_c{cid}_d{d}_b{b}")
                x[(cid, d, b)] = var
                # Bloqueos de matriz docente o matriz de curso
                if (pid, d, b) in indisp_set or (curso_id, d, b) in bloq_curso_set:
                    model.Add(var == 0)

    # 1. Cumplir exactamente las horas semanales de cada carga
    for c in cargas:
        cid = c["id"]
        model.Add(
            sum(x[(cid, d, b)] for d in dias for b in bloques) == c["horas_semanales"]
        )

    cargas_por_curso = defaultdict(list)
    cargas_por_profesor = defaultdict(list)
    max_horas_profesor = {}
    for c in cargas:
        cargas_por_curso[c["curso_id"]].append(c)
        cargas_por_profesor[c["profesor_id"]].append(c)
        max_horas_profesor[c["profesor_id"]] = c["max_horas_dia"]

    # 2. Cero topes por curso
    for _curso_id, lista_cargas in cargas_por_curso.items():
        for d in dias:
            for b in bloques:
                model.Add(sum(x[(c["id"], d, b)] for c in lista_cargas) <= 1)

    # 3. Cero topes por profesor y tope máximo diario en sala
    for prof_id, lista_cargas in cargas_por_profesor.items():
        for d in dias:
            for b in bloques:
                model.Add(sum(x[(c["id"], d, b)] for c in lista_cargas) <= 1)
            model.Add(
                sum(x[(c["id"], d, b)] for c in lista_cargas for b in bloques)
                <= max_horas_profesor[prof_id]
            )

    # 4. Máximo 2 bloques diarios de la misma asignatura por curso
    for c in cargas:
        cid = c["id"]
        for d in dias:
            model.Add(sum(x[(cid, d, b)] for b in bloques) <= 2)

    objetivo = []

    # Reglas personalizadas (IA o manuales)
    avisos = []
    if reglas_activas:
        avisos = _aplicar_reglas_personalizadas(
            model, x, objetivo, cargas, reglas_activas, bloques, cargas_por_profesor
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
            # Estricta (obligatoria)
            for d in dias:
                for b in bloques:
                    if b not in bloques_objetivo:
                        model.Add(x[(cid, d, b)] == 0)
        else:
            # Preferencia blanda (no estricta) según intensidad elegida
            peso_base = PESOS_INTENSIDAD.get(intensidad, 15)
            peso_final = max(1, int(round(peso_base * factor_prioridad_franja)))
            for d in dias:
                for b in bloques_objetivo:
                    objetivo.append(peso_final * x[(cid, d, b)])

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

    # Preferencia: Compactar horario docente (menos ventanas)
    if peso_compacto_profesor > 0 and len(bloques) >= 2:
        for prof_id, lista_cargas in cargas_por_profesor.items():
            for d in dias:
                ocupado = {}
                for b in bloques:
                    occ = model.NewBoolVar(f"occ_p{prof_id}_d{d}_b{b}")
                    model.Add(occ == sum(x[(c["id"], d, b)] for c in lista_cargas))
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
        return {
            "ok": False,
            "mensaje": (
                "No se encontró un horario factible con las restricciones actuales. "
                "Revisa las matrices de bloqueo (cursos o docentes), si alguna prioridad está en modo 'Estricta' o si hay reglas duras en conflicto."
            ),
            "duracion": duracion,
        }

    horario_resultado = []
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
        "avisos": avisos,
        "metricas": {
            "total_bloques": len(horario_resultado),
            "pct_franja": pct_franja,
            "cumplidas_franja": cumplidas_franja,
            "total_con_franja": total_con_franja,
            "reglas_aplicadas": len(reglas_activas or []),
        },
    }

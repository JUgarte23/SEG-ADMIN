from collections import defaultdict
from typing import Dict, List, Set, Tuple
import time

from ortools.sat.python import cp_model

from src.database import BLOQUES_MANANA_DEFAULT, BLOQUES_POR_DIA_DEFAULT, DIAS_SEMANA


def validar_factibilidad_previa(
    cargas: List[Dict],
    indisponibilidades: Set[Tuple[int, int, int]],
    bloques_por_dia: int = BLOQUES_POR_DIA_DEFAULT,
) -> List[str]:
    """Detecta problemas obvios antes de correr el solver para dar mensajes claros."""
    errores = []
    total_bloques_semana = len(DIAS_SEMANA) * bloques_por_dia

    horas_por_curso = defaultdict(int)
    horas_por_profe = defaultdict(int)
    max_dia_profe = {}
    nombre_curso = {}
    nombre_profe = {}

    for c in cargas:
        horas_por_curso[c["curso_id"]] += c["horas_semanales"]
        horas_por_profe[c["profesor_id"]] += c["horas_semanales"]
        max_dia_profe[c["profesor_id"]] = c["max_horas_dia"]
        nombre_curso[c["curso_id"]] = c["curso_nombre"]
        nombre_profe[c["profesor_id"]] = c["profesor_nombre"]

    for cid, h in horas_por_curso.items():
        if h > total_bloques_semana:
            errores.append(
                f"El curso {nombre_curso[cid]} tiene {h} horas asignadas, pero solo hay {total_bloques_semana} bloques semanales."
            )

    for pid, h in horas_por_profe.items():
        bloqueados = sum(1 for (p, _, _) in indisponibilidades if p == pid)
        disponibles = total_bloques_semana - bloqueados
        if h > disponibles:
            errores.append(
                f"{nombre_profe[pid]} tiene {h} horas asignadas, pero solo {disponibles} bloques disponibles."
            )
        capacidad_max_diaria = max_dia_profe[pid] * len(DIAS_SEMANA)
        if h > capacidad_max_diaria:
            errores.append(
                f"{nombre_profe[pid]} tiene {h} horas asignadas, superando su máximo semanal según tope diario ({max_dia_profe[pid]} hrs/día × {len(DIAS_SEMANA)} días = {capacidad_max_diaria})."
            )

    return errores


def generar_horario_ortools(
    cargas: List[Dict],
    indisponibilidades: List[Tuple[int, int, int]],
    bloques_por_dia: int = BLOQUES_POR_DIA_DEFAULT,
    bloques_manana: int = BLOQUES_MANANA_DEFAULT,
    peso_manana: int = 10,
    peso_bloque_doble: int = 6,
    peso_compacto_profesor: int = 3,
    tiempo_limite_seg: int = 15,
) -> Dict:
    if not cargas:
        return {"ok": False, "mensaje": "No hay carga académica registrada."}

    indisp_set = set(indisponibilidades)
    errores_previos = validar_factibilidad_previa(cargas, indisp_set, bloques_por_dia)
    if errores_previos:
        return {"ok": False, "mensaje": "\n".join(errores_previos)}

    inicio = time.time()
    model = cp_model.CpModel()

    dias = range(len(DIAS_SEMANA))
    bloques = range(1, bloques_por_dia + 1)

    x = {}
    for c in cargas:
        cid = c["id"]
        pid = c["profesor_id"]
        for d in dias:
            for b in bloques:
                var = model.NewBoolVar(f"x_c{cid}_d{d}_b{b}")
                x[(cid, d, b)] = var
                if (pid, d, b) in indisp_set:
                    model.Add(var == 0)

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

    for curso_id, lista_cargas in cargas_por_curso.items():
        for d in dias:
            for b in bloques:
                model.Add(sum(x[(c["id"], d, b)] for c in lista_cargas) <= 1)

    for prof_id, lista_cargas in cargas_por_profesor.items():
        for d in dias:
            for b in bloques:
                model.Add(sum(x[(c["id"], d, b)] for c in lista_cargas) <= 1)
            model.Add(
                sum(x[(c["id"], d, b)] for c in lista_cargas for b in bloques)
                <= max_horas_profesor[prof_id]
            )

    for c in cargas:
        cid = c["id"]
        for d in dias:
            model.Add(sum(x[(cid, d, b)] for b in bloques) <= 2)

    objetivo = []

    if peso_manana > 0:
        for c in cargas:
            if c["prioridad_manana"]:
                cid = c["id"]
                for d in dias:
                    for b in range(1, min(bloques_manana, bloques_por_dia) + 1):
                        objetivo.append(peso_manana * x[(cid, d, b)])

    if peso_bloque_doble > 0:
        for c in cargas:
            if c["prefiere_bloque_doble"] and c["horas_semanales"] >= 2:
                cid = c["id"]
                for d in dias:
                    for b in range(1, bloques_por_dia):
                        par = model.NewBoolVar(f"par_c{cid}_d{d}_b{b}")
                        model.AddBoolAnd([x[(cid, d, b)], x[(cid, d, b + 1)]]).OnlyEnforceIf(par)
                        model.AddBoolOr(
                            [x[(cid, d, b)].Not(), x[(cid, d, b + 1)].Not()]
                        ).OnlyEnforceIf(par.Not())
                        objetivo.append(peso_bloque_doble * par)

    if peso_compacto_profesor > 0:
        for prof_id, lista_cargas in cargas_por_profesor.items():
            for d in dias:
                ocupado = {}
                for b in bloques:
                    occ = model.NewBoolVar(f"occ_p{prof_id}_d{d}_b{b}")
                    model.Add(occ == sum(x[(c["id"], d, b)] for c in lista_cargas))
                    ocupado[b] = occ
                for b in range(1, bloques_por_dia):
                    seg = model.NewBoolVar(f"seg_p{prof_id}_d{d}_b{b}")
                    model.AddBoolAnd([ocupado[b], ocupado[b + 1]]).OnlyEnforceIf(seg)
                    model.AddBoolOr(
                        [ocupado[b].Not(), ocupado[b + 1].Not()]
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
                "Revisa si algún profesor tiene demasiados bloques bloqueados o un tope diario muy bajo."
            ),
            "duracion": duracion,
        }

    horario_resultado = []
    total_prio_manana = 0
    cumplidas_manana = 0

    for c in cargas:
        cid = c["id"]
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
                    if c["prioridad_manana"]:
                        total_prio_manana += 1
                        if b <= bloques_manana:
                            cumplidas_manana += 1

    pct_manana = (
        round(100 * cumplidas_manana / total_prio_manana, 1)
        if total_prio_manana > 0
        else 100.0
    )

    return {
        "ok": True,
        "estado": "Óptimo" if status == cp_model.OPTIMAL else "Factible",
        "duracion": duracion,
        "horario": horario_resultado,
        "metricas": {
            "total_bloques": len(horario_resultado),
            "pct_prioridad_manana": pct_manana,
            "cumplidas_manana": cumplidas_manana,
            "total_prio_manana": total_prio_manana,
        },
    }

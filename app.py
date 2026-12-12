from datetime import date
from io import BytesIO
import pandas as pd
import streamlit as st

from src.database import (
    BLOQUES_MANANA_DEFAULT,
    BLOQUES_POR_DIA_DEFAULT,
    DIAS_SEMANA,
    HORARIOS_BLOQUES,
    cargar_datos_ejemplo,
    crear_asignatura,
    crear_curso,
    crear_profesor,
    db_esta_vacia,
    eliminar_asignatura,
    eliminar_carga_academica,
    eliminar_curso,
    eliminar_profesor,
    guardar_carga_academica,
    guardar_horario,
    guardar_indisponibilidades_profesor,
    init_db,
    listar_asignaturas,
    listar_carga_academica,
    listar_cursos,
    listar_profesores,
    listar_reemplazos,
    obtener_horario,
    obtener_indisponibilidades,
    registrar_reemplazo,
)
from src.replacements import buscar_reemplazos_disponibles
from src.solver import generar_horario_ortools

st.set_page_config(
    page_title="SEG-Admin | Horarios y Reemplazos",
    page_icon="🏫",
    layout="wide",
)

init_db()
if db_esta_vacia():
    cargar_datos_ejemplo()


def construir_grilla_horario(horario: list, filtro_campo: str, filtro_id: int, modo: str) -> pd.DataFrame:
    matriz = {dia: {b: "" for b in range(1, BLOQUES_POR_DIA_DEFAULT + 1)} for dia in DIAS_SEMANA}

    for h in horario:
        if h[filtro_campo] == filtro_id:
            dia_nom = DIAS_SEMANA[h["dia"]]
            if modo == "curso":
                celda = f"{h['asignatura_nombre']}\n({h['profesor_nombre']})"
            else:
                celda = f"{h['curso_nombre']}\n({h['asignatura_nombre']})"
            matriz[dia_nom][h["bloque"]] = celda

    filas = []
    for b in range(1, BLOQUES_POR_DIA_DEFAULT + 1):
        fila = {"Bloque": f"B{b} ({HORARIOS_BLOQUES.get(b, '')})"}
        for dia_nom in DIAS_SEMANA:
            fila[dia_nom] = matriz[dia_nom][b]
        filas.append(fila)
    return pd.DataFrame(filas)


def exportar_horarios_excel(horario: list, cursos: list, profesores: list) -> bytes:
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        for c in cursos:
            df = construir_grilla_horario(horario, "curso_id", c["id"], "curso")
            sheet_name = c["nombre"][:31]
            df.to_excel(writer, sheet_name=sheet_name, index=False)
        for p in profesores:
            df = construir_grilla_horario(horario, "profesor_id", p["id"], "profesor")
            sheet_name = f"Prof {p['nombre']}"[:31]
            df.to_excel(writer, sheet_name=sheet_name, index=False)
    return output.getvalue()


st.sidebar.title("🏫 SEG-Admin")
st.sidebar.caption("Gestión de Horarios y Reemplazos")

cursos = listar_cursos()
asignaturas = listar_asignaturas()
profesores = listar_profesores()
cargas = listar_carga_academica()
horario_actual = obtener_horario()

st.sidebar.metric("Cursos", len(cursos))
st.sidebar.metric("Profesores", len(profesores))
st.sidebar.metric("Bloques programados", len(horario_actual))

st.sidebar.divider()
if st.sidebar.button("🔄 Restablecer datos de ejemplo", use_container_width=True):
    cargar_datos_ejemplo()
    st.toast("Datos de ejemplo restablecidos.")
    st.rerun()

tab_reemplazos, tab_horarios, tab_generar, tab_datos = st.tabs(
    [
        "🔁 Reemplazos",
        "📅 Ver Horarios",
        "⚙️ Generar Horarios",
        "🗂️ Datos del Colegio",
    ]
)

with tab_reemplazos:
    st.header("Gestión de Reemplazos Docentes")

    if not horario_actual:
        st.info(
            "Todavía no hay un horario generado. Ve a la pestaña **⚙️ Generar Horarios** y presiona el botón para crear uno."
        )
    else:
        col1, col2, col3 = st.columns([2, 1, 1])
        prof_opciones = {p["nombre"]: p["id"] for p in profesores}
        prof_ausente_nom = col1.selectbox("Profesor ausente", list(prof_opciones.keys()))
        prof_ausente_id = prof_opciones[prof_ausente_nom]

        fecha_reemplazo = col2.date_input("Fecha", value=date.today())
        dia_idx_default = fecha_reemplazo.weekday() if fecha_reemplazo.weekday() < 5 else 0
        dia_nom = col3.selectbox("Día de la semana", DIAS_SEMANA, index=dia_idx_default)
        dia_idx = DIAS_SEMANA.index(dia_nom)

        clases_afectadas = [
            h
            for h in horario_actual
            if h["profesor_id"] == prof_ausente_id and h["dia"] == dia_idx
        ]

        st.subheader(f"Clases de {prof_ausente_nom} el {dia_nom}")
        if not clases_afectadas:
            st.success(f"{prof_ausente_nom} no tiene clases asignadas el {dia_nom}.")
        else:
            indisp = obtener_indisponibilidades()
            for clase in clases_afectadas:
                b = clase["bloque"]
                hora_txt = HORARIOS_BLOQUES.get(b, "")
                with st.expander(
                    f"Bloque {b} ({hora_txt}) — {clase['curso_nombre']} · {clase['asignatura_nombre']}",
                    expanded=True,
                ):
                    candidatos = buscar_reemplazos_disponibles(
                        dia=dia_idx,
                        bloque=b,
                        profesores=profesores,
                        horario=horario_actual,
                        indisponibilidades=indisp,
                        asignatura_objetivo=clase["asignatura_nombre"],
                        profesor_ausente_id=prof_ausente_id,
                    )

                    if not candidatos:
                        st.error("No hay profesores disponibles en este bloque.")
                    else:
                        df_cand = pd.DataFrame(
                            [
                                {
                                    "Profesor": c["nombre"],
                                    "Especialidad": c["especialidades"],
                                    "Misma asignatura": "Sí" if c["misma_asignatura"] else "No",
                                    "Ya en colegio hoy": "Sí" if c["en_colegio_hoy"] else "No",
                                    "Horas hoy": f"{c['horas_hoy']} / {c['max_horas_dia']}",
                                    "Horas semana": c["horas_semana"],
                                }
                                for c in candidatos
                            ]
                        )
                        st.dataframe(df_cand, use_container_width=True, hide_index=True)

                        c_sel, c_mot, c_btn = st.columns([2, 2, 1])
                        reemplazo_nom = c_sel.selectbox(
                            "Seleccionar reemplazo",
                            [c["nombre"] for c in candidatos],
                            key=f"sel_{dia_idx}_{b}_{clase['curso_id']}",
                        )
                        motivo = c_mot.text_input(
                            "Motivo (opcional)",
                            placeholder="Ej. Licencia médica",
                            key=f"mot_{dia_idx}_{b}_{clase['curso_id']}",
                        )
                        if c_btn.button(
                            "Asignar",
                            key=f"btn_{dia_idx}_{b}_{clase['curso_id']}",
                            use_container_width=True,
                        ):
                            reemp_id = next(
                                c["profesor_id"] for c in candidatos if c["nombre"] == reemplazo_nom
                            )
                            registrar_reemplazo(
                                fecha=fecha_reemplazo.isoformat(),
                                dia=dia_idx,
                                bloque=b,
                                curso_id=clase["curso_id"],
                                asignatura_id=clase["asignatura_id"],
                                profesor_ausente_id=prof_ausente_id,
                                profesor_reemplazo_id=reemp_id,
                                motivo=motivo,
                            )
                            st.success(f"Reemplazo asignado a {reemplazo_nom}.")
                            st.rerun()

        st.divider()
        st.subheader("Historial de Reemplazos Registrados")
        reemplazos = listar_reemplazos()
        if reemplazos:
            df_rep = pd.DataFrame(
                [
                    {
                        "Fecha": r["fecha"],
                        "Día": DIAS_SEMANA[r["dia"]],
                        "Bloque": f"B{r['bloque']}",
                        "Curso": r["curso_nombre"],
                        "Asignatura": r["asignatura_nombre"],
                        "Ausente": r["profesor_ausente"],
                        "Reemplaza": r["profesor_reemplazo"],
                        "Motivo": r["motivo"],
                    }
                    for r in reemplazos
                ]
            )
            st.dataframe(df_rep, use_container_width=True, hide_index=True)
        else:
            st.caption("Aún no se han registrado reemplazos.")

with tab_horarios:
    st.header("Visualización de Horarios")

    if not horario_actual:
        st.info("Aún no has generado ningún horario. Ve a la pestaña **⚙️ Generar Horarios**.")
    else:
        vista = st.radio("Ver horario por:", ["Curso", "Profesor"], horizontal=True)

        if vista == "Curso":
            curso_map = {c["nombre"]: c["id"] for c in cursos}
            curso_sel = st.selectbox("Selecciona un curso", list(curso_map.keys()))
            df_grid = construir_grilla_horario(
                horario_actual, "curso_id", curso_map[curso_sel], "curso"
            )
            st.dataframe(df_grid, use_container_width=True, hide_index=True, height=340)
        else:
            prof_map = {p["nombre"]: p["id"] for p in profesores}
            prof_sel = st.selectbox("Selecciona un profesor", list(prof_map.keys()))
            df_grid = construir_grilla_horario(
                horario_actual, "profesor_id", prof_map[prof_sel], "profesor"
            )
            st.dataframe(df_grid, use_container_width=True, hide_index=True, height=340)

        excel_bytes = exportar_horarios_excel(horario_actual, cursos, profesores)
        st.download_button(
            label="📥 Descargar todos los horarios en Excel (.xlsx)",
            data=excel_bytes,
            file_name="horarios_colegio.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

with tab_generar:
    st.header("Generador Automático de Horarios")
    st.write(
        "El motor garantiza **0 topes de cursos**, **0 topes de profesores**, cumplimiento exacto de horas semanales y respeto total a las indisponibilidades. Abajo puedes ajustar la importancia de las preferencias:"
    )

    c1, c2, c3 = st.columns(3)
    peso_manana = c1.slider("Prioridad mañana (asignaturas troncales)", 0, 20, 10)
    peso_doble = c2.slider("Preferencia por bloques dobles seguidos", 0, 20, 6)
    peso_compacto = c3.slider("Compactar horario docente (menos ventanas)", 0, 20, 4)

    if st.button("🚀 Generar Horario Óptimo", type="primary"):
        with st.spinner("Calculando horario sin topes con OR-Tools..."):
            indisp = obtener_indisponibilidades()
            res = generar_horario_ortools(
                cargas=cargas,
                indisponibilidades=indisp,
                bloques_por_dia=BLOQUES_POR_DIA_DEFAULT,
                bloques_manana=BLOQUES_MANANA_DEFAULT,
                peso_manana=peso_manana,
                peso_bloque_doble=peso_doble,
                peso_compacto_profesor=peso_compacto,
            )

        if not res["ok"]:
            st.error(res["mensaje"])
        else:
            guardar_horario(res["horario"])
            m = res["metricas"]
            st.success(
                f"Horario generado ({res['estado']}) en {res['duracion']} segundos. "
                f"Total bloques: {m['total_bloques']} | Prioridad mañana cumplida: {m['pct_prioridad_manana']}% "
                f"({m['cumplidas_manana']}/{m['total_prio_manana']})."
            )
            st.rerun()

with tab_datos:
    st.header("Configuración del Colegio")
    sub_cursos, sub_asig, sub_prof, sub_indisp, sub_carga = st.tabs(
        ["Cursos", "Asignaturas", "Profesores", "Indisponibilidad", "Carga Académica"]
    )

    with sub_cursos:
        with st.form("form_curso", clear_on_submit=True):
            nuevo_curso = st.text_input("Nombre del curso", placeholder="Ej. 3° Medio A")
            if st.form_submit_button("Agregar curso") and nuevo_curso.strip():
                try:
                    crear_curso(nuevo_curso)
                    st.rerun()
                except Exception as e:
                    st.error(f"No se pudo agregar: {e}")
        for c in cursos:
            col_a, col_b = st.columns([4, 1])
            col_a.write(f"**{c['nombre']}**")
            if col_b.button("Eliminar", key=f"del_c_{c['id']}"):
                eliminar_curso(c["id"])
                st.rerun()

    with sub_asig:
        with st.form("form_asig", clear_on_submit=True):
            col1, col2, col3 = st.columns([2, 1, 1])
            nueva_asig = col1.text_input("Asignatura", placeholder="Ej. Física")
            prio_m = col2.checkbox("Priorizar mañana", value=True)
            doble = col3.checkbox("Prefiere bloque doble", value=True)
            if st.form_submit_button("Agregar asignatura") and nueva_asig.strip():
                try:
                    crear_asignatura(nueva_asig, prio_m, doble)
                    st.rerun()
                except Exception as e:
                    st.error(f"No se pudo agregar: {e}")

        for a in asignaturas:
            col_a, col_b, col_c, col_d = st.columns([3, 1, 1, 1])
            col_a.write(f"**{a['nombre']}**")
            col_b.write("🌅 Mañana" if a["prioridad_manana"] else "Flexible")
            col_c.write("2️⃣ Doble" if a["prefiere_bloque_doble"] else "Simple")
            if col_d.button("Eliminar", key=f"del_a_{a['id']}"):
                eliminar_asignatura(a["id"])
                st.rerun()

    with sub_prof:
        with st.form("form_prof", clear_on_submit=True):
            c1, c2, c3 = st.columns([2, 2, 1])
            nom_p = c1.text_input("Nombre completo", placeholder="Ej. Paula Contreras")
            esp_p = c2.text_input("Especialidades (separadas por coma)", placeholder="Ej. Matemática, Física")
            max_h = c3.number_input("Máx. hrs/día", min_value=1, max_value=8, value=6)
            if st.form_submit_button("Agregar profesor") and nom_p.strip():
                try:
                    crear_profesor(nom_p, esp_p, int(max_h))
                    st.rerun()
                except Exception as e:
                    st.error(f"No se pudo agregar: {e}")

        for p in profesores:
            col_a, col_b, col_c, col_d = st.columns([3, 3, 1, 1])
            col_a.write(f"**{p['nombre']}**")
            col_b.write(p["especialidades"])
            col_c.write(f"Máx {p['max_horas_dia']}h/día")
            if col_d.button("Eliminar", key=f"del_p_{p['id']}"):
                eliminar_profesor(p["id"])
                st.rerun()

    with sub_indisp:
        st.write("Marca los bloques en los que el profesor **NO** puede hacer clases.")
        if profesores:
            prof_map_ind = {p["nombre"]: p["id"] for p in profesores}
            p_nom_ind = st.selectbox("Profesor", list(prof_map_ind.keys()), key="indisp_prof")
            p_id_ind = prof_map_ind[p_nom_ind]
            actuales = {(d, b) for (_, d, b) in obtener_indisponibilidades(p_id_ind)}

            nuevos_bloqueados = []
            cols_header = st.columns([1.5] + [1] * len(DIAS_SEMANA))
            cols_header[0].write("**Bloque**")
            for idx, d_nom in enumerate(DIAS_SEMANA):
                cols_header[idx + 1].write(f"**{d_nom}**")

            for b in range(1, BLOQUES_POR_DIA_DEFAULT + 1):
                cols = st.columns([1.5] + [1] * len(DIAS_SEMANA))
                cols[0].write(f"B{b} ({HORARIOS_BLOQUES.get(b, '')})")
                for d_idx in range(len(DIAS_SEMANA)):
                    marcado = cols[d_idx + 1].checkbox(
                        "No disp.",
                        value=(d_idx, b) in actuales,
                        key=f"chk_{p_id_ind}_{d_idx}_{b}",
                        label_visibility="collapsed",
                    )
                    if marcado:
                        nuevos_bloqueados.append((d_idx, b))

            if st.button("Guardar indisponibilidad", type="primary"):
                guardar_indisponibilidades_profesor(p_id_ind, nuevos_bloqueados)
                st.success(f"Indisponibilidad de {p_nom_ind} guardada.")

    with sub_carga:
        if cursos and asignaturas and profesores:
            with st.form("form_carga"):
                c1, c2, c3, c4 = st.columns([2, 2, 2, 1])
                c_sel = c1.selectbox("Curso", cursos, format_func=lambda x: x["nombre"])
                a_sel = c2.selectbox("Asignatura", asignaturas, format_func=lambda x: x["nombre"])
                p_sel = c3.selectbox("Profesor", profesores, format_func=lambda x: x["nombre"])
                h_sem = c4.number_input("Hrs/sem", min_value=1, max_value=12, value=4)
                if st.form_submit_button("Guardar carga"):
                    guardar_carga_academica(c_sel["id"], a_sel["id"], p_sel["id"], int(h_sem))
                    st.rerun()

        if cargas:
            df_carga = pd.DataFrame(
                [
                    {
                        "ID": c["id"],
                        "Curso": c["curso_nombre"],
                        "Asignatura": c["asignatura_nombre"],
                        "Profesor": c["profesor_nombre"],
                        "Horas/sem": c["horas_semanales"],
                    }
                    for c in cargas
                ]
            )
            st.dataframe(df_carga, use_container_width=True, hide_index=True)

            id_del = st.number_input("ID de carga a eliminar", min_value=1, step=1)
            if st.button("Eliminar carga por ID"):
                eliminar_carga_academica(int(id_del))
                st.rerun()

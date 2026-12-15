import base64
from collections import defaultdict
from datetime import date
from io import BytesIO
import os
from pathlib import Path
import sys

import pandas as pd
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from src.ai_rules import TIPOS_REGLAS_SOPORTADOS, traducir_restriccion_con_ia
from src.database import (
    DIAS_SEMANA,
    actualizar_profesor,
    cargar_datos_ejemplo,
    crear_asignatura,
    crear_curso,
    crear_profesor,
    db_esta_vacia,
    eliminar_asignatura,
    eliminar_carga_academica,
    eliminar_curso,
    eliminar_profesor,
    eliminar_regla,
    guardar_carga_academica,
    guardar_horario,
    guardar_indisponibilidades_profesor,
    guardar_jornada,
    guardar_regla,
    importar_malla_mineduc_nivel,
    init_db,
    listar_asignaturas,
    listar_carga_academica,
    listar_cursos,
    listar_profesores,
    listar_reemplazos,
    listar_reglas,
    obtener_horario,
    obtener_indisponibilidades,
    obtener_info_bloques_clase,
    registrar_reemplazo,
    toggle_regla,
)
from src.mineduc import MALLAS_MINEDUC, obtener_niveles_mineduc
from src.replacements import buscar_reemplazos_disponibles
from src.solver import generar_horario_ortools

# --- Identidad visual institucional Fundación SEG ---
BASE_DIR = Path(__file__).resolve().parent
LOGO_PATH = BASE_DIR / "assets" / "logo_seg.png"

SEG_AZUL = "#074891"
SEG_CELESTE = "#1E9CD5"
SEG_VERDE = "#89BC2B"
SEG_MORADO = "#813A8D"
SEG_NARANJO = "#EA7C19"

st.set_page_config(
    page_title="Fundación SEG | Horarios y Reemplazos",
    page_icon=str(LOGO_PATH) if LOGO_PATH.exists() else "🏫",
    layout="wide",
)


def _logo_base64() -> str:
    if LOGO_PATH.exists():
        return base64.b64encode(LOGO_PATH.read_bytes()).decode("utf-8")
    return ""


def aplicar_estilos_institucionales() -> None:
    st.markdown(
        f"""
        <style>
        /* Franja cuatricolor institucional en la parte superior */
        .seg-color-bar {{
            height: 6px;
            width: 100%;
            border-radius: 6px;
            background: linear-gradient(
                90deg,
                {SEG_MORADO} 0%, {SEG_MORADO} 25%,
                {SEG_VERDE} 25%, {SEG_VERDE} 50%,
                {SEG_NARANJO} 50%, {SEG_NARANJO} 75%,
                {SEG_CELESTE} 75%, {SEG_CELESTE} 100%
            );
            margin-bottom: 14px;
        }}

        /* Encabezado institucional principal */
        .seg-header {{
            display: flex;
            align-items: center;
            gap: 18px;
            background: #FFFFFF;
            border: 1px solid #E3EAF3;
            border-left: 6px solid {SEG_AZUL};
            border-radius: 12px;
            padding: 14px 22px;
            margin-bottom: 18px;
            box-shadow: 0 2px 8px rgba(7, 72, 145, 0.06);
        }}
        .seg-header img {{
            height: 66px;
            width: auto;
            object-fit: contain;
        }}
        .seg-header-title {{
            font-size: 1.55rem;
            font-weight: 800;
            color: {SEG_AZUL};
            margin: 0;
            line-height: 1.15;
        }}
        .seg-header-sub {{
            font-size: 0.92rem;
            color: #4A5B70;
            margin: 3px 0 0 0;
        }}
        .seg-pill {{
            display: inline-block;
            font-size: 0.72rem;
            font-weight: 700;
            padding: 2px 9px;
            border-radius: 999px;
            margin-right: 6px;
            margin-top: 6px;
            color: #FFFFFF;
        }}

        /* Tarjetas de métricas con acentos institucionales en sidebar */
        .seg-kpi {{
            background: #FFFFFF;
            border: 1px solid #E3EAF3;
            border-radius: 10px;
            padding: 10px 12px;
            margin-bottom: 8px;
            box-shadow: 0 1px 4px rgba(7, 72, 145, 0.04);
        }}
        .seg-kpi-label {{
            font-size: 0.76rem;
            font-weight: 600;
            color: #55657A;
            text-transform: uppercase;
            letter-spacing: 0.03em;
        }}
        .seg-kpi-val {{
            font-size: 1.45rem;
            font-weight: 800;
            color: #1A2433;
            line-height: 1.2;
        }}

        /* Títulos y subtítulos */
        h1, h2, h3 {{
            color: {SEG_AZUL} !important;
        }}

        /* Pestañas principales con identidad SEG */
        .stTabs [data-baseweb="tab-list"] {{
            gap: 6px;
            border-bottom: 2px solid #E3EAF3;
        }}
        .stTabs [data-baseweb="tab"] {{
            background-color: #F4F7FB;
            border-radius: 8px 8px 0 0;
            padding: 8px 16px;
            font-weight: 600;
            color: #2B3B4E;
        }}
        .stTabs [aria-selected="true"] {{
            background-color: {SEG_AZUL} !important;
            color: #FFFFFF !important;
        }}

        /* Botones primarios en azul SEG con hover celeste */
        .stButton > button[kind="primary"],
        .stFormSubmitButton > button[kind="primary"] {{
            background-color: {SEG_AZUL} !important;
            border-color: {SEG_AZUL} !important;
            color: #FFFFFF !important;
            font-weight: 600 !important;
            border-radius: 8px !important;
        }}
        .stButton > button[kind="primary"]:hover,
        .stFormSubmitButton > button[kind="primary"]:hover {{
            background-color: {SEG_CELESTE} !important;
            border-color: {SEG_CELESTE} !important;
        }}

        /* Botón de descarga en verde institucional */
        .stDownloadButton > button {{
            background-color: {SEG_VERDE} !important;
            border-color: {SEG_VERDE} !important;
            color: #FFFFFF !important;
            font-weight: 700 !important;
            border-radius: 8px !important;
        }}
        .stDownloadButton > button:hover {{
            opacity: 0.92;
        }}

        /* Sidebar limpia */
        section[data-testid="stSidebar"] {{
            background-color: #F4F7FB;
            border-right: 1px solid #DCE5F0;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


aplicar_estilos_institucionales()

init_db()
if db_esta_vacia():
    cargar_datos_ejemplo()


def obtener_api_key_gemini() -> str:
    """Busca la API key en st.secrets, variable de entorno o input de sesión."""
    try:
        if "GEMINI_API_KEY" in st.secrets and st.secrets["GEMINI_API_KEY"]:
            return str(st.secrets["GEMINI_API_KEY"]).strip()
    except Exception:
        pass
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key
    return st.session_state.get("gemini_api_key_input", "").strip()


def construir_grilla_horario(
    horario: list,
    info_jornada: dict,
    filtro_campo: str,
    filtro_id: int,
    modo: str,
) -> pd.DataFrame:
    """Construye una tabla con Bloques de Clase, Recreos y Almuerzo × Días."""
    bloques_clase = info_jornada["bloques"]
    matriz = {dia: {b: "" for b in bloques_clase} for dia in DIAS_SEMANA}

    for h in horario:
        if h[filtro_campo] == filtro_id and h["bloque"] in matriz[DIAS_SEMANA[h["dia"]]]:
            dia_nom = DIAS_SEMANA[h["dia"]]
            if modo == "curso":
                celda = f"{h['asignatura_nombre']} ({h['profesor_nombre']})"
            else:
                celda = f"{h['curso_nombre']} ({h['asignatura_nombre']})"
            matriz[dia_nom][h["bloque"]] = celda

    filas = []
    for item in info_jornada["jornada"]:
        hora_txt = f"{item['hora_inicio']} - {item['hora_fin']}"
        if item["tipo"] == "clase":
            b = item["numero_bloque"]
            fila = {"Horario": f"B{b} · {hora_txt}"}
            for dia_nom in DIAS_SEMANA:
                fila[dia_nom] = matriz[dia_nom][b]
        else:
            icono = "☕" if item["tipo"] == "recreo" else "🍽️"
            etiqueta = f"{icono} {item['etiqueta']}"
            fila = {"Horario": f"{item['etiqueta']} ({hora_txt})"}
            for dia_nom in DIAS_SEMANA:
                fila[dia_nom] = etiqueta
        filas.append(fila)
    return pd.DataFrame(filas)


def estilizar_grilla_horario(df: pd.DataFrame):
    """Aplica tintes suaves institucionales a filas de Recreo (verde) y Almuerzo (naranjo)."""
    def resaltar_fila(row):
        h = str(row.iloc[0]).lower()
        if "recreo" in h:
            return [f"background-color: #F1F8E4; color: #3D5A0F; font-weight: 600;" for _ in row]
        if "almuerzo" in h:
            return [f"background-color: #FDF1E6; color: #9A4D09; font-weight: 600;" for _ in row]
        return ["" for _ in row]

    return df.style.apply(resaltar_fila, axis=1)


def exportar_horarios_excel(horario: list, info_jornada: dict, cursos: list, profesores: list) -> bytes:
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        for c in cursos:
            df = construir_grilla_horario(horario, info_jornada, "curso_id", c["id"], "curso")
            df.to_excel(writer, sheet_name=c["nombre"][:31], index=False)
        for p in profesores:
            df = construir_grilla_horario(horario, info_jornada, "profesor_id", p["id"], "profesor")
            df.to_excel(writer, sheet_name=f"Prof {p['nombre']}"[:31], index=False)
    return output.getvalue()


# --- Carga de datos globales ---
info_jornada = obtener_info_bloques_clase()
cursos = listar_cursos()
asignaturas = listar_asignaturas()
profesores = listar_profesores()
cargas = listar_carga_academica()
reglas_todas = listar_reglas(solo_activas=False)
reglas_activas = [r for r in reglas_todas if r["activa"]]
horario_actual = obtener_horario()

# --- Sidebar institucional ---
with st.sidebar:
    st.markdown('<div class="seg-color-bar"></div>', unsafe_allow_html=True)
    if LOGO_PATH.exists():
        col_l, col_c, col_r = st.columns([1, 3, 1])
        col_c.image(str(LOGO_PATH), use_container_width=True)
    st.markdown(
        f"<div style='text-align:center; margin-top:-4px; margin-bottom:12px;'>"
        f"<div style='font-size:1.05rem; font-weight:800; color:{SEG_AZUL};'>SEG-Admin</div>"
        f"<div style='font-size:0.8rem; color:#55657A;'>Red de Colegios · Horarios y Reemplazos</div>"
        f"</div>",
        unsafe_allow_html=True,
    )

    k1, k2 = st.columns(2)
    k1.markdown(
        f'<div class="seg-kpi" style="border-top:4px solid {SEG_AZUL};">'
        f'<div class="seg-kpi-label">Cursos</div><div class="seg-kpi-val">{len(cursos)}</div></div>',
        unsafe_allow_html=True,
    )
    k2.markdown(
        f'<div class="seg-kpi" style="border-top:4px solid {SEG_VERDE};">'
        f'<div class="seg-kpi-label">Profesores</div><div class="seg-kpi-val">{len(profesores)}</div></div>',
        unsafe_allow_html=True,
    )
    k3, k4 = st.columns(2)
    k3.markdown(
        f'<div class="seg-kpi" style="border-top:4px solid {SEG_MORADO};">'
        f'<div class="seg-kpi-label">Bloques</div><div class="seg-kpi-val">{len(horario_actual)}</div></div>',
        unsafe_allow_html=True,
    )
    k4.markdown(
        f'<div class="seg-kpi" style="border-top:4px solid {SEG_NARANJO};">'
        f'<div class="seg-kpi-label">Reglas IA</div><div class="seg-kpi-val">{len(reglas_activas)}</div></div>',
        unsafe_allow_html=True,
    )

    st.divider()
    with st.expander("🔑 API Key de Gemini (Reglas IA)", expanded=False):
        st.caption(
            "Traduce restricciones en español a reglas matemáticas OR-Tools. "
            "En Streamlit Cloud puedes guardarla en Secrets como `GEMINI_API_KEY`."
        )
        st.text_input(
            "GEMINI_API_KEY",
            type="password",
            key="gemini_api_key_input",
            placeholder="AIza...",
        )
        if obtener_api_key_gemini():
            st.success("API Key lista.")
        else:
            st.info("Sin API Key (puedes usar el constructor manual).")

    st.divider()
    if st.button("🔄 Restablecer datos de ejemplo MINEDUC", use_container_width=True):
        cargar_datos_ejemplo()
        st.toast("Datos de ejemplo MINEDUC restablecidos.")
        st.rerun()

# --- Encabezado institucional principal ---
logo_b64 = _logo_base64()
img_tag = f'<img src="data:image/png;base64,{logo_b64}" alt="Logo Fundación SEG" />' if logo_b64 else ""
st.markdown('<div class="seg-color-bar"></div>', unsafe_allow_html=True)
st.markdown(
    f"""
    <div class="seg-header">
        {img_tag}
        <div>
            <div class="seg-header-title">Fundación SEG · Plataforma de Horarios y Reemplazos</div>
            <div class="seg-header-sub">Gestión académica, optimización horaria con OR-Tools y cobertura docente en tiempo real</div>
            <div>
                <span class="seg-pill" style="background:{SEG_AZUL};">Malla MINEDUC</span>
                <span class="seg-pill" style="background:{SEG_VERDE};">Jornada y Recreos</span>
                <span class="seg-pill" style="background:{SEG_MORADO};">Reglas IA → OR-Tools</span>
                <span class="seg-pill" style="background:{SEG_NARANJO};">Reemplazos</span>
            </div>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# --- Navegación principal ---
tab_reemplazos, tab_horarios, tab_reglas_ia, tab_generar, tab_datos = st.tabs(
    [
        "🔁 Reemplazos",
        "📅 Ver Horarios",
        "🤖 Reglas con IA",
        "⚙️ Generar Horarios",
        "🗂️ Datos del Colegio",
    ]
)

# ==============================================================================
# TAB 1: GESTIÓN DE REEMPLAZOS
# ==============================================================================
with tab_reemplazos:
    st.header("Gestión de Reemplazos Docentes")

    if not horario_actual:
        st.info(
            "Todavía no hay un horario generado. Ve a **⚙️ Generar Horarios** para armar el horario del colegio."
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
                hora_txt = info_jornada["horarios"].get(b, "")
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
                                    "Bloques hoy": f"{c['horas_hoy']} / {c['max_horas_dia']}",
                                    "Sala semana": f"{c['horas_semana']} / {c['horas_en_sala']}",
                                    "No lectivas": f"{c['horas_no_lectivas']} h",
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
                            type="primary",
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

# ==============================================================================
# TAB 2: VER Y EXPORTAR HORARIOS (CON RECREOS Y ALMUERZO)
# ==============================================================================
with tab_horarios:
    st.header("Visualización de Horarios")

    if not horario_actual:
        st.info("Aún no has generado ningún horario. Ve a **⚙️ Generar Horarios**.")
    else:
        vista = st.radio("Ver horario por:", ["Curso", "Profesor"], horizontal=True)

        if vista == "Curso":
            curso_map = {c["nombre"]: c["id"] for c in cursos}
            curso_sel = st.selectbox("Selecciona un curso", list(curso_map.keys()))
            df_grid = construir_grilla_horario(
                horario_actual, info_jornada, "curso_id", curso_map[curso_sel], "curso"
            )
            st.dataframe(
                estilizar_grilla_horario(df_grid),
                use_container_width=True,
                hide_index=True,
                height=440,
            )
        else:
            prof_map = {p["nombre"]: p["id"] for p in profesores}
            prof_sel = st.selectbox("Selecciona un profesor", list(prof_map.keys()))
            df_grid = construir_grilla_horario(
                horario_actual, info_jornada, "profesor_id", prof_map[prof_sel], "profesor"
            )
            st.dataframe(
                estilizar_grilla_horario(df_grid),
                use_container_width=True,
                hide_index=True,
                height=440,
            )

        excel_bytes = exportar_horarios_excel(horario_actual, info_jornada, cursos, profesores)
        st.download_button(
            label="📥 Descargar todos los horarios en Excel (.xlsx)",
            data=excel_bytes,
            file_name="horarios_fundacion_seg.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

# ==============================================================================
# TAB 3: TRADUCTOR DE REGLAS CON IA -> OR-TOOLS
# ==============================================================================
with tab_reglas_ia:
    st.header("Restricciones Personalizadas (Traductor IA → Matemáticas)")
    st.write(
        "Escribe cualquier restricción o cambio en español normal. La IA la traduce a una regla estructurada "
        "que el motor **OR-Tools** cumple matemáticamente al armar el horario."
    )

    st.caption(
        "Ejemplos: *\"Camila Rojas no puede los viernes después de almuerzo\"* · "
        "*\"Matemática en 1° Medio A siempre en la mañana\"* · "
        "*\"Dejar 2 bloques libres en común para Camila Rojas y Diego Morales\"* · "
        "*\"Orientación de 7° Básico A fijo el lunes en el bloque 1\"*"
    )

    texto_regla = st.text_area(
        "Describe la restricción o cambio que necesitas:",
        placeholder="Ej. Educación Física nunca en el bloque 7 ni 8, y ojalá Camila Rojas tenga máximo 4 bloques los lunes.",
        height=90,
    )

    if st.button("✨ Traducir a regla matemática con IA", type="primary"):
        if not texto_regla.strip():
            st.warning("Escribe primero una restricción.")
        else:
            with st.spinner("Traduciendo restricción con Gemini..."):
                res_ia = traducir_restriccion_con_ia(
                    texto_usuario=texto_regla,
                    cursos=cursos,
                    asignaturas=asignaturas,
                    profesores=profesores,
                    info_jornada=info_jornada,
                    api_key=obtener_api_key_gemini(),
                )
            if not res_ia["ok"]:
                st.error(res_ia["error"])
            else:
                st.session_state["preview_reglas_ia"] = {
                    "texto_original": texto_regla,
                    "reglas": res_ia["reglas"],
                }

    preview = st.session_state.get("preview_reglas_ia")
    if preview:
        st.subheader("Vista previa de la traducción matemática")
        for idx, r in enumerate(preview["reglas"]):
            tipo_lbl = "🔒 DURA (obligatoria)" if r["es_dura"] else "⚖️ BLANDA (preferencia)"
            st.info(f"**{tipo_lbl}** · `{r['tipo_regla']}`\n\n{r['explicacion']}")
            with st.expander(f"Ver parámetros matemáticos JSON #{idx + 1}"):
                st.json(r["parametros"])

        col_ok, col_cancel = st.columns([1, 1])
        if col_ok.button("✅ Confirmar y guardar regla(s)", type="primary", use_container_width=True):
            for r in preview["reglas"]:
                guardar_regla(
                    texto_original=preview["texto_original"],
                    explicacion=r["explicacion"],
                    tipo_regla=r["tipo_regla"],
                    parametros=r["parametros"],
                    es_dura=r["es_dura"],
                    peso=r["peso"],
                )
            del st.session_state["preview_reglas_ia"]
            st.success("Regla(s) guardadas. Ahora puedes regenerar el horario en ⚙️ Generar Horarios.")
            st.rerun()
        if col_cancel.button("Descartar", use_container_width=True):
            del st.session_state["preview_reglas_ia"]
            st.rerun()

    with st.expander("➕ Agregar regla manualmente (sin usar IA)", expanded=False):
        tipo_m = st.selectbox(
            "Tipo de regla",
            list(TIPOS_REGLAS_SOPORTADOS.keys()),
            format_func=lambda k: f"{k} — {TIPOS_REGLAS_SOPORTADOS[k]}",
        )
        es_dura_m = st.checkbox("Obligatoria (regla dura)", value=True, key="man_dura")
        bloques_lista = info_jornada["bloques"]

        params_m = {}
        expl_m = ""
        if tipo_m == "profesor_no_disponible" and profesores:
            p_m = st.selectbox("Profesor", [p["nombre"] for p in profesores], key="m_p1")
            d_m = st.multiselect("Días", DIAS_SEMANA, default=["Viernes"], key="m_d1")
            b_m = st.multiselect("Bloques", bloques_lista, default=bloques_lista[-2:], key="m_b1")
            params_m = {"profesor": p_m, "dias": [DIAS_SEMANA.index(x) for x in d_m], "bloques": b_m}
            expl_m = f"{p_m} no disponible en {', '.join(d_m)} bloques {b_m}."
        elif tipo_m in ("asignatura_evitar_bloques", "asignatura_rango_bloques") and asignaturas:
            a_m = st.selectbox("Asignatura", [a["nombre"] for a in asignaturas], key="m_a2")
            c_opts = ["(Todos los cursos)"] + [c["nombre"] for c in cursos]
            c_m = st.selectbox("Curso", c_opts, key="m_c2")
            b_m = st.multiselect("Bloques", bloques_lista, default=[bloques_lista[-1]], key="m_b2")
            params_m = {
                "asignatura": a_m,
                "curso": None if c_m == "(Todos los cursos)" else c_m,
                "dias": [0, 1, 2, 3, 4],
                "bloques": b_m,
            }
            verbo = "evitar" if tipo_m == "asignatura_evitar_bloques" else "solo en"
            expl_m = f"{a_m} ({c_m}) {verbo} bloques {b_m}."
        elif tipo_m == "bloque_fijo" and cursos and asignaturas:
            c_m = st.selectbox("Curso", [c["nombre"] for c in cursos], key="m_c3")
            a_m = st.selectbox("Asignatura", [a["nombre"] for a in asignaturas], key="m_a3")
            d_m = st.selectbox("Día", DIAS_SEMANA, key="m_d3")
            b_m = st.selectbox("Bloque", bloques_lista, key="m_b3")
            params_m = {"curso": c_m, "asignatura": a_m, "dia": DIAS_SEMANA.index(d_m), "bloque": b_m}
            expl_m = f"Fijar {a_m} de {c_m} el {d_m} en bloque {b_m}."
        elif tipo_m == "mismo_bloque_libre_profesores" and len(profesores) >= 2:
            ps_m = st.multiselect("Profesores", [p["nombre"] for p in profesores], key="m_ps4")
            cant_m = st.number_input("Bloques libres en común / semana", 1, 6, 2, key="m_cant4")
            params_m = {"profesores": ps_m, "cantidad_bloques_semana": int(cant_m), "dias": [0, 1, 2, 3, 4]}
            expl_m = f"Dejar {cant_m} bloques libres en común para {', '.join(ps_m)}."
        elif tipo_m == "profesor_max_horas_dia_especifico" and profesores:
            p_m = st.selectbox("Profesor", [p["nombre"] for p in profesores], key="m_p5")
            d_m = st.multiselect("Días", DIAS_SEMANA, default=["Lunes"], key="m_d5")
            mx_m = st.number_input("Máximo bloques ese día", 0, 8, 4, key="m_mx5")
            params_m = {"profesor": p_m, "dias": [DIAS_SEMANA.index(x) for x in d_m], "max_horas": int(mx_m)}
            expl_m = f"{p_m} máximo {mx_m} bloques en {', '.join(d_m)}."
        elif tipo_m == "curso_evitar_dia" and cursos:
            c_m = st.selectbox("Curso", [c["nombre"] for c in cursos], key="m_c6")
            a_opts = ["(Todas)"] + [a["nombre"] for a in asignaturas]
            a_m = st.selectbox("Asignatura", a_opts, key="m_a6")
            d_m = st.multiselect("Días a evitar", DIAS_SEMANA, default=["Viernes"], key="m_d6")
            params_m = {
                "curso": c_m,
                "asignatura": None if a_m == "(Todas)" else a_m,
                "dias": [DIAS_SEMANA.index(x) for x in d_m],
            }
            expl_m = f"{c_m} evitar {a_m} en {', '.join(d_m)}."

        if st.button("Guardar regla manual") and params_m:
            guardar_regla(expl_m, expl_m, tipo_m, params_m, es_dura=es_dura_m)
            st.success("Regla manual guardada.")
            st.rerun()

    st.divider()
    st.subheader(f"Reglas guardadas ({len(reglas_todas)})")
    if not reglas_todas:
        st.caption("No hay reglas personalizadas todavía.")
    else:
        for r in reglas_todas:
            c1, c2, c3 = st.columns([5, 1, 1])
            badge_color = SEG_MORADO if r["es_dura"] else SEG_NARANJO
            badge_txt = "DURA" if r["es_dura"] else "BLANDA"
            estado = "Activa" if r["activa"] else "Pausada"
            c1.markdown(
                f'<span class="seg-pill" style="background:{badge_color};">{badge_txt}</span> '
                f'<strong>{estado}</strong> — {r["explicacion"]}<br/>'
                f'<code style="font-size:0.82rem;">{r["texto_original"]}</code>',
                unsafe_allow_html=True,
            )
            nuevo_estado = c2.toggle("Activa", value=bool(r["activa"]), key=f"tog_r_{r['id']}")
            if nuevo_estado != bool(r["activa"]):
                toggle_regla(r["id"], nuevo_estado)
                st.rerun()
            if c3.button("Eliminar", key=f"del_r_{r['id']}"):
                eliminar_regla(r["id"])
                st.rerun()

# ==============================================================================
# TAB 4: GENERAR HORARIOS (OR-TOOLS CP-SAT)
# ==============================================================================
with tab_generar:
    st.header("Generador Automático de Horarios")
    st.write(
        f"Se aplicarán automáticamente **0 topes de cursos**, **0 topes de profesores**, tope de horas en sala por contrato, "
        f"recreos/almuerzo reales y **{len(reglas_activas)} regla(s) personalizada(s) activa(s)**."
    )

    c1, c2, c3 = st.columns(3)
    peso_manana = c1.slider("Prioridad mañana (asignaturas troncales)", 0, 20, 10)
    peso_doble = c2.slider("Bloques dobles seguidos (sin recreo entre medio)", 0, 20, 6)
    peso_compacto = c3.slider("Compactar horario docente (menos ventanas)", 0, 20, 4)

    if st.button("🚀 Generar Horario Óptimo", type="primary"):
        with st.spinner("Calculando horario sin topes con OR-Tools..."):
            indisp = obtener_indisponibilidades()
            res = generar_horario_ortools(
                cargas=cargas,
                indisponibilidades=indisp,
                info_jornada=info_jornada,
                reglas_activas=reglas_activas,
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
                f"Horario generado ({res['estado']}) en {res['duracion']} s. "
                f"Bloques: {m['total_bloques']} | Prioridad mañana: {m['pct_prioridad_manana']}% "
                f"({m['cumplidas_manana']}/{m['total_prio_manana']}) | "
                f"Reglas aplicadas: {m['reglas_aplicadas']}."
            )
            for av in res.get("avisos", []):
                st.warning(av)
            st.rerun()

# ==============================================================================
# TAB 5: DATOS DEL COLEGIO
# ==============================================================================
with tab_datos:
    st.header("Configuración del Colegio")
    (
        sub_jornada,
        sub_mineduc,
        sub_cursos,
        sub_asig,
        sub_prof,
        sub_indisp,
        sub_carga,
    ) = st.tabs(
        [
            "⏰ Jornada y Recreos",
            "🇨🇱 Malla MINEDUC",
            "Cursos",
            "Asignaturas",
            "👩‍🏫 Profesores (Lectivas / No Lectivas)",
            "Indisponibilidad",
            "Carga Académica",
        ]
    )

    with sub_jornada:
        st.subheader("Estructura diaria de bloques, recreos y almuerzo")
        st.write(
            "Edita los horarios o agrega/elimina filas. Los bloques dobles solo se juntan cuando **no** hay un recreo ni almuerzo entre medio."
        )
        df_jornada = pd.DataFrame(
            [
                {
                    "tipo": it["tipo"],
                    "etiqueta": it["etiqueta"],
                    "hora_inicio": it["hora_inicio"],
                    "hora_fin": it["hora_fin"],
                    "es_manana": bool(it["es_manana"]),
                }
                for it in info_jornada["jornada"]
            ]
        )
        edited_j = st.data_editor(
            df_jornada,
            num_rows="dynamic",
            use_container_width=True,
            column_config={
                "tipo": st.column_config.SelectboxColumn(
                    "Tipo", options=["clase", "recreo", "almuerzo"], required=True
                ),
                "etiqueta": st.column_config.TextColumn("Etiqueta", required=True),
                "hora_inicio": st.column_config.TextColumn("Inicio (HH:MM)", required=True),
                "hora_fin": st.column_config.TextColumn("Fin (HH:MM)", required=True),
                "es_manana": st.column_config.CheckboxColumn("¿Es mañana?"),
            },
        )
        if st.button("💾 Guardar estructura de jornada", type="primary"):
            items_nuevos = edited_j.dropna(subset=["tipo", "etiqueta"]).to_dict("records")
            if not any(it["tipo"] == "clase" for it in items_nuevos):
                st.error("Debe haber al menos un bloque de tipo 'clase'.")
            else:
                guardar_jornada(items_nuevos)
                st.success("Jornada actualizada. Regenera el horario si cambiaste la cantidad de bloques.")
                st.rerun()

    with sub_mineduc:
        st.subheader("Planes de Estudio Oficiales MINEDUC (JEC)")
        nivel_sel = st.selectbox("Selecciona un nivel del currículum nacional:", obtener_niveles_mineduc())
        malla = MALLAS_MINEDUC[nivel_sel]
        st.caption(f"Total semanal objetivo JEC: **{malla['total_objetivo']} horas pedagógicas** de 45 min.")

        df_malla = pd.DataFrame(
            [
                {
                    "Asignatura oficial": nom,
                    "Horas/sem MINEDUC": hrs,
                    "Prioridad mañana": "Sí" if prio else "No",
                    "Bloque doble": "Sí" if dob else "No",
                }
                for nom, hrs, prio, dob in malla["asignaturas"]
            ]
        )
        st.dataframe(df_malla, use_container_width=True, hide_index=True)

        if st.button("📥 Importar asignaturas de este nivel al colegio", type="primary"):
            n_add = importar_malla_mineduc_nivel(nivel_sel)
            st.success(f"Listo: se agregaron {n_add} asignatura(s) nueva(s) de {nivel_sel}.")
            st.rerun()

    with sub_cursos:
        with st.form("form_curso", clear_on_submit=True):
            c1, c2 = st.columns([2, 2])
            nuevo_curso = c1.text_input("Nombre del curso", placeholder="Ej. 3° Medio A")
            nivel_c = c2.selectbox("Nivel MINEDUC (referencia)", [""] + obtener_niveles_mineduc())
            if st.form_submit_button("Agregar curso", type="primary") and nuevo_curso.strip():
                try:
                    crear_curso(nuevo_curso, nivel_c)
                    st.rerun()
                except Exception as e:
                    st.error(f"No se pudo agregar: {e}")
        for c in cursos:
            col_a, col_b, col_c = st.columns([2, 3, 1])
            col_a.write(f"**{c['nombre']}**")
            col_b.caption(c.get("nivel_mineduc") or "Sin nivel asociado")
            if col_c.button("Eliminar", key=f"del_c_{c['id']}"):
                eliminar_curso(c["id"])
                st.rerun()

    with sub_asig:
        with st.form("form_asig", clear_on_submit=True):
            col1, col2, col3 = st.columns([2, 1, 1])
            nueva_asig = col1.text_input("Asignatura", placeholder="Ej. Electivo Programación")
            prio_m = col2.checkbox("Priorizar mañana", value=True)
            doble = col3.checkbox("Prefiere bloque doble", value=True)
            if st.form_submit_button("Agregar / actualizar asignatura", type="primary") and nueva_asig.strip():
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
        st.subheader("Base de datos docente: Horas en Sala vs. No Lectivas")
        horas_asignadas_map = defaultdict(int)
        for cg in cargas:
            horas_asignadas_map[cg["profesor_id"]] += cg["horas_semanales"]

        if profesores:
            filas_p = []
            for p in profesores:
                asig_h = horas_asignadas_map[p["id"]]
                saldo = p["horas_en_sala"] - asig_h
                estado_txt = "⚠️ Sobrecargado" if saldo < 0 else ("✅ Completo" if saldo == 0 else f"🟢 {saldo} libres")
                filas_p.append(
                    {
                        "Profesor": p["nombre"],
                        "Especialidades": p["especialidades"],
                        "Contrato (h)": p["horas_contrato"],
                        "Tope en sala (bloques)": p["horas_en_sala"],
                        "Asignadas en carga": asig_h,
                        "Estado sala": estado_txt,
                        "No lectivas (h)": p["horas_no_lectivas"],
                        "Máx/día": p["max_horas_dia"],
                    }
                )
            st.dataframe(pd.DataFrame(filas_p), use_container_width=True, hide_index=True)

        st.markdown("#### Agregar nuevo profesor")
        with st.form("form_prof", clear_on_submit=True):
            c1, c2 = st.columns([2, 2])
            nom_p = c1.text_input("Nombre completo", placeholder="Ej. Paula Contreras")
            esp_p = c2.text_input("Especialidades (separadas por coma)", placeholder="Ej. Matemática, Física")

            c3, c4, c5, c6 = st.columns(4)
            h_cont = c3.number_input("Horas contrato", 1, 44, 44)
            h_sala = c4.number_input("Tope horas en sala (bloques)", 1, 44, 30)
            h_nolec = c5.number_input("Horas no lectivas", 0, 30, 14)
            max_h = c6.number_input("Máx. bloques/día", 1, 10, 6)

            if st.form_submit_button("Agregar profesor", type="primary") and nom_p.strip():
                try:
                    crear_profesor(nom_p, esp_p, int(h_cont), int(h_sala), int(h_nolec), int(max_h))
                    st.rerun()
                except Exception as e:
                    st.error(f"No se pudo agregar: {e}")

        if profesores:
            st.markdown("#### Editar o eliminar profesor existente")
            p_edit_map = {p["nombre"]: p for p in profesores}
            p_sel_nom = st.selectbox("Selecciona profesor", list(p_edit_map.keys()), key="edit_prof_sel")
            p_sel = p_edit_map[p_sel_nom]
            with st.form("form_edit_prof"):
                e_esp = st.text_input("Especialidades", value=p_sel["especialidades"])
                ec1, ec2, ec3, ec4 = st.columns(4)
                e_cont = ec1.number_input("Contrato (h)", 1, 44, int(p_sel["horas_contrato"]))
                e_sala = ec2.number_input("Tope en sala", 1, 44, int(p_sel["horas_en_sala"]))
                e_nolec = ec3.number_input("No lectivas (h)", 0, 30, int(p_sel["horas_no_lectivas"]))
                e_maxd = ec4.number_input("Máx. bloques/día", 1, 10, int(p_sel["max_horas_dia"]))
                b_save, b_del = st.columns([2, 1])
                if b_save.form_submit_button("Guardar cambios", type="primary"):
                    actualizar_profesor(
                        p_sel["id"], e_esp, int(e_cont), int(e_sala), int(e_nolec), int(e_maxd)
                    )
                    st.success("Profesor actualizado.")
                    st.rerun()
                if b_del.form_submit_button("Eliminar profesor"):
                    eliminar_profesor(p_sel["id"])
                    st.rerun()

    with sub_indisp:
        st.write("Marca los bloques en los que el profesor **NO** puede hacer clases.")
        if profesores and info_jornada["bloques"]:
            prof_map_ind = {p["nombre"]: p["id"] for p in profesores}
            p_nom_ind = st.selectbox("Profesor", list(prof_map_ind.keys()), key="indisp_prof")
            p_id_ind = prof_map_ind[p_nom_ind]
            actuales = {(d, b) for (_, d, b) in obtener_indisponibilidades(p_id_ind)}

            nuevos_bloqueados = []
            cols_header = st.columns([1.8] + [1] * len(DIAS_SEMANA))
            cols_header[0].write("**Bloque**")
            for idx, d_nom in enumerate(DIAS_SEMANA):
                cols_header[idx + 1].write(f"**{d_nom}**")

            for b in info_jornada["bloques"]:
                cols = st.columns([1.8] + [1] * len(DIAS_SEMANA))
                cols[0].write(f"B{b} ({info_jornada['horarios'].get(b, '')})")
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
                if st.form_submit_button("Guardar carga", type="primary"):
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

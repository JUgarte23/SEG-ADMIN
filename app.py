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
    FRANJA_LABELS,
    INTENSIDAD_LABELS,
    actualizar_asignatura,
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
    guardar_bloqueos_curso,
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
    obtener_bloqueos_curso,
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
        h1, h2, h3 {{
            color: {SEG_AZUL} !important;
        }}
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
    try:
        if "GEMINI_API_KEY" in st.secrets and st.secrets["GEMINI_API_KEY"]:
            return str(st.secrets["GEMINI_API_KEY"]).strip()
    except Exception:
        pass
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key
    return st.session_state.get("gemini_api_key_input", "").strip()


def render_matriz_disponibilidad(
    prefix_key: str,
    entity_id: int,
    bloqueados_actuales: set,
    info_jornada: dict,
    on_save_callback,
    titulo_ayuda: str,
) -> int:
    """
    Componente reutilizable de matriz Días × Bloques (para Cursos y Docentes).
    Casilla marcada = ✅ PERMITIDO / DISPONIBLE; desmarcada = 🚫 BLOQUEADO.
    """
    st.caption(titulo_ayuda)
    bloques_clase = info_jornada["bloques"]
    bloques_manana = info_jornada["bloques_manana"]
    bloques_tarde = [b for b in bloques_clase if b not in bloques_manana]

    # Botones rápidos de preset
    b_all, b_v_tarde, b_solo_m, b_none = st.columns(4)
    if b_all.button("✅ Habilitar todos", key=f"{prefix_key}_all_{entity_id}", use_container_width=True):
        on_save_callback(entity_id, [])
        st.rerun()
    if b_v_tarde.button("🚫 Bloquear viernes tarde", key=f"{prefix_key}_vt_{entity_id}", use_container_width=True):
        nuevos = set(bloqueados_actuales)
        for b in bloques_tarde:
            nuevos.add((4, b))
        on_save_callback(entity_id, sorted(nuevos))
        st.rerun()
    if b_solo_m.button("🌅 Solo mañana", key=f"{prefix_key}_sm_{entity_id}", use_container_width=True):
        nuevos = [(d, b) for d in range(len(DIAS_SEMANA)) for b in bloques_tarde]
        on_save_callback(entity_id, nuevos)
        st.rerun()
    if b_none.button("🧹 Bloquear todos", key=f"{prefix_key}_none_{entity_id}", use_container_width=True):
        nuevos = [(d, b) for d in range(len(DIAS_SEMANA)) for b in bloques_clase]
        on_save_callback(entity_id, nuevos)
        st.rerun()

    # Matriz visual con recreos y almuerzo como referencia
    cols_header = st.columns([2.2] + [1] * len(DIAS_SEMANA))
    cols_header[0].markdown("**Bloque / Horario**")
    for idx, d_nom in enumerate(DIAS_SEMANA):
        cols_header[idx + 1].markdown(f"**{d_nom}**")

    nuevos_bloqueados = []
    habilitados_count = 0

    for item in info_jornada["jornada"]:
        hora_txt = f"{item['hora_inicio']} - {item['hora_fin']}"
        if item["tipo"] != "clase":
            icono = "☕" if item["tipo"] == "recreo" else "🍽️"
            st.markdown(
                f"<div style='background:#F4F7FB; border-left:4px solid "
                f"{SEG_VERDE if item['tipo']=='recreo' else SEG_NARANJO}; "
                f"padding:3px 10px; border-radius:4px; font-size:0.82rem; color:#4A5B70; margin:3px 0;'>"
                f"{icono} <strong>{item['etiqueta']}</strong> ({hora_txt})</div>",
                unsafe_allow_html=True,
            )
            continue

        b = item["numero_bloque"]
        turno_ico = "🌅" if item["es_manana"] else "🌇"
        cols = st.columns([2.2] + [1] * len(DIAS_SEMANA))
        cols[0].write(f"{turno_ico} **B{b}** ({hora_txt})")

        for d_idx in range(len(DIAS_SEMANA)):
            permitido = cols[d_idx + 1].checkbox(
                "Permitido",
                value=(d_idx, b) not in bloqueados_actuales,
                key=f"{prefix_key}_chk_{entity_id}_{d_idx}_{b}",
                label_visibility="collapsed",
            )
            if permitido:
                habilitados_count += 1
            else:
                nuevos_bloqueados.append((d_idx, b))

    total_posibles = len(DIAS_SEMANA) * len(bloques_clase)
    c_info, c_btn = st.columns([3, 1.5])
    c_info.info(
        f"Bloques habilitados: **{habilitados_count}** de {total_posibles} "
        f"(bloqueados: **{len(nuevos_bloqueados)}**)."
    )
    if c_btn.button("💾 Guardar matriz", type="primary", key=f"{prefix_key}_save_{entity_id}", use_container_width=True):
        on_save_callback(entity_id, nuevos_bloqueados)
        st.success("Matriz guardada.")
        st.rerun()

    return habilitados_count


def construir_grilla_horario(
    horario: list,
    info_jornada: dict,
    filtro_campo: str,
    filtro_id: int,
    modo: str,
    bloqueados_set: set = None,
) -> pd.DataFrame:
    bloques_clase = info_jornada["bloques"]
    matriz = {dia: {b: "" for b in bloques_clase} for dia in DIAS_SEMANA}

    if bloqueados_set:
        for d_idx, b in bloqueados_set:
            if 0 <= d_idx < len(DIAS_SEMANA) and b in matriz[DIAS_SEMANA[d_idx]]:
                matriz[DIAS_SEMANA[d_idx]][b] = "🚫 Bloqueado"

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
    def resaltar_fila(row):
        h = str(row.iloc[0]).lower()
        if "recreo" in h:
            return ["background-color: #F1F8E4; color: #3D5A0F; font-weight: 600;" for _ in row]
        if "almuerzo" in h:
            return ["background-color: #FDF1E6; color: #9A4D09; font-weight: 600;" for _ in row]
        estilos = []
        for val in row:
            if str(val).startswith("🚫"):
                estilos.append("background-color: #F3F4F6; color: #9CA3AF;")
            else:
                estilos.append("")
        return estilos

    return df.style.apply(resaltar_fila, axis=1)


def exportar_horarios_excel(
    horario: list,
    info_jornada: dict,
    cursos: list,
    profesores: list,
    bloqueos_cursos_all: list,
    indisp_all: list,
) -> bytes:
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        for c in cursos:
            bloq_c = {(d, b) for (cid, d, b) in bloqueos_cursos_all if cid == c["id"]}
            df = construir_grilla_horario(horario, info_jornada, "curso_id", c["id"], "curso", bloq_c)
            df.to_excel(writer, sheet_name=c["nombre"][:31], index=False)
        for p in profesores:
            bloq_p = {(d, b) for (pid, d, b) in indisp_all if pid == p["id"]}
            df = construir_grilla_horario(horario, info_jornada, "profesor_id", p["id"], "profesor", bloq_p)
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
bloqueos_cursos_all = obtener_bloqueos_curso()
indisp_all = obtener_indisponibilidades()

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
        f'<div class="seg-kpi-label">Docentes</div><div class="seg-kpi-val">{len(profesores)}</div></div>',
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
            placeholder="AQ... o AIza...",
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
            <div class="seg-header-sub">Administración de cursos, asignaturas y docentes · Optimización OR-Tools · Reemplazos en tiempo real</div>
            <div>
                <span class="seg-pill" style="background:{SEG_AZUL};">Cursos y Matrices</span>
                <span class="seg-pill" style="background:{SEG_VERDE};">Malla MINEDUC</span>
                <span class="seg-pill" style="background:{SEG_MORADO};">Prioridades Flexibles + IA</span>
                <span class="seg-pill" style="background:{SEG_NARANJO};">Reemplazos</span>
            </div>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# --- Menú principal simplificado ---
tab_admin, tab_generar, tab_horarios, tab_reemplazos, tab_reglas_ia = st.tabs(
    [
        "🗂️ Administración",
        "⚙️ Generar Horarios",
        "📅 Ver Horarios",
        "🔁 Reemplazos",
        "🤖 Reglas con IA",
    ]
)

# ==============================================================================
# TAB 1: MENÚ UNIFICADO DE ADMINISTRACIÓN (CURSOS · ASIGNATURAS · DOCENTES · JORNADA)
# ==============================================================================
with tab_admin:
    sub_cursos, sub_asig, sub_docentes, sub_jornada = st.tabs(
        [
            "🎓 Cursos (Matriz y Ramos)",
            "📚 Asignaturas y Prioridades",
            "👩‍🏫 Docentes (Horas y Matriz)",
            "⏰ Jornada y Recreos",
        ]
    )

    # --------------------------------------------------------------------------
    # 1A. CURSOS: crear curso, matriz de bloques permitidos/bloqueados, y horas por asignatura
    # --------------------------------------------------------------------------
    with sub_cursos:
        col_crear, col_gestion = st.columns([1.2, 2.8], gap="large")

        with col_crear:
            st.subheader("Crear o eliminar curso")
            with st.form("form_curso", clear_on_submit=True):
                nuevo_curso = st.text_input("Nombre del curso", placeholder="Ej. 2° Medio A")
                nivel_c = st.selectbox("Nivel MINEDUC (opcional)", [""] + obtener_niveles_mineduc())
                if st.form_submit_button("➕ Crear curso", type="primary", use_container_width=True):
                    if nuevo_curso.strip():
                        try:
                            crear_curso(nuevo_curso, nivel_c)
                            st.success(f"Curso {nuevo_curso} creado.")
                            st.rerun()
                        except Exception as e:
                            st.error(f"No se pudo crear: {e}")

            st.markdown("##### Cursos actuales")
            for c in cursos:
                ca, cb = st.columns([3, 1])
                ca.write(f"**{c['nombre']}**")
                if cb.button("🗑️", key=f"del_c_{c['id']}", help="Eliminar curso"):
                    eliminar_curso(c["id"])
                    st.rerun()

        with col_gestion:
            if not cursos:
                st.info("Crea tu primer curso a la izquierda para configurar su matriz horaria y asignaturas.")
            else:
                curso_map = {c["nombre"]: c for c in cursos}
                curso_sel_nom = st.selectbox(
                    "Selecciona el curso que quieres configurar:",
                    list(curso_map.keys()),
                    key="admin_curso_sel",
                )
                curso_sel = curso_map[curso_sel_nom]
                cid = curso_sel["id"]

                st.markdown(f"### 1) Matriz horaria de **{curso_sel_nom}**")
                bloq_curso_actual = {(d, b) for (c_id, d, b) in bloqueos_cursos_all if c_id == cid}
                habilitados_curso = render_matriz_disponibilidad(
                    prefix_key="curso",
                    entity_id=cid,
                    bloqueados_actuales=bloq_curso_actual,
                    info_jornada=info_jornada,
                    on_save_callback=guardar_bloqueos_curso,
                    titulo_ayuda="Marca los bloques donde este curso SÍ tiene clases. Desmarca para bloquear (ej. salida anticipada los viernes).",
                )

                st.divider()
                st.markdown(f"### 2) Asignaturas y horas semanales de **{curso_sel_nom}**")

                cargas_curso = listar_carga_academica(curso_id=cid)
                total_horas_curso = sum(x["horas_semanales"] for x in cargas_curso)
                if total_horas_curso > habilitados_curso:
                    st.error(
                        f"⚠️ Este curso tiene **{total_horas_curso} horas** asignadas, pero solo **{habilitados_curso} bloques habilitados** en su matriz."
                    )
                else:
                    st.success(
                        f"Horas asignadas: **{total_horas_curso}** / **{habilitados_curso}** bloques habilitados en la matriz del curso."
                    )

                if asignaturas and profesores:
                    with st.form(f"form_carga_curso_{cid}"):
                        f1, f2, f3, f4 = st.columns([2.2, 2.2, 1, 1.2])
                        a_sel = f1.selectbox("Asignatura", asignaturas, format_func=lambda x: x["nombre"])
                        p_sel = f2.selectbox("Docente", profesores, format_func=lambda x: x["nombre"])
                        h_sem = f3.number_input("Horas/sem", min_value=1, max_value=15, value=4)
                        f4.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
                        if f4.form_submit_button("Guardar", type="primary", use_container_width=True):
                            guardar_carga_academica(cid, a_sel["id"], p_sel["id"], int(h_sem))
                            st.rerun()
                else:
                    st.warning("Crea al menos una asignatura y un docente para asignar horas a este curso.")

                if cargas_curso:
                    for cg in cargas_curso:
                        rc1, rc2, rc3, rc4 = st.columns([2.5, 2.3, 1, 0.8])
                        franja_txt = FRANJA_LABELS.get(cg.get("preferencia_franja", "sin_preferencia"), "")
                        rc1.write(f"**{cg['asignatura_nombre']}** · _{franja_txt}_")
                        rc2.write(f"👩‍🏫 {cg['profesor_nombre']}")
                        rc3.write(f"**{cg['horas_semanales']} h/sem**")
                        if rc4.button("🗑️", key=f"del_cg_{cg['id']}", help="Quitar asignatura del curso"):
                            eliminar_carga_academica(cg["id"])
                            st.rerun()
                else:
                    st.caption("Este curso aún no tiene asignaturas asignadas.")

    # --------------------------------------------------------------------------
    # 1B. ASIGNATURAS: crear, importar MINEDUC y configurar prioridad temprano/tarde + exigencia
    # --------------------------------------------------------------------------
    with sub_asig:
        col_izq, col_der = st.columns([1.3, 2.7], gap="large")

        with col_izq:
            st.subheader("Nueva asignatura")
            with st.form("form_asig", clear_on_submit=True):
                nueva_asig = st.text_input("Nombre de asignatura", placeholder="Ej. Física")
                franja_new = st.radio(
                    "Prioridad de horario (no estricta por defecto):",
                    options=["temprano", "sin_preferencia", "tarde"],
                    format_func=lambda k: FRANJA_LABELS[k],
                    index=1,
                )
                intens_new = st.select_slider(
                    "¿Qué tan estricta es esta prioridad?",
                    options=[1, 2, 3, 4],
                    value=2,
                    format_func=lambda k: INTENSIDAD_LABELS[k],
                )
                doble_new = st.checkbox("Prefiere bloques dobles seguidos (90 min)", value=True)
                if st.form_submit_button("➕ Guardar asignatura", type="primary", use_container_width=True):
                    if nueva_asig.strip():
                        crear_asignatura(nueva_asig, franja_new, int(intens_new), doble_new)
                        st.success(f"Asignatura '{nueva_asig}' guardada.")
                        st.rerun()

            st.divider()
            st.subheader("🇨🇱 Importar malla MINEDUC")
            nivel_imp = st.selectbox("Nivel oficial JEC:", obtener_niveles_mineduc())
            st.caption(f"Total JEC: {MALLAS_MINEDUC[nivel_imp]['total_objetivo']} horas pedagógicas/sem.")
            if st.button("📥 Importar ramos de este nivel", use_container_width=True):
                n_add = importar_malla_mineduc_nivel(nivel_imp)
                st.success(f"Se agregaron {n_add} asignatura(s) nuevas.")
                st.rerun()

        with col_der:
            st.subheader("Prioridades por asignatura (Temprano / Tarde y nivel de exigencia)")
            st.caption(
                "Ajusta rápidamente si cada ramo conviene en la mañana, en la tarde o sin preferencia, "
                "y qué tan estricta debe ser esa prioridad (Suave, Media y Alta son flexibles; solo 'Estricta' es obligatoria)."
            )

            if not asignaturas:
                st.info("No hay asignaturas registradas todavía.")
            else:
                for a in asignaturas:
                    aid = a["id"]
                    franja_act = a.get("preferencia_franja") or (
                        "temprano" if a.get("prioridad_manana") else "sin_preferencia"
                    )
                    intens_act = int(a.get("intensidad_franja", 2))
                    doble_act = bool(a.get("prefiere_bloque_doble", 0))

                    with st.container(border=True):
                        c_nom, c_franja, c_int, c_dob, c_act = st.columns([2.1, 2.0, 2.0, 1.1, 1.2])
                        c_nom.markdown(f"**{a['nombre']}**")

                        # Botones rápidos Temprano / Neutral / Tarde
                        nueva_franja = c_franja.selectbox(
                            "Franja",
                            options=["temprano", "sin_preferencia", "tarde"],
                            index=["temprano", "sin_preferencia", "tarde"].index(franja_act),
                            format_func=lambda k: FRANJA_LABELS[k],
                            key=f"franja_{aid}",
                            label_visibility="collapsed",
                        )
                        nueva_int = c_int.select_slider(
                            "Exigencia",
                            options=[1, 2, 3, 4],
                            value=intens_act,
                            format_func=lambda k: {1: "Suave", 2: "Media", 3: "Alta", 4: "Estricta"}[k],
                            key=f"int_{aid}",
                            label_visibility="collapsed",
                            disabled=(nueva_franja == "sin_preferencia"),
                        )
                        nuevo_doble = c_dob.checkbox(
                            "Doble",
                            value=doble_act,
                            key=f"dob_{aid}",
                            help="Prefiere bloques dobles de 90 min",
                        )

                        b_save, b_del = c_act.columns(2)
                        cambio = (
                            nueva_franja != franja_act
                            or int(nueva_int) != intens_act
                            or nuevo_doble != doble_act
                        )
                        if b_save.button(
                            "💾",
                            key=f"sav_a_{aid}",
                            type="primary" if cambio else "secondary",
                            help="Guardar prioridad",
                        ):
                            actualizar_asignatura(aid, nueva_franja, int(nueva_int), nuevo_doble)
                            st.toast(f"Actualizado: {a['nombre']}")
                            st.rerun()
                        if b_del.button("🗑️", key=f"del_a_{aid}", help="Eliminar asignatura"):
                            eliminar_asignatura(aid)
                            st.rerun()

    # --------------------------------------------------------------------------
    # 1C. DOCENTES: base de datos (lectivas/no lectivas) + matriz de disponibilidad
    # --------------------------------------------------------------------------
    with sub_docentes:
        st.subheader("Resumen de carga docente (Horas en Sala vs. No Lectivas)")
        horas_asignadas_map = defaultdict(int)
        for cg in cargas:
            horas_asignadas_map[cg["profesor_id"]] += cg["horas_semanales"]

        if profesores:
            filas_p = []
            for p in profesores:
                asig_h = horas_asignadas_map[p["id"]]
                saldo = p["horas_en_sala"] - asig_h
                estado_txt = (
                    "⚠️ Sobrecargado"
                    if saldo < 0
                    else ("✅ Completo" if saldo == 0 else f"🟢 {saldo} libres")
                )
                filas_p.append(
                    {
                        "Docente": p["nombre"],
                        "Especialidades": p["especialidades"],
                        "Contrato (h)": p["horas_contrato"],
                        "Tope sala": p["horas_en_sala"],
                        "Asignadas": asig_h,
                        "Estado": estado_txt,
                        "No lectivas (h)": p["horas_no_lectivas"],
                        "Máx/día": p["max_horas_dia"],
                    }
                )
            st.dataframe(pd.DataFrame(filas_p), use_container_width=True, hide_index=True)

        col_d_izq, col_d_der = st.columns([1.3, 2.7], gap="large")

        with col_d_izq:
            st.markdown("#### Agregar nuevo docente")
            with st.form("form_prof", clear_on_submit=True):
                nom_p = st.text_input("Nombre completo", placeholder="Ej. Paula Contreras")
                esp_p = st.text_input("Especialidades (coma)", placeholder="Ej. Matemática, Física")
                dc1, dc2 = st.columns(2)
                h_cont = dc1.number_input("Contrato (h)", 1, 44, 44)
                h_sala = dc2.number_input("Tope sala (bloques)", 1, 44, 30)
                dc3, dc4 = st.columns(2)
                h_nolec = dc3.number_input("No lectivas (h)", 0, 30, 14)
                max_h = dc4.number_input("Máx. bloques/día", 1, 10, 6)
                if st.form_submit_button("➕ Agregar docente", type="primary", use_container_width=True):
                    if nom_p.strip():
                        try:
                            crear_profesor(nom_p, esp_p, int(h_cont), int(h_sala), int(h_nolec), int(max_h))
                            st.success(f"Docente {nom_p} agregado.")
                            st.rerun()
                        except Exception as e:
                            st.error(f"No se pudo agregar: {e}")

        with col_d_der:
            if not profesores:
                st.info("Agrega tu primer docente a la izquierda para gestionar sus horas y matriz de disponibilidad.")
            else:
                p_map = {p["nombre"]: p for p in profesores}
                p_sel_nom = st.selectbox(
                    "Selecciona un docente para editar sus datos y su matriz horaria:",
                    list(p_map.keys()),
                    key="admin_prof_sel",
                )
                p_sel = p_map[p_sel_nom]
                pid = p_sel["id"]

                with st.expander("✏️ Editar contrato, horas en sala y no lectivas", expanded=False):
                    with st.form(f"form_edit_prof_{pid}"):
                        e_esp = st.text_input("Especialidades", value=p_sel["especialidades"])
                        ec1, ec2, ec3, ec4 = st.columns(4)
                        e_cont = ec1.number_input("Contrato (h)", 1, 44, int(p_sel["horas_contrato"]))
                        e_sala = ec2.number_input("Tope sala", 1, 44, int(p_sel["horas_en_sala"]))
                        e_nolec = ec3.number_input("No lectivas (h)", 0, 30, int(p_sel["horas_no_lectivas"]))
                        e_maxd = ec4.number_input("Máx/día", 1, 10, int(p_sel["max_horas_dia"]))
                        b_save, b_del = st.columns([2, 1])
                        if b_save.form_submit_button("💾 Guardar cambios", type="primary", use_container_width=True):
                            actualizar_profesor(pid, e_esp, int(e_cont), int(e_sala), int(e_nolec), int(e_maxd))
                            st.success("Docente actualizado.")
                            st.rerun()
                        if b_del.form_submit_button("🗑️ Eliminar", use_container_width=True):
                            eliminar_profesor(pid)
                            st.rerun()

                st.markdown(f"### Matriz de disponibilidad de **{p_sel_nom}**")
                bloq_prof_actual = {(d, b) for (p_id, d, b) in indisp_all if p_id == pid}
                hab_prof = render_matriz_disponibilidad(
                    prefix_key="prof",
                    entity_id=pid,
                    bloqueados_actuales=bloq_prof_actual,
                    info_jornada=info_jornada,
                    on_save_callback=guardar_indisponibilidades_profesor,
                    titulo_ayuda="Marca los bloques donde este docente SÍ puede hacer clases. Desmarca para bloquear.",
                )
                asig_p = horas_asignadas_map[pid]
                if asig_p > hab_prof:
                    st.error(
                        f"⚠️ {p_sel_nom} tiene **{asig_p} horas** asignadas en cursos, pero solo **{hab_prof} bloques habilitados**."
                    )

    # --------------------------------------------------------------------------
    # 1D. JORNADA Y RECREOS
    # --------------------------------------------------------------------------
    with sub_jornada:
        st.subheader("Estructura diaria de bloques, recreos y almuerzo")
        st.write(
            "Define las horas de entrada, bloques de clase, recreos y almuerzo. "
            "Los bloques marcados como **¿Es mañana?** se usan para las prioridades de **Temprano** vs **Tarde**."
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
                st.success("Jornada actualizada.")
                st.rerun()

# ==============================================================================
# TAB 2: GENERAR HORARIOS (OR-TOOLS CP-SAT)
# ==============================================================================
with tab_generar:
    st.header("Generador Automático de Horarios")
    st.write(
        f"El motor respeta automáticamente las **matrices de bloqueo de cada curso y docente**, **0 topes**, "
        f"las **prioridades temprano/tarde con su nivel de exigencia** y **{len(reglas_activas)} regla(s) IA activa(s)**."
    )

    c1, c2, c3 = st.columns(3)
    factor_franja = c1.slider(
        "Peso global de prioridades temprano/tarde",
        min_value=0.0,
        max_value=2.0,
        value=1.0,
        step=0.25,
        help="Multiplica la importancia de las prioridades flexibles configuradas en Asignaturas.",
    )
    peso_doble = c2.slider("Bloques dobles seguidos (sin recreo entre medio)", 0, 20, 6)
    peso_compacto = c3.slider("Compactar horario docente (menos ventanas)", 0, 20, 4)

    if st.button("🚀 Generar Horario Óptimo", type="primary"):
        with st.spinner("Calculando horario sin topes con OR-Tools..."):
            res = generar_horario_ortools(
                cargas=cargas,
                indisponibilidades=indisp_all,
                info_jornada=info_jornada,
                bloqueos_curso=bloqueos_cursos_all,
                reglas_activas=reglas_activas,
                factor_prioridad_franja=factor_franja,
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
                f"Bloques: {m['total_bloques']} | Prioridades temprano/tarde cumplidas: **{m['pct_franja']}%** "
                f"({m['cumplidas_franja']}/{m['total_con_franja']}) | Reglas IA aplicadas: {m['reglas_aplicadas']}."
            )
            for av in res.get("avisos", []):
                st.warning(av)
            st.rerun()

# ==============================================================================
# TAB 3: VER Y EXPORTAR HORARIOS
# ==============================================================================
with tab_horarios:
    st.header("Visualización de Horarios")

    if not horario_actual:
        st.info("Aún no has generado ningún horario. Ve a **⚙️ Generar Horarios**.")
    else:
        vista = st.radio("Ver horario por:", ["Curso", "Docente"], horizontal=True)

        if vista == "Curso":
            curso_map = {c["nombre"]: c["id"] for c in cursos}
            curso_sel = st.selectbox("Selecciona un curso", list(curso_map.keys()))
            cid = curso_map[curso_sel]
            bloq_c = {(d, b) for (c_id, d, b) in bloqueos_cursos_all if c_id == cid}
            df_grid = construir_grilla_horario(
                horario_actual, info_jornada, "curso_id", cid, "curso", bloq_c
            )
            st.dataframe(
                estilizar_grilla_horario(df_grid),
                use_container_width=True,
                hide_index=True,
                height=440,
            )
        else:
            prof_map = {p["nombre"]: p["id"] for p in profesores}
            prof_sel = st.selectbox("Selecciona un docente", list(prof_map.keys()))
            pid = prof_map[prof_sel]
            bloq_p = {(d, b) for (p_id, d, b) in indisp_all if p_id == pid}
            df_grid = construir_grilla_horario(
                horario_actual, info_jornada, "profesor_id", pid, "profesor", bloq_p
            )
            st.dataframe(
                estilizar_grilla_horario(df_grid),
                use_container_width=True,
                hide_index=True,
                height=440,
            )

        excel_bytes = exportar_horarios_excel(
            horario_actual, info_jornada, cursos, profesores, bloqueos_cursos_all, indisp_all
        )
        st.download_button(
            label="📥 Descargar todos los horarios en Excel (.xlsx)",
            data=excel_bytes,
            file_name="horarios_fundacion_seg.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

# ==============================================================================
# TAB 4: GESTIÓN DE REEMPLAZOS
# ==============================================================================
with tab_reemplazos:
    st.header("Gestión de Reemplazos Docentes")

    if not horario_actual:
        st.info("Todavía no hay un horario generado. Ve a **⚙️ Generar Horarios** para armar uno.")
    else:
        col1, col2, col3 = st.columns([2, 1, 1])
        prof_opciones = {p["nombre"]: p["id"] for p in profesores}
        prof_ausente_nom = col1.selectbox("Docente ausente", list(prof_opciones.keys()))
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
                        indisponibilidades=indisp_all,
                        asignatura_objetivo=clase["asignatura_nombre"],
                        profesor_ausente_id=prof_ausente_id,
                    )

                    if not candidatos:
                        st.error("No hay docentes disponibles en este bloque.")
                    else:
                        df_cand = pd.DataFrame(
                            [
                                {
                                    "Docente": c["nombre"],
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
# TAB 5: REGLAS CON IA -> OR-TOOLS
# ==============================================================================
with tab_reglas_ia:
    st.header("Restricciones Personalizadas (Traductor IA → Matemáticas)")
    st.write(
        "Escribe cualquier restricción adicional en español normal. La IA la traduce a una regla estructurada "
        "que **OR-Tools** aplica al generar el horario."
    )

    st.caption(
        "Ejemplos: *\"Camila Rojas no puede los viernes después de almuerzo\"* · "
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
            st.success("Regla(s) guardadas.")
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
            p_m = st.selectbox("Docente", [p["nombre"] for p in profesores], key="m_p1")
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
            ps_m = st.multiselect("Docentes", [p["nombre"] for p in profesores], key="m_ps4")
            cant_m = st.number_input("Bloques libres en común / semana", 1, 6, 2, key="m_cant4")
            params_m = {"profesores": ps_m, "cantidad_bloques_semana": int(cant_m), "dias": [0, 1, 2, 3, 4]}
            expl_m = f"Dejar {cant_m} bloques libres en común para {', '.join(ps_m)}."
        elif tipo_m == "profesor_max_horas_dia_especifico" and profesores:
            p_m = st.selectbox("Docente", [p["nombre"] for p in profesores], key="m_p5")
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

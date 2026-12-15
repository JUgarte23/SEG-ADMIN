"""
Traductor de restricciones en lenguaje natural a reglas matemáticas estructuradas para OR-Tools.
Usa Gemini (google-genai) con salida JSON estricta validada contra las entidades reales del colegio.
Soporta tanto claves de Google AI Studio (AIza...) como claves de Vertex AI Express Mode (AQ...).
"""

import json
import os
from typing import Dict, List, Optional

TIPOS_REGLAS_SOPORTADOS = {
    "profesor_no_disponible": "Un profesor no puede hacer clases en ciertos días y bloques.",
    "asignatura_rango_bloques": "Una asignatura (en todos los cursos o en uno específico) solo debe ir en ciertos bloques (ej. mañana).",
    "asignatura_evitar_bloques": "Una asignatura no debe ir en ciertos bloques (ej. después de almuerzo).",
    "curso_evitar_dia": "Un curso no debe tener una asignatura (o ninguna clase) en ciertos días.",
    "bloque_fijo": "Fija una asignatura de un curso en un día y bloque exacto.",
    "profesor_max_horas_dia_especifico": "Limita el máximo de bloques en sala de un profesor en días específicos.",
    "mismo_bloque_libre_profesores": "Deja bloques libres simultáneos para un grupo de profesores (ej. reunión de departamento o PIE).",
}


def _construir_prompt_sistema(
    cursos: List[Dict],
    asignaturas: List[Dict],
    profesores: List[Dict],
    info_jornada: Dict,
) -> str:
    nombres_cursos = [c["nombre"] for c in cursos]
    nombres_asigs = [a["nombre"] for a in asignaturas]
    nombres_profes = [p["nombre"] for p in profesores]

    bloques_desc = []
    for item in info_jornada["jornada"]:
        if item["tipo"] == "clase":
            turno = "mañana" if item["es_manana"] else "tarde"
            bloques_desc.append(
                f"Bloque {item['numero_bloque']}: {item['hora_inicio']}-{item['hora_fin']} ({turno})"
            )
        else:
            bloques_desc.append(
                f"[{item['tipo'].upper()}] {item['etiqueta']}: {item['hora_inicio']}-{item['hora_fin']}"
            )

    return f"""Eres un traductor experto de restricciones escolares chilenas a reglas matemáticas JSON para un solver OR-Tools CP-SAT.

ENTIDADES EXACTAS DEL COLEGIO (usa SIEMPRE estos nombres exactos cuando coincidan):
- Cursos: {json.dumps(nombres_cursos, ensure_ascii=False)}
- Asignaturas: {json.dumps(nombres_asigs, ensure_ascii=False)}
- Profesores: {json.dumps(nombres_profes, ensure_ascii=False)}
- Días (índice 0 a 4): 0=Lunes, 1=Martes, 2=Miércoles, 3=Jueves, 4=Viernes
- Estructura de la jornada:
  {chr(10).join("  - " + b for b in bloques_desc)}

TIPOS DE REGLAS PERMITIDOS y su estructura exacta en "parametros":
1. "profesor_no_disponible":
   {{"profesor": "<nombre exacto>", "dias": [0..4], "bloques": [1..N]}}
2. "asignatura_rango_bloques":
   {{"asignatura": "<nombre exacto>", "curso": "<nombre exacto o null>", "dias": [0..4], "bloques": [1..N]}}
3. "asignatura_evitar_bloques":
   {{"asignatura": "<nombre exacto>", "curso": "<nombre exacto o null>", "dias": [0..4], "bloques": [1..N]}}
4. "curso_evitar_dia":
   {{"curso": "<nombre exacto>", "asignatura": "<nombre exacto o null>", "dias": [0..4]}}
5. "bloque_fijo":
   {{"curso": "<nombre exacto>", "asignatura": "<nombre exacto>", "dia": 0..4, "bloque": 1..N}}
6. "profesor_max_horas_dia_especifico":
   {{"profesor": "<nombre exacto>", "dias": [0..4], "max_horas": <entero>}}
7. "mismo_bloque_libre_profesores":
   {{"profesores": ["<nombre1>", "<nombre2>", ...], "cantidad_bloques_semana": <entero>, "dias": [0..4]}}

INSTRUCCIONES:
- Devuelve EXCLUSIVAMENTE un objeto JSON válido (sin markdown ni texto extra) con esta forma:
{{
  "ok": true,
  "reglas": [
    {{
      "tipo_regla": "<uno de los 7 tipos>",
      "es_dura": true o false,
      "peso": 15,
      "explicacion": "<resumen claro en español de la regla matemática>",
      "parametros": {{ ... }}
    }}
  ],
  "error": null
}}
- Si el usuario usa palabras como "ojalá", "preferiría", "idealmente", "tratar de", pon "es_dura": false (preferencia blanda). Si dice "nunca", "siempre", "no puede", "obligatorio", "fijo", pon "es_dura": true.
- Si el texto menciona "en la mañana", usa los bloques marcados como mañana. Si dice "en la tarde" o "después de almuerzo", usa los bloques marcados como tarde.
- Si el texto no se puede mapear a ninguna entidad del colegio o es ambiguo, devuelve {{"ok": false, "reglas": [], "error": "<explicación breve de qué faltó o qué nombre no coincide>"}}.
"""


def _crear_cliente_genai(genai_module, api_key: str):
    """Detecta automáticamente si la clave es de Vertex AI Express Mode (AQ....) o AI Studio (AIza...)."""
    if api_key.startswith("AQ."):
        return genai_module.Client(vertexai=True, api_key=api_key)
    return genai_module.Client(api_key=api_key)


def traducir_restriccion_con_ia(
    texto_usuario: str,
    cursos: List[Dict],
    asignaturas: List[Dict],
    profesores: List[Dict],
    info_jornada: Dict,
    api_key: Optional[str] = None,
) -> Dict:
    """Traduce una restricción en lenguaje natural a una o más reglas JSON para OR-Tools."""
    key = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        return {
            "ok": False,
            "reglas": [],
            "error": "Falta configurar tu GEMINI_API_KEY (en el panel lateral o en Secrets de Streamlit Cloud).",
        }

    try:
        from google import genai
        from google.genai import types
    except ImportError:
        return {
            "ok": False,
            "reglas": [],
            "error": "No está instalado el paquete 'google-genai'. Corre: pip install google-genai",
        }

    prompt_sistema = _construir_prompt_sistema(cursos, asignaturas, profesores, info_jornada)

    try:
        client = _crear_cliente_genai(genai, key)
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=f"Restricción del usuario: {texto_usuario}",
            config=types.GenerateContentConfig(
                system_instruction=prompt_sistema,
                response_mime_type="application/json",
                temperature=0.1,
            ),
        )
        raw_text = (response.text or "").strip()
        data = json.loads(raw_text)

        if not data.get("ok"):
            return {
                "ok": False,
                "reglas": [],
                "error": data.get("error") or "No pude interpretar esa restricción.",
            }

        reglas_validas = []
        for r in data.get("reglas", []):
            tipo = r.get("tipo_regla")
            if tipo not in TIPOS_REGLAS_SOPORTADOS:
                continue
            reglas_validas.append(
                {
                    "tipo_regla": tipo,
                    "es_dura": bool(r.get("es_dura", True)),
                    "peso": int(r.get("peso", 15)),
                    "explicacion": r.get("explicacion", "").strip()
                    or f"Regla {tipo}",
                    "parametros": r.get("parametros", {}),
                }
            )

        if not reglas_validas:
            return {
                "ok": False,
                "reglas": [],
                "error": "La IA no devolvió una regla soportada por el motor matemático.",
            }

        return {"ok": True, "reglas": reglas_validas, "error": None}
    except Exception as e:
        return {
            "ok": False,
            "reglas": [],
            "error": f"Error al consultar Gemini: {e}",
        }

# SEG-Admin — Plataforma de Horarios y Reemplazos Escolares (Chile)

Plataforma en Python + Streamlit + **Google OR-Tools (CP-SAT)** + **Gemini** para administrar horarios escolares en Chile y gestionar reemplazos docentes.

## Funcionalidades principales
- **Malla Curricular Oficial MINEDUC (JEC):** planes de estudio vigentes de 1° Básico a 4° Medio HC listos para importar.
- **Jornada con bloques, recreos y almuerzo configurables:** los bloques dobles solo se agrupan cuando no hay recreo ni almuerzo entre medio, y la grilla/Excel muestra las pausas reales.
- **Base de datos docente (lectivas vs. no lectivas):** control de contrato, tope de horas en sala, horas asignadas, saldo disponible y horas no lectivas.
- **Traductor de restricciones con IA (Gemini → OR-Tools):** escribe reglas en español normal y la IA las convierte en restricciones matemáticas (duras o blandas) que el motor cumple sin topes.
- **Gestión de reemplazos:** muestra profesores libres ordenados por especialidad, presencia ese día en el colegio y carga diaria/no lectiva.

## Instalación y ejecución local

```powershell
pip install -r requirements.txt
streamlit run app.py
```

Para activar la traducción de reglas con IA en Streamlit Cloud, agrega `GEMINI_API_KEY = "tu_clave"` en **Settings → Secrets** (o ingrésala en el panel lateral de la app).

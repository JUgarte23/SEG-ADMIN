import sqlite3
from pathlib import Path
from typing import Dict, List, Optional, Tuple

DB_PATH = Path(__file__).resolve().parent.parent / "seg_admin.db"

DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"]
BLOQUES_POR_DIA_DEFAULT = 8
BLOQUES_MANANA_DEFAULT = 4  # Bloques 1 al 4 se consideran mañana

HORARIOS_BLOQUES = {
    1: "08:00 - 08:45",
    2: "08:45 - 09:30",
    3: "09:45 - 10:30",
    4: "10:30 - 11:15",
    5: "11:30 - 12:15",
    6: "12:15 - 13:00",
    7: "14:00 - 14:45",
    8: "14:45 - 15:30",
}


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS cursos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS asignaturas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL UNIQUE,
                prioridad_manana INTEGER NOT NULL DEFAULT 0,
                prefiere_bloque_doble INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS profesores (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL UNIQUE,
                especialidades TEXT NOT NULL DEFAULT '',
                max_horas_dia INTEGER NOT NULL DEFAULT 6
            );

            CREATE TABLE IF NOT EXISTS indisponibilidad_profesor (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profesor_id INTEGER NOT NULL,
                dia INTEGER NOT NULL,
                bloque INTEGER NOT NULL,
                UNIQUE(profesor_id, dia, bloque),
                FOREIGN KEY (profesor_id) REFERENCES profesores(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS carga_academica (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                curso_id INTEGER NOT NULL,
                asignatura_id INTEGER NOT NULL,
                profesor_id INTEGER NOT NULL,
                horas_semanales INTEGER NOT NULL,
                UNIQUE(curso_id, asignatura_id),
                FOREIGN KEY (curso_id) REFERENCES cursos(id) ON DELETE CASCADE,
                FOREIGN KEY (asignatura_id) REFERENCES asignaturas(id) ON DELETE CASCADE,
                FOREIGN KEY (profesor_id) REFERENCES profesores(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS horarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                curso_id INTEGER NOT NULL,
                asignatura_id INTEGER NOT NULL,
                profesor_id INTEGER NOT NULL,
                dia INTEGER NOT NULL,
                bloque INTEGER NOT NULL,
                FOREIGN KEY (curso_id) REFERENCES cursos(id) ON DELETE CASCADE,
                FOREIGN KEY (asignatura_id) REFERENCES asignaturas(id) ON DELETE CASCADE,
                FOREIGN KEY (profesor_id) REFERENCES profesores(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS reemplazos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha TEXT NOT NULL,
                dia INTEGER NOT NULL,
                bloque INTEGER NOT NULL,
                curso_id INTEGER NOT NULL,
                asignatura_id INTEGER NOT NULL,
                profesor_ausente_id INTEGER NOT NULL,
                profesor_reemplazo_id INTEGER NOT NULL,
                motivo TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (curso_id) REFERENCES cursos(id) ON DELETE CASCADE,
                FOREIGN KEY (asignatura_id) REFERENCES asignaturas(id) ON DELETE CASCADE,
                FOREIGN KEY (profesor_ausente_id) REFERENCES profesores(id) ON DELETE CASCADE,
                FOREIGN KEY (profesor_reemplazo_id) REFERENCES profesores(id) ON DELETE CASCADE
            );
            """
        )


def db_esta_vacia() -> bool:
    with get_connection() as conn:
        count = conn.execute("SELECT COUNT(*) FROM cursos").fetchone()[0]
        return count == 0


def limpiar_todo() -> None:
    with get_connection() as conn:
        conn.executescript(
            """
            DELETE FROM reemplazos;
            DELETE FROM horarios;
            DELETE FROM carga_academica;
            DELETE FROM indisponibilidad_profesor;
            DELETE FROM profesores;
            DELETE FROM asignaturas;
            DELETE FROM cursos;
            """
        )


def cargar_datos_ejemplo() -> None:
    """Carga un colegio de ejemplo (4 cursos, 9 profesores, 8 asignaturas) para probar de inmediato."""
    limpiar_todo()
    with get_connection() as conn:
        cursos = ["1° Medio A", "1° Medio B", "2° Medio A", "2° Medio B"]
        for c in cursos:
            conn.execute("INSERT INTO cursos (nombre) VALUES (?)", (c,))

        asignaturas = [
            ("Matemática", 1, 1),
            ("Lenguaje", 1, 1),
            ("Ciencias Naturales", 1, 1),
            ("Historia", 0, 1),
            ("Inglés", 1, 0),
            ("Educación Física", 0, 1),
            ("Artes Visuales", 0, 1),
            ("Tecnología", 0, 0),
        ]
        for nombre, prio, doble in asignaturas:
            conn.execute(
                "INSERT INTO asignaturas (nombre, prioridad_manana, prefiere_bloque_doble) VALUES (?, ?, ?)",
                (nombre, prio, doble),
            )

        profesores = [
            ("Camila Rojas", "Matemática", 6),
            ("Diego Morales", "Matemática, Tecnología", 6),
            ("Francisca Muñoz", "Lenguaje", 6),
            ("Sebastián Díaz", "Lenguaje, Historia", 6),
            ("Valentina Castro", "Ciencias Naturales", 6),
            ("Matías Soto", "Historia", 6),
            ("Javiera Herrera", "Inglés", 6),
            ("Cristóbal Vega", "Educación Física", 6),
            ("Antonia Silva", "Artes Visuales, Tecnología", 6),
        ]
        for nombre, esp, max_h in profesores:
            conn.execute(
                "INSERT INTO profesores (nombre, especialidades, max_horas_dia) VALUES (?, ?, ?)",
                (nombre, esp, max_h),
            )

        curso_ids = {r["nombre"]: r["id"] for r in conn.execute("SELECT id, nombre FROM cursos")}
        asig_ids = {r["nombre"]: r["id"] for r in conn.execute("SELECT id, nombre FROM asignaturas")}
        prof_ids = {r["nombre"]: r["id"] for r in conn.execute("SELECT id, nombre FROM profesores")}

        for b in [5, 6, 7, 8]:
            conn.execute(
                "INSERT INTO indisponibilidad_profesor (profesor_id, dia, bloque) VALUES (?, ?, ?)",
                (prof_ids["Camila Rojas"], 4, b),
            )
        for b in [1, 2]:
            conn.execute(
                "INSERT INTO indisponibilidad_profesor (profesor_id, dia, bloque) VALUES (?, ?, ?)",
                (prof_ids["Cristóbal Vega"], 0, b),
            )

        cargas = [
            ("1° Medio A", "Matemática", "Camila Rojas", 6),
            ("1° Medio A", "Lenguaje", "Francisca Muñoz", 6),
            ("1° Medio A", "Ciencias Naturales", "Valentina Castro", 4),
            ("1° Medio A", "Historia", "Matías Soto", 4),
            ("1° Medio A", "Inglés", "Javiera Herrera", 3),
            ("1° Medio A", "Educación Física", "Cristóbal Vega", 2),
            ("1° Medio A", "Artes Visuales", "Antonia Silva", 2),
            ("1° Medio A", "Tecnología", "Diego Morales", 2),
            ("1° Medio B", "Matemática", "Camila Rojas", 6),
            ("1° Medio B", "Lenguaje", "Francisca Muñoz", 6),
            ("1° Medio B", "Ciencias Naturales", "Valentina Castro", 4),
            ("1° Medio B", "Historia", "Matías Soto", 4),
            ("1° Medio B", "Inglés", "Javiera Herrera", 3),
            ("1° Medio B", "Educación Física", "Cristóbal Vega", 2),
            ("1° Medio B", "Artes Visuales", "Antonia Silva", 2),
            ("1° Medio B", "Tecnología", "Diego Morales", 2),
            ("2° Medio A", "Matemática", "Diego Morales", 6),
            ("2° Medio A", "Lenguaje", "Sebastián Díaz", 6),
            ("2° Medio A", "Ciencias Naturales", "Valentina Castro", 4),
            ("2° Medio A", "Historia", "Matías Soto", 4),
            ("2° Medio A", "Inglés", "Javiera Herrera", 3),
            ("2° Medio A", "Educación Física", "Cristóbal Vega", 2),
            ("2° Medio A", "Artes Visuales", "Antonia Silva", 2),
            ("2° Medio A", "Tecnología", "Antonia Silva", 2),
            ("2° Medio B", "Matemática", "Diego Morales", 6),
            ("2° Medio B", "Lenguaje", "Sebastián Díaz", 6),
            ("2° Medio B", "Ciencias Naturales", "Valentina Castro", 4),
            ("2° Medio B", "Historia", "Sebastián Díaz", 4),
            ("2° Medio B", "Inglés", "Javiera Herrera", 3),
            ("2° Medio B", "Educación Física", "Cristóbal Vega", 2),
            ("2° Medio B", "Artes Visuales", "Antonia Silva", 2),
            ("2° Medio B", "Tecnología", "Antonia Silva", 2),
        ]
        for c_nom, a_nom, p_nom, horas in cargas:
            conn.execute(
                """
                INSERT INTO carga_academica (curso_id, asignatura_id, profesor_id, horas_semanales)
                VALUES (?, ?, ?, ?)
                """,
                (curso_ids[c_nom], asig_ids[a_nom], prof_ids[p_nom], horas),
            )


def listar_cursos() -> List[Dict]:
    with get_connection() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM cursos ORDER BY nombre")]


def crear_curso(nombre: str) -> None:
    with get_connection() as conn:
        conn.execute("INSERT INTO cursos (nombre) VALUES (?)", (nombre.strip(),))


def eliminar_curso(curso_id: int) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM cursos WHERE id = ?", (curso_id,))


def listar_asignaturas() -> List[Dict]:
    with get_connection() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM asignaturas ORDER BY nombre")]


def crear_asignatura(nombre: str, prioridad_manana: bool, prefiere_bloque_doble: bool) -> None:
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO asignaturas (nombre, prioridad_manana, prefiere_bloque_doble) VALUES (?, ?, ?)",
            (nombre.strip(), int(prioridad_manana), int(prefiere_bloque_doble)),
        )


def eliminar_asignatura(asignatura_id: int) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM asignaturas WHERE id = ?", (asignatura_id,))


def listar_profesores() -> List[Dict]:
    with get_connection() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM profesores ORDER BY nombre")]


def crear_profesor(nombre: str, especialidades: str, max_horas_dia: int) -> None:
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO profesores (nombre, especialidades, max_horas_dia) VALUES (?, ?, ?)",
            (nombre.strip(), especialidades.strip(), max_horas_dia),
        )


def eliminar_profesor(profesor_id: int) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM profesores WHERE id = ?", (profesor_id,))


def obtener_indisponibilidades(profesor_id: Optional[int] = None) -> List[Tuple[int, int, int]]:
    with get_connection() as conn:
        if profesor_id is not None:
            rows = conn.execute(
                "SELECT profesor_id, dia, bloque FROM indisponibilidad_profesor WHERE profesor_id = ?",
                (profesor_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT profesor_id, dia, bloque FROM indisponibilidad_profesor"
            ).fetchall()
        return [(r["profesor_id"], r["dia"], r["bloque"]) for r in rows]


def guardar_indisponibilidades_profesor(profesor_id: int, bloques_bloqueados: List[Tuple[int, int]]) -> None:
    with get_connection() as conn:
        conn.execute(
            "DELETE FROM indisponibilidad_profesor WHERE profesor_id = ?", (profesor_id,)
        )
        for dia, bloque in bloques_bloqueados:
            conn.execute(
                "INSERT INTO indisponibilidad_profesor (profesor_id, dia, bloque) VALUES (?, ?, ?)",
                (profesor_id, dia, bloque),
            )


def listar_carga_academica() -> List[Dict]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                ca.id,
                ca.curso_id,
                c.nombre AS curso_nombre,
                ca.asignatura_id,
                a.nombre AS asignatura_nombre,
                a.prioridad_manana,
                a.prefiere_bloque_doble,
                ca.profesor_id,
                p.nombre AS profesor_nombre,
                p.max_horas_dia,
                ca.horas_semanales
            FROM carga_academica ca
            JOIN cursos c ON c.id = ca.curso_id
            JOIN asignaturas a ON a.id = ca.asignatura_id
            JOIN profesores p ON p.id = ca.profesor_id
            ORDER BY c.nombre, a.nombre
            """
        ).fetchall()
        return [dict(r) for r in rows]


def guardar_carga_academica(curso_id: int, asignatura_id: int, profesor_id: int, horas_semanales: int) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO carga_academica (curso_id, asignatura_id, profesor_id, horas_semanales)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(curso_id, asignatura_id)
            DO UPDATE SET profesor_id = excluded.profesor_id, horas_semanales = excluded.horas_semanales
            """,
            (curso_id, asignatura_id, profesor_id, horas_semanales),
        )


def eliminar_carga_academica(carga_id: int) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM carga_academica WHERE id = ?", (carga_id,))


def guardar_horario(entradas: List[Dict]) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM horarios")
        for e in entradas:
            conn.execute(
                """
                INSERT INTO horarios (curso_id, asignatura_id, profesor_id, dia, bloque)
                VALUES (?, ?, ?, ?, ?)
                """,
                (e["curso_id"], e["asignatura_id"], e["profesor_id"], e["dia"], e["bloque"]),
            )


def obtener_horario() -> List[Dict]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                h.id,
                h.curso_id,
                c.nombre AS curso_nombre,
                h.asignatura_id,
                a.nombre AS asignatura_nombre,
                a.prioridad_manana,
                h.profesor_id,
                p.nombre AS profesor_nombre,
                h.dia,
                h.bloque
            FROM horarios h
            JOIN cursos c ON c.id = h.curso_id
            JOIN asignaturas a ON a.id = h.asignatura_id
            JOIN profesores p ON p.id = h.profesor_id
            ORDER BY h.dia, h.bloque, c.nombre
            """
        ).fetchall()
        return [dict(r) for r in rows]


def registrar_reemplazo(
    fecha: str,
    dia: int,
    bloque: int,
    curso_id: int,
    asignatura_id: int,
    profesor_ausente_id: int,
    profesor_reemplazo_id: int,
    motivo: str = "",
) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO reemplazos (
                fecha, dia, bloque, curso_id, asignatura_id,
                profesor_ausente_id, profesor_reemplazo_id, motivo
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                fecha,
                dia,
                bloque,
                curso_id,
                asignatura_id,
                profesor_ausente_id,
                profesor_reemplazo_id,
                motivo.strip(),
            ),
        )


def listar_reemplazos() -> List[Dict]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                r.id,
                r.fecha,
                r.dia,
                r.bloque,
                c.nombre AS curso_nombre,
                a.nombre AS asignatura_nombre,
                pa.nombre AS profesor_ausente,
                pr.nombre AS profesor_reemplazo,
                r.motivo,
                r.created_at
            FROM reemplazos r
            JOIN cursos c ON c.id = r.curso_id
            JOIN asignaturas a ON a.id = r.asignatura_id
            JOIN profesores pa ON pa.id = r.profesor_ausente_id
            JOIN profesores pr ON pr.id = r.profesor_reemplazo_id
            ORDER BY r.created_at DESC
            """
        ).fetchall()
        return [dict(r) for r in rows]

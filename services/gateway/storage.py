import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from models import Material, Program, ProgramImport, Project, RelatedProject, Statistics, Version


class RevisionConflict(Exception):
    pass


class Database:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS programs (
                    owner TEXT NOT NULL,
                    id TEXT NOT NULL,
                    sample INTEGER NOT NULL,
                    body TEXT NOT NULL,
                    PRIMARY KEY (owner, id)
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_sample_per_owner
                    ON programs (owner) WHERE sample = 1;
                CREATE TABLE IF NOT EXISTS materials (
                    owner TEXT NOT NULL,
                    id TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    updated_at TEXT NOT NULL,
                    body TEXT NOT NULL,
                    PRIMARY KEY (owner, id)
                );
                CREATE INDEX IF NOT EXISTS materials_by_owner_updated
                    ON materials (owner, updated_at DESC);
                CREATE TABLE IF NOT EXISTS material_batch_items (
                    owner TEXT NOT NULL,
                    batch_id TEXT NOT NULL,
                    material_id TEXT NOT NULL,
                    position INTEGER NOT NULL,
                    PRIMARY KEY (owner, batch_id, position),
                    UNIQUE (owner, material_id),
                    FOREIGN KEY (owner, material_id) REFERENCES materials (owner, id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS versions (
                    owner TEXT NOT NULL,
                    material_id TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    body TEXT NOT NULL,
                    PRIMARY KEY (owner, material_id, revision)
                );
                CREATE TABLE IF NOT EXISTS usage (
                    owner TEXT NOT NULL,
                    day TEXT NOT NULL,
                    count INTEGER NOT NULL,
                    PRIMARY KEY (owner, day)
                );
                CREATE INDEX IF NOT EXISTS usage_by_day ON usage (day);
                CREATE TABLE IF NOT EXISTS statistics (
                    owner TEXT PRIMARY KEY,
                    exports INTEGER NOT NULL
                );
                """
            )

    def get_programs(self, owner: str) -> list[Program]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT body FROM programs WHERE owner = ? ORDER BY rowid DESC", (owner,)
            ).fetchall()
        return [Program.model_validate_json(row["body"]) for row in rows]

    def get_program(self, owner: str, program_id: str) -> Program | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT body FROM programs WHERE owner = ? AND id = ?", (owner, program_id)
            ).fetchone()
        return Program.model_validate_json(row["body"]) if row else None

    def get_sample(self, owner: str) -> Program | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT body FROM programs WHERE owner = ? AND sample = 1", (owner,)
            ).fetchone()
        return Program.model_validate_json(row["body"]) if row else None

    def add_program(self, owner: str, imported: ProgramImport, *, sample: bool = False) -> Program:
        program = Program(id=uuid4().hex, **imported.model_dump())
        with self.connect() as connection:
            insert = connection.execute(
                """
                INSERT INTO programs (owner, id, sample, body) VALUES (?, ?, ?, ?)
                ON CONFLICT (owner) WHERE sample = 1 DO NOTHING
                """,
                (owner, program.id, sample, program.model_dump_json()),
            )
            if insert.rowcount:
                return program
            row = connection.execute(
                "SELECT body FROM programs WHERE owner = ? AND sample = 1", (owner,)
            ).fetchone()
            return Program.model_validate_json(row["body"])

    def get_materials(self, owner: str) -> list[Project]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT body FROM materials WHERE owner = ? ORDER BY updated_at DESC", (owner,)
            ).fetchall()
        return [Project.model_validate_json(row["body"]) for row in rows]

    def get_material(self, owner: str, material_id: str) -> Project | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT body FROM materials WHERE owner = ? AND id = ?", (owner, material_id)
            ).fetchone()
        return Project.model_validate_json(row["body"]) if row else None

    def add_material(self, owner: str, project: Project):
        with self.connect() as connection:
            self.insert_material(connection, owner, project)

    def add_material_batch(self, owner: str, batch_id: str, projects: list[Project]):
        with self.connect() as connection:
            for project in projects:
                self.insert_material(connection, owner, project)
            connection.executemany(
                "INSERT INTO material_batch_items (owner, batch_id, material_id, position) VALUES (?, ?, ?, ?)",
                ((owner, batch_id, project.id, position) for position, project in enumerate(projects)),
            )

    def insert_material(self, connection: sqlite3.Connection, owner: str, project: Project):
        connection.execute(
            "INSERT INTO materials (owner, id, revision, updated_at, body) VALUES (?, ?, ?, ?, ?)",
            (owner, project.id, project.revision, project.updated_at, project.model_dump_json()),
        )
        self.insert_version(connection, owner, project)

    def get_related_materials(self, owner: str, batch_id: str) -> list[RelatedProject]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT m.body FROM material_batch_items b
                JOIN materials m ON m.owner = b.owner AND m.id = b.material_id
                WHERE b.owner = ? AND b.batch_id = ?
                ORDER BY b.position
                """,
                (owner, batch_id),
            ).fetchall()
        projects = (Project.model_validate_json(row["body"]) for row in rows)
        return [
            RelatedProject(id=project.id, kind=project.settings.kind, title=project.material.title)
            for project in projects
        ]

    def update_material(self, owner: str, project: Project, material: Material) -> Project:
        updated = project.model_copy(
            update={
                "revision": project.revision + 1,
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "material": material,
            }
        )
        with self.connect() as connection:
            row = connection.execute(
                """
                UPDATE materials SET revision = ?, updated_at = ?, body = ?
                WHERE owner = ? AND id = ? AND revision = ?
                """,
                (
                    updated.revision,
                    updated.updated_at,
                    updated.model_dump_json(),
                    owner,
                    project.id,
                    project.revision,
                ),
            )
            if not row.rowcount:
                raise RevisionConflict
            self.insert_version(connection, owner, updated)
        return updated

    @staticmethod
    def insert_version(connection: sqlite3.Connection, owner: str, project: Project):
        version = Version(
            revision=project.revision, updated_at=project.updated_at, material=project.material
        )
        connection.execute(
            "INSERT INTO versions (owner, material_id, revision, body) VALUES (?, ?, ?, ?)",
            (owner, project.id, version.revision, version.model_dump_json()),
        )

    def get_versions(self, owner: str, material_id: str) -> list[Version]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT body FROM versions WHERE owner = ? AND material_id = ? ORDER BY revision DESC",
                (owner, material_id),
            ).fetchall()
        return [Version.model_validate_json(row["body"]) for row in rows]

    def get_version(self, owner: str, material_id: str, revision: int) -> Version | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT body FROM versions WHERE owner = ? AND material_id = ? AND revision = ?",
                (owner, material_id, revision),
            ).fetchone()
        return Version.model_validate_json(row["body"]) if row else None

    @staticmethod
    def count_usage(connection: sqlite3.Connection, key: str, day: str) -> int:
        row = connection.execute(
            "SELECT count FROM usage WHERE owner = ? AND day = ?", (key, day)
        ).fetchone()
        return row["count"] if row else 0

    def get_usage(self, owner: str, day: str) -> int:
        with self.connect() as connection:
            return self.count_usage(connection, owner, day)

    def reserve_usage(self, owner: str, peer: str, day: str, limit: int, peer_limit: int) -> bool:
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if self.count_usage(connection, owner, day) >= limit:
                return False
            if self.count_usage(connection, peer, day) >= peer_limit:
                return False
            connection.executemany(
                """
                INSERT INTO usage (owner, day, count) VALUES (?, ?, 1)
                ON CONFLICT (owner, day) DO UPDATE SET count = count + 1
                """,
                ((owner, day), (peer, day)),
            )
        return True

    def release_usage(self, owner: str, peer: str, day: str):
        with self.connect() as connection:
            connection.executemany(
                "UPDATE usage SET count = count - 1 WHERE owner = ? AND day = ? AND count > 0",
                ((owner, day), (peer, day)),
            )

    def record_export(self, owner: str):
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO statistics (owner, exports) VALUES (?, 1)
                ON CONFLICT (owner) DO UPDATE SET exports = exports + 1
                """,
                (owner,),
            )

    def get_statistics(self, owner: str) -> Statistics:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM programs WHERE owner = :owner) AS programs,
                    (SELECT COUNT(*) FROM materials WHERE owner = :owner) AS materials,
                    (SELECT COUNT(*) FROM versions WHERE owner = :owner) AS versions,
                    COALESCE((SELECT exports FROM statistics WHERE owner = :owner), 0) AS exports
                """,
                {"owner": owner},
            ).fetchone()
        return Statistics(**dict(rows))

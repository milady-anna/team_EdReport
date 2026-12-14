import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from models import (
    Material, MaterialFeedback, MaterialFeedbackRequest, Program, ProgramImport, Project, RelatedProject,
    Statistics, SubtopicDiscovery, TheoryApproval, TheoryBlock, Topic, Version,
)


SUBTOPIC_DISCOVERY_VERSION = 3
APPROVED_RULES_PER_TOPIC = 8
APPROVED_RULES_PER_REQUEST = 24
APPROVED_CONTEXT_CHARS = 6000
CORPUS_INSTRUCTION = "Подготовь для урока русского языка проверенный раздел теории по указанной теме. Верни раздел в JSON."


def approved_scope(topic: Topic) -> str:
    return json.dumps(sorted(subtopic.id for subtopic in topic.subtopics), separators=(",", ":"))


def approved_subtopic_key(topic: Topic) -> str:
    # Keep one key per approved section in the existing bank, including flat lessons.
    return json.dumps([topic.id, topic.subtopics[0].id], separators=(",", ":"))


def approval_sections(project: Project) -> list[tuple[str, Topic, TheoryBlock]]:
    sections = project.material.theory
    if len(sections) == len(project.topics):
        return [(topic.id, topic, section) for topic, section in zip(project.topics, sections, strict=True)]

    scopes = []
    for topic in project.topics:
        if len(topic.subtopics) < 2:
            scopes.append((topic.id, topic))
            continue
        for subtopic in topic.subtopics:
            scoped = topic.model_copy(update={"subtopics": [subtopic]})
            scopes.append((approved_subtopic_key(scoped), scoped))
    if len(sections) != len(scopes):
        raise ValueError("Для банка нужен раздел теории по каждой выбранной теме или подтеме.")
    return [(key, topic, section) for (key, topic), section in zip(scopes, sections, strict=True)]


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
                CREATE TABLE IF NOT EXISTS program_subtopics (
                    owner TEXT NOT NULL,
                    program_id TEXT NOT NULL,
                    topic_id TEXT NOT NULL,
                    body TEXT,
                    claim_id TEXT,
                    claim_until REAL,
                    PRIMARY KEY (owner, program_id, topic_id),
                    FOREIGN KEY (owner, program_id) REFERENCES programs (owner, id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS program_subtopic_discoveries (
                    owner TEXT NOT NULL,
                    program_id TEXT NOT NULL,
                    topic_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    body TEXT,
                    claim_id TEXT,
                    claim_until REAL,
                    PRIMARY KEY (owner, program_id, topic_id, version),
                    FOREIGN KEY (owner, program_id) REFERENCES programs (owner, id) ON DELETE CASCADE
                );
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
                CREATE TABLE IF NOT EXISTS material_feedback (
                    owner TEXT NOT NULL,
                    material_id TEXT NOT NULL,
                    revision INTEGER NOT NULL CHECK (revision >= 1),
                    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
                    comment TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (owner, material_id, revision),
                    FOREIGN KEY (owner, material_id) REFERENCES materials (owner, id) ON DELETE CASCADE,
                    FOREIGN KEY (owner, material_id, revision) REFERENCES versions (owner, material_id, revision) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS approved_theory (
                    owner TEXT NOT NULL,
                    material_id TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    program_id TEXT NOT NULL,
                    grade INTEGER NOT NULL,
                    topic_id TEXT NOT NULL,
                    subtopic_ids TEXT NOT NULL,
                    approved_at TEXT NOT NULL,
                    context TEXT NOT NULL,
                    body TEXT NOT NULL,
                    PRIMARY KEY (owner, material_id, topic_id),
                    FOREIGN KEY (owner, material_id) REFERENCES materials (owner, id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS approved_theory_by_scope
                    ON approved_theory (owner, program_id, grade, topic_id, subtopic_ids, approved_at DESC);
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

    def get_subtopics(self, owner: str, program_id: str, topic_id: str) -> SubtopicDiscovery | None:
        with self.connect() as connection:
            row = connection.execute(
                """
                SELECT body FROM program_subtopic_discoveries
                WHERE owner = ? AND program_id = ? AND topic_id = ? AND version = ? AND body IS NOT NULL
                """,
                (owner, program_id, topic_id, SUBTOPIC_DISCOVERY_VERSION),
            ).fetchone()
        return SubtopicDiscovery.model_validate_json(row["body"]) if row else None

    def get_subtopic_history(self, owner: str, program_id: str, topic_id: str) -> list[SubtopicDiscovery]:
        # Older discoveries can still be selected in existing projects and drafts.
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT body, version FROM program_subtopic_discoveries
                WHERE owner = ? AND program_id = ? AND topic_id = ? AND body IS NOT NULL
                UNION ALL
                SELECT body, 1 AS version FROM program_subtopics
                WHERE owner = ? AND program_id = ? AND topic_id = ? AND body IS NOT NULL
                ORDER BY version
                """,
                (owner, program_id, topic_id, owner, program_id, topic_id),
            ).fetchall()
        return [SubtopicDiscovery.model_validate_json(row["body"]) for row in rows]

    def claim_subtopics(
        self, owner: str, program_id: str, topic_id: str, claim_id: str, now: float, claim_until: float
    ) -> bool:
        with self.connect() as connection:
            row = connection.execute(
                """
                INSERT INTO program_subtopic_discoveries (owner, program_id, topic_id, version, claim_id, claim_until)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (owner, program_id, topic_id, version) DO UPDATE SET
                    claim_id = excluded.claim_id, claim_until = excluded.claim_until
                WHERE program_subtopic_discoveries.body IS NULL AND program_subtopic_discoveries.claim_until <= ?
                """,
                (owner, program_id, topic_id, SUBTOPIC_DISCOVERY_VERSION, claim_id, claim_until, now),
            )
        return bool(row.rowcount)

    def save_subtopics(
        self, owner: str, program_id: str, topic_id: str, claim_id: str, result: SubtopicDiscovery
    ) -> bool:
        with self.connect() as connection:
            row = connection.execute(
                """
                UPDATE program_subtopic_discoveries SET body = ?, claim_id = NULL, claim_until = NULL
                WHERE owner = ? AND program_id = ? AND topic_id = ? AND version = ? AND claim_id = ?
                """,
                (result.model_dump_json(), owner, program_id, topic_id, SUBTOPIC_DISCOVERY_VERSION, claim_id),
            )
        return bool(row.rowcount)

    def release_subtopic_claim(self, owner: str, program_id: str, topic_id: str, claim_id: str):
        with self.connect() as connection:
            connection.execute(
                """
                DELETE FROM program_subtopic_discoveries
                WHERE owner = ? AND program_id = ? AND topic_id = ? AND version = ? AND claim_id = ?
                """,
                (owner, program_id, topic_id, SUBTOPIC_DISCOVERY_VERSION, claim_id),
            )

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
            revision=project.revision, updated_at=project.updated_at, material=project.material,
            mode=project.mode, model=project.model,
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

    def get_material_feedback(self, owner: str, material_id: str, revision: int) -> MaterialFeedback | None:
        with self.connect() as connection:
            row = connection.execute(
                """
                SELECT revision, rating, comment, updated_at FROM material_feedback
                WHERE owner = ? AND material_id = ? AND revision = ?
                """,
                (owner, material_id, revision),
            ).fetchone()
        return MaterialFeedback.model_validate(dict(row)) if row else None

    def save_material_feedback(
        self, owner: str, project: Project, feedback: MaterialFeedbackRequest,
    ) -> MaterialFeedback:
        now = datetime.now(timezone.utc).isoformat()
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT revision FROM materials WHERE owner = ? AND id = ?", (owner, project.id),
            ).fetchone()
            if not current or current["revision"] != feedback.revision or project.revision != feedback.revision:
                raise RevisionConflict
            row = connection.execute(
                """
                INSERT INTO material_feedback (owner, material_id, revision, rating, comment, mode, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (owner, material_id, revision) DO UPDATE SET
                    updated_at = CASE WHEN rating != excluded.rating OR comment != excluded.comment
                        THEN excluded.updated_at ELSE updated_at END,
                    rating = excluded.rating, comment = excluded.comment
                RETURNING revision, rating, comment, updated_at
                """,
                (owner, project.id, feedback.revision, feedback.rating, feedback.comment, project.mode, now, now),
            ).fetchone()
        return MaterialFeedback.model_validate(dict(row))

    def get_theory_approval(self, owner: str, material_id: str) -> TheoryApproval | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT MAX(revision) AS revision, COUNT(*) AS sections FROM approved_theory WHERE owner = ? AND material_id = ?",
                (owner, material_id),
            ).fetchone()
        return TheoryApproval(revision=row["revision"], sections=row["sections"]) if row["sections"] else None

    def approve_theory(self, owner: str, project: Project) -> TheoryApproval:
        approved_at = datetime.now(timezone.utc).isoformat()
        rows = [
            (
                owner, project.id, project.revision, project.program_id, topic.grade, key, approved_scope(topic), approved_at,
                json.dumps(
                    {"grade": topic.grade, "topic": topic.title, "subtopics": [item.title for item in topic.subtopics]},
                    ensure_ascii=False,
                ),
                section.model_dump_json(),
            )
            for key, topic, section in approval_sections(project)
        ]
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT revision FROM materials WHERE owner = ? AND id = ?", (owner, project.id)
            ).fetchone()
            if not current or current["revision"] != project.revision:
                raise RevisionConflict
            connection.execute(
                "DELETE FROM approved_theory WHERE owner = ? AND material_id = ? AND revision != ?",
                (owner, project.id, project.revision),
            )
            connection.executemany(
                """
                INSERT INTO approved_theory (owner, material_id, revision, program_id, grade, topic_id, subtopic_ids, approved_at, context, body)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (owner, material_id, topic_id) DO UPDATE SET
                    revision = excluded.revision, approved_at = excluded.approved_at,
                    context = excluded.context, body = excluded.body
                WHERE approved_theory.revision != excluded.revision
                """,
                rows,
            )
        return TheoryApproval(revision=project.revision, sections=len(rows))

    def withdraw_theory(self, owner: str, material_id: str, revision: int):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            newer = connection.execute(
                "SELECT 1 FROM approved_theory WHERE owner = ? AND material_id = ? AND revision != ? LIMIT 1",
                (owner, material_id, revision),
            ).fetchone()
            if newer:
                raise RevisionConflict
            connection.execute(
                "DELETE FROM approved_theory WHERE owner = ? AND material_id = ? AND revision = ?",
                (owner, material_id, revision),
            )

    def approved_rules(self, owner: str, program_id: str, topics: list[Topic]) -> dict[str, list[dict[str, str]]]:
        result: dict[str, list[dict[str, str]]] = {}
        rule_budget, char_budget = APPROVED_RULES_PER_REQUEST, APPROVED_CONTEXT_CHARS
        with self.connect() as connection:
            for topic in topics:
                if not rule_budget or not char_budget:
                    break
                subtopic_key = approved_subtopic_key(topic) if len(topic.subtopics) == 1 else topic.id
                rows = connection.execute(
                    """
                    SELECT body FROM approved_theory
                    WHERE owner = ? AND program_id = ? AND grade = ? AND topic_id IN (?, ?) AND subtopic_ids = ?
                    ORDER BY approved_at DESC, material_id LIMIT ?
                    """,
                    (owner, program_id, topic.grade, topic.id, subtopic_key, approved_scope(topic), APPROVED_RULES_PER_TOPIC),
                )
                rules = []
                seen = set()
                for row in rows:
                    for rule in TheoryBlock.model_validate_json(row["body"]).rules:
                        key = (" ".join(rule.text.casefold().split()), " ".join(rule.example.casefold().split()))
                        size = len(rule.text) + len(rule.example) + len(rule.explanation)
                        if rule.example and key not in seen and size <= char_budget:
                            rules.append(rule.model_dump())
                            seen.add(key)
                            rule_budget -= 1
                            char_budget -= size
                        if not rule_budget or len(rules) == APPROVED_RULES_PER_TOPIC:
                            break
                    if not rule_budget or len(rules) == APPROVED_RULES_PER_TOPIC:
                        break
                if rules:
                    result[topic.id] = rules
        return result

    def approved_corpus(self, owner: str) -> Iterator[str] | None:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT context, body FROM approved_theory WHERE owner = ? ORDER BY approved_at, material_id, topic_id",
                (owner,),
            ).fetchall()
        if not rows:
            return None
        return (
            json.dumps(
                {"instruction": CORPUS_INSTRUCTION, "input": row["context"], "output": row["body"]},
                ensure_ascii=False, separators=(",", ":"),
            ) + "\n"
            for row in rows
        )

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

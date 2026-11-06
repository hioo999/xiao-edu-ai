from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import uuid

from .exporter import LessonBlock


def _now() -> str:
    """Return an ISO-8601 UTC timestamp used by course version snapshots."""
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class CourseRecord:
    course_id: str
    organization_id: str
    author_user_id: str
    title: str
    summary: str
    blocks: tuple[LessonBlock, ...] = field(default_factory=tuple)
    teacher_script: str = ""
    prompt_examples: tuple[str, ...] = field(default_factory=tuple)
    student_flow: tuple[str, ...] = field(default_factory=tuple)
    published: bool = False
    review_status: str = "draft"
    review_note: str = ""
    lessons: tuple[dict[str, object], ...] = field(default_factory=tuple)
    archived: bool = False
    archived_at: str = ""


@dataclass(frozen=True)
class CourseVersion:
    """Immutable snapshot of everything a student can see in a course."""

    version_id: str
    course_id: str
    organization_id: str
    version_number: int
    content_hash: str
    title: str
    summary: str
    blocks: tuple[LessonBlock, ...] = field(default_factory=tuple)
    lessons: tuple[dict[str, object], ...] = field(default_factory=tuple)
    teacher_script: str = ""
    prompt_examples: tuple[str, ...] = field(default_factory=tuple)
    student_flow: tuple[str, ...] = field(default_factory=tuple)
    created_at: str = ""
    created_by: str = ""


def course_content_hash(course: CourseRecord) -> str:
    """Return a sha256 over every student-visible field of ``course``.

    The hash decides whether a publication needs a new version. Only content a
    student can observe participates, so re-saving review metadata or the
    ``published`` flag never creates a version.
    """
    payload = {
        "title": course.title,
        "summary": course.summary,
        "blocks": [
            {"kind": block.kind, "content": block.content, "authored_by": block.authored_by}
            for block in course.blocks
        ],
        "lessons": [dict(lesson) for lesson in course.lessons],
        "teacher_script": course.teacher_script,
        "prompt_examples": list(course.prompt_examples),
        "student_flow": list(course.student_flow),
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def record_from_version(version: CourseVersion, live: CourseRecord) -> CourseRecord:
    """Build the student-facing course from ``version`` plus live metadata.

    Teaching metadata (author, review state, archive flag) always follows the
    live course: a learner reading an old version must still be blocked when the
    teacher archived the course.
    """
    return replace(
        live,
        title=version.title,
        summary=version.summary,
        blocks=version.blocks,
        lessons=version.lessons,
        teacher_script=version.teacher_script,
        prompt_examples=version.prompt_examples,
        student_flow=version.student_flow,
    )


class CourseCatalog:
    def __init__(self, storage_path: str | Path | None = None) -> None:
        self._courses: dict[str, CourseRecord] = {}
        self._versions: dict[str, CourseVersion] = {}
        self._storage_path = Path(storage_path) if storage_path else None
        if self._storage_path:
            self._storage_path.parent.mkdir(parents=True, exist_ok=True)
            self._initialize_storage()
            self._load_storage()

    def _connect(self) -> sqlite3.Connection:
        if not self._storage_path:
            raise RuntimeError("course persistence is not configured")
        connection = sqlite3.connect(self._storage_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize_storage(self) -> None:
        with self._connect() as connection:
            connection.execute("create table if not exists courses (course_id text primary key, organization_id text not null, author_user_id text not null, title text not null, summary text not null, blocks text not null, teacher_script text not null, prompt_examples text not null, student_flow text not null, published integer not null, review_status text not null default 'draft', review_note text not null default '')")
            columns = {row[1] for row in connection.execute("pragma table_info(courses)")}
            if "review_status" not in columns: connection.execute("alter table courses add column review_status text not null default 'draft'")
            if "review_note" not in columns: connection.execute("alter table courses add column review_note text not null default ''")
            if "lessons" not in columns: connection.execute("alter table courses add column lessons text not null default '[]'")
            if "archived" not in columns: connection.execute("alter table courses add column archived integer not null default 0")
            if "archived_at" not in columns: connection.execute("alter table courses add column archived_at text not null default ''")
            connection.execute("create table if not exists course_classrooms (course_id text not null, class_id text not null, organization_id text not null, primary key (course_id, class_id))")
            classroom_columns = {row[1] for row in connection.execute("pragma table_info(course_classrooms)")}
            if "version_id" not in classroom_columns: connection.execute("alter table course_classrooms add column version_id text not null default ''")
            connection.execute("""create table if not exists course_versions (
                version_id text primary key,
                course_id text not null,
                organization_id text not null,
                version_number integer not null,
                content_hash text not null,
                title text not null,
                summary text not null,
                blocks text not null,
                lessons text not null,
                teacher_script text not null,
                prompt_examples text not null,
                student_flow text not null,
                created_at text not null,
                created_by text not null
            )""")

    def _load_storage(self) -> None:
        with self._connect() as connection:
            rows = connection.execute("select * from courses").fetchall()
        for row in rows:
            blocks = tuple(LessonBlock(**block) for block in json.loads(row["blocks"]))
            stored_lessons = tuple(json.loads(row["lessons"]))
            if not stored_lessons:
                stored_lessons = tuple({"lessonId": f"{row['course_id']}-lesson-{index + 1}", "title": title, "content": blocks[index].content if index < len(blocks) else title, "sortOrder": index, "required": True} for index, title in enumerate(json.loads(row["student_flow"]) or [block.content for block in blocks]))
            self._courses[row["course_id"]] = CourseRecord(row["course_id"], row["organization_id"], row["author_user_id"], row["title"], row["summary"], blocks, row["teacher_script"], tuple(json.loads(row["prompt_examples"])), tuple(json.loads(row["student_flow"])), bool(row["published"]), row["review_status"], row["review_note"], stored_lessons, bool(row["archived"]), row["archived_at"])

    def _persist(self, course: CourseRecord) -> None:
        if not self._storage_path:
            return
        with self._connect() as connection:
            connection.execute("insert into courses (course_id, organization_id, author_user_id, title, summary, blocks, teacher_script, prompt_examples, student_flow, published, review_status, review_note, lessons, archived, archived_at) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) on conflict(course_id) do update set title=excluded.title, summary=excluded.summary, blocks=excluded.blocks, teacher_script=excluded.teacher_script, prompt_examples=excluded.prompt_examples, student_flow=excluded.student_flow, published=excluded.published, review_status=excluded.review_status, review_note=excluded.review_note, lessons=excluded.lessons, archived=excluded.archived, archived_at=excluded.archived_at", (course.course_id, course.organization_id, course.author_user_id, course.title, course.summary, json.dumps([block.__dict__ for block in course.blocks], ensure_ascii=False), course.teacher_script, json.dumps(course.prompt_examples, ensure_ascii=False), json.dumps(course.student_flow, ensure_ascii=False), int(course.published), course.review_status, course.review_note, json.dumps(course.lessons, ensure_ascii=False), int(course.archived), course.archived_at))

    def save(self, course: CourseRecord) -> CourseRecord:
        existing = self._courses.get(course.course_id)
        if existing is not None and existing.organization_id != course.organization_id:
            raise PermissionError("course belongs to another organization")
        self._courses[course.course_id] = course
        self._persist(course)
        return course

    def get(self, course_id: str, organization_id: str) -> CourseRecord:
        course = self._courses.get(course_id)
        if course is None:
            raise KeyError(course_id)
        if course.organization_id != organization_id:
            raise PermissionError("course belongs to another organization")
        return course

    def list_for_organization(self, organization_id: str) -> list[CourseRecord]:
        return [course for course in self._courses.values() if course.organization_id == organization_id]

    @property
    def storage_path(self) -> Path | None:
        return self._storage_path

    def refresh_from_storage(self) -> None:
        if self._storage_path:
            self._courses.clear()
            self._load_storage()

    # --- version primitives ------------------------------------------------
    # These four methods are the only storage-specific pieces of the version
    # feature. ``PostgresCourseCatalog`` overrides exactly them.

    def _write_version(self, version: CourseVersion) -> None:
        self._versions[version.version_id] = version
        if not self._storage_path:
            return
        with self._connect() as connection:
            connection.execute("insert or replace into course_versions (version_id, course_id, organization_id, version_number, content_hash, title, summary, blocks, lessons, teacher_script, prompt_examples, student_flow, created_at, created_by) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", self._version_values(version))

    @staticmethod
    def _version_values(version: CourseVersion) -> tuple[object, ...]:
        return (version.version_id, version.course_id, version.organization_id, version.version_number, version.content_hash, version.title, version.summary, json.dumps([block.__dict__ for block in version.blocks], ensure_ascii=False), json.dumps([dict(lesson) for lesson in version.lessons], ensure_ascii=False), version.teacher_script, json.dumps(list(version.prompt_examples), ensure_ascii=False), json.dumps(list(version.student_flow), ensure_ascii=False), version.created_at, version.created_by)

    @staticmethod
    def _version_from_values(values: tuple[object, ...]) -> CourseVersion:
        return CourseVersion(
            version_id=str(values[0]),
            course_id=str(values[1]),
            organization_id=str(values[2]),
            version_number=int(values[3]),  # type: ignore[arg-type]
            content_hash=str(values[4]),
            title=str(values[5]),
            summary=str(values[6]),
            blocks=tuple(LessonBlock(**block) for block in json.loads(str(values[7]))),
            lessons=tuple(json.loads(str(values[8]))),
            teacher_script=str(values[9]),
            prompt_examples=tuple(json.loads(str(values[10]))),
            student_flow=tuple(json.loads(str(values[11]))),
            created_at=str(values[12]),
            created_by=str(values[13]),
        )

    _VERSION_COLUMNS = "version_id, course_id, organization_id, version_number, content_hash, title, summary, blocks, lessons, teacher_script, prompt_examples, student_flow, created_at, created_by"

    def _read_versions(self, course_id: str, organization_id: str) -> list[CourseVersion]:
        if not self._storage_path:
            return sorted((version for version in self._versions.values() if version.course_id == course_id and version.organization_id == organization_id), key=lambda item: item.version_number, reverse=True)
        with self._connect() as connection:
            rows = connection.execute(f"select {self._VERSION_COLUMNS} from course_versions where course_id = ? and organization_id = ? order by version_number desc", (course_id, organization_id)).fetchall()
        return [self._version_from_values(tuple(row)) for row in rows]

    def _read_version(self, version_id: str, course_id: str, organization_id: str) -> CourseVersion | None:
        if not self._storage_path:
            cached = self._versions.get(version_id)
            if cached is None or cached.course_id != course_id or cached.organization_id != organization_id:
                return None
            return cached
        with self._connect() as connection:
            row = connection.execute(f"select {self._VERSION_COLUMNS} from course_versions where version_id = ? and course_id = ? and organization_id = ?", (version_id, course_id, organization_id)).fetchone()
        return self._version_from_values(tuple(row)) if row is not None else None

    def _read_bindings(self, class_id: str, organization_id: str) -> list[tuple[str, str]]:
        if not self._storage_path:
            return []
        with self._connect() as connection:
            rows = connection.execute("select course_id, version_id from course_classrooms where class_id = ? and organization_id = ?", (class_id, organization_id)).fetchall()
        return [(str(row[0]), str(row[1] or "")) for row in rows]

    def _write_binding(self, course_id: str, class_id: str, organization_id: str, version_id: str) -> None:
        if not self._storage_path:
            return
        with self._connect() as connection:
            connection.execute("insert into course_classrooms (course_id, class_id, organization_id, version_id) values (?, ?, ?, ?) on conflict(course_id, class_id) do update set organization_id=excluded.organization_id, version_id=excluded.version_id", (course_id, class_id, organization_id, version_id))

    def _clear_course_bindings(self, course_id: str, organization_id: str) -> None:
        if not self._storage_path:
            return
        with self._connect() as connection:
            connection.execute("delete from course_classrooms where course_id = ? and organization_id = ?", (course_id, organization_id))

    # --- version api -------------------------------------------------------

    def list_versions(self, course_id: str, organization_id: str) -> list[CourseVersion]:
        """Return every frozen snapshot of ``course_id``, newest first."""
        self.get(course_id, organization_id)
        return self._read_versions(course_id, organization_id)

    def get_version(self, course_id: str, version_id: str, organization_id: str) -> CourseVersion:
        self.get(course_id, organization_id)
        version = self._read_version(version_id, course_id, organization_id)
        if version is None:
            raise KeyError(version_id)
        return version

    def latest_version(self, course_id: str, organization_id: str) -> CourseVersion | None:
        versions = self._read_versions(course_id, organization_id)
        return versions[0] if versions else None

    def ensure_version(self, course: CourseRecord, *, actor_id: str = "") -> CourseVersion:
        """Freeze ``course`` into a version, reusing the newest one when identical.

        Publishing the same content twice must stay on the same version number,
        otherwise version history fills up with duplicates of one lesson.
        """
        latest = self.latest_version(course.course_id, course.organization_id)
        digest = course_content_hash(course)
        if latest is not None and latest.content_hash == digest:
            return latest
        version = CourseVersion(
            version_id=f"cv-{uuid.uuid4().hex[:12]}",
            course_id=course.course_id,
            organization_id=course.organization_id,
            version_number=(latest.version_number + 1) if latest else 1,
            content_hash=digest,
            title=course.title,
            summary=course.summary,
            blocks=course.blocks,
            lessons=course.lessons,
            teacher_script=course.teacher_script,
            prompt_examples=course.prompt_examples,
            student_flow=course.student_flow,
            created_at=_now(),
            created_by=actor_id,
        )
        self._write_version(version)
        return version

    def restore_version(self, course_id: str, version_id: str, organization_id: str) -> CourseRecord:
        """Copy a snapshot back into the live course without republishing it."""
        course = self.get(course_id, organization_id)
        version = self.get_version(course_id, version_id, organization_id)
        return self.save(record_from_version(version, course))

    # --- archive -----------------------------------------------------------

    def archive(self, course_id: str, organization_id: str) -> CourseRecord:
        """Close a course: keep history readable, take it off every classroom."""
        course = self.get(course_id, organization_id)
        archived = self.save(replace(course, published=False, archived=True, archived_at=_now()))
        self._clear_course_bindings(course_id, organization_id)
        return archived

    def unarchive(self, course_id: str, organization_id: str) -> CourseRecord:
        course = self.get(course_id, organization_id)
        return self.save(replace(course, archived=False, archived_at=""))

    # --- publication -------------------------------------------------------

    def publish_to_class(self, course_id: str, class_id: str, organization_id: str, *, actor_id: str = "") -> CourseVersion:
        """Bind the class to a frozen version of the course and return it."""
        course = self.get(course_id, organization_id)
        if not course.published:
            course = self.save(replace(course, published=True))
        version = self.ensure_version(course, actor_id=actor_id)
        self._write_binding(course_id, class_id, organization_id, version.version_id)
        return version

    def unpublish_from_class(self, course_id: str, class_id: str, organization_id: str) -> None:
        course = self.get(course_id, organization_id)
        if self._storage_path:
            with self._connect() as connection:
                connection.execute("delete from course_classrooms where course_id = ? and class_id = ? and organization_id = ?", (course_id, class_id, organization_id))
        if course.published and not self._has_class_publication(course_id, organization_id):
            self.save(replace(course, published=False))

    def _has_class_publication(self, course_id: str, organization_id: str) -> bool:
        if not self._storage_path:
            return False
        with self._connect() as connection:
            return connection.execute("select 1 from course_classrooms where course_id = ? and organization_id = ? limit 1", (course_id, organization_id)).fetchone() is not None

    def delete(self, course_id: str, organization_id: str) -> None:
        self.get(course_id, organization_id)
        del self._courses[course_id]
        for version_id in [version_id for version_id, version in self._versions.items() if version.course_id == course_id]:
            self._versions.pop(version_id, None)
        if self._storage_path:
            with self._connect() as connection:
                connection.execute("delete from courses where course_id = ?", (course_id,))
                connection.execute("delete from course_classrooms where course_id = ?", (course_id,))
                connection.execute("delete from course_versions where course_id = ?", (course_id,))

    def list_for_class(self, class_id: str, organization_id: str) -> list[CourseRecord]:
        """Return the frozen versions published to ``class_id``.

        This is the single student-facing entry point, so freezing here keeps
        learning progress, materials and homework checks consistent. Bindings
        written before versions existed (``version_id`` empty) fall back to the
        live course so historic classrooms keep working.
        """
        published: list[CourseRecord] = []
        for course_id, version_id in self._read_bindings(class_id, organization_id):
            live = self._courses.get(course_id)
            if live is None or not live.published:
                continue
            version = self._read_version(version_id, course_id, organization_id) if version_id else None
            published.append(record_from_version(version, live) if version is not None else live)
        return published


class PostgresCourseCatalog(CourseCatalog):
    def __init__(self, database_url: str) -> None:
        super().__init__()
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("PostgreSQL course catalog requires psycopg") from exc
        self._psycopg, self._database_url = psycopg, database_url
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("""create table if not exists runtime_courses (course_id text primary key, organization_id text not null, author_user_id text not null, title text not null, summary text not null, blocks text not null, teacher_script text not null, prompt_examples text not null, student_flow text not null, published boolean not null)""")
            cursor.execute("alter table runtime_courses add column if not exists review_status text not null default 'draft'")
            cursor.execute("alter table runtime_courses add column if not exists review_note text not null default ''")
            cursor.execute("alter table runtime_courses add column if not exists lessons text not null default '[]'")
            cursor.execute("alter table runtime_courses add column if not exists archived boolean not null default false")
            cursor.execute("alter table runtime_courses add column if not exists archived_at text not null default ''")
            cursor.execute("create table if not exists runtime_course_classrooms (course_id text not null, class_id text not null, organization_id text not null, primary key (course_id, class_id))")
            cursor.execute("alter table runtime_course_classrooms add column if not exists version_id text not null default ''")
            cursor.execute("""create table if not exists runtime_course_versions (
                version_id text primary key,
                course_id text not null,
                organization_id text not null,
                version_number integer not null,
                content_hash text not null,
                title text not null,
                summary text not null,
                blocks text not null,
                lessons text not null,
                teacher_script text not null,
                prompt_examples text not null,
                student_flow text not null,
                created_at text not null,
                created_by text not null
            )""")
        self._refresh()

    def _connect_postgres(self): return self._psycopg.connect(self._database_url)

    def _refresh(self) -> None:
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("select course_id, organization_id, author_user_id, title, summary, blocks, teacher_script, prompt_examples, student_flow, published, review_status, review_note, lessons, archived, archived_at from runtime_courses")
            rows = cursor.fetchall()
        self._courses = {str(row[0]): CourseRecord(str(row[0]), str(row[1]), str(row[2]), str(row[3]), str(row[4]), tuple(LessonBlock(**block) for block in json.loads(row[5])), str(row[6]), tuple(json.loads(row[7])), tuple(json.loads(row[8])), bool(row[9]), str(row[10]), str(row[11]), tuple(json.loads(row[12])), bool(row[13]), str(row[14])) for row in rows}

    def _persist(self, course: CourseRecord) -> None:
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("""insert into runtime_courses (course_id,organization_id,author_user_id,title,summary,blocks,teacher_script,prompt_examples,student_flow,published,review_status,review_note,lessons,archived,archived_at) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                on conflict(course_id) do update set title=excluded.title, summary=excluded.summary, blocks=excluded.blocks, teacher_script=excluded.teacher_script, prompt_examples=excluded.prompt_examples, student_flow=excluded.student_flow, published=excluded.published, review_status=excluded.review_status, review_note=excluded.review_note, lessons=excluded.lessons, archived=excluded.archived, archived_at=excluded.archived_at""", (course.course_id, course.organization_id, course.author_user_id, course.title, course.summary, json.dumps([block.__dict__ for block in course.blocks], ensure_ascii=False), course.teacher_script, json.dumps(course.prompt_examples, ensure_ascii=False), json.dumps(course.student_flow, ensure_ascii=False), course.published, course.review_status, course.review_note, json.dumps(course.lessons, ensure_ascii=False), course.archived, course.archived_at))

    # --- version primitives (Postgres) -------------------------------------

    def _write_version(self, version: CourseVersion) -> None:
        self._versions[version.version_id] = version
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("""insert into runtime_course_versions (version_id, course_id, organization_id, version_number, content_hash, title, summary, blocks, lessons, teacher_script, prompt_examples, student_flow, created_at, created_by) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                on conflict(version_id) do nothing""", self._version_values(version))

    def _read_versions(self, course_id: str, organization_id: str) -> list[CourseVersion]:
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute(f"select {self._VERSION_COLUMNS} from runtime_course_versions where course_id = %s and organization_id = %s order by version_number desc", (course_id, organization_id))
            rows = cursor.fetchall()
        return [self._version_from_values(tuple(row)) for row in rows]

    def _read_version(self, version_id: str, course_id: str, organization_id: str) -> CourseVersion | None:
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute(f"select {self._VERSION_COLUMNS} from runtime_course_versions where version_id = %s and course_id = %s and organization_id = %s", (version_id, course_id, organization_id))
            row = cursor.fetchone()
        return self._version_from_values(tuple(row)) if row is not None else None

    def _read_bindings(self, class_id: str, organization_id: str) -> list[tuple[str, str]]:
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("select course_id, version_id from runtime_course_classrooms where class_id = %s and organization_id = %s", (class_id, organization_id))
            rows = cursor.fetchall()
        return [(str(row[0]), str(row[1] or "")) for row in rows]

    def _write_binding(self, course_id: str, class_id: str, organization_id: str, version_id: str) -> None:
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("insert into runtime_course_classrooms (course_id, class_id, organization_id, version_id) values (%s, %s, %s, %s) on conflict (course_id, class_id) do update set organization_id=excluded.organization_id, version_id=excluded.version_id", (course_id, class_id, organization_id, version_id))

    def _clear_course_bindings(self, course_id: str, organization_id: str) -> None:
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("delete from runtime_course_classrooms where course_id = %s and organization_id = %s", (course_id, organization_id))

    def get(self, course_id: str, organization_id: str) -> CourseRecord:
        self._refresh()
        return super().get(course_id, organization_id)

    def list_for_organization(self, organization_id: str) -> list[CourseRecord]:
        self._refresh()
        return super().list_for_organization(organization_id)

    def list_for_class(self, class_id: str, organization_id: str) -> list[CourseRecord]:
        self._refresh()
        return super().list_for_class(class_id, organization_id)

    def unpublish_from_class(self, course_id: str, class_id: str, organization_id: str) -> None:
        course = self.get(course_id, organization_id)
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("delete from runtime_course_classrooms where course_id = %s and class_id = %s and organization_id = %s", (course_id, class_id, organization_id))
            cursor.execute("select 1 from runtime_course_classrooms where course_id = %s and organization_id = %s limit 1", (course_id, organization_id))
            has_publication = cursor.fetchone() is not None
        if course.published and not has_publication:
            self.save(replace(course, published=False))

    def delete(self, course_id: str, organization_id: str) -> None:
        self.get(course_id, organization_id)
        with self._connect_postgres() as connection, connection.cursor() as cursor:
            cursor.execute("delete from runtime_courses where course_id = %s", (course_id,))
            cursor.execute("delete from runtime_course_classrooms where course_id = %s", (course_id,))
            cursor.execute("delete from runtime_course_versions where course_id = %s", (course_id,))
        self._courses.pop(course_id, None)

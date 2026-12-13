"""Database tables. Raw tables are written at import; derived tables are rebuilt by each run.

Mirrors the "Data model" section of the build plan.
"""

from datetime import UTC, datetime
from typing import Any

from sqlmodel import JSON, Column, Field, SQLModel, UniqueConstraint


def utcnow() -> datetime:
    return datetime.now(UTC)


# --- Import -----------------------------------------------------------------


class ImportBatch(SQLModel, table=True):
    __tablename__ = "import_batch"
    id: int | None = Field(default=None, primary_key=True)
    source: str  # "claude" | "chatgpt"
    file_name: str
    imported_at: datetime = Field(default_factory=utcnow)
    year: int | None = None
    conversations: int = 0
    new_conversations: int = 0
    projects: int = 0
    memories: int = 0


class Conversation(SQLModel, table=True):
    __tablename__ = "conversation"
    __table_args__ = (UniqueConstraint("source", "external_id"),)
    id: int | None = Field(default=None, primary_key=True)
    source: str = Field(index=True)
    external_id: str
    title: str | None = None
    started: datetime | None = Field(default=None, index=True)
    ended: datetime | None = None
    message_count: int = 0
    batch_id: int | None = Field(default=None, foreign_key="import_batch.id")


class Message(SQLModel, table=True):
    __tablename__ = "message"
    id: int | None = Field(default=None, primary_key=True)
    conversation_id: int = Field(foreign_key="conversation.id", index=True)
    role: str  # "user" | "assistant"
    text: str
    timestamp: datetime | None = Field(default=None, index=True)
    position: int


class ContextDoc(SQLModel, table=True):
    """Background the person keeps about themselves: Claude memory files and projects.

    Not conversations: no dates or tags. The year model reads them to understand goals.
    """

    __tablename__ = "context_doc"
    __table_args__ = (UniqueConstraint("source", "external_id"),)
    id: int | None = Field(default=None, primary_key=True)
    source: str
    kind: str  # "memory" | "project"
    external_id: str
    title: str
    text: str
    updated: datetime | None = None
    sensitivity: str = "none"  # a SENSITIVE_CATEGORIES name guessed from the title, or "none"
    batch_id: int | None = Field(default=None, foreign_key="import_batch.id")


# --- Chunk and tag ------------------------------------------------------------


class Chunk(SQLModel, table=True):
    __tablename__ = "chunk"
    id: int | None = Field(default=None, primary_key=True)
    conversation_id: int = Field(foreign_key="conversation.id", index=True)
    first_position: int
    last_position: int
    token_count: int
    content_hash: str = Field(index=True)


class Tag(SQLModel, table=True):
    __tablename__ = "tag"
    id: int | None = Field(default=None, primary_key=True)
    chunk_id: int = Field(foreign_key="chunk.id", index=True)
    kind: str  # topic | goal | struggle | skill | value | emotion
    label: str
    quote: str | None = None
    sensitivity: str | None = None
    confidence: float | None = None
    theme: str | None = Field(default=None, index=True)


class TagCache(SQLModel, table=True):
    """Tagging results per chunk text and model, so re-runs never pay twice for the same chunk."""

    __tablename__ = "tag_cache"
    content_hash: str = Field(primary_key=True)
    model: str = Field(primary_key=True)
    items: list = Field(default_factory=list, sa_column=Column(JSON))


# --- Year model ---------------------------------------------------------------


class Thread(SQLModel, table=True):
    __tablename__ = "thread"
    id: int | None = Field(default=None, primary_key=True)
    name: str
    theme: str | None = None
    first_seen: datetime | None = None
    last_seen: datetime | None = None
    status_guess: str | None = None  # done | in_motion | on_the_table | evolved
    confidence: float | None = None
    sensitivity: str | None = None
    kind: str | None = None  # goal | skill | interest
    summary: str | None = None
    before: str | None = None
    after: str | None = None
    active_days: int = 0
    data: dict = Field(default_factory=dict, sa_column=Column(JSON))  # per-month, streaks, gaps


class ThreadEvidence(SQLModel, table=True):
    __tablename__ = "thread_evidence"
    id: int | None = Field(default=None, primary_key=True)
    thread_id: int = Field(foreign_key="thread.id", index=True)
    tag_id: int = Field(foreign_key="tag.id")
    conversation_id: int = Field(foreign_key="conversation.id")


class Stat(SQLModel, table=True):
    __tablename__ = "stat"
    key: str = Field(primary_key=True)
    value: Any = Field(default=None, sa_column=Column(JSON))


# --- Story --------------------------------------------------------------------


class Card(SQLModel, table=True):
    __tablename__ = "card"
    id: int | None = Field(default=None, primary_key=True)
    year: int = Field(index=True)
    mode: str = Field(default="goals", index=True)  # which set: "goals" | "fun"
    version: int = Field(default=1, index=True)  # each run of a set is kept as a new version
    number: int
    position: int = 0  # viewing order in the reveal
    type: str
    art: dict = Field(default_factory=dict, sa_column=Column(JSON))
    back: dict = Field(default_factory=dict, sa_column=Column(JSON))
    hidden: bool = False
    edited: bool = False
    original: dict = Field(default_factory=dict, sa_column=Column(JSON))  # back as generated
    sources: list = Field(default_factory=list, sa_column=Column(JSON))  # thread ids
    hidden_claims: list = Field(default_factory=list, sa_column=Column(JSON))
    created: datetime = Field(default_factory=utcnow)


# --- Cross-cutting ------------------------------------------------------------


class Settings(SQLModel, table=True):
    """Single row (id=1). API keys are never stored here."""

    __tablename__ = "settings"
    id: int = Field(default=1, primary_key=True)
    model_tag: str
    model_year: str
    model_story: str
    year_window: str = "calendar"  # "calendar" | "last_12_months"
    year: int | None = None
    sensitivity: dict = Field(default_factory=dict, sa_column=Column(JSON))
    tone: str = "positive"
    mode: str = "goals"  # which set the next run writes: "goals" | "fun"
    # Fun set tone toggles: spicy (proper roast), absurd (unhinged), swearing (allowed + card)
    fun_tone: dict | None = Field(default=None, sa_column=Column(JSON))
    timezone: str | None = None  # IANA name; the UI fills it from the browser on first load


class Run(SQLModel, table=True):
    __tablename__ = "run"
    id: int | None = Field(default=None, primary_key=True)
    stage: str
    model: str | None = None
    mode: str | None = None  # for the story stage: which set it wrote
    started: datetime = Field(default_factory=utcnow)
    finished: datetime | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost_estimate: float | None = None
    cost: float | None = None
    status: str = "running"  # running | done | failed | cancelled
    done: int = 0
    total: int = 0
    message: str | None = None
    details: dict | None = Field(default=None, sa_column=Column(JSON))  # what went wrong


MODES = ("goals", "fun")

SENSITIVE_CATEGORIES = [
    "mental_health",
    "physical_health",
    "relationships_and_sex",
    "family_conflict",
    "grief_and_loss",
    "money_and_debt",
    "legal_issues",
    "religion_and_politics",
    "identity",
    "substance_use",
    "confidential_work",
]

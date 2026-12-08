from collections.abc import Iterator

from sqlalchemy import event, inspect, text
from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, create_engine, select

from app.config import get_config
from app.models import SENSITIVE_CATEGORIES, Settings

_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        cfg = get_config()
        cfg.data_dir.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(
            f"sqlite:///{cfg.db_path}", connect_args={"check_same_thread": False}
        )

        @event.listens_for(_engine, "connect")
        def _pragmas(dbapi_conn, _record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

    return _engine


def reset_engine() -> None:
    """For tests: forget the cached engine so a new data dir takes effect."""
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = None


def _add_missing_columns(engine: Engine) -> None:
    """Tiny forward-only migration: add columns that newer versions define on existing tables."""
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in SQLModel.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            existing = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in existing:
                    continue
                ddl = col.type.compile(engine.dialect)
                default = ""
                if col.default is not None and getattr(col.default, "is_scalar", False):
                    v = col.default.arg
                    default = f" DEFAULT {int(v) if isinstance(v, bool) else repr(v)}"
                elif not col.nullable:
                    default = " DEFAULT ''" if "CHAR" in ddl or "TEXT" in ddl else " DEFAULT 0"
                conn.execute(
                    text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {ddl}{default}')
                )


def init_db() -> None:
    engine = get_engine()
    SQLModel.metadata.create_all(engine)
    _add_missing_columns(engine)
    with Session(engine) as session:
        if session.exec(select(Settings)).first() is None:
            cfg = get_config()
            session.add(
                Settings(
                    model_tag=cfg.model_tag,
                    model_year=cfg.model_year,
                    model_story=cfg.model_story,
                    sensitivity={c: False for c in SENSITIVE_CATEGORIES},
                )
            )
            session.commit()


def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session

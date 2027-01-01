from sqlalchemy import (
    JSON,
    URL,
    Boolean,
    Column,
    ForeignKey,
    Integer,
    LargeBinary,
    MetaData,
    Table,
    Text,
    create_engine,
    select,
)
from sqlalchemy.exc import IntegrityError

from .profile import Candidate

schema = MetaData()
masters = Table(
    "masters",
    schema,
    Column("id", Integer, primary_key=True),
    Column("pdf", LargeBinary, nullable=False),
    Column("template", LargeBinary),
    Column("source", Text, nullable=False),
)
versions = Table(
    "versions",
    schema,
    Column("revision", Integer, primary_key=True),
    Column("master", ForeignKey("masters.id"), nullable=False),
    Column("fields", JSON, nullable=False),
    Column("verified", Boolean, nullable=False),
)


class Conflict(Exception):
    pass


class Store:
    def __init__(self, path):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.engine = create_engine(URL.create("sqlite", database=str(path)))
        schema.create_all(self.engine)

    def latest(self):
        query = (
            select(versions, masters.c.source)
            .join(masters)
            .order_by(versions.c.revision.desc())
            .limit(1)
        )
        with self.engine.connect() as db:
            return db.execute(query).mappings().first()

    def save(self, revision, candidate, verified=False, upload=None):
        if verified:
            candidate.verify()
        try:
            with self.engine.begin() as db:
                if upload is not None:
                    master = db.execute(
                        masters.insert().values(**upload)
                    ).inserted_primary_key[0]
                else:
                    master = db.scalar(
                        select(versions.c.master).where(versions.c.revision == revision)
                    )
                    if master is None:
                        raise Conflict
                # Concurrent edits based on the same revision compete for one key.
                db.execute(
                    versions.insert().values(
                        revision=revision + 1,
                        master=master,
                        fields=candidate.model_dump(),
                        verified=verified,
                    )
                )
        except IntegrityError:
            raise Conflict from None

    def verified_candidate(self):
        row = self.latest()
        if not row or not row.verified:
            return None
        candidate = Candidate(**row.fields)
        candidate.verify()
        return candidate

    def review_material(self):
        """Read both inputs from the same immutable revision."""
        query = select(versions.c.fields, versions.c.verified, masters.c.pdf).join(
            masters).order_by(versions.c.revision.desc()).limit(1)
        with self.engine.connect() as db:
            row = db.execute(query).first()
        if not row or not row.verified:
            raise ValueError("Verify the current profile first.")
        candidate = Candidate(**row.fields)
        candidate.verify()
        return candidate, row.pdf

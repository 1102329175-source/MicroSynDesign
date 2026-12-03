"""Versioned, read-only research catalogue. Simulation tools do not use this store."""

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, model_validator

from backend.config import ROOT
from backend.database import now


Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9.-]{0,79}$")]
Entity = Literal["taxonomy", "strain_records", "publications", "evidence_claims", "phenotype_evidence"]


class CatalogueModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Source(CatalogueModel):
    source_id: Identifier
    name: str = Field(min_length=1)
    url: HttpUrl
    terms_url: HttpUrl
    licence: str = Field(min_length=1)
    scope: str = Field(min_length=1)


class Taxonomy(CatalogueModel):
    entity: Literal["taxonomy"] = "taxonomy"
    record_id: Identifier
    name: str = Field(min_length=1)
    rank: Literal["species", "subspecies"]
    url: HttpUrl


class StrainRecord(CatalogueModel):
    entity: Literal["strain_records"] = "strain_records"
    record_id: Identifier
    name: str = Field(min_length=1)
    accession: Annotated[str, StringConstraints(pattern=r"^DSM [0-9]+$")]
    equivalent_accession: Annotated[str, StringConstraints(pattern=r"^ATCC [0-9]+$")] | None = None
    taxonomy_id: Identifier
    url: HttpUrl
    source_version: str = Field(min_length=1)


class Publication(CatalogueModel):
    entity: Literal["publications"] = "publications"
    record_id: Identifier
    name: str = Field(min_length=1)
    doi: str = Field(pattern=r"^10\.\d{4,9}/\S+$")
    pmid: str = Field(pattern=r"^[0-9]+$")
    year: int = Field(ge=1800, le=2100)
    journal: str = Field(min_length=1)
    url: HttpUrl


class EvidenceClaim(CatalogueModel):
    entity: Literal["evidence_claims", "phenotype_evidence"] = "evidence_claims"
    record_id: Identifier
    name: str = Field(min_length=1)
    publication_id: Identifier
    strain_id: Identifier | None = None
    study_object: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    locator: str = Field(min_length=1)
    verification: Literal["metadata_and_abstract", "full_text"]
    url: HttpUrl

    @model_validator(mode="after")
    def require_identity(self):
        if self.entity == "phenotype_evidence" and self.strain_id is None:
            raise ValueError("Phenotype evidence requires a strain-level identifier")
        return self


class Snapshot(CatalogueModel):
    dataset_id: Identifier
    version: Identifier
    title: str = Field(min_length=1)
    acquired_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    source: Source
    transformation: str = Field(min_length=1)
    records: list[Annotated[Taxonomy | StrainRecord | Publication | EvidenceClaim, Field(discriminator="entity")]] = Field(
        min_length=1, max_length=10000,
    )


SCHEMA = """
CREATE TABLE data_sources(source_id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE datasets(dataset_id TEXT PRIMARY KEY, title TEXT NOT NULL);
CREATE TABLE dataset_versions(
    dataset_id TEXT NOT NULL REFERENCES datasets, version TEXT NOT NULL,
    source_id TEXT NOT NULL REFERENCES data_sources, acquired_on TEXT NOT NULL,
    sha256 TEXT NOT NULL, transformation TEXT NOT NULL, snapshot BLOB NOT NULL,
    source_snapshot TEXT NOT NULL, PRIMARY KEY(dataset_id,version)
);
CREATE TABLE scientific_records(
    dataset_id TEXT NOT NULL, version TEXT NOT NULL, entity TEXT NOT NULL,
    record_id TEXT NOT NULL, name TEXT NOT NULL, data TEXT NOT NULL,
    PRIMARY KEY(dataset_id,version,entity,record_id),
    FOREIGN KEY(dataset_id,version) REFERENCES dataset_versions
);
CREATE INDEX scientific_entity ON scientific_records(entity,name);
CREATE TABLE ingestion_runs(
    run_id TEXT PRIMARY KEY, dataset_id TEXT, version TEXT, sha256 TEXT NOT NULL,
    imported_at TEXT NOT NULL, status TEXT NOT NULL, records INTEGER NOT NULL, error TEXT
);
"""


class ScientificCatalogue:
    def __init__(self, root: Path):
        root.mkdir(parents=True, exist_ok=True)
        self.path = root / "science.sqlite3"
        with closing(self.connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                for statement in SCHEMA.strip().split(";"):
                    if statement.strip():
                        conn.execute(statement)
                conn.execute("PRAGMA user_version=1")
            elif version != 1:
                raise ValueError(f"Unsupported scientific catalogue schema {version}")

    def connect(self):
        conn = sqlite3.connect(self.path, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def seed(self):
        for bundled in sorted((ROOT / "data/science").glob("*.json")):
            raw = bundled.read_bytes()
            digest = sha256(raw).hexdigest()
            with closing(self.connect()) as conn:
                found = conn.execute("SELECT 1 FROM dataset_versions WHERE sha256=?", (digest,)).fetchone()
            if not found:
                self.ingest(raw)

    def ingest(self, raw: bytes):
        digest = sha256(raw).hexdigest()
        snapshot = None
        try:
            snapshot = Snapshot.model_validate_json(raw)
            records = {}
            for record in snapshot.records:
                key = record.entity, record.record_id
                if key in records and records[key] != record:
                    raise ValueError("Conflicting duplicate record: " + record.record_id)
                records[key] = record
            for record in records.values():
                if isinstance(record, StrainRecord) and ("taxonomy", record.taxonomy_id) not in records:
                    raise ValueError("Strain taxonomy link missing from snapshot")
                if isinstance(record, EvidenceClaim):
                    if ("publications", record.publication_id) not in records:
                        raise ValueError("Evidence publication missing from snapshot")
                    if record.strain_id and ("strain_records", record.strain_id) not in records:
                        raise ValueError("Evidence strain missing from snapshot")
            for field, rows in (
                ("accession", [r for r in records.values() if isinstance(r, StrainRecord)]),
                ("doi", [r for r in records.values() if isinstance(r, Publication)]),
                ("pmid", [r for r in records.values() if isinstance(r, Publication)]),
            ):
                if len({getattr(r, field).casefold() for r in rows}) != len(rows):
                    raise ValueError("Duplicate normalized identity: " + field)
            with closing(self.connect()) as conn, conn:
                conn.execute("BEGIN IMMEDIATE")
                previous = conn.execute("SELECT sha256 FROM dataset_versions WHERE dataset_id=? AND version=?",
                                        (snapshot.dataset_id, snapshot.version)).fetchone()
                if previous and previous[0] != digest:
                    raise ValueError("This dataset version is immutable")
                status = "duplicate" if previous else "imported"
                if not previous:
                    self.insert(conn, snapshot, raw, digest, records.values())
                return self.log(conn, snapshot, digest, status, len(records))
        except ValueError as exc:
            with closing(self.connect()) as conn, conn:
                self.log(conn, snapshot, digest, "failed", 0, str(exc).splitlines()[0][:240])
            raise

    @staticmethod
    def insert(conn, snapshot, raw, digest, records):
        key = snapshot.dataset_id, snapshot.version
        source = snapshot.source.model_dump_json()
        conn.execute("INSERT OR IGNORE INTO data_sources VALUES (?,?)", (snapshot.source.source_id, source))
        conn.execute("INSERT OR IGNORE INTO datasets VALUES (?,?)", (snapshot.dataset_id, snapshot.title))
        conn.execute("INSERT INTO dataset_versions VALUES (?,?,?,?,?,?,?,?)", (
            *key, snapshot.source.source_id, snapshot.acquired_on, digest, snapshot.transformation, raw, source,
        ))
        conn.executemany("INSERT INTO scientific_records VALUES (?,?,?,?,?,?)", (
            (*key, record.entity, record.record_id, record.name, record.model_dump_json()) for record in records
        ))

    @staticmethod
    def log(conn, snapshot, digest, status, count, error=None):
        dataset_id, version = (snapshot.dataset_id, snapshot.version) if snapshot else (None, None)
        row = dict(run_id=uuid4().hex, dataset_id=dataset_id, version=version, sha256=digest,
                   imported_at=now(), status=status, records=count, error=error)
        conn.execute("INSERT INTO ingestion_runs VALUES (?,?,?,?,?,?,?,?)", tuple(row.values()))
        return row

    def datasets(self):
        with closing(self.connect()) as conn:
            return [{**dict(row), "source": json.loads(row["source"])} for row in conn.execute("""
                SELECT v.dataset_id,v.version,d.title,v.acquired_on,v.sha256,v.transformation,
                       v.source_snapshot AS source,COUNT(r.record_id) AS records
                FROM dataset_versions v JOIN datasets d USING(dataset_id)
                LEFT JOIN scientific_records r USING(dataset_id,version)
                GROUP BY v.dataset_id,v.version ORDER BY v.dataset_id,v.version DESC
            """)]

    def query(self, entity=None, dataset_id=None, version=None, term="", limit=50, record_id=None, publication_id=None):
        with closing(self.connect()) as conn:
            rows = conn.execute("""
                SELECT r.*,v.sha256,v.source_snapshot FROM scientific_records r
                JOIN dataset_versions v USING(dataset_id,version)
                WHERE (? IS NULL OR r.entity=?) AND (? IS NULL OR r.dataset_id=?)
                AND (? IS NULL OR r.version=?)
                AND (? IS NULL OR r.record_id=?) AND (? IS NULL OR json_extract(r.data,'$.publication_id')=?)
                AND (?='' OR instr(lower(r.name || ' ' || r.record_id || ' ' ||
                    COALESCE(json_extract(r.data,'$.accession'),'') || ' ' ||
                    COALESCE(json_extract(r.data,'$.equivalent_accession'),'') || ' ' ||
                    COALESCE(json_extract(r.data,'$.doi'),'')),lower(?))>0)
                ORDER BY r.dataset_id,r.version DESC,r.entity,r.record_id LIMIT ?
            """, (entity, entity, dataset_id, dataset_id, version, version, record_id, record_id,
                  publication_id, publication_id, term, term, limit))
            return [{**json.loads(r["data"]), "dataset_id": r["dataset_id"], "version": r["version"],
                     "sha256": r["sha256"], "source": json.loads(r["source_snapshot"])} for r in rows]

    def ingestion_runs(self, dataset_id):
        with closing(self.connect()) as conn:
            return [dict(row) for row in conn.execute(
                "SELECT * FROM ingestion_runs WHERE dataset_id=? ORDER BY rowid DESC LIMIT 20", (dataset_id,),
            )]

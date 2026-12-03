"""Versioned, read-only research catalogue. Simulation tools do not use this store."""

from contextlib import closing
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, TypeAdapter, field_validator, model_validator

from backend.config import ROOT
from backend.database import now
from backend.schemas import ResearchDomain


Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9.-]{0,79}$")]
Domain = ResearchDomain
Entity = Literal["taxonomy", "strain_records", "publications", "evidence_claims", "phenotype_evidence",
                 "genome_assemblies", "functional_annotations", "metabolic_pathways", "biosafety_records"]
LEGACY_DOMAINS = {
    "bacdive-food-fermentation-identities": ["food_fermentation"],
    "community-methods-literature": ["synthetic_communities"],
}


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
    ncbi_tax_id: int | None = Field(default=None, gt=0)
    synonyms: list[str] = Field(default_factory=list, max_length=40)


class ExternalIdentifier(CatalogueModel):
    system: Literal["culture_collection", "bacdive", "ncbi_taxonomy", "ncbi_assembly", "genbank", "local"]
    value: str = Field(min_length=1, max_length=96, pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._:\/-]*$")

    @property
    def normalized(self):
        return self.system, "".join(self.value.upper().split())


class StrainRecord(CatalogueModel):
    entity: Literal["strain_records"] = "strain_records"
    record_id: Identifier
    name: str = Field(min_length=1)
    accession: str | None = Field(default=None, min_length=1, max_length=96)
    equivalent_accession: str | None = Field(default=None, min_length=1, max_length=96)
    identifiers: list[ExternalIdentifier] = Field(default_factory=list, max_length=40)
    designation: str | None = Field(default=None, max_length=160)
    taxonomy_id: Identifier
    url: HttpUrl
    source_version: str = Field(min_length=1)
    source_record_id: str | None = Field(default=None, max_length=150)
    verification: Literal["source_record", "cross_checked"] = "source_record"

    @model_validator(mode="after")
    def require_strain_identifier(self):
        strong = {"culture_collection", "bacdive", "local"}
        if not self.accession and not any(item.system in strong for item in self.identifiers):
            raise ValueError("A strain requires a strain-level identity separate from taxonomy and sequence identifiers")
        if self.accession or self.equivalent_accession:
            for value in (self.accession, self.equivalent_accession):
                if value:
                    ExternalIdentifier(system="culture_collection", value=value)
        return self

    def identifiers_for_matching(self):
        values = list(self.identifiers)
        values.extend(ExternalIdentifier(system="culture_collection", value=value)
                      for value in (self.accession, self.equivalent_accession) if value)
        return [entry for entry in values if entry.system in {"culture_collection", "bacdive"}]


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
    domain: Domain | None = None
    host: str | None = Field(default=None, max_length=180)
    conditions: str | None = Field(default=None, max_length=500)
    outcome: str | None = Field(default=None, max_length=500)
    evidence_level: Literal["bibliographic", "published_observation", "computational_inference", "health_benefit"] = "bibliographic"

    @model_validator(mode="after")
    def require_identity(self):
        if self.entity == "phenotype_evidence" and self.strain_id is None:
            raise ValueError("Phenotype evidence requires a strain-level identifier")
        if self.evidence_level == "health_benefit" and (
            self.domain != "probiotics" or not all((self.strain_id, self.host, self.conditions, self.outcome))
        ):
            raise ValueError("Health benefit requires probiotic context, strain, host, conditions and outcome")
        return self


class GenomeAssembly(CatalogueModel):
    entity: Literal["genome_assemblies"] = "genome_assemblies"
    record_id: Identifier
    strain_id: Identifier
    name: str = Field(min_length=1, max_length=250)
    accession: str = Field(pattern=r"^GC[AF]_[0-9]{9}\.[0-9]+$")
    organism_tax_id: int | None = Field(default=None, gt=0)
    assembly_level: str | None = Field(default=None, max_length=90)
    source_version: str = Field(min_length=1)
    record_source: Source | None = None
    url: HttpUrl


class LinkedRecord(CatalogueModel):
    entity: Literal["functional_annotations", "metabolic_pathways", "biosafety_records"]
    record_id: Identifier
    name: str = Field(min_length=1, max_length=300)
    strain_id: Identifier
    publication_id: Identifier | None = None
    domain: Domain | None = None
    scope: str = Field(min_length=1, max_length=500)
    evidence_level: Literal["source_statement", "published_observation", "computational_inference"]
    url: HttpUrl


Record = Annotated[Taxonomy | StrainRecord | Publication | EvidenceClaim | GenomeAssembly | LinkedRecord,
                   Field(discriminator="entity")]
RECORD = TypeAdapter(Record)


class Snapshot(CatalogueModel):
    dataset_id: Identifier
    version: Identifier
    title: str = Field(min_length=1)
    acquired_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    source: Source
    transformation: str = Field(min_length=1)
    domains: list[Domain] = Field(default_factory=list, max_length=6)
    acquisition_sha256: list[str] = Field(default_factory=list, max_length=40)
    records: list[Record] = Field(min_length=1, max_length=10000)

    @field_validator("acquired_on")
    @classmethod
    def calendar_date(cls, value):
        return date.fromisoformat(value).isoformat()

    @field_validator("acquisition_sha256")
    @classmethod
    def digests(cls, values):
        if any(len(value) != 64 or any(c not in "0123456789abcdef" for c in value) for value in values):
            raise ValueError("Invalid acquisition checksum")
        return list(dict.fromkeys(values))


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

CATALOGUE_VERSION = 2
ACQUISITIONS = """CREATE TABLE data_acquisitions(
    acquisition_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
    provider TEXT NOT NULL, url TEXT NOT NULL, request_key TEXT NOT NULL,
    fetched_at TEXT NOT NULL, status TEXT NOT NULL, http_status INTEGER, sha256 TEXT,
    candidate_json TEXT NOT NULL, snapshot BLOB, issue TEXT
)"""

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
            if version in {0, 1}:
                conn.execute(ACQUISITIONS)
                conn.execute("CREATE INDEX acquisition_project ON data_acquisitions(project_id,task_id)")
                conn.execute("PRAGMA user_version=2")
            elif version != CATALOGUE_VERSION:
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
                if isinstance(record, StrainRecord):
                    taxonomy = records.get(("taxonomy", record.taxonomy_id))
                    if taxonomy is None:
                        raise ValueError("Strain taxonomy link missing from snapshot")
                    if record.name.casefold() not in {name.casefold() for name in [taxonomy.name, *taxonomy.synonyms]}:
                        raise ValueError("Strain name does not match the linked taxonomy")
                if isinstance(record, (EvidenceClaim, GenomeAssembly, LinkedRecord)):
                    publication_id = getattr(record, "publication_id", None)
                    domain = getattr(record, "domain", None)
                    if domain and domain not in snapshot.domains:
                        raise ValueError("Evidence domain is not declared for the dataset version")
                    if publication_id and ("publications", publication_id) not in records:
                        raise ValueError("Evidence publication missing from snapshot")
                    if record.strain_id and ("strain_records", record.strain_id) not in records:
                        raise ValueError("Evidence strain missing from snapshot")
            identities = {}
            for record in records.values():
                if isinstance(record, StrainRecord):
                    for identifier in record.identifiers_for_matching():
                        prior = identities.setdefault(identifier.normalized, record.record_id)
                        if prior != record.record_id:
                            raise ValueError("Duplicate normalized strain identifier: " + identifier.value)
            for field, rows in (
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

    @staticmethod
    def domain_list(dataset_id, tagged):
        return json.loads(tagged) if tagged else LEGACY_DOMAINS.get(dataset_id, [])

    def datasets(self, domain=None):
        with closing(self.connect()) as conn:
            rows = conn.execute("""
                SELECT v.dataset_id,v.version,d.title,v.acquired_on,v.sha256,v.transformation,
                       json_extract(CAST(v.snapshot AS TEXT),'$.domains') AS tagged,
                       json_extract(CAST(v.snapshot AS TEXT),'$.acquisition_sha256') AS acquisitions,
                       v.source_snapshot AS source,COUNT(r.record_id) AS records
                FROM dataset_versions v JOIN datasets d USING(dataset_id)
                LEFT JOIN scientific_records r USING(dataset_id,version)
                GROUP BY v.dataset_id,v.version ORDER BY v.dataset_id,v.version DESC
            """)
            datasets = []
            for row in rows:
                current = dict(row)
                domains = self.domain_list(row["dataset_id"], current.pop("tagged"))
                if domain is None or domain in domains:
                    datasets.append({**current, "domains": domains, "source": json.loads(row["source"]),
                                     "acquisitions": json.loads(current["acquisitions"] or "[]")})
            return datasets

    def query(self, entity=None, dataset_id=None, version=None, term="", limit=50, record_id=None, publication_id=None,
              domain=None, source_id=None, strain_id=None):
        scoped_datasets = [r["dataset_id"] + "/" + r["version"] for r in self.datasets(domain)] if domain else None
        with closing(self.connect()) as conn:
            rows = conn.execute("""
                SELECT r.*,v.sha256,v.acquired_on,v.source_snapshot,
                       json_extract(CAST(v.snapshot AS TEXT),'$.domains') AS tagged FROM scientific_records r
                JOIN dataset_versions v USING(dataset_id,version)
                WHERE (? IS NULL OR r.entity=?) AND (? IS NULL OR r.dataset_id=?)
                AND (? IS NULL OR r.version=?)
                AND (? IS NULL OR r.record_id=?) AND (? IS NULL OR json_extract(r.data,'$.publication_id')=?)
                AND (? IS NULL OR v.source_id=?) AND (? IS NULL OR json_extract(r.data,'$.strain_id')=?)
                AND (? IS NULL OR r.dataset_id || '/' || r.version IN (SELECT value FROM json_each(?)))
                AND (?='' OR instr(lower(r.name || ' ' || r.record_id || ' ' ||
                    COALESCE(json_extract(r.data,'$.accession'),'') || ' ' ||
                    COALESCE(json_extract(r.data,'$.equivalent_accession'),'') || ' ' ||
                    COALESCE(json_extract(r.data,'$.doi'),'') || ' ' ||
                    COALESCE(json_extract(r.data,'$.identifiers'),'') || ' ' ||
                    COALESCE(json_extract(r.data,'$.synonyms'),'')),lower(?))>0)
                ORDER BY r.dataset_id,r.version DESC,r.entity,r.record_id LIMIT ?
            """, (entity, entity, dataset_id, dataset_id, version, version, record_id, record_id,
                  publication_id, publication_id, source_id, source_id, strain_id, strain_id, domain,
                  json.dumps(scoped_datasets), term, term, limit))
            return [{**json.loads(r["data"]), "dataset_id": r["dataset_id"], "version": r["version"],
                     "sha256": r["sha256"], "source": json.loads(r["source_snapshot"]), "acquired_on": r["acquired_on"],
                     "domains": self.domain_list(r["dataset_id"], r["tagged"])} for r in rows]

    def log_acquisition(self, project_id, task_id, provider, url, request_key, candidates, *, status,
                        http_status=None, raw=None, issue=None):
        entry = {"acquisition_id": uuid4().hex, "project_id": project_id, "task_id": task_id,
                 "provider": provider, "url": url, "request_key": request_key, "fetched_at": now(),
                 "status": status, "http_status": http_status, "sha256": sha256(raw).hexdigest() if raw else None,
                 "issue": issue, "candidates": candidates}
        with closing(self.connect()) as conn, conn:
            conn.execute("INSERT INTO data_acquisitions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                entry["acquisition_id"], project_id, task_id, provider, url, request_key, entry["fetched_at"],
                status, http_status, entry["sha256"], json.dumps(candidates, ensure_ascii=False), raw, issue,
            ))
        return entry

    def acquisitions(self, project_id, task_id=None):
        with closing(self.connect()) as conn:
            rows = conn.execute("""SELECT acquisition_id,project_id,task_id,provider,url,request_key,fetched_at,status,
                   http_status,sha256,candidate_json,issue FROM data_acquisitions
                   WHERE project_id=? AND (? IS NULL OR task_id=?) ORDER BY rowid DESC LIMIT 50""",
                                (project_id, task_id, task_id))
            entries = []
            for row in rows:
                acquisition = dict(row)
                candidates = json.loads(acquisition.pop("candidate_json"))
                entries.append({**acquisition, "candidates": candidates})
            return entries

    def ingestion_runs(self, dataset_id):
        with closing(self.connect()) as conn:
            return [dict(row) for row in conn.execute(
                "SELECT * FROM ingestion_runs WHERE dataset_id=? ORDER BY rowid DESC LIMIT 20", (dataset_id,),
            )]

    def strain_detail(self, dataset_id, version, record_id):
        profiles = self.query("strain_records", dataset_id, version, limit=1, record_id=record_id)
        if not profiles:
            return None
        profile = profiles[0]
        taxonomy = self.query("taxonomy", dataset_id, version, limit=1, record_id=profile["taxonomy_id"])
        related = self.query(dataset_id=dataset_id, version=version, strain_id=record_id, limit=200)
        publications = {}
        for item in related:
            key = item.get("publication_id")
            if key and key not in publications:
                rows = self.query("publications", dataset_id, version, limit=1, record_id=key)
                if rows:
                    publications[key] = rows[0]
        return {"identity": profile, "taxonomy": taxonomy[0] if taxonomy else None, "related": related,
                "publications": list(publications.values())}

import asyncio
from contextlib import closing
from io import BytesIO
import json
from time import monotonic, sleep
from zipfile import ZipFile

from fastapi.testclient import TestClient
import httpx
from pydantic import ValidationError
import pytest

from backend.config import ROOT, Settings
from backend.data_sources import AcquisitionService, BacDive, EuropePMC, NCBI
from backend.main import create_app
from backend.research_files import FilePolicyError, safe_svg
from backend.scientific_data import EvidenceClaim, ScientificCatalogue, StrainRecord


FIXTURE = json.loads((ROOT / "evaluation/strain/plant-identity.json").read_text(encoding="utf-8"))


def test_science_migration_and_source_domain_filters(tmp_path):
    catalog = ScientificCatalogue(tmp_path)
    catalog.seed()
    with closing(catalog.connect()) as conn, conn:
        conn.execute("DROP TABLE data_acquisitions")
        conn.execute("PRAGMA user_version=1")
    science = ScientificCatalogue(tmp_path)
    rows = science.query("strain_records", limit=100)
    assert len(rows) == 20
    assert len(science.query("strain_records", domain="food_fermentation")) == 4
    assert len(science.query("strain_records", domain="agriculture", source_id="bacdive")) == 16
    assert not science.query("strain_records", domain="probiotics")
    assert science.query("strain_records", term="CCUG 3357")[0]["record_id"] == "bacdive-141590"
    with closing(science.connect()) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
    assert not science.acquisitions("default")


def test_source_identifiers_deduplicate_and_benefit_needs_context(tmp_path):
    science = ScientificCatalogue(tmp_path)
    raw = json.loads((ROOT / "data/science/plant-strain-identities.json").read_bytes())
    strain = next(row for row in raw["records"] if row["entity"] == "strain_records")
    duplicate = dict(strain, record_id="other", identifiers=[{"system": "culture_collection", "value": strain["accession"].lower()}])
    raw["records"].append(duplicate)
    with pytest.raises(ValueError, match="Duplicate normalized strain identifier"):
        science.ingest(json.dumps(raw).encode())
    with pytest.raises(ValidationError, match="strain-level identity"):
        StrainRecord.model_validate(dict(strain, accession=None, identifiers=[{"system": "ncbi_assembly", "value": "GCF_000000001.1"}]))
    claim = next(item for item in raw["records"] if item["entity"] == "evidence_claims")
    with pytest.raises(ValidationError, match="Health benefit"):
        EvidenceClaim.model_validate(dict(claim, evidence_level="health_benefit"))
    assert EvidenceClaim.model_validate(dict(claim, evidence_level="health_benefit", domain="probiotics",
                                             host="recorded study host", conditions="from source", outcome="reported outcome")).host


def test_official_provider_normalization_cache_rate_and_failures(tmp_path):
    source = ScientificCatalogue(tmp_path)
    requests = []
    bacdive = BacDive()
    ncbi = NCBI()
    europe = EuropePMC()

    def handle(request):
        requests.append((request.url, monotonic()))
        if request.url.host == "api.bacdive.dsmz.de":
            return httpx.Response(200, json={"results": {"12736": {
                "General": {"BacDive-ID": 12736, "DSM-Number": 2286, "doi": "10.13145/bacdive12736.20260601.11"},
                "Name and taxonomic classification": {"species": "Azotobacter chroococcum"},
                "unrelated_source_field": {"raw": "retained separately"},
            }}})
        if request.url.host == "api.ncbi.nlm.nih.gov":
            return httpx.Response(200, json={"reports": [{"taxonomy": {
                "tax_id": 353, "rank": "SPECIES", "current_scientific_name": {"name": "Azotobacter chroococcum"},
            }}]})
        raise httpx.ReadTimeout("test", request=request)

    async def checks():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            service = AcquisitionService(source, http)
            first = await service.fetch(bacdive, bacdive.fetch("12736"), "a", "one")
            assert first["status"] == "candidate" and first["http_status"] == 200
            assert first["candidates"][0]["accession"] == "DSM 2286"
            assert "unrelated_source_field" not in first["candidates"][0]
            again = await service.fetch(bacdive, bacdive.fetch("12736"), "b", "two")
            assert again["status"] == "cache" and again["sha256"] == first["sha256"]
            results = await asyncio.gather(*(service.fetch(ncbi, ncbi.search(str(tax)), "a", "one") for tax in [353, 354]))
            assert results[0]["candidates"][0]["level"] == "taxonomy"
            failed = await service.fetch(europe, europe.search("DSM 2286"), "a", "one")
            assert failed["status"] == "failed" and failed["issue"] == "timeout"

    asyncio.run(checks())
    urls = [str(url) for url, _ in requests]
    assert any("/v2/fetch/12736" in url for url in urls)
    times = [time for url, time in requests if url.host == "api.ncbi.nlm.nih.gov"]
    assert len(times) == 2 and times[1] - times[0] >= 0.30
    assert sum("ebi.ac.uk" in url for url in urls) == 2
    assert len(source.acquisitions("b")) == 1 and not source.query("strain_records")
    assert "/v2/taxon/Azotobacter/chroococcum" in bacdive.search("Azotobacter chroococcum", 2).url
    assert "page=1" in bacdive.search("Azotobacter chroococcum", 2).url
    assert "page=" not in bacdive.by_collection("DSM 2286").url
    assert bacdive.normalize({"results": [12736]})[0]["source_record_id"] == "12736"


def wait_task(client, task_id):
    target = f"/api/tasks/{task_id}/runtime"
    deadline = monotonic() + 20
    while monotonic() < deadline:
        result = client.get(target)
        result.raise_for_status()
        data = result.json()
        if data["task"]["task_status"] != "running":
            assert data["task"]["task_status"] == "completed", data
            return data
        sleep(.05)
    pytest.fail("Task did not reach a terminal state")


def test_strain_research_workflow_and_scoped_deliverables(tmp_path):
    with TestClient(create_app(Settings(tmp_path))) as client:
        project = client.post("/api/projects", json={"name": "Plant evidence"}).json()["project_id"]
        session = client.post("/api/sessions", json={"project_id": project}).json()["session_id"]
        response = client.post(f"/api/sessions/{session}/tasks", json={"user_requirement": FIXTURE["prompt"]})
        assert response.status_code == 202, response.text
        task_id = response.json()["task_id"]
        runtime = wait_task(client, task_id)
        data = runtime["task"]["intermediate_results"]
        assert data["execution_plan"]["route"] == FIXTURE["route"]
        assert data["research_plan"]["domain"] == FIXTURE["domain"]
        assert "plans" not in data and data["research"]["candidate_count"] == FIXTURE["expected_identities"]
        names = {call["tool_name"] for run in runtime["runs"] for call in run["tool_calls"]}
        assert {"search_strain_catalogue", "query_taxonomy", "validate_strain_evidence", "write_file"} <= names
        assert not (names & {"query_strain", "optimize_community"})
        base = f"/api/projects/{project}/runs/{task_id}"
        run = client.get(base).json()
        assert {entry["logical_path"].split("/")[-1] for entry in run["deliverables"]} == set(FIXTURE["expected_files"])
        assert all(entry["file_id"] == entry["artifact_id"] for entry in run["deliverables"])
        folders = client.get(base + "/file-tree").json()["directories"]
        assert {(folder["group"], folder["name"]) for folder in folders} == {
            ("deliverables", "results"), ("work", "reviews"), ("work", "intermediate"),
        }
        assert client.get(base.replace(project, "default")).status_code == 404
        with ZipFile(BytesIO(client.get(base + "/bundle").content)) as bundle:
            candidates = json.loads(bundle.read("results/v1-candidates.json"))
            assert sum(len(row["genomes"]) for row in candidates) == FIXTURE["expected_assembly_records"]
            assert sum(len(row["evidence"]["publications"]) for row in candidates) == FIXTURE["expected_strain_publications"]
            assert all("缺少对应研究领域和菌株的表型证据" in row["missing"] for row in candidates)
            assert bundle.testzip() is None


def test_project_private_upload_checked_versioned_and_isolated(tmp_path):
    with TestClient(create_app(Settings(tmp_path))) as client:
        project = client.post("/api/projects", json={"name": "Private tables"}).json()["project_id"]
        source = f"/api/projects/{project}/datasets"
        upload = lambda name, content: client.post(source, params={"name": name}, content=content,
                                                   headers={"Content-Type": "application/octet-stream"})
        raw = b"a\tb\n1\t\n1\t\n"
        response = upload("project.tsv", raw)
        assert response.status_code == 201, response.text
        version = response.json()
        assert version["visibility"] == "project_private" and not version["training_eligible"]
        assert version["quality"]["duplicate_rows"] == 1 and version["quality"]["missing_cells"] == 1
        assert upload("project.tsv", raw).json()["dataset_id"] == version["dataset_id"]
        assert upload("project.tsv", b"a\tb\n2\t3\n").json()["version"] == 2
        assert upload("unsafe.json", b'{"row":[1]}').status_code == 422
        download = f"{source}/{version['dataset_id']}/download"
        assert client.get(download).content == raw
        assert client.get(download.replace(project, "default")).status_code == 404
        assert "project.tsv" not in client.get("/api/science/datasets").text


def test_static_svg_strips_active_formats():
    simple = b'<svg xmlns="http://www.w3.org/2000/svg"><rect height="5" width="10"/></svg>'
    assert b"rect" in safe_svg(simple)
    for markup in (b'<script/>', b'<rect onload="action()"/>', b'<rect fill="url(https://example.org/x)"/>',
                   b'<foreignObject/>'):
        with pytest.raises(FilePolicyError):
            safe_svg(simple.replace(b"</svg>", markup + b"</svg>"))

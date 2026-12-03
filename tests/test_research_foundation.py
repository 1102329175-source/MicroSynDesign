import asyncio
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
import os
import stat
import sqlite3
from types import SimpleNamespace
from time import monotonic, sleep
from zipfile import ZipFile

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from backend.agents.runner import AgentRun
from backend.config import ROOT, Settings
from backend.database import copy_workspace, migrate_v1, SCHEMA_VERSION
from backend.llm.client import ModelError
from backend.main import create_app
from backend.research_files import ResearchFiles, atomic_write, safe_component
from backend.scientific_data import ScientificCatalogue
from backend.schemas import Strain
from backend.store import Store
from backend.tools.knowledge import catalog
from backend.tools.research import DatasetRef, inspect_dataset
from scripts.evaluate_literature import evaluate


def test_science_ingestion_provenance_and_immutable_version(tmp_path):
    science = ScientificCatalogue(tmp_path)
    raw = (ROOT / "data/science/bacdive-identities.json").read_bytes()
    first = science.ingest(raw)
    assert first["status"] == "imported" and first["records"] == 8
    assert science.ingest(raw)["status"] == "duplicate"
    with pytest.raises(ValueError, match="immutable"):
        science.ingest(raw + b"\n")
    invalid = json.loads(raw)
    del invalid["source"]["licence"]
    with pytest.raises(ValidationError):
        science.ingest(json.dumps(invalid).encode())
    rows = science.query("strain_records")
    assert {row["accession"] for row in rows} == {"DSM 20081", "DSM 20074", "DSM 20174", "DSM 20481"}
    assert all(row["source"]["licence"] == "CC BY 4.0" and row["sha256"] == sha256(raw).hexdigest() for row in rows)
    assert [r["status"] for r in science.ingestion_runs(first["dataset_id"])] == ["failed", "duplicate", "imported"]
    with pytest.raises(ValidationError):
        Strain.model_validate(rows[0])
    assert len(catalog()) == 10 and all(s.is_simulation for s in catalog())
    args = DatasetRef(dataset_id=first["dataset_id"], version=first["version"])
    assert inspect_dataset({"science": science}, args).verified
    with closing(science.connect()) as conn, conn:
        conn.execute("UPDATE scientific_records SET data=json_set(data,'$.name','unexpected') WHERE entity='strain_records'")
    assert not inspect_dataset({"science": science}, args).verified


def test_v1_artifacts_survive_migration_and_allow_two_of_one_kind(tmp_path):
    path = tmp_path / "microsyn.sqlite3"
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.row_factory = sqlite3.Row
        migrate_v1(conn, tmp_path)
        conn.execute("PRAGMA user_version=1")
        conn.execute("INSERT INTO sessions(session_id,title,project_id) VALUES ('session','Test','default')")
        conn.execute("INSERT INTO tasks VALUES ('task','session','completed','{}','2026-12-03',NULL)")
        conn.execute("INSERT INTO artifacts VALUES ('original','task',NULL,'report','Report','old.md','2026-12-03')")
    db = Store(tmp_path)
    with db.connect(write=True) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        conn.execute("INSERT INTO artifacts VALUES ('second','task',NULL,'report','Second','new.md','2026-12-03')")
        assert conn.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0] == 2
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    assert len(list((tmp_path / "backups").glob("before-v2-*"))) == 1


def research_task(client, session):
    submitted = client.post(f"/api/sessions/{session}/tasks", json={
        "task_kind": "literature_review", "user_requirement": "核对公开群落方法的证据及适用范围。",
    })
    assert submitted.status_code == 202, submitted.text
    task_id = submitted.json()["task_id"]
    payload = None
    deadline = monotonic() + 12
    while monotonic() < deadline:
        result = client.get(f"/api/tasks/{task_id}/runtime")
        assert result.status_code == 200, result.text
        payload = result.json()
        if payload["task"]["task_status"] != "running":
            break
        sleep(.1)
    assert payload["task"]["task_status"] == "completed", payload
    return task_id, payload


def test_literature_task_executes_tools_and_reviews_before_publication(tmp_path):
    settings = Settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        session = client.post("/api/sessions").json()["session_id"]
        task_id, runtime = research_task(client, session)
        result = runtime["task"]["intermediate_results"]
        research = result["research"]
        assert result["execution_plan"]["route"] == "research"
        assert research["audit"]["revision"] == 1
        assert research["audit"]["summary"]["counts"] == {"metadata_and_abstract": 4, "full_text": 1}
        assert {x["pmids"][0] for x in research["audit"]["citations"]} == {"39478084", "39478083", "40408146", "30082706"}
        assert research["retrieval"]["retrieval"] == "local"
        assert [s["name"] for s in research["skills"]] == ["literature-review", "citation-verification"]
        assert "Figure 1b,d" in runtime["task"]["final_report"]
        evaluation = evaluate(runtime)
        assert evaluation["score"] == evaluation["max_score"] == 7
        assert not evaluation["training_eligible"]
        calls = [call for run in runtime["runs"] for call in run["tool_calls"]]
        assert all(call["status"] == "completed" for call in calls)
        assert {"search_literature", "read_literature", "validate_citation", "create_artifact", "plot_chart"} <= {
            call["tool_name"] for call in calls}
        files = [a for a in runtime["artifacts"] if a["kind"] == "research_file"]
        assert len(files) == 6 and all(a["run_id"] for a in files)
        assert all("text" not in call["arguments"] for call in calls if call["tool_name"] == "write_file")
        root = f"/api/projects/default/runs/{task_id}"
        with ZipFile(BytesIO(client.get(root + "/bundle").content)) as bundle:
            assert "report.md" in bundle.namelist()
            assert "results/v1-evidence.csv" in bundle.namelist()
            assert bundle.read("figures/v1-evidence-levels.png").startswith(b"\x89PNG")
            assert len(json.loads(bundle.read("manifest.json"))["tool_calls"]) == len(calls)
        assert (tmp_path / "projects/default/runs" / task_id / "manifest.json").exists()

    with TestClient(create_app(settings)) as client:
        assert client.get(f"/api/tasks/{task_id}/runtime").json() == runtime
    restored = tmp_path / "restored"
    copy_workspace(tmp_path, restored, restore=True)
    assert (restored / "projects/default/runs" / task_id / "report.md").is_file()
    assert len(ResearchFiles(Store(restored)).list(task_id)) == 6


def test_workspace_upload_versions_download_and_project_scope(tmp_path):
    with TestClient(create_app(Settings(tmp_path))) as client:
        sid = client.post("/api/sessions").json()["session_id"]
        task_id, _ = research_task(client, sid)
        base = f"/api/projects/default/runs/{task_id}"
        headers = {"Content-Type": "application/octet-stream"}
        url = base + "/files?name=notes.csv"
        post = lambda data: client.post(url, content=data, headers=headers)
        first = post(b"note\none\n").json()
        assert post(b"note\none\n").json() == first
        second = post(b"note\ntwo\n").json()
        assert (first["version"], second["version"]) == (1, 2)
        exact = base + "/files/" + first["file_id"]
        assert client.get(exact).content == b"note\none\n"
        assert client.get(exact + "/preview").json()["rows"] == [["note"], ["one"]]
        other = client.post("/api/projects", json={"name": "Other"}).json()["project_id"]
        assert client.get(exact.replace("/default/", f"/{other}/")).status_code == 404
        for unsafe in ("..%2Fnotes.csv", "NUL.txt", "notes.exe", "notes.svg", "notes.png"):
            assert client.post(base + "/files?name=" + unsafe, content=b"bad", headers=headers).status_code == 422
        assert post(b"x" * (2 * 1024 * 1024 + 1)).status_code == 413


def test_workspace_rejects_directory_links_and_scoped_tools(tmp_path, monkeypatch):
    db = Store(tmp_path / "workspace")
    session = db.create_session()["session_id"]
    task_id = db.start(session, "Task", "demo").task_id
    run = AgentRun("literature", {"task_id": task_id}, lambda _: None, None)
    with pytest.raises(ModelError, match="仅可在研究任务"):
        asyncio.run(run.invoke("list_datasets"))
    run = AgentRun("strain", {"task_id": task_id, "research_mode": True}, lambda _: None, None)
    with pytest.raises(ModelError, match="未注册"):
        asyncio.run(run.invoke("read_text", {"file_id": task_id}))
    files = ResearchFiles(db)
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        (db.root / "projects").symlink_to(outside, target_is_directory=True)
    except OSError:
        path_type = type(db.root)
        original = path_type.lstat

        def reparse_directory(path, *args, **kwargs):
            if path == db.root / "projects":
                return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
            return original(path, *args, **kwargs)

        monkeypatch.setattr(path_type, "lstat", reparse_directory)
    with pytest.raises(ValueError, match="工作区拒绝"):
        files.write(task_id, "inputs/notes.txt", b"checked", "user-upload")
    assert not list(outside.iterdir())


def test_workspace_refuses_hardlinks(tmp_path):
    outside = tmp_path / "original.txt"
    outside.write_bytes(b"original")
    alias = tmp_path / "linked.txt"
    os.link(outside, alias)
    with pytest.raises(ValueError, match="工作区拒绝"):
        atomic_write(alias, b"changed")
    assert outside.read_bytes() == b"original"


def test_reviewed_pdf_tool_reads_only_a_task_attachment(tmp_path):
    from pypdf import PdfWriter

    db = Store(tmp_path)
    task_id = db.start(db.create_session()["session_id"], "PDF", "demo").task_id
    source = PdfWriter()
    source.add_blank_page(200, 200)
    payload = BytesIO()
    source.write(payload)
    files = ResearchFiles(db)
    pdf = files.write(task_id, "inputs/notes.pdf", payload.getvalue(), "user-upload")
    events = []
    run = AgentRun("literature", {"task_id": task_id, "research_mode": True, "research_files": files}, events.append, None)
    result = asyncio.run(run.invoke("read_pdf", {"file_id": pdf["file_id"]}))
    assert not result.text.strip() and not result.truncated
    assert [item["event"] for item in events] == ["tool_started", "tool_completed"]


def test_skills_discover_import_confirm_and_disable(tmp_path):
    with TestClient(create_app(Settings(tmp_path))) as client:
        route = "/api/research/skills"
        raw = "---\nname: note-review\ndescription: Review notes\nmetadata:\n  version: '1.1'\nallowed-tools: read_text\n---\nReview the note."
        records = client.get(route).json()
        assert {r["name"] for r in records} == {"literature-review", "citation-verification"}
        added = client.post(route, json={"content": raw})
        assert added.status_code == 201 and not added.json()["enabled"] and not added.json()["tools"]
        activation = route + "/note-review/1.1"
        assert client.patch(activation, json={"enabled": True}).status_code == 422
        assert client.patch(activation, json={"enabled": True, "confirmed": True}).json()["enabled"]
        assert not client.patch(activation, json={"enabled": False}).json()["enabled"]
        assert client.post(route, json={"content": raw + "\nDifferent"}).status_code == 422

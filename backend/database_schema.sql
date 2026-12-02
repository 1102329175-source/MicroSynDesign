CREATE TABLE IF NOT EXISTS sessions (session_id TEXT PRIMARY KEY, title TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions,
    status TEXT NOT NULL, data TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_run_per_session ON tasks(session_id) WHERE status='running';
CREATE INDEX IF NOT EXISTS session_tasks ON tasks(session_id,created_at);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks, kind TEXT NOT NULL, data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS task_events ON events(task_id,id);

CREATE TABLE projects (
    project_id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
ALTER TABLE sessions ADD COLUMN project_id TEXT REFERENCES projects;
ALTER TABLE sessions ADD COLUMN updated_at TEXT;
CREATE INDEX project_sessions ON sessions(project_id,updated_at);
CREATE TRIGGER session_project_required BEFORE INSERT ON sessions WHEN NEW.project_id IS NULL
BEGIN SELECT RAISE(ABORT,'project is required'); END;
CREATE TRIGGER session_project_required_update BEFORE UPDATE OF project_id ON sessions WHEN NEW.project_id IS NULL
BEGIN SELECT RAISE(ABORT,'project is required'); END;
ALTER TABLE tasks ADD COLUMN launch TEXT;
ALTER TABLE events ADD COLUMN event_uid TEXT;
CREATE UNIQUE INDEX event_delivery ON events(task_id,event_uid) WHERE event_uid IS NOT NULL;

CREATE TABLE messages (
    message_id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions,
    task_id TEXT REFERENCES tasks, role TEXT NOT NULL CHECK(role IN ('user','assistant')),
    message_type TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL,
    UNIQUE(task_id,role),
    FOREIGN KEY(task_id,session_id) REFERENCES tasks(task_id,session_id)
);
CREATE UNIQUE INDEX task_session_pair ON tasks(task_id, session_id);
CREATE INDEX session_messages ON messages(session_id,created_at);

CREATE TABLE agent_runs (
    run_id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks, agent_name TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending','running','completed','failed','cancelled','skipped')),
    input_snapshot TEXT NOT NULL DEFAULT '{}', output_snapshot TEXT NOT NULL DEFAULT '{}',
    detail TEXT NOT NULL DEFAULT '', started_at TEXT, finished_at TEXT, duration_ms INTEGER, error TEXT
);
CREATE INDEX task_runs ON agent_runs(task_id,agent_name);
CREATE TABLE tool_calls (
    call_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES agent_runs, tool_name TEXT NOT NULL,
    arguments TEXT NOT NULL DEFAULT '{}', result_summary TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL CHECK(status IN ('running','completed','failed','cancelled')),
    started_at TEXT, finished_at TEXT, duration_ms INTEGER, error TEXT
);
CREATE INDEX run_calls ON tool_calls(run_id);
CREATE TABLE artifacts (
    artifact_id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks,
    run_id TEXT REFERENCES agent_runs, kind TEXT NOT NULL, name TEXT NOT NULL,
    path TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(task_id,kind)
);
CREATE INDEX artifact_runs ON artifacts(run_id);
CREATE TABLE strains (strain_id TEXT PRIMARY KEY, is_simulation INTEGER NOT NULL CHECK(is_simulation=1), data TEXT NOT NULL);
CREATE TABLE literature (paper_id TEXT PRIMARY KEY, data TEXT NOT NULL, curated INTEGER NOT NULL CHECK(curated IN (0,1)));
CREATE TABLE task_strains (task_id TEXT NOT NULL REFERENCES tasks, strain_id TEXT NOT NULL REFERENCES strains, PRIMARY KEY(task_id,strain_id));
CREATE TABLE task_literature (task_id TEXT NOT NULL REFERENCES tasks, paper_id TEXT NOT NULL REFERENCES literature, PRIMARY KEY(task_id,paper_id));

CREATE VIEW communities AS
SELECT t.task_id, json_extract(p.value,'$.community_id') AS community_id, p.value AS snapshot,
       json_extract(t.data,'$.intermediate_results.scoring_config') AS scoring_snapshot,
       json_extract(t.data,'$.intermediate_results.literature') AS evidence_snapshot, t.created_at
FROM tasks t, json_each(t.data,'$.intermediate_results.plans') p WHERE t.status='completed';

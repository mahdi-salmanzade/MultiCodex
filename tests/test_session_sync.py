"""Exercise real SQLite merges in disposable homes, without launching agents."""

import importlib.util
import contextlib
import io
import json
from pathlib import Path
import plistlib
import sqlite3
import tempfile
import unittest
from unittest import mock

SPEC = importlib.util.spec_from_file_location(
    "session_sync", Path(__file__).resolve().parents[1] / "tools/session_sync.py")
sync = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sync)


class SessionSync(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.homes = [self.root / "default", self.root / "work"]
        self.folder = self.root / "sync"
        for home in self.homes:
            home.mkdir()
            (home / "sessions").mkdir()
            (home / "auth.json").write_text(home.name + " credentials")
            with sqlite3.connect(home / "state_5.sqlite") as db:
                db.executescript('''
                    CREATE TABLE projects (id TEXT PRIMARY KEY, name TEXT, updated_at_ms INTEGER);
                    CREATE TABLE threads (id TEXT PRIMARY KEY, rollout_path TEXT, title TEXT,
                        updated_at_ms INTEGER, archived INTEGER DEFAULT 0,
                        project_id TEXT REFERENCES projects(id));
                    CREATE TABLE remote_control_enrollments (account_id TEXT);
                ''')
                db.execute("INSERT INTO remote_control_enrollments VALUES (?)", (home.name,))
            with sqlite3.connect(home / "thread_history_1.sqlite") as db:
                db.executescript('''
                    CREATE TABLE thread_turns (thread_id TEXT, turn_id TEXT, status TEXT,
                        PRIMARY KEY(thread_id,turn_id));
                    CREATE TABLE thread_items (thread_id TEXT, turn_id TEXT, item_id TEXT,
                        item_json TEXT, updated_at_ordinal INTEGER,
                        PRIMARY KEY(thread_id,turn_id,item_id));
                    CREATE TABLE thread_history_projection_state (thread_id TEXT PRIMARY KEY,
                        next_rollout_ordinal INTEGER, next_rollout_byte_offset INTEGER);
                ''')

    def seed(self, home, thread_id):
        path = home / "sessions" / (thread_id + ".jsonl")
        path.write_text('{"type":"session_meta"}\n')
        with sqlite3.connect(home / "state_5.sqlite") as db:
            db.execute("INSERT INTO projects VALUES (?,?,?)", (thread_id, "project", 1))
            db.execute("INSERT INTO threads VALUES (?,?,?,?,?,?)",
                       (thread_id, str(path), "chat " + thread_id, 1, 0, thread_id))
        with sqlite3.connect(home / "thread_history_1.sqlite") as db:
            db.execute("INSERT INTO thread_turns VALUES (?,?,?)", (thread_id, "turn", "completed"))
            db.execute("INSERT INTO thread_items VALUES (?,?,?,?,?)",
                       (thread_id, "turn", "item", '{"text":"hello"}', 1))
            db.execute("INSERT INTO thread_history_projection_state VALUES (?,?,?)", (thread_id, 2, 42))
        return path

    def rows(self, home, table, *, history=False):
        path = home / ("thread_history_1.sqlite" if history else "state_5.sqlite")
        with sqlite3.connect(path) as db:
            return db.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()

    def run_sync(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return sync.sync_once(*self.homes, self.folder)

    def test_two_way_import_includes_history_projects_and_preserves_accounts(self):
        paths = [self.seed(home, home.name) for home in self.homes]
        contents = [p.read_bytes() for p in paths]
        result = self.run_sync()
        self.assertEqual(result["history_threads"], 2)
        for table in ("threads", "projects"):
            self.assertEqual(self.rows(self.homes[0], table), self.rows(self.homes[1], table))
            self.assertEqual(len(self.rows(self.homes[0], table)), 2)
        for table in ("thread_turns", "thread_items", "thread_history_projection_state"):
            self.assertEqual(self.rows(self.homes[0], table, history=True),
                             self.rows(self.homes[1], table, history=True))
        for home in self.homes:
            self.assertEqual((home / "auth.json").read_text(), home.name + " credentials")
            self.assertEqual(self.rows(home, "remote_control_enrollments"), [(home.name,)])
            with sqlite3.connect(home / "state_5.sqlite") as db:
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual([p.read_bytes() for p in paths], contents)
        self.assertTrue((self.folder / "backup/complete.json").is_file())
        with sqlite3.connect(self.folder / "backup/0-state_5.sqlite") as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM threads").fetchone()[0], 1)
        result = self.run_sync()
        self.assertEqual(result["metadata_writes"], 0)
        self.assertEqual(result["history_threads"], 0)

    def test_updates_in_either_app_without_timestamp_change(self):
        self.seed(self.homes[0], "chat")
        self.run_sync()
        for home in reversed(self.homes):
            with sqlite3.connect(home / "state_5.sqlite") as db:
                db.execute("UPDATE threads SET title=?", (home.name,))
            self.run_sync()
            for peer in self.homes:
                self.assertEqual(self.rows(peer, "threads")[0][2], home.name)

    def test_history_progress_copies_new_and_updated_messages_both_ways(self):
        self.seed(self.homes[0], "chat")
        self.run_sync()
        for index, home in enumerate(reversed(self.homes), 3):
            with sqlite3.connect(home / "thread_history_1.sqlite") as db:
                db.execute("UPDATE thread_items SET item_json=?,updated_at_ordinal=?", (home.name, index))
                db.execute("UPDATE thread_turns SET status=?", (home.name,))
                db.execute("UPDATE thread_history_projection_state SET next_rollout_ordinal=?", (index,))
            self.run_sync()
            self.assertEqual(self.rows(self.homes[0], "thread_items", history=True),
                             self.rows(self.homes[1], "thread_items", history=True))
            self.assertEqual(self.rows(self.homes[0], "thread_turns", history=True),
                             self.rows(self.homes[1], "thread_turns", history=True))

    def test_archive_uses_existing_rollout_at_new_location(self):
        path = self.seed(self.homes[0], "chat")
        self.run_sync()
        archived = self.homes[0] / "archived_sessions"
        archived.mkdir()
        path.rename(archived / path.name)
        with sqlite3.connect(self.homes[0] / "state_5.sqlite") as db:
            db.execute("UPDATE threads SET rollout_path=?,archived=1", (str(archived / path.name),))
        self.run_sync()
        self.assertEqual(self.rows(self.homes[1], "threads")[0][4], 1)
        self.assertTrue(Path(self.rows(self.homes[1], "threads")[0][1]).is_file())

    def test_schema_mismatch_stops_before_any_import(self):
        self.seed(self.homes[0], "chat")
        with sqlite3.connect(self.homes[1] / "thread_history_1.sqlite") as db:
            db.execute("ALTER TABLE thread_items ADD COLUMN new_field TEXT")
        with self.assertRaisesRegex(ValueError, "Different thread_items schemas"):
            self.run_sync()
        self.assertEqual(self.rows(self.homes[1], "threads"), [])
        self.assertFalse((self.folder / "backup").exists())

    def add_attachments(self, home, *, legacy=False):
        with sqlite3.connect(home / "state_5.sqlite") as db:
            db.executescript('''
                CREATE TABLE thread_attachments (
                    id TEXT PRIMARY KEY,
                    thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
                    attachment_type TEXT NOT NULL, identity_key TEXT NOT NULL,
                    payload TEXT NOT NULL, created_at INTEGER NOT NULL,
                    UNIQUE (thread_id, attachment_type, identity_key));
                CREATE TABLE thread_read_receipts (thread_id TEXT PRIMARY KEY, revision TEXT);
                CREATE TABLE thread_dynamic_tools (
                    thread_id TEXT REFERENCES threads(id) ON DELETE CASCADE,
                    position INTEGER, name TEXT, PRIMARY KEY (thread_id, position));
            ''')
            if legacy:
                db.execute("ALTER TABLE thread_attachments RENAME COLUMN attachment_type TO artifact_type")
                db.execute("ALTER TABLE thread_attachments RENAME TO thread_artifacts")

    def test_attachment_records_sync_both_ways_but_read_receipts_stay_local(self):
        for home in self.homes:
            self.add_attachments(home)
            self.seed(home, home.name)
            with sqlite3.connect(home / "state_5.sqlite") as db:
                db.execute("INSERT INTO thread_attachments VALUES (?, ?, 'file', 'key', ?, 1)",
                           (home.name + "-id", home.name, home.name))
                db.execute("INSERT INTO thread_read_receipts VALUES (?, 'read')", (home.name,))
        self.run_sync()
        self.assertEqual(self.rows(self.homes[0], "thread_attachments"),
                         self.rows(self.homes[1], "thread_attachments"))
        for home in self.homes:
            self.assertEqual(len(self.rows(home, "thread_attachments")), 2)
            self.assertEqual(self.rows(home, "thread_read_receipts"), [(home.name, "read")])
        self.assertEqual(self.run_sync()["metadata_writes"], 0)

    def test_same_attachment_with_different_local_ids_keeps_each_id_and_syncs_edits(self):
        self.seed(self.homes[0], "chat")
        self.run_sync()
        for home in self.homes:
            self.add_attachments(home)
            with sqlite3.connect(home / "state_5.sqlite") as db:
                db.execute("INSERT INTO thread_attachments VALUES (?, 'chat', 'file', 'key', 'start', 1)",
                           (home.name + "-id",))
        self.assertEqual(self.run_sync()["metadata_writes"], 0)
        for home in reversed(self.homes):
            with sqlite3.connect(home / "state_5.sqlite") as db:
                db.execute("UPDATE thread_attachments SET payload = ?", (home.name,))
            self.assertEqual(self.run_sync()["metadata_writes"], 1)
            for peer in self.homes:
                self.assertEqual(self.rows(peer, "thread_attachments"),
                                 [(peer.name + "-id", "chat", "file", "key", home.name, 1)])
            result = self.run_sync()
            self.assertEqual(result["metadata_writes"], 0)
            self.assertEqual(result["conflicts_resolved"], 0)

    def test_legacy_artifacts_still_sync(self):
        for home in self.homes:
            self.add_attachments(home, legacy=True)
        self.seed(self.homes[0], "chat")
        with sqlite3.connect(self.homes[0] / "state_5.sqlite") as db:
            db.execute("INSERT INTO thread_artifacts VALUES ('id', 'chat', 'file', 'key', 'old', 1)")
        self.run_sync()
        self.assertEqual(self.rows(self.homes[0], "thread_artifacts"),
                         self.rows(self.homes[1], "thread_artifacts"))

    def test_attachment_migration_mismatch_stops_before_any_import(self):
        for home in self.homes:
            self.add_attachments(home)
        with sqlite3.connect(self.homes[0] / "state_5.sqlite") as db:
            db.execute("ALTER TABLE thread_attachments ADD COLUMN new_field TEXT")
        self.seed(self.homes[0], "chat")
        with self.assertRaisesRegex(ValueError, "Different thread_attachments schemas"):
            self.run_sync()
        self.assertEqual(self.rows(self.homes[1], "thread_items", history=True), [])
        self.assertFalse((self.folder / "backup").exists())

    def test_missing_rollout_defers_thread_and_its_dependents(self):
        for home in self.homes:
            self.add_attachments(home)
        path = self.seed(self.homes[0], "chat")
        self.seed(self.homes[0], "other")
        with sqlite3.connect(self.homes[0] / "state_5.sqlite") as db:
            db.execute("INSERT INTO thread_attachments VALUES ('id', 'chat', 'file', 'key', 'data', 1)")
            db.execute("INSERT INTO thread_dynamic_tools VALUES ('chat', 1, 'tool')")
        path.unlink()
        self.run_sync()
        self.assertEqual([r[0] for r in self.rows(self.homes[1], "threads")], ["other"])
        for table in ("thread_dynamic_tools", "thread_attachments"):
            self.assertEqual(self.rows(self.homes[1], table), [])
        path.touch()
        self.run_sync()
        for table in ("threads", "thread_dynamic_tools", "thread_attachments"):
            self.assertEqual(self.rows(self.homes[0], table), self.rows(self.homes[1], table))

    def test_compressed_rollout_still_syncs(self):
        path = self.seed(self.homes[0], "chat")
        path.rename(path.with_name(path.name + ".zst"))
        self.run_sync()
        self.assertEqual(self.rows(self.homes[1], "threads")[0][1], str(path.resolve()))

    def test_agent_logs_are_trimmed(self):
        self.seed(self.homes[0], "chat")
        self.folder.mkdir()
        log = self.folder / "agent.log"
        log.write_bytes(b"x" * (sync.LOG_LIMIT + 1))
        self.run_sync()
        self.assertEqual(log.stat().st_size, 0)

    def test_simultaneous_metadata_changes_choose_latest(self):
        self.seed(self.homes[0], "chat")
        self.run_sync()
        for index, home in enumerate(self.homes, 2):
            with sqlite3.connect(home / "state_5.sqlite") as db:
                db.execute("UPDATE threads SET title=?,updated_at_ms=?", (home.name, index))
        result = self.run_sync()
        self.assertEqual(result["conflicts_resolved"], 1)
        self.assertEqual(self.rows(self.homes[0], "threads")[0][2], "work")

    def write_sidebar(self, home, projects, assignments=(), projectless=()):
        state = {"other-setting": home.name,
                 "local-projects": {pid: {"id": pid, "name": name, "rootPaths": [root],
                                          "createdAt": 1, "updatedAt": 1}
                                    for pid, name, root in projects},
                 "project-order": [pid for pid, _, _ in projects],
                 "thread-project-assignments": {t: {"projectKind": "local", "projectId": p}
                                                for t, p in assignments},
                 "projectless-thread-ids": list(projectless)}
        (home / sync.GLOBAL_STATE).write_text(json.dumps(state))

    def read_sidebar(self, home):
        return json.loads((home / sync.GLOBAL_STATE).read_text())

    def sidebar_sync(self, running=()):
        with mock.patch.object(sync, "app_running", lambda home: home.name in running):
            return self.run_sync()

    def test_sidebar_projects_match_by_folder_across_different_ids(self):
        self.write_sidebar(self.homes[0], [("local-a", "Shared", "/tmp/shared"),
                                           ("local-b", "Only default", "/tmp/default")],
                           [("t1", "local-a"), ("t2", "local-b")], ["t3"])
        self.write_sidebar(self.homes[1], [("uuid-a", "Shared", "/tmp/shared"),
                                           ("uuid-c", "Only work", "/tmp/work")],
                           [("t4", "uuid-a"), ("t5", "uuid-c")])
        result = self.sidebar_sync()
        self.assertEqual(result["sidebar_writes"], 2)
        views = [sync.sidebar(self.read_sidebar(h)) for h in self.homes]
        self.assertEqual(views[0], views[1])
        work = self.read_sidebar(self.homes[1])
        self.assertEqual(len(work["local-projects"]), 3)
        self.assertEqual(work["thread-project-assignments"]["t1"]["projectId"], "uuid-a")
        self.assertEqual(work["project-order"][:2], ["uuid-a", "uuid-c"])
        self.assertEqual(work["projectless-thread-ids"], ["t3"])
        self.assertEqual(work["other-setting"], "work")
        self.assertTrue((self.folder / "backup/1-codex-global-state.json").is_file())
        self.assertEqual(self.sidebar_sync()["sidebar_writes"], 0)

    def test_sidebar_waits_for_an_open_app_and_catches_up_after_it_quits(self):
        self.write_sidebar(self.homes[0], [("local-a", "A", "/tmp/a")], [("t1", "local-a")])
        self.write_sidebar(self.homes[1], [])
        result = self.sidebar_sync(running={"work"})
        self.assertEqual(result["sidebar_waiting_for_quit"], [str(self.homes[1])])
        self.assertEqual(self.read_sidebar(self.homes[1])["local-projects"], {})
        self.assertFalse((self.folder / "sidebar-baseline.json").exists())
        self.sidebar_sync()
        self.assertEqual(self.read_sidebar(self.homes[1])["thread-project-assignments"]["t1"]["projectId"],
                         "local-a")

    def test_sidebar_removals_and_moves_sync_both_ways(self):
        self.write_sidebar(self.homes[0], [("local-a", "A", "/tmp/a"), ("local-b", "B", "/tmp/b")],
                           [("t1", "local-a"), ("t2", "local-b")])
        self.write_sidebar(self.homes[1], [])
        self.sidebar_sync()
        work = self.read_sidebar(self.homes[1])
        del work["local-projects"]["local-b"]
        work["project-order"].remove("local-b")
        del work["thread-project-assignments"]["t2"]
        work["thread-project-assignments"]["t1"] = {"projectKind": "local", "projectId": "local-a"}
        work["projectless-thread-ids"] = []
        (self.homes[1] / sync.GLOBAL_STATE).write_text(json.dumps(work))
        default = self.read_sidebar(self.homes[0])
        del default["thread-project-assignments"]["t1"]
        default["projectless-thread-ids"] = ["t1"]
        (self.homes[0] / sync.GLOBAL_STATE).write_text(json.dumps(default))
        self.sidebar_sync()
        for home in self.homes:
            state = self.read_sidebar(home)
            self.assertEqual(list(state["local-projects"]), ["local-a"])
            self.assertNotIn("t2", state["thread-project-assignments"])
            self.assertEqual(state["projectless-thread-ids"], ["t1"])

    def test_sidebar_does_not_copy_account_backed_project_fields(self):
        self.write_sidebar(self.homes[0], [("local-a", "A", "/tmp/a")])
        self.write_sidebar(self.homes[1], [])
        state = self.read_sidebar(self.homes[0])
        state["local-projects"]["local-a"]["chatGptBacking"] = {"accountId": "default-account"}
        (self.homes[0] / sync.GLOBAL_STATE).write_text(json.dumps(state))
        self.sidebar_sync()
        self.assertNotIn("chatGptBacking", self.read_sidebar(self.homes[1])["local-projects"]["local-a"])

    def move_sidebar_to_database(self, home, **changes):
        """Mimic Codex's own migration, which leaves the old JSON file behind."""
        state = dict(self.read_sidebar(home), **changes)
        with contextlib.closing(sqlite3.connect(home / sync.GLOBAL_DATABASE)) as db, db:
            db.execute("CREATE TABLE settings (scope TEXT NOT NULL, key TEXT NOT NULL, "
                       "value TEXT NOT NULL, PRIMARY KEY (scope, key)) WITHOUT ROWID")
            db.executemany("INSERT INTO settings VALUES ('global', ?, ?)",
                           [(k, json.dumps(v)) for k, v in state.items()])
            db.execute("INSERT INTO settings VALUES ('atom', 'local-projects', '\"private\"')")
            db.execute("PRAGMA user_version = 1")

    def settings(self, home):
        with contextlib.closing(sqlite3.connect(home / sync.GLOBAL_DATABASE)) as db:
            return {(s, k): json.loads(v) for s, k, v in db.execute("SELECT * FROM settings")}

    def test_sidebar_database_replaces_the_frozen_json_file(self):
        for home in self.homes:
            self.write_sidebar(home, [("local-a", "A", "/tmp/a")])
        frozen = [(h / sync.GLOBAL_STATE).read_bytes() for h in self.homes]
        self.sidebar_sync()
        project = {"id": "local-b", "name": "Bé", "rootPaths": ["/tmp/b"], "createdAt": 1, "updatedAt": 1}
        self.move_sidebar_to_database(self.homes[0], **{
            "local-projects": {**self.read_sidebar(self.homes[0])["local-projects"], "local-b": project},
            "thread-project-assignments": {"t1": {"projectKind": "local", "projectId": "local-b"}}})
        self.move_sidebar_to_database(self.homes[1])
        self.assertEqual(self.sidebar_sync()["sidebar_writes"], 1)
        work = self.settings(self.homes[1])
        self.assertEqual(work["global", "local-projects"]["local-b"], project)
        self.assertEqual(work["global", "thread-project-assignments"]["t1"]["projectId"], "local-b")
        self.assertEqual(work["global", "other-setting"], "work")
        self.assertEqual(work["atom", "local-projects"], "private")
        self.assertEqual(frozen, [(h / sync.GLOBAL_STATE).read_bytes() for h in self.homes])
        with contextlib.closing(sqlite3.connect(self.folder / "backup/1-codex-global-state.sqlite")) as db:
            saved = json.loads(db.execute("SELECT value FROM settings WHERE scope='global' "
                                          "AND key='local-projects'").fetchone()[0])
        self.assertEqual(list(saved), ["local-a"])
        self.assertEqual(self.sidebar_sync()["sidebar_writes"], 0)

    def test_sidebar_syncs_between_a_database_and_an_older_json_file(self):
        self.write_sidebar(self.homes[0], [("local-a", "A", "/tmp/a")])
        self.move_sidebar_to_database(self.homes[0])
        self.write_sidebar(self.homes[1], [("local-b", "B", "/tmp/b")])
        self.assertEqual(self.sidebar_sync()["sidebar_writes"], 2)
        self.assertEqual(len(self.settings(self.homes[0])["global", "local-projects"]), 2)
        self.assertEqual(len(self.read_sidebar(self.homes[1])["local-projects"]), 2)

    def test_sidebar_database_is_left_alone_if_its_app_opens_during_the_write(self):
        self.write_sidebar(self.homes[0], [("local-a", "A", "/tmp/a")])
        self.write_sidebar(self.homes[1], [])
        for home in self.homes:
            self.move_sidebar_to_database(home)
        with mock.patch.object(sync, "app_running", side_effect=[False, True]):
            result = self.run_sync()
        self.assertEqual(result["sidebar_waiting_for_quit"], [str(self.homes[1])])
        self.assertEqual(self.settings(self.homes[1])["global", "local-projects"], {})
        self.assertFalse((self.folder / "sidebar-baseline.json").exists())
        self.assertEqual(self.sidebar_sync()["sidebar_writes"], 1)

    def test_unknown_sidebar_database_version_is_reported_not_written(self):
        for home in self.homes:
            self.write_sidebar(home, [(home.name, home.name, "/tmp/" + home.name)])
            self.move_sidebar_to_database(home)
        with contextlib.closing(sqlite3.connect(self.homes[1] / sync.GLOBAL_DATABASE)) as db, db:
            db.execute("PRAGMA user_version = 2")
        before = [self.settings(h) for h in self.homes]
        with self.assertRaisesRegex(ValueError, "Unsupported sidebar database"):
            self.sidebar_sync()
        self.assertEqual(before, [self.settings(h) for h in self.homes])

    def test_running_apps_are_told_apart_by_their_data_directory(self):
        official = f"{self.root}/ChatGPT.app/Contents/MacOS/ChatGPT"
        data = "/Users/me/Library/Application Support/MultiCodex"
        work, other = Path("/profiles/work"), Path("/profiles/workshop")
        cases = (
            (official, {sync.DEFAULT_HOME}),
            (f"{self.root}/Codex.app/Contents/MacOS/Codex", {sync.DEFAULT_HOME}),
            (f"{official} --user-data-dir={data}/work", {work}),
            # Started with a link, which follows the directory on the command line.
            (f"{official} --user-data-dir={data}/work codex://threads/abc", {work}),
            (f"/Users/me/Applications/Codex work.app/Contents/MacOS/ChatGPT --user-data-dir={data}/work --flag", {work}),
            (f"{official} --user-data-dir={data}/workshop codex://threads/work", {other}),
        )
        for command, running in cases:
            with self.subTest(command=command):
                result = mock.Mock(returncode=0, stdout=command + "\n")
                with mock.patch.object(sync.subprocess, "run", return_value=result):
                    found = {home for home in (sync.DEFAULT_HOME, work, other) if sync.app_running(home)}
                self.assertEqual(found, running)

    def test_classic_can_stay_open_during_a_sidebar_sync(self):
        contents = self.root / "ChatGPT.app/Contents"
        contents.mkdir(parents=True)
        (contents / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "com.openai.chat"}))
        result = mock.Mock(returncode=0, stdout=f"{contents}/MacOS/ChatGPT\n")
        with mock.patch.object(sync.subprocess, "run", return_value=result):
            self.assertFalse(sync.app_running(sync.DEFAULT_HOME))
            result.stdout += f"{self.root}/Codex.app/Contents/MacOS/ChatGPT\n"
            self.assertTrue(sync.app_running(sync.DEFAULT_HOME))

    def test_launch_agent_runs_same_pair_every_15_seconds(self):
        plist = sync.agent_plist("test", Path("/repo/tools/session_sync.py"), *self.homes, self.folder)
        self.assertEqual(plist["StartInterval"], 15)
        self.assertTrue(plist["RunAtLoad"])
        self.assertIn("sync", plist["ProgramArguments"])
        self.assertEqual(plist["Umask"], 0o077)


if __name__ == "__main__":
    unittest.main()

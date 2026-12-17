"""Remote sync, the claude.ai import, the nightly read, version history and "still true".

Temp folders only. The cloud store and Claude are replaced by fakes; nothing leaves the machine.
"""
import json
import os
import sys
import tempfile
import time
import unittest
import zipfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hippocampus import cloud, digest, imports, index, review, search, store, web  # noqa: E402
from hippocampus.config import Paths  # noqa: E402

INDEX = "# Memory\n\n## About\n\n## Projects\n"


class FakeKV:
    def __init__(self):
        self.data = {}

    def put(self, key, text):
        self.data[key] = text

    def keys(self, prefix):
        return sorted(k for k in self.data if k.startswith(prefix))

    def get(self, key):
        return self.data[key]

    def delete(self, key):
        del self.data[key]


def transcript(path: Path, prompts: list[str], reply: str = "Done.", age: float = 3 * 3600) -> None:
    lines = []
    for i, p in enumerate(prompts):
        lines.append(json.dumps({"type": "user", "message": {"role": "user", "content": p},
                                 "timestamp": "2026-01-0%dT10:00:00Z" % (i + 1), "cwd": "/home/x/site", "entrypoint": "cli"}))
    lines.append(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": reply}]},
                             "timestamp": "2026-01-09T10:00:00Z", "cwd": "/home/x/site"}))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    old = time.time() - age
    os.utime(path, (old, old))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.paths = Paths(memory_dir=root / "memory", projects_dir=root / "projects", data_dir=root / "data")
        self.paths.memory_dir.mkdir(parents=True)
        self.paths.data_dir.mkdir()
        self.paths.index_file.write_text(INDEX, encoding="utf-8")
        self.conf = {"namespace_id": "x"}
        (self.paths.data_dir / "remote.json").write_text(json.dumps(self.conf), encoding="utf-8")
        self.kv = FakeKV()

    def tearDown(self):
        self.tmp.cleanup()

    def cloud_save(self, name, body="A fact worth keeping.", section="", stamp="2026-01-01T00:00:00Z"):
        self.kv.put(f"inbox:{stamp}:{name}", json.dumps(
            {"name": name, "description": f"about {name}", "type": "project", "body": body, "section": section,
             "reason": "the user asked"}))


class SyncTest(Base):
    def test_cloud_save_with_a_section_goes_straight_in(self):
        self.cloud_save("robot", section="Projects")
        got = cloud.pull(self.paths, self.conf, self.kv)
        self.assertEqual(got["saved"], 1)
        self.assertTrue((self.paths.memory_dir / "robot.md").exists())
        self.assertEqual(self.kv.keys("inbox:"), [])

    def test_cloud_save_without_a_section_waits_in_the_inbox_not_the_cloud(self):
        self.cloud_save("robot")                                  # the bug this replaced: skipped for ever
        code, lines = cloud.sync(self.paths, "pull", self.kv)
        self.assertEqual(code, 0)
        self.assertEqual([i["name"] for i in store.list_inbox(self.paths)], ["robot"])
        self.assertIn("section", store.list_inbox(self.paths)[0]["reason"])
        self.assertEqual(self.kv.keys("inbox:"), [])
        self.assertFalse((self.paths.memory_dir / "robot.md").exists())

    def test_same_note_changed_in_both_places_is_not_overwritten(self):
        store.save(self.paths, "robot", "about robot", "project", "Version one.", section="Projects")
        cloud.push(self.paths, self.conf, self.kv)
        store.edit(self.paths, "robot", "about robot", "Edited on the laptop.")
        self.cloud_save("robot", body="Edited in the cloud.")
        got = cloud.pull(self.paths, self.conf, self.kv)
        self.assertEqual(got["conflicts"], ["robot"])
        self.assertIn("Edited on the laptop.", (self.paths.memory_dir / "robot.md").read_text(encoding="utf-8"))
        waiting = store.list_inbox(self.paths)[0]
        self.assertIn("Edited in the cloud.", waiting["body"])
        self.assertIn("computer and in a cloud", waiting["reason"])

    def test_unchanged_note_takes_the_cloud_version_and_two_saves_do_not_clash(self):
        store.save(self.paths, "robot", "about robot", "project", "Version one.", section="Projects")
        cloud.push(self.paths, self.conf, self.kv)
        self.cloud_save("robot", body="Cloud two.", stamp="2026-01-01T00:00:00Z")
        self.cloud_save("robot", body="Cloud three.", stamp="2026-01-02T00:00:00Z")
        got = cloud.pull(self.paths, self.conf, self.kv)
        self.assertEqual((got["saved"], got["conflicts"]), (2, []))
        self.assertIn("Cloud three.", (self.paths.memory_dir / "robot.md").read_text(encoding="utf-8"))

    def test_inbox_on_queues_everything(self):
        store.set_inbox(self.paths, True)
        self.cloud_save("robot", section="Projects")
        self.assertEqual(cloud.pull(self.paths, self.conf, self.kv)["queued"], 1)

    def test_broken_item_is_reported_and_kept(self):
        self.kv.put("inbox:2026:bad", "not json")
        code, lines = cloud.sync(self.paths, "pull", self.kv)
        self.assertEqual(code, 1)                                 # a scheduled task must show this as failed
        self.assertTrue(any(l.startswith("FAILED") for l in lines))
        self.assertEqual(self.kv.keys("inbox:"), ["inbox:2026:bad"])
        self.assertTrue(cloud.needs_attention(cloud.status(self.paths)))

    def test_push_holds_back_a_note_with_a_secret_and_hides_its_index_line(self):
        store.save(self.paths, "plain", "a plain note", "project", "Nothing secret here.", section="Projects")
        store.save(self.paths, "keys", "where keys are", "reference", "api_key = abcd1234efgh5678ijkl", section="Projects")
        code, lines = cloud.sync(self.paths, "push", self.kv)
        sent = json.loads(self.kv.get("bundle"))
        self.assertEqual(list(sent["files"]), ["plain.md"])
        self.assertNotIn("keys.md", sent["index"])
        self.assertEqual(code, 1)
        self.assertEqual(cloud.status(self.paths)["held_back"][0]["name"], "keys")
        (self.paths.data_dir / "remote.json").write_text(json.dumps({"namespace_id": "x", "allow": ["keys"]}))
        code, _ = cloud.sync(self.paths, "push", self.kv)
        self.assertEqual((code, len(json.loads(self.kv.get("bundle"))["files"])), (0, 2))

    def test_secret_check_leaves_ordinary_notes_alone(self):
        for ordinary in ("Ask for the API key before deploying.", "token: see the password manager",
                         "The password policy is 12 characters.", "tracking 552448451101", "sk-learn is installed"):
            self.assertEqual(cloud.secret_reason(ordinary), "", ordinary)
        for secret in ("ghp_" + "a1B2" * 9, "-----BEGIN RSA PRIVATE KEY-----", "password: hunter2hunter2x",
                       "https://x.example/cal.ics?token=abcdefghijklmnop1234"):
            self.assertTrue(cloud.secret_reason(secret), secret)

    def test_push_is_skipped_when_nothing_changed(self):
        store.save(self.paths, "plain", "a plain note", "project", "Nothing secret here.", section="Projects")
        self.assertTrue(cloud.push(self.paths, self.conf, self.kv)["uploaded"])
        self.assertFalse(cloud.push(self.paths, self.conf, self.kv)["uploaded"])
        store.edit(self.paths, "plain", "a plain note", "Now it says more.")
        self.assertTrue(cloud.push(self.paths, self.conf, self.kv)["uploaded"])

    def test_summaries_are_uploaded_only_when_shared(self):
        digest.save(self.paths, {"sessions": {"s1": {"ts": date.today().isoformat() + "T10:00:00Z", "project": "site",
                                                      "title": "t", "summary": "Fixed the nav."}}, "seen": {}})
        cloud.push(self.paths, self.conf, self.kv)
        self.assertNotIn("sessions", json.loads(self.kv.get("bundle")))
        digest.set_sharing(self.paths, True)
        cloud.push(self.paths, self.conf, self.kv)
        self.assertEqual(json.loads(self.kv.get("bundle"))["sessions"][0]["summary"], "Fixed the nav.")

    def test_not_set_up_does_nothing(self):
        (self.paths.data_dir / "remote.json").unlink()
        self.assertEqual(cloud.sync(self.paths, "both", self.kv)[0], 2)
        self.assertFalse(cloud.request_push(self.paths))
        self.assertEqual(self.kv.data, {})

    def test_push_soon_gives_way_to_a_later_request(self):
        store.save(self.paths, "plain", "a plain note", "project", "Text.", section="Projects")
        self.assertEqual(cloud.push_soon(self.paths, wait=0, kv=self.kv), 0)
        self.assertIn("bundle", self.kv.data)


class ImportTest(Base):
    def export(self) -> Path:
        chats = [
            {"uuid": "abc-1", "name": "Tide tables", "chat_messages": [
                {"sender": "human", "created_at": "2026-02-01T09:00:00Z", "text": "When is low tide at the pier?"},
                {"sender": "assistant", "created_at": "2026-02-01T09:00:05Z",
                 "content": [{"type": "text", "text": "Low tide is at 6:40 in the morning."}]}]},
            {"uuid": "abc-2", "name": "Empty", "chat_messages": []},
            "not a conversation",
        ]
        target = Path(self.tmp.name) / "export.zip"
        with zipfile.ZipFile(target, "w") as archive:
            archive.writestr("conversations.json", json.dumps(chats))
            archive.writestr("users.json", json.dumps([{"email": "someone@example.com"}]))
        return target

    def test_import_makes_chats_searchable_and_is_repeatable(self):
        got = imports.run(self.paths, self.export())
        self.assertEqual((got["added"], got["empty"]), (1, 1))
        db = index.connect(self.paths)
        index.refresh_sessions(self.paths, db)
        hits = search.search(db, "low tide pier", "sessions")["sessions"]
        self.assertEqual(hits[0]["project"], imports.LABEL)
        self.assertEqual(hits[0]["title"], "Tide tables")
        db.close()
        again = imports.run(self.paths, self.export())
        self.assertEqual((again["added"], again["unchanged"]), (0, 1))
        stored = "".join(p.read_text(encoding="utf-8") for p in index.imported_dir(self.paths).rglob("*.jsonl"))
        self.assertNotIn("someone@example.com", stored)           # only the conversations file is read

    def test_bad_exports_are_refused_plainly(self):
        with self.assertRaises(imports.ImportError_):
            imports.run(self.paths, Path(self.tmp.name) / "missing.zip")
        empty = Path(self.tmp.name) / "other.zip"
        with zipfile.ZipFile(empty, "w") as archive:
            archive.writestr("readme.txt", "hello")
        with self.assertRaises(imports.ImportError_):
            imports.run(self.paths, empty)


class NightlyTest(Base):
    def test_summary_and_a_quoted_draft_reach_the_inbox_when_it_is_on(self):
        store.set_inbox(self.paths, True)
        transcript(self.paths.projects_dir / "p" / "one.jsonl",
                   ["Always deploy the site with the preview flag first please", "now fix the nav bar on phones"])

        def runner(prompt):
            self.assertIn("preview flag", prompt)
            return json.dumps({"sessions": {"s1": "Fixed the phone nav bar and deployed."}, "memories": [
                {"session": "s1", "name": "deploy-preview-first", "description": "Deploy with the preview flag first",
                 "type": "feedback", "body": "Deploy with the preview flag first.\nWhy: asked.",
                 "quote": "Always deploy the site with the preview flag first please"},
                {"session": "s1", "name": "made-up", "description": "d", "type": "feedback", "body": "b",
                 "quote": "words the person never typed anywhere"}]})

        got = digest.run(self.paths, runner=runner)
        self.assertEqual((got["sessions"], got["drafts"]), (1, ["deploy-preview-first"]))
        self.assertEqual(digest.recent(self.paths, 99999)[0]["summary"], "Fixed the phone nav bar and deployed.")
        self.assertEqual(digest.recent(self.paths, 99999)[0]["project"], "site")
        [item] = store.list_inbox(self.paths)
        self.assertIn("You said", item["reason"])
        self.assertEqual(store.list_memories(self.paths), [])     # a draft is never saved straight into memory
        self.assertEqual(digest.run(self.paths, runner=runner)["sessions"], 0)      # read once

    def test_with_the_inbox_off_a_quoted_note_is_saved_under_the_section_for_its_kind(self):
        store.save(self.paths, "known", "already known", "feedback", "Body.", section="About")
        transcript(self.paths.projects_dir / "p" / "one.jsonl", ["Always deploy the site with the preview flag first please"])
        quote = "Always deploy the site with the preview flag first please"
        note = {"session": "s1", "description": "Deploy with the preview flag first", "body": "Preview first.", "quote": quote}
        reply = json.dumps({"sessions": {"s1": "Deployed."}, "memories": [
            {**note, "name": "deploy-preview-first", "type": "feedback"}, {**note, "name": "no-place", "type": "project"}]})
        got = digest.run(self.paths, runner=lambda p: reply)
        self.assertEqual(got["drafts"], ["deploy-preview-first", "no-place"])
        saved = store.find_memory(self.paths, "deploy-preview-first")
        self.assertIn(quote, saved["body"])                       # where it came from stays with the note
        self.assertEqual(store.index_map(self.paths)[saved["file"]]["section"], "About")
        self.assertEqual([i["name"] for i in store.list_inbox(self.paths)], ["no-place"])   # no section to go by: it waits

    def test_rejected_drafts_do_not_come_back_and_a_known_subject_gets_the_detail_added(self):
        store.save(self.paths, "known", "already known", "feedback", "Body.", section="About")
        store.propose(self.paths, "nope", "d", "feedback", "b")
        store.reject(self.paths, "nope")
        transcript(self.paths.projects_dir / "p" / "one.jsonl", ["Please remember that I prefer short answers always"])
        quote = "Please remember that I prefer short answers always"
        reply = json.dumps({"sessions": {"s1": "Talked."}, "memories": [
            {"session": "s1", "name": n, "description": "d", "type": "feedback", "body": "Short answers.", "quote": quote}
            for n in ("known", "nope")]})
        self.assertEqual(digest.run(self.paths, runner=lambda p: reply)["drafts"], ["known"])
        known = store.find_memory(self.paths, "known")
        self.assertTrue(known["body"].startswith("Body."))
        self.assertIn("Short answers.", known["body"])
        self.assertEqual(known["description"], "already known")
        self.assertEqual(len(store.list_memories(self.paths)), 1)

    def test_a_draft_on_an_existing_subject_joins_that_note(self):
        store.save(self.paths, "chem101-final-prep", "CHEM 101 final exam prep plan", "project", "Plan: labs first.",
                   section="About")
        transcript(self.paths.projects_dir / "p" / "one.jsonl", ["Remember the chem final moved to Friday at noon"])
        quote = "Remember the chem final moved to Friday at noon"
        base = {"session": "s1", "type": "project", "quote": quote}
        reply = json.dumps({"sessions": {"s1": "Talked."}, "memories": [
            {**base, "name": "chem-final-date", "description": "d", "body": "Final is Friday noon.",
             "into": "chem101-final-prep"}]})
        self.assertEqual(digest.run(self.paths, runner=lambda p: reply)["drafts"], ["chem101-final-prep"])
        self.assertIn("Final is Friday noon.", store.find_memory(self.paths, "chem101-final-prep")["body"])
        self.assertIsNone(store.find_memory(self.paths, "chem-final-date"))

    def test_a_draft_that_looks_like_an_existing_subject_is_saved_for_the_tidy_up(self):
        store.save(self.paths, "chem101-final-prep", "CHEM 101 final exam prep plan", "project", "Plan.", section="About")
        transcript(self.paths.projects_dir / "p" / "one.jsonl", ["Remember I scored 80 on the chem practice final"])
        quote = "Remember I scored 80 on the chem practice final"
        reply = json.dumps({"sessions": {"s1": "Talked."}, "memories": [
            {"session": "s1", "name": "chem101-practice-score", "description": "practice final score",
             "type": "project", "body": "Scored 80.", "quote": quote}]})
        digest.run(self.paths, runner=lambda p: reply)
        self.assertEqual(store.list_inbox(self.paths), [])          # nothing waits on the user
        self.assertIsNotNone(store.find_memory(self.paths, "chem101-practice-score"))   # consolidate folds it in

    def test_failed_batch_is_left_for_next_time_and_ignored_sessions_are_skipped(self):
        transcript(self.paths.projects_dir / "p" / "one.jsonl", ["a prompt that is long enough to count"])
        transcript(self.paths.projects_dir / "p" / "old.jsonl", ["a prompt that is long enough to count"],
                   age=(digest.RECENT_DAYS + 2) * 86400)

        def broken(prompt):
            raise digest.patterns.ScanError("no claude")

        got = digest.run(self.paths, runner=broken)
        self.assertEqual((got["sessions"], len(got["failures"])), (0, 1))
        self.assertEqual([p.stem for p in digest.pending(self.paths, digest.load(self.paths))], ["one"])

    def test_disagreeing_notes_show_in_the_health_check_until_one_changes(self):
        store.save(self.paths, "launch-date", "robot launch date plan", "project", "Launch is in March.", section="Projects")
        store.save(self.paths, "launch-plan", "robot launch date plan and budget", "project", "Launch is in May.", section="Projects")
        calls = []

        def runner(prompt):
            calls.append(prompt)
            return json.dumps({"disagree": [{"pair": "p1", "what": "March in one, May in the other."}]})

        self.assertEqual(digest.check_disagreements(self.paths, runner)["found"], 1)
        report = review.review(self.paths)
        self.assertEqual(report["disagreements"][0]["what"], "March in one, May in the other.")
        self.assertIn("DISAGREE", review.format_review(report))
        digest.check_disagreements(self.paths, runner)
        self.assertEqual(len(calls), 1)                           # the same pair is not asked about twice
        store.edit(self.paths, "launch-plan", "robot launch date plan and budget", "Launch is in March.")
        self.assertEqual(review.review(self.paths)["disagreements"], [])

    def test_dismissed_disagreement_stays_away(self):
        store.save(self.paths, "a-plan", "robot launch date plan", "project", "March.", section="Projects")
        store.save(self.paths, "b-plan", "robot launch date plan too", "project", "May.", section="Projects")
        digest.check_disagreements(self.paths, lambda p: json.dumps({"disagree": [{"pair": "p1", "what": "Dates differ."}]}))
        key = review.review(self.paths)["disagreements"][0]["key"]
        self.assertTrue(review.dismiss_disagreement(self.paths, key))
        self.assertEqual(review.review(self.paths)["disagreements"], [])


class StoreExtrasTest(Base):
    def test_still_true_clears_stale_and_keeps_the_text(self):
        store.save(self.paths, "old-plan", "a plan from 2020-01-01", "project", "Decided 2020-01-01.", section="Projects")
        self.assertEqual(len(review.review(self.paths)["stale"]), 1)
        store.mark_reviewed(self.paths, "old-plan")
        self.assertEqual(review.review(self.paths)["stale"], [])
        mem = store.find_memory(self.paths, "old-plan")
        self.assertEqual((mem["body"].strip(), mem["type"]), ("Decided 2020-01-01.", "project"))
        store.mark_reviewed(self.paths, "old-plan")
        self.assertEqual(mem["raw"].count("reviewed:"), 1)
        self.assertEqual(store.find_memory(self.paths, "old-plan")["raw"].count("reviewed:"), 1)

    def test_history_lists_earlier_versions_and_restore_brings_one_back(self):
        store.save(self.paths, "note", "first", "project", "Version one.", section="Projects")
        store.edit(self.paths, "note", "second", "Version two.")
        [old] = store.history(self.paths, "note")
        self.assertEqual((old["description"], old["body"].strip()), ("first", "Version one."))
        store.restore(self.paths, "note", old["id"])
        self.assertEqual(store.find_memory(self.paths, "note")["body"].strip(), "Version one.")
        self.assertIn("first", self.paths.index_file.read_text(encoding="utf-8"))
        self.assertEqual([v["body"].strip() for v in store.history(self.paths, "note")], ["Version two."])
        with self.assertRaises(ValueError):
            store.restore(self.paths, "note", "../../elsewhere.md")

    def test_search_points_at_linked_notes(self):
        store.save(self.paths, "boat", "the boat project", "project", "Hull repairs. See [[trailer]].", section="Projects")
        store.save(self.paths, "trailer", "the trailer", "project", "Needs new tyres.", section="Projects")
        db = index.connect(self.paths)
        index.refresh_memories(self.paths, db)
        found = search.add_related(search.search(db, "hull", "memories", vault=str(self.paths.memory_dir)),
                                   store.list_memories(self.paths))
        self.assertEqual(found["memories"][0]["related"], ["trailer"])
        self.assertIn("linked notes: trailer", search.format_results(found, "hull"))
        starts = search.search(db, "repair tyre", "memories", vault=str(self.paths.memory_dir))
        self.assertEqual(len(starts["memories"]), 2)
        db.close()

    def test_trim_profile_only_clears_browser_extras(self):
        profile = self.paths.data_dir / "window"
        (profile / "Default" / "Cache").mkdir(parents=True)
        (profile / "Default" / "Cache" / "x").write_text("x")
        (profile / "Default" / "Preferences").write_text("{}")
        self.assertEqual(web.trim_profile(profile), 1)
        self.assertTrue((profile / "Default" / "Preferences").exists())
        self.assertFalse((profile / "Default" / "Cache").exists())
        self.assertEqual(web.trim_profile(self.paths.memory_dir), 0)


if __name__ == "__main__":
    unittest.main()

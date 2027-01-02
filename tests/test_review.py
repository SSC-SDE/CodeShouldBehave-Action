import io
import json
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import run_review as runner
from summary import render

BASE, HEAD, UPDATED = "1" * 40, "2" * 40, "3" * 40
REPO = "Example/synthetic"


def event(action="opened", head=HEAD):
    return {"repository": {"id": 100, "full_name": REPO, "private": False}, "action": action,
            "pull_request": {"base": {"repo": {"id": 100, "private": False}, "sha": BASE},
                             "head": {"repo": {"id": 100, "private": False}, "sha": head}}}


def documents(base=BASE, head=HEAD, *, outcome="SUCCESS_WITH_FINDINGS", incomplete=False):
    poison = 'f|@target/[x](https://invalid.example)<img>\n::error::.rs'
    index = {"schema": "csb-local-review-v1", "generated_by": {"name": "csb", "version": "0.2.0-rc.6"},
             "baseline": base, "proposal": head, "incomplete": incomplete,
             "coverage": {**dict.fromkeys(("indexed", "failed", "excluded", "deferred", "unsupported"), 0),
                          "indexed": 3, "enumeration_complete": True}}
    review = {"schema": index["schema"], "baseline": base, "proposal": head, "warnings": [],
              "files": [{"path": poison, "notes": []}], "architecture": {
                  "before": [{"path": "core.rs", "oid": "a"}, {"path": "old.rs", "oid": "b"}],
                  "after": [{"path": "core.rs", "oid": "c"}, {"path": "new.rs", "oid": "d"},
                            {"path": poison, "oid": "e"}],
                  "edges": [{"from": "core.rs", "to": "old.rs", "status": "removed", "name": "old"},
                            {"from": "core.rs", "to": "new.rs", "status": "added", "name": "new"}]}}
    canonical = {"selected_baseline": base, "effective_baseline": base, "proposal": head, "truncated": False,
                 "outcome": outcome, "findings": [{"claim": "branch_or_loop_syntax_changed", "classification": "VERIFIED",
                                                   "evidence": [{"path": poison}]},
                                                  {"claim": "signature_changed", "classification": "VERIFIED",
                                                   "evidence": [{"path": "core.rs"}]}]}
    return index, review, canonical


class ReviewTests(unittest.TestCase):
    def select(self, data, event_name="pull_request"):
        return runner.select(event_name, "https://github.com", REPO, data)

    def test_open_synchronize_reopen_pin_event_commits(self):
        for action, head in (("opened", HEAD), ("synchronize", UPDATED), ("reopened", UPDATED)):
            self.assertEqual(self.select(event(action, head)), runner.Comparison(REPO, BASE, head))
        for invalid in ("refs/heads/main", "--upload-pack=bad", "a" * 39, "ab\n"):
            with self.assertRaises(runner.ReviewError):
                self.select(event(head=invalid))
        with self.assertRaises(runner.ReviewError):
            self.select(event(), "pull_request_target")

    def test_private_and_fork_fail_before_engine_execution(self):
        def must_not_run(*args):
            self.fail("An excluded PR reached the engine")
        data = event()
        data["pull_request"]["head"]["repo"]["id"] = 99
        code, text = self.run_event(data, must_not_run)
        self.assertEqual(code, 0)
        self.assertIn("Fork pull requests are not reviewed", text)
        data["repository"]["private"] = True
        code, text = self.run_event(data, must_not_run)
        self.assertEqual(code, 0)
        self.assertIn("qualified public scope", text)
        data = event()
        data["pull_request"]["base"]["repo"]["id"] = 99
        code, text = self.run_event(data, must_not_run)
        self.assertEqual(code, 1)
        self.assertIn("Review failed", text)

    def test_summary_is_bounded_and_does_not_copy_attacker_markdown(self):
        text, failed = render(*documents(), BASE, HEAD)
        self.assertFalse(failed)
        for expected in (BASE, HEAD, "**Added (2):**", "**Removed (1):**", "**Modified (1):**",
                         "**Added relations (1):**", "**Removed relations (1):**", "A branch or loop changed",
                         "Function signature changed", "Not determined", "label omitted"):
            self.assertIn(expected, text)
        for forbidden in ("untouched-secret-sentinel", "https://invalid.example", "@target", "<img>", "::error::"):
            self.assertNotIn(forbidden, text)
        with self.assertRaises(ValueError):
            render(*documents(), BASE, UPDATED)

    def test_incomplete_evidence_overrides_success_without_exposing_messages(self):
        for key, value, expected in (
            ("warnings", ["untouched-secret-sentinel"], "Comparison warnings: 1"),
            ("notes", ["patch omitted: untouched-secret-sentinel"], "Files with review notes: 1"),
            ("truncated", True, "Finding limit reached"),
        ):
            with self.subTest(key=key):
                index, review, canonical = documents(outcome="SUCCESS_NO_FINDINGS")
                canonical["findings"] = []
                review["architecture"].update(before=[], after=[], edges=[])
                target = {"warnings": review, "notes": review["files"][0], "truncated": canonical}[key]
                target[key] = value
                text, failed = render(index, review, canonical, BASE, HEAD)
                self.assertFalse(failed)
                self.assertIn("Incomplete coverage", text.split("<details>")[0])
                self.assertIn(expected, text)
                self.assertNotIn("No change detected", text)
                self.assertNotIn("untouched-secret-sentinel", text)
                target[key] = "false"
                with self.assertRaises(ValueError):
                    render(index, review, canonical, BASE, HEAD)

    def test_one_sided_static_evidence_stays_a_candidate(self):
        docs = documents(incomplete=True)
        graph = docs[1]["architecture"]
        graph["before"][0]["calls"] = ["old"]
        graph["before"][1]["definitions"] = ["old"]
        graph["after"][0]["calls"] = ["new"]
        graph["after"][1]["definitions"] = ["new"]
        for row in graph["edges"]:
            row["status"] = "unknown"
        text, failed = render(*docs, BASE, HEAD)
        self.assertFalse(failed)
        self.assertIn("**Added candidates (1):** `core.rs` → `new.rs`", text)
        self.assertIn("**Removed candidates (1):** `core.rs` → `old.rs`", text)
        self.assertNotIn("**Added relations", text)
        self.assertNotIn("**Removed relations", text)

    def test_comment_only_edit_is_not_a_modified_component(self):
        docs = documents(outcome="SUCCESS_NO_FINDINGS")
        before = {"path": "core.rs", "oid": "a", "definitions": ["dispatch"], "calls": []}
        docs[1]["architecture"].update(before=[before], after=[dict(before, oid="b")], edges=[])
        docs[2]["findings"] = []
        text, failed = render(*docs, BASE, HEAD)
        self.assertFalse(failed)
        self.assertNotIn("**Modified", text)
        self.assertIn("Other content edits: 1", text)
        self.assertNotIn("Review first:", text)
        self.assertNotIn("compatibility", text)

    def test_no_change_unsupported_incomplete_and_failure_are_distinct(self):
        for outcome, expected, failed in (
            ("SUCCESS_NO_FINDINGS", "no static findings", False), ("LIMITED", "Incomplete coverage", False),
            ("UNSUPPORTED", "Unsupported input", False), ("PARTIAL_FAILURE", "Partial engine failure", True),
            ("FAILED", "Review failed", True),
        ):
            docs = documents(outcome=outcome)
            docs[1]["architecture"].update(before=[], after=[], edges=[])
            docs[2]["findings"] = []
            text, code = render(*docs, BASE, HEAD)
            self.assertIn(expected, text)
            self.assertEqual(failed, code)
            self.assertEqual("No change detected" in text, outcome == "SUCCESS_NO_FINDINGS")

    def test_guard_sequence_is_visible_and_pinned_to_verified_symbols(self):
        docs = documents(incomplete=True)
        record = ("<div class='trace' data-entry='submit' data-target='save' data-condition='!valid(x)' "
                  "data-exit='Err(Blank)' data-blank='true' data-old='()' data-new='Ok(())' data-receiver=''>")
        docs[0]["guard_record"] = record
        for finding in docs[2]["findings"]:
            finding["evidence"][0]["symbol"] = "core.rs::function_item:submit:1:0"
        text, _ = render(*docs, BASE, HEAD)
        self.assertIn("Blank input no longer reaches `save`", text)
        self.assertIn("now returns a `Result`", text)
        self.assertIn("Incomplete coverage", text.split("<details>")[0])
        self.assertEqual(text.count("<details>"), text.count("</details>"))
        self.assertNotIn("<details open", text)
        self.assertIn("\n\n```mermaid\nsequenceDiagram", text)
        visible, extra = text.split("<details>", 1)
        self.assertLess(visible.index("Review first:"), visible.index("```mermaid"))
        self.assertLess(visible.index("\n```\n"), visible.index("**Build time**"))
        self.assertIn("**Runtime**", visible)
        self.assertIn("Compare inputs", extra)
        self.assertIn("**Optimistic:**", extra)
        self.assertIn("**Pessimistic:**", extra)
        self.assertNotIn("S->>T", visible.split("After · Same input")[1])
        docs[0]["guard_record"] = record.replace("data-blank='true'", "data-blank='false'").replace("Err(Blank)", "false")
        generic, _ = render(*docs, BASE, HEAD)
        self.assertIn("can now skip `save`", generic)
        self.assertIn("Return early", generic)
        self.assertNotIn("Blank", generic)
        self.assertNotIn("Result", generic)
        self.assertIn("Nonblank input", text)
        self.assertNotIn("!valid(x)", text)
        for unsafe in ("save\nend", "save`@org", "save;click", "save</details>"):
            docs[0]["guard_record"] = record.replace("save", unsafe)
            self.assertNotIn("```mermaid", render(*docs, BASE, HEAD)[0])
        docs[0]["guard_record"] = record
        docs[2]["findings"][0]["classification"] = "UNKNOWN"
        self.assertNotIn("```mermaid", render(*docs, BASE, HEAD)[0])

    def test_links_require_the_current_repository_and_revision(self):
        url = f"https://example.github.io/synthetic/reports/{HEAD}/"
        for candidate in (url.replace(HEAD, BASE), url + ")\n@org", url.replace("example.", "other."), ""):
            text, _ = render(*documents(), BASE, HEAD, REPO, candidate)
            self.assertNotIn("Open interactive report", text)
            self.assertIn(f"/compare/{BASE}..{HEAD}", text)
        text, _ = render(*documents(), BASE, HEAD, REPO, url)
        self.assertIn(f"[Open interactive report →]({url})", text)
        self.assertNotIn("/compare/", text)
        failed, _ = render(*documents(outcome="FAILED"), BASE, HEAD, REPO, url)
        self.assertNotIn(url, failed)

    def test_real_process_deadline_and_engine_failure_clean_temporary_data(self):
        for args, phrase in ((["import time; time.sleep(20)"], "timed out"),
                             (["raise SystemExit(23)"], "failed;")):
            roots = []

            def analyze(root, _selected, _machine):
                roots.append(root)
                (root / "temporary-source").write_text("synthetic")
                runner.execute([sys.executable, "-c", *args], directory=root, env={},
                               timeout=0.2 if "time" in args[0] else 5, stage="Engine")
                self.fail("Engine failure not propagated")

            code, text = self.run_event(event(), analyze)
            self.assertEqual(code, 1)
            self.assertIn(phrase, text)
            self.assertTrue(roots and not roots[0].exists())
            self.assertNotIn("Architecture changes", text)

    def test_cleanup_on_success_uses_new_head(self):
        roots = []

        def analyze(root, selected, _machine):
            roots.append(root)
            return documents(selected.base, selected.head)

        code, text = self.run_event(event("synchronize", UPDATED), analyze)
        self.assertEqual(code, 0)
        self.assertIn(UPDATED, text)
        self.assertNotIn(HEAD, text)
        self.assertTrue(roots and not roots[0].exists())

    def test_review_pack_rejects_unsafe_names_and_unexpected_members(self):
        for name in ("../index.json", "/index.json", "source.txt", "index.json"):
            stream = io.BytesIO()
            with tarfile.open(fileobj=stream, mode="w:") as archive:
                member = tarfile.TarInfo(name)
                member.size = 2
                archive.addfile(member, io.BytesIO(b"{}"))
            stream.seek(0)
            with self.assertRaises(runner.ReviewError):
                runner.read_report(stream)

    def run_event(self, data, analyze):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "event.json"
            path.write_text(json.dumps(data))
            out = io.StringIO()
            env = {"GITHUB_EVENT_PATH": str(path), "GITHUB_EVENT_NAME": "pull_request",
                   "GITHUB_SERVER_URL": "https://github.com", "GITHUB_REPOSITORY": REPO}
            with patch.object(sys, "platform", "linux"), patch.object(runner.platform, "machine", return_value="x86_64"):
                with patch.object(os, "getuid", return_value=1000), patch.object(sys, "stderr", io.StringIO()):
                    code = runner.entry(out, env, analyze, render)
            return code, out.getvalue()

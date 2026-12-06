"""brainkit tests. No dependencies: python -m unittest discover -s tests

All fixtures are synthetic. A few cases use Turkish text on purpose, because case and diacritic
folding and suffix-tolerant matching are features of the tokenizer and the routing table.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from brainkit import agents, brain, cost, gates, hooks, pathmap, rag, routing, setup, vault  # noqa: E402
from brainkit.config import Config  # noqa: E402
from brainkit.textutil import chunk_markdown, fold, split_frontmatter, tokenize  # noqa: E402

ROUTING_TEMPLATE = setup.TEMPLATES / "project" / "orchestrator" / "ROUTING_TABLE.md"


def _dir_link(link: Path, target: Path) -> bool:
    """Points link at target: a junction on Windows (no privilege needed), a symlink elsewhere."""
    try:
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
        else:
            os.symlink(target, link, target_is_directory=True)
    except (OSError, subprocess.CalledProcessError):
        return False
    return True


def _short_name(path: Path) -> str | None:
    """The Windows 8.3 spelling of path, or None when the path has none (8.3 names off on the volume)."""
    import ctypes

    buf = ctypes.create_unicode_buffer(1024)
    n = ctypes.windll.kernel32.GetShortPathNameW(str(path), buf, len(buf))
    short = buf.value if 0 < n < len(buf) else ""
    return short if short and short.lower() != os.path.realpath(path).lower() else None


class Temp(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.proj = self.tmp / "project"
        self.proj.mkdir()
        self.vault_dir = self.tmp / "vault"
        os.environ["BRAINKIT_ROOT"] = str(self.proj)

    def tearDown(self):
        os.environ.pop("BRAINKIT_ROOT", None)
        self._tmp.cleanup()

    def write(self, rel: str, text: str) -> Path:
        p = self.proj / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def cfg(self, **over) -> Config:
        data = {"project": "demo"}
        data.update(over)
        (self.proj / "brainkit.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return Config(self.proj)

    def with_vault(self) -> Config:
        proj_dir, _ = vault.install_template(setup.TEMPLATES / "vault", self.vault_dir, "demo")
        return self.cfg(vault=str(self.vault_dir), vault_project_dir=proj_dir.name)


class TextTests(unittest.TestCase):
    def test_fold_and_stem(self):
        # Turkish: dotted capital I, dotless i and suffixes fold to one stem.
        self.assertEqual(fold("GÜVENLİK Açığı"), "guvenlik acigi")
        self.assertEqual(tokenize("Kurulumda kurulumu KURULUM ve bir"), ["kurul", "kurul", "kurul"])
        # English: stopwords dropped, plural and singular share the 5-letter stem.
        self.assertEqual(tokenize("Payments and the payment"), ["payme", "payme"])

    def test_frontmatter(self):
        fm, body, start = split_frontmatter("---\nid: x-001\naliases: [a, \"b c\"]\ntags:\n  - T1\n---\n# Head\ntext\n")
        self.assertEqual(fm["id"], "x-001")
        self.assertEqual(fm["aliases"], ["a", "b c"])
        self.assertEqual(fm["tags"], ["T1"])
        self.assertEqual(start, 7)
        self.assertTrue(body.startswith("# Head"))

    def test_chunk_lines_and_headings(self):
        text = "# A\n\none\n\n## B\n\n" + ("a long line of text " * 20 + "\n") * 6
        chunks = chunk_markdown(text, target_chars=400, overlap_chars=50)
        self.assertGreater(len(chunks), 2)
        self.assertEqual(chunks[0]["heading"], "A")
        self.assertTrue(all(c["heading"].startswith("A > B") for c in chunks[1:]))
        self.assertEqual(chunks[0]["start"], 1)
        self.assertTrue(all(c["end"] >= c["start"] for c in chunks))


class RagTests(Temp):
    def test_index_search_incremental(self):
        self.write("knowledge/payments.md",
                   "# Payments\n\nThe webhook signature is verified. A second copy of the same notification is ignored.\n")
        self.write("knowledge/design.md", "# Design\n\nColor palette and font choice.\n")
        cfg = self.cfg(rag={"include_vault": False})
        r = rag.index(cfg)
        self.assertEqual((r["indexed"], r["files"]), (2, 2))
        hits = rag.search(cfg, "webhook signatures for payments")
        self.assertEqual(hits[0]["path"], "knowledge/payments.md")
        self.assertGreaterEqual(hits[0]["start"], 1)
        self.assertEqual(rag.index(cfg)["indexed"], 0)  # unchanged files are skipped
        self.write("knowledge/design.md", "# Design\n\nLogo updated.\n")
        self.assertEqual(rag.index(cfg)["indexed"], 1)
        (self.proj / "knowledge" / "design.md").unlink()
        self.assertEqual(rag.index(cfg)["pruned"], 1)
        self.assertEqual(rag.search(cfg, "logo"), [])

    def test_hybrid_with_stub_embedder(self):
        """Exercises the vector path without fastembed: storage, RRF fusion, full re-index on model change."""
        import hashlib

        def vec(text):
            v = [0.0] * 64
            for t in tokenize(text):
                v[int(hashlib.md5(t.encode()).hexdigest(), 16) % 64] += 1.0
            return v

        saved = (rag.embed_model_name, rag.embed_passages, rag.embed_query)
        state = {"model": "stub-a"}
        rag.embed_model_name = lambda cfg: state["model"]
        rag.embed_passages = lambda name, texts: [vec(t) for t in texts]
        rag.embed_query = lambda name, text: vec(text)
        try:
            self.write("knowledge/payments.md", "# Payments\n\nThe webhook signature is verified.\n")
            self.write("knowledge/design.md", "# Design\n\nColor palette choice.\n")
            cfg = self.cfg(rag={"include_vault": False, "embeddings": "stub-a"})
            r = rag.index(cfg)
            self.assertEqual(r["chunk_tokens"], 112)  # fits a 128-token model window
            st = rag.stats(cfg)
            self.assertEqual(st["vectors"], st["chunks"])
            self.assertEqual(rag.search(cfg, "webhook signature")[0]["path"], "knowledge/payments.md")
            state["model"] = "stub-b"
            self.assertEqual(rag.index(cfg)["indexed"], 2)  # model changed: everything is re-indexed
        finally:
            rag.embed_model_name, rag.embed_passages, rag.embed_query = saved

    def test_min_terms_filter(self):
        self.write("knowledge/a.md", "# A\n\ninvoice issuing\n")
        cfg = self.cfg(rag={"include_vault": False})
        rag.index(cfg)
        self.assertEqual(len(rag.search(cfg, "invoice report", mode="bm25", min_terms=2)), 0)
        self.assertEqual(len(rag.search(cfg, "invoice issuing", mode="bm25", min_terms=2)), 1)


class VaultTests(Temp):
    def test_template_new_sync_resolve(self):
        cfg = self.with_vault()
        # A Turkish name checks that ids, aliases and lookups fold case and diacritics.
        p = vault.new_note(cfg, "client", "Örnek Fırın", ["fırın", "ornek-firin.example"])
        self.assertTrue(p.name.startswith("client-001-ornek_firin"))
        r = vault.sync(cfg)
        self.assertEqual(r["errors"], [])
        reg = (self.vault_dir / "00_SYSTEM" / "ENTITY_REGISTRY.md").read_text(encoding="utf-8")
        self.assertIn("client-001-ornek_firin", reg)
        rt = (self.vault_dir / "00_SYSTEM" / "ROUTING_TABLE.md").read_text(encoding="utf-8")
        self.assertIn("ornek-firin.example", rt)
        self.assertEqual(vault.resolve(cfg, "FIRIN")[0]["id"], "client-001-ornek_firin")
        self.assertEqual(vault.sync(cfg)["changed"], [])  # a second sync changes nothing

    def test_broken_link_and_alias_clash(self):
        cfg = self.with_vault()
        a = vault.new_note(cfg, "client", "One", ["shared"])
        vault.new_note(cfg, "client", "Two", ["shared"])
        a.write_text(a.read_text(encoding="utf-8") + "\n[[no-such-note]]\n", encoding="utf-8")
        errors = vault.sync(cfg)["errors"]
        self.assertTrue(any("broken link" in e for e in errors))
        self.assertTrue(any("alias clash" in e for e in errors))

    def test_second_project_same_vault(self):
        self.with_vault()
        second, _ = vault.install_template(setup.TEMPLATES / "vault", self.vault_dir, "second")
        self.assertTrue(second.name.startswith("02_"))
        cfg = self.cfg(vault=str(self.vault_dir), vault_project_dir=second.name)
        self.assertEqual(vault.sync(cfg)["errors"], [])

    def test_log_newest_first(self):
        cfg = self.with_vault()
        vault.add_log(cfg, "first", "a")
        p = vault.add_log(cfg, "second", "b")
        text = p.read_text(encoding="utf-8")
        self.assertLess(text.index("| second |"), text.index("| first |"))

    def test_mirror(self):
        self.write("knowledge/rule.md", "# Rule\n\ntext\n")
        cfg = self.with_vault()
        cfg.data["mirror"] = {"enabled": True, "folders": ["knowledge"]}
        r = vault.sync(cfg)
        dest = cfg.vault_project / "_repo" / "knowledge" / "rule.md"
        self.assertTrue(dest.is_file())
        self.assertEqual(r["errors"], [])
        (self.proj / "knowledge" / "rule.md").unlink()
        self.assertEqual(vault.mirror(cfg)["removed"], 1)


class HookTests(Temp):
    def run_hook(self, fn, cfg, payload) -> str:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            fn(cfg, payload)
        return buf.getvalue()

    def test_guard_blocks_until_log(self):
        cfg = self.with_vault()
        target = str(self.proj / "src" / "a.py")
        self.run_hook(hooks.do_post, cfg, {"session_id": "s1", "tool_name": "Write", "tool_input": {"file_path": target}})
        out = json.loads(self.run_hook(hooks.do_stop, cfg, {"session_id": "s1"}))
        self.assertEqual(out["decision"], "block")
        self.assertIn("brainkit.py log", out["reason"])
        self.run_hook(hooks.do_post, cfg, {"session_id": "s1", "tool_name": "Bash",
                                           "tool_input": {"command": "python bin/brainkit.py log --topic x --done y"}})
        self.assertEqual(self.run_hook(hooks.do_stop, cfg, {"session_id": "s1"}), "")

    def test_msys_path_counts_as_work(self):
        self.assertEqual(hooks._norm("/c/Users/a/b/"), "c:/users/a/b")
        self.assertEqual(hooks._norm("C:\\Users\\a\\b"), "c:/users/a/b")

    def test_linked_path_counts_as_work(self):
        cfg = self.with_vault()
        alias = self.tmp / "alias"
        if not _dir_link(alias, self.proj):
            self.skipTest("cannot create a directory link here")
        self.run_hook(hooks.do_post, cfg, {"session_id": "s5", "tool_name": "Write",
                                           "tool_input": {"file_path": str(alias / "src" / "a.py")}})
        self.assertTrue(hooks.Guard(cfg, "s5").has("work"))

    @unittest.skipUnless(os.name == "nt", "8.3 short names exist only on Windows")
    def test_short_name_path_counts_as_work(self):
        # GitHub's Windows runners set TEMP to C:\Users\RUNNER~1\..., while Config.root is resolved.
        cfg = self.with_vault()
        short = _short_name(self.proj)
        if short is None:
            self.skipTest("no 8.3 short name for this path")
        self.run_hook(hooks.do_post, cfg, {"session_id": "s6", "tool_name": "Write",
                                           "tool_input": {"file_path": short + "\\src\\a.py"}})
        self.assertTrue(hooks.Guard(cfg, "s6").has("work"))

    def test_guard_gives_up_after_max_blocks(self):
        cfg = self.with_vault()
        self.run_hook(hooks.do_post, cfg, {"session_id": "s2", "tool_name": "Bash", "tool_input": {"command": "git commit -m x"}})
        for _ in range(3):
            self.assertIn("block", self.run_hook(hooks.do_stop, cfg, {"session_id": "s2"}))
        self.assertIn("systemMessage", self.run_hook(hooks.do_stop, cfg, {"session_id": "s2"}))

    def test_no_work_no_block(self):
        cfg = self.with_vault()
        self.assertEqual(self.run_hook(hooks.do_stop, cfg, {"session_id": "s3"}), "")

    def test_start_context(self):
        cfg = self.with_vault()
        board = cfg.vault_project / "OPEN_ITEMS.md"
        board.write_text(board.read_text(encoding="utf-8").replace(
            "## Urgent\n", "## Urgent\n\n- [ ] TLS certificate expires\n"), encoding="utf-8")
        out = json.loads(self.run_hook(hooks.do_start, cfg, {}))
        ctx = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("TLS certificate expires", ctx)
        self.assertIn("Urgent 1", ctx)
        self.assertNotIn("Recently closed", ctx)

    def test_route_silent_without_match(self):
        cfg = self.cfg(rag={"include_vault": False})
        self.write("orchestrator/ROUTING_TABLE.md", ROUTING_TEMPLATE.read_text(encoding="utf-8"))
        self.assertEqual(self.run_hook(hooks.do_route, cfg, {"prompt": "hello, how are you"}), "")
        self.assertIn("security", self.run_hook(hooks.do_route, cfg, {"prompt": "Is there a security hole?"}))


class HookCliTests(Temp):
    """Runs the hooks the way Claude Code does: a subprocess with a JSON payload on stdin."""

    def run_cli(self, mode: str, payload: dict) -> str:
        env = {**os.environ, "BRAINKIT_ROOT": str(self.proj), "PYTHONIOENCODING": "utf-8"}
        proc = subprocess.run([sys.executable, str(ROOT / "bin" / "brainkit.py"), "hook", mode], cwd=str(self.proj),
                              input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8",
                              env=env, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def test_start_and_route_via_cli(self):
        self.with_vault()
        self.write("orchestrator/ROUTING_TABLE.md", ROUTING_TEMPLATE.read_text(encoding="utf-8"))
        out = json.loads(self.run_cli("start", {"session_id": "cli", "source": "startup"}))
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "SessionStart")
        self.assertIn("Open items board", out["hookSpecificOutput"]["additionalContext"])
        self.assertIn("[routing hint] security", self.run_cli("route", {"prompt": "rotate the leaked token"}))
        self.assertEqual(self.run_cli("route", {"prompt": "hello"}), "")


class RoutingTests(unittest.TestCase):
    def test_rank_priority_and_suffix(self):
        rows = routing.parse_table(ROUTING_TEMPLATE.read_text(encoding="utf-8"))
        ranked = routing.rank("a security hole in the code and failing tests", rows)
        self.assertEqual(ranked[0][0]["dept"], "security")
        self.assertEqual(routing.rank("a UIless thing", rows), [])  # two-letter codes match whole words only

    def test_turkish_table_and_suffixes(self):
        table = ("| Anahtar Kelimeler | Departman | Öncelik |\n|---|---|---|\n"
                 "| güvenlik, şifre | security | KRITIK |\n| kod, test | engineering | YUKSEK |\n")
        rows = routing.parse_table(table)
        self.assertEqual([r["priority"] for r in rows], [0, 1])
        ranked = routing.rank("kodda bir güvenlik açığı ve testler", rows)
        self.assertEqual([r[0]["dept"] for r in ranked], ["security", "engineering"])


class GateTests(Temp):
    def test_secret_scan_never_returns_value(self):
        fake = "AKIA" + "ABCDEFGHIJKLMNOP"
        rows = gates.scan_text(f"key = {fake}\npassword = \"<your-password>\"\n")
        self.assertEqual([r[1] for r in rows], ["aws_access_key"])
        self.assertNotIn(fake, repr(rows))

    def test_check_journal_and_outputs(self):
        self.write("journal/entries/2026-01-01_0900_x.md", "---\nid: 2026-01-01_0900_x\nstatus: pending\n---\n")
        self.write("outputs/qa/report.md", "x")
        cfg = self.cfg()
        codes = {v[0] for v in gates.check(cfg)}
        self.assertTrue({"C1", "C2", "C4"} <= codes)

    def test_deliver(self):
        p = self.write("outputs/x/2026-01-01_proposal.md",
                       "Dear {{NAME}}, prepared for Example Holding...\nC:\\Users\\someone\\file\n")
        cfg = self.cfg()
        rows = gates.deliver(cfg, p, ["example holding"])
        kinds = {r[:2] for r in rows}
        self.assertTrue({"D1", "D2", "D3"} <= kinds)


class AgentTests(Temp):
    def test_dept_bridge_and_manual_protection(self):
        self.write("agents/engineering/AGENT.md", "# e\n\n## Mission\n\nWrites code.\n")
        manual = self.write(".claude/agents/dept-manual.md", "---\nname: dept-manual\n---\nby hand\n")
        self.write("agents/manual/AGENT.md", "# manual\n\nx\n")
        cfg = self.cfg()
        r = agents.sync(cfg)
        self.assertIn("dept-engineering.md", r["written"])
        self.assertIn("dept-manual.md", r["skipped_manual"])
        self.assertEqual(manual.read_text(encoding="utf-8"), "---\nname: dept-manual\n---\nby hand\n")
        gen = (self.proj / ".claude" / "agents" / "dept-engineering.md").read_text(encoding="utf-8")
        self.assertIn("Writes code.", gen)
        self.assertNotIn("model:", gen)
        self.assertFalse(agents.sync(cfg, check=True)["drift"])


class BrainTests(Temp):
    def test_manifest_status_and_push(self):
        self.write(brain.MANIFEST, "# manifest\n\n## MANAGED\n\n- `STANDARDS.md`\n- `agents/x/AGENT.md`\n"
                                   "- `knowledge/README.md`\n\n## Origin (never pushed back)\n\n"
                                   "| File | Repository it came from |\n|---|---|\n| `agents/x/AGENT.md` | sibling |\n")
        for rel in ("STANDARDS.md", "agents/x/AGENT.md", "knowledge/README.md"):
            self.write(rel, f"source {rel}\n")
        cfg = self.cfg()
        target = self.tmp / "sibling"
        (target / "agents" / "x").mkdir(parents=True)
        (target / "STANDARDS.md").write_text("an older copy\n", encoding="utf-8")
        st = dict(brain.status(cfg, target))
        self.assertEqual(st["STANDARDS.md"], "DRIFTED")
        self.assertTrue(st["agents/x/AGENT.md"].startswith("NO_PUSH_BACK"))
        self.assertEqual(st["knowledge/README.md"], "MISSING")
        self.assertEqual(len(brain.push(cfg, target)), 2)  # dry run
        self.assertFalse((target / "knowledge" / "README.md").exists())
        brain.push(cfg, target, apply=True)
        st = dict(brain.status(cfg, target))
        self.assertEqual((st["STANDARDS.md"], st["knowledge/README.md"]), ("SAME", "SAME"))
        self.assertFalse((target / "agents" / "x" / "AGENT.md").exists())  # never pushed back


class CostTests(Temp):
    def test_report_counts_boot_files_and_rag(self):
        self.write("CLAUDE.md", "# demo\n\n" + "rule line\n" * 40)
        self.write("knowledge/payments.md", "# Payments\n\nThe webhook signature is verified.\n" * 20)
        cfg = self.cfg(rag={"include_vault": False})
        rag.index(cfg)
        with mock.patch("pathlib.Path.home", return_value=self.tmp):  # keep the real ~/.claude out of the test
            text = cost.report(cfg, "webhook signature")
        self.assertIn("CLAUDE.md", text)
        self.assertIn("TOTAL", text)
        self.assertIn("RAG corpus (2 files", text)
        self.assertIn("of the corpus is not read", text)


class MapTests(Temp):
    def test_paths_md(self):
        self.write("knowledge/PAYMENTS.md", "# Payment rules\n")
        self.write("tools/x.py", '"""Invoice tool."""\n')
        for i in range(30):
            self.write(f"journal/entries/2026-01-{i % 28 + 1:02d}_{i:04d}_k.md", "x")
        cfg = self.cfg()
        text, info = pathmap.build(cfg)
        self.assertIn("`knowledge/PAYMENTS.md`: Payment rules", text)
        self.assertIn("`tools/x.py`: Invoice tool.", text)
        self.assertIn("`journal/entries/` 30 files", text)


class EndToEndTests(Temp):
    def test_init_doctor_and_mcp(self):
        cwd = os.getcwd()
        try:
            os.chdir(self.proj)
            report = setup.init(self.proj, "demo", str(self.vault_dir))
        finally:
            os.chdir(cwd)
        self.assertTrue(any("vault sync" in r and "0 errors" in r for r in report), report)
        settings = json.loads((self.proj / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
        self.assertEqual(set(settings["hooks"]), {"SessionStart", "UserPromptSubmit", "PostToolUse", "Stop"})
        self.assertNotIn("env", settings)
        self.assertNotIn("model", settings)
        self.assertTrue((self.proj / ".claude" / "agents" / "dept-engineering.md").is_file())
        lines, bad = setup.doctor(Config(self.proj))
        self.assertEqual(bad, 0, lines)
        self.assertEqual(gates.check(Config(self.proj)), [])

        msgs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "search", "arguments": {"query": "approval gates push"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "vault_resolve", "arguments": {"name": "token rules"}}},
        ]
        env = {**os.environ, "BRAINKIT_ROOT": str(self.proj), "PYTHONIOENCODING": "utf-8"}
        proc = subprocess.run([sys.executable, str(ROOT / "bin" / "brainkit.py"), "mcp"], cwd=str(self.proj),
                              input="\n".join(json.dumps(m) for m in msgs) + "\n", capture_output=True,
                              text=True, encoding="utf-8", env=env, timeout=60)
        replies = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
        self.assertEqual([r["id"] for r in replies], [1, 2, 3, 4])
        self.assertEqual(replies[0]["result"]["serverInfo"]["name"], "brainkit")
        self.assertEqual({t["name"] for t in replies[1]["result"]["tools"]}, {"search", "paths", "vault_resolve", "log"})
        self.assertIn("STANDARDS.md", replies[2]["result"]["content"][0]["text"])
        self.assertIn("sop-001-token_budget", replies[3]["result"]["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()

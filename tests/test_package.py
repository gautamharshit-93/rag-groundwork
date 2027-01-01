import ast
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile

import pytest
from conftest import ROOT

from groundwork.cli import build_parser

SKILLS = sorted((ROOT / "skills").glob("*/SKILL.md"))
AGENTS = sorted((ROOT / "agents").glob("*.md"))
COMMANDS = build_parser()._subparsers._group_actions[0].choices
SH = shutil.which("sh")
ANTIGRAVITY = json.loads((ROOT / "hooks.json").read_text())["groundwork-guard"]["PreToolUse"][0]["hooks"][0]["command"]


def test_every_json_file_parses():
    for path in ROOT.rglob("*.json"):
        json.loads(path.read_text(encoding="utf-8"))


def test_the_plugin_has_one_name():
    name = json.loads((ROOT / "plugin.json").read_text())["name"]
    for path in (".claude-plugin/plugin.json", ".claude-plugin/marketplace.json", ".codex-plugin/plugin.json",
                 ".agents/plugins/marketplace.json"):
        data = json.loads((ROOT / path).read_text())
        assert {data["name"], *(p["name"] for p in data.get("plugins", []))} == {name}, path
    text = "".join((ROOT / f).read_text(encoding="utf-8") for f in ("README.md", "docs/install.md", "references/reviewers.md"))
    assert set(re.findall(r"([\w-]+)@[\w-]+\b", text)) == {name}
    assert set(re.findall(r"[/$\"]([\w-]+):(?:rag|<name>)", text)) == {name}


def test_generated_files_are_current():
    result = subprocess.run([sys.executable, "tools/build.py", "--check"], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize("path", SKILLS + AGENTS, ids=lambda p: p.stem if p.parent.name == "agents" else p.parent.name)
def test_skill_and_agent_files(path):
    text = path.read_text(encoding="utf-8")
    name = path.stem if path.parent.name == "agents" else path.parent.name
    assert text.startswith(f"---\nname: {name}\ndescription: ") and re.match(r"rag(-|$)", name)
    description = re.sub(r"\s+", " ", text.split("---")[1].split("description:")[1]).strip(" >-")
    assert len(description) < 1024
    known = {p.parent.name for p in SKILLS} | {p.stem for p in AGENTS}
    assert set(re.findall(r"`(rag-[a-z-]+)`", text)) <= known
    for ref in re.findall(r"`((?:references|templates|examples|skills|agents)/[\w./-]+)`", text):
        assert (ROOT / ref).exists(), ref
    for command in re.findall(r"`gw ([a-z-]+)", text):
        assert command in COMMANDS, command


def test_documented_options_exist():
    for path in [*SKILLS, *ROOT.glob("*.md"), *ROOT.glob("docs/*.md"), *ROOT.glob("references/*.md"), *ROOT.glob("templates/*")]:
        for command, rest in re.findall(r"\b(?:gw|scripts/groundwork\"?) ([a-z-]+)([^`\n]*)", path.read_text(encoding="utf-8")):
            if command in COMMANDS:
                for option in re.findall(r"(?<=\s)--[a-z-]+", rest):
                    assert option in COMMANDS[command]._option_string_actions, f"{path.name}: {command} {option}"


def test_links_in_the_docs_exist():
    for path in [*ROOT.glob("*.md"), *ROOT.glob("docs/*.md")]:
        for link in re.findall(r"\]\((?!http|#)([^)#]+)", path.read_text(encoding="utf-8")):
            assert (path.parent / link).exists(), f"{path.name}: {link}"


def test_code_runs_on_python_3_9():
    for path in [*ROOT.glob("lib/**/*.py"), *ROOT.glob("examples/**/*.py")]:
        ast.parse(path.read_text(encoding="utf-8"), feature_version=(3, 9))


def shells():
    if SH:
        yield "sh", [SH, "scripts/groundwork"]
        yield "antigravity-unix", [SH, "-c", ANTIGRAVITY]
    if os.name == "nt":
        yield "cmd", ["cmd", "/c", r"scripts\groundwork.cmd"]
        yield "antigravity-windows", ["cmd", "/c", ANTIGRAVITY]


@pytest.mark.parametrize("name,command", list(shells()), ids=[n for n, _ in shells()])
def test_launchers(name, command, tmp_path):
    def run(*args, data=b""):
        return subprocess.run([*command, *args], cwd=ROOT, input=data, capture_output=True, timeout=60)
    edit = json.dumps({"cwd": str(tmp_path), "tool_input": {"file_path": ".groundwork/config.json"}}).encode()
    harmless = json.dumps({"cwd": str(tmp_path), "tool_input": {"file_path": "src/a.py"}}).encode()
    guard = [] if name.startswith("antigravity") else ["guard"]
    result = run(*guard, data=edit)
    assert result.returncode == 0 and json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"] == "ask"
    result = run(*guard, data=harmless)
    assert (result.returncode, result.stdout.strip()) == (0, b"")
    if guard:
        assert run("--version").stdout.strip() == json.loads((ROOT / "plugin.json").read_text())["version"].encode()
        assert run("--root", str(tmp_path / "with space"), "score", "none").returncode == 2


def test_the_antigravity_matcher_covers_its_tools():
    antigravity = json.loads((ROOT / "hooks.json").read_text())["groundwork-guard"]["PreToolUse"][0]
    for tool in ("write_to_file", "replace_file_content", "multi_replace_file_content", "run_command", "view_file"):
        assert re.fullmatch(antigravity["matcher"], tool)
    assert not re.fullmatch(antigravity["matcher"], "list_dir")


@pytest.mark.skipif(os.name != "nt", reason="about Windows")
def test_antigravity_hook_without_git_bash_or_current_folder_lookup():
    python = os.pathsep.join([os.path.dirname(sys.executable), r"C:\Windows\System32", r"C:\Windows"])
    env = {**os.environ, "PATH": python, "NoDefaultCurrentDirectoryInExePath": "1"}
    assert not shutil.which("sh", path=python)
    payload = {"toolCall": {"name": "run_command", "args": {"CommandLine": "echo x > .groundwork/config.json"}}}
    result = subprocess.run(f"cmd /c {ANTIGRAVITY}", cwd=ROOT, env=env, timeout=60, capture_output=True, input=json.dumps(payload).encode())
    assert json.loads(result.stdout)["decision"] == "force_ask"
    assert not result.stderr


@pytest.mark.skipif(os.name != "nt", reason="Codex uses this form on Windows only")
def test_codex_hook_on_windows():
    hook = json.loads((ROOT / "hooks/hooks.json").read_text())["hooks"]["PreToolUse"][0]["hooks"][0]
    patch = "*** Begin Patch\n*** Update File: .groundwork/config.json\n*** End Patch"
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", hook["commandWindows"]], timeout=60, capture_output=True,
        env={**os.environ, "CLAUDE_PLUGIN_ROOT": str(ROOT)},
        input=json.dumps({"tool_name": "apply_patch", "tool_input": {"command": patch}}).encode())
    assert json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_release_works_after_unpacking(tmp_path):
    subprocess.run([sys.executable, "tools/build.py", "--dist"], cwd=ROOT, check=True, capture_output=True)
    version = json.loads((ROOT / "plugin.json").read_text())["version"]
    with zipfile.ZipFile(ROOT / f"dist/rag-groundwork-{version}.zip") as bundle:
        names = bundle.namelist()
        bundle.extractall(tmp_path)
    assert not [n for n in names if "tests/" in n or "__pycache__" in n or n.startswith("rag-groundwork/bin/")]
    for needed in ("plugin.json", "hooks.json", ".claude-plugin/plugin.json", ".codex-plugin/plugin.json",
                   ".agents/plugins/marketplace.json", "skills/rag/SKILL.md", "scripts/groundwork.cmd"):
        assert f"rag-groundwork/{needed}" in names
    result = subprocess.run([sys.executable, "-B", str(tmp_path / "rag-groundwork/lib"), "--version"], capture_output=True, text=True)
    assert result.stdout.strip() == version

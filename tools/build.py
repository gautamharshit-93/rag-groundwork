"""Keep the generated files in step with their sources, and pack a release.

python tools/build.py           write the generated files
python tools/build.py --check   fail if any is out of date
python tools/build.py --dist    also write dist/rag-groundwork-<version>.zip
"""

import json
import re
import struct
import sys
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE = [
    "plugin.json", "hooks.json", "README.md", "CHANGELOG.md", "NOTICE.md", "LICENSE*", "hooks/*", "agents/*", "assets/*",
    ".claude-plugin/**/*", ".codex-plugin/*", ".agents/plugins/*", "references/*", "scripts/*", "templates/*",
    "docs/*", "skills/**/*", "lib/**/*.py", "examples/**/*",
]
CLAUDE_FIELDS = "tools: [Read, Grep, Glob]\nmodel: inherit\nomitClaudeMd: true\n"


def dump(value):
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def icon(size=512):
    """The logo as a PNG, drawn here so that no image library is needed."""
    def pixel(x, y):
        dx, dy = max(96 - x, x - 415, 0), max(96 - y, y - 415, 0)
        if dx * dx + dy * dy > 96 * 96:
            return (0, 0, 0, 0)
        if (x - 256) ** 2 + (y - 128) ** 2 <= 32 * 32:
            return (134, 239, 172, 255)
        for left, top, shade in ((96, 344, 255), (136, 264, 208), (176, 184, 161)):
            if left <= x < 512 - left and top <= y < top + 56:
                return (shade, 255 if shade == 255 else shade + 15, shade, 255)
        return (20, 83, 45, 255)
    raw = b"".join(b"\0" + b"".join(bytes(pixel(x, y)) for x in range(size)) for y in range(size))
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def generated():
    """Return {path: content} for every generated file."""
    source = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))
    out = {}
    agents = sorted((ROOT / "agents").glob("*.md"))
    for path in agents:
        # Other hosts read "tools" differently, so only Claude's copy limits them.
        head, body = path.read_text(encoding="utf-8")[4:].split("---\n", 1)
        out[f".claude-plugin/agents/{path.name}"] = f"---\n{head}{CLAUDE_FIELDS}---\n{body}"
    shared = {k: source[k] for k in ("name", "version", "description", "author")}
    keywords = ["rag", "retrieval", "agents", "evaluation", "design-review"]
    out[".claude-plugin/plugin.json"] = dump({
        **shared, "displayName": source["displayName"], "keywords": keywords, "icon": "./.claude-plugin/icon.png",
        "hooks": "./.claude-plugin/read-hook.json",
        "agents": [f"./.claude-plugin/agents/{p.name}" for p in agents]})
    out[".claude-plugin/marketplace.json"] = dump({
        "name": source["name"], "owner": source["author"],
        "description": source["description"],
        "plugins": [{"name": source["name"], "source": "./", "description": source["description"],
                     "category": "development"}]})
    codex = json.loads((ROOT / ".codex-plugin/plugin.json").read_text(encoding="utf-8"))
    codex.update(shared)
    codex["interface"].update(displayName=source["displayName"], defaultPrompt=source["suggestedPrompts"])
    out[".codex-plugin/plugin.json"] = dump(codex)
    init = (ROOT / "lib/groundwork/__init__.py").read_text(encoding="utf-8")
    out["lib/groundwork/__init__.py"] = re.sub(r'__version__ = ".*"', f'__version__ = "{source["version"]}"', init)
    # Reads are frequent, so only Claude's "if" filter makes a hook on them cheap. Codex rejects that key.
    out[".claude-plugin/read-hook.json"] = dump({"hooks": {"PreToolUse": [{"matcher": "Read", "hooks": [{
        "type": "command", "if": "Read(**/.groundwork/goldens.jsonl)",
        "command": 'sh "${CLAUDE_PLUGIN_ROOT}/scripts/groundwork" guard', "timeout": 15}]}]}})
    out[".claude-plugin/icon.png"] = icon()
    return out


def main(argv):
    stale = []
    for name, content in generated().items():
        path = ROOT / name
        data = content if isinstance(content, bytes) else content.encode("utf-8")
        # zlib versions compress differently, so an existing icon only has to exist.
        if path.is_file() and (path.suffix == ".png" or path.read_bytes().replace(b"\r\n", b"\n") == data):
            continue
        stale.append(name)
        if "--check" not in argv:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    extra = {p.name for p in (ROOT / ".claude-plugin/agents").glob("*.md")} - {p.name for p in (ROOT / "agents").glob("*.md")}
    stale += [f".claude-plugin/agents/{n} (no source)" for n in sorted(extra)]
    print("\n".join(stale) or "generated files are up to date")
    if stale and ("--check" in argv or extra):
        return 1
    if "--dist" in argv:
        version = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))["version"]
        target = ROOT / "dist" / f"rag-groundwork-{version}.zip"
        target.parent.mkdir(exist_ok=True)
        names = sorted({p.relative_to(ROOT).as_posix() for g in RELEASE for p in ROOT.glob(g) if p.is_file()})
        names = [n for n in names if "__pycache__" not in n and "/reports/" not in n]
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as bundle:
            for name in names:
                info = zipfile.ZipInfo(f"rag-groundwork/{name}", (2026, 1, 1, 0, 0, 0))
                info.create_system, info.compress_type = 3, zipfile.ZIP_DEFLATED
                info.external_attr = (0o100755 if name == "scripts/groundwork" else 0o100644) << 16
                bundle.writestr(info, (ROOT / name).read_bytes())
        print(f"packed {len(names)} files into {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

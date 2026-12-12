
import argparse
import datetime
import json
import os
import shutil
import tempfile
from pathlib import Path


def detect_command() -> str:
    if shutil.which("uvx"):
        return "uvx"
    return "cognex"


PLATFORMS = {
    "claude-code": {
        "paths": [
            Path.home() / ".claude.json",
        ],
        "format": "claude_json",
        "display": "Claude Code",
    },
    "claude-desktop": {
        "paths": [
            Path(os.environ.get("APPDATA", ""))
            / "Claude"
            / "claude_desktop_config.json",
            Path.home()
            / "Library"
            / "Application Support"
            / "Claude"
            / "claude_desktop_config.json",
            Path.home() / ".config" / "Claude" / "claude_desktop_config.json",
        ],
        "format": "mcp_servers",
        "display": "Claude Desktop",
    },
    "opencode": {
        "paths": [
            Path.home() / ".config" / "opencode" / "opencode.json",
        ],
        "format": "opencode",
        "display": "OpenCode",
    },
    "cursor": {
        "paths": [
            Path.home() / ".cursor" / "mcp.json",
        ],
        "format": "mcp_servers",
        "display": "Cursor",
    },
    "vscode": {
        "paths": [
            Path.home() / ".vscode" / "mcp.json",
        ],
        "format": "vscode_servers",
        "display": "VS Code Copilot",
    },
    "cline": {
        "paths": [
            Path(os.environ.get("APPDATA", ""))
            / "Code"
            / "User"
            / "globalStorage"
            / "saoudrizwan.claude-dev"
            / "settings"
            / "cline_mcp_settings.json",
            Path.home()
            / "Library"
            / "Application Support"
            / "Code"
            / "User"
            / "globalStorage"
            / "saoudrizwan.claude-dev"
            / "settings"
            / "cline_mcp_settings.json",
        ],
        "format": "mcp_servers",
        "display": "Cline",
    },
    "windsurf": {
        "paths": [
            Path.home() / ".codeium" / "windsurf" / "mcp_config.json",
        ],
        "format": "mcp_servers",
        "display": "Windsurf",
    },
}


def detect_installed_platforms() -> list[str]:
    found = []
    for name, config in PLATFORMS.items():
        for path in config["paths"]:
            if path.exists() or (path.parent != Path.home() and path.parent.is_dir()):
                found.append(name)
                break
    return found


def _atomic_write(path: Path, content: str, original: str | None) -> None:
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        except OSError:
            stream.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        if original is not None:
            if path.read_text(encoding="utf-8") != original:
                raise OSError(f"{path} changed during installation")
            stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
            shutil.copy2(path, path.with_name(f"{path.name}.bak.{stamp}"))
            shutil.copymode(path, tmp)
        elif path.exists():
            raise OSError(f"{path} appeared during installation")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def write_config(platform: str, dry_run: bool = False) -> bool:
    try:
        return _write_config(platform, dry_run)
    except (OSError, ValueError) as exc:
        print(f"  Failed to configure {platform}: {exc}")
        return False


def _write_config(platform: str, dry_run: bool = False) -> bool:
    config = PLATFORMS[platform]
    cmd = detect_command()

    if cmd == "uvx":
        cognex_entry = {"command": "uvx", "args": ["cognex"]}
    else:
        cognex_entry = {"command": "cognex"}

    for path in sorted(config["paths"], key=lambda p: not p.exists()):
        if path.parent.is_dir():
            original = path.read_text(encoding="utf-8") if path.exists() else None
            existing = json.loads(original) if original is not None else {}
            fmt = config["format"]
            key = {"opencode": "mcp", "vscode_servers": "servers"}.get(fmt, "mcpServers")
            if not isinstance(existing, dict) or not isinstance(existing.get(key, {}), dict):
                raise ValueError(f"Expected a JSON object with a {key} mapping in {path}")
            if fmt == "mcp_servers":
                existing.setdefault("mcpServers", {})["cognex"] = cognex_entry
            elif fmt == "opencode":
                existing.setdefault("mcp", {})["cognex"] = {
                    "type": "local",
                    "command": ["uvx", "cognex"] if cmd == "uvx" else ["cognex"],
                    "enabled": True,
                }
                if "$schema" not in existing:
                    existing["$schema"] = "https://opencode.ai/config.json"
            elif fmt == "vscode_servers":
                existing.setdefault("servers", {})["cognex"] = cognex_entry
            elif fmt == "claude_json":
                existing.setdefault("mcpServers", {})["cognex"] = cognex_entry

            if dry_run:
                print(f"  [dry-run] Would write to {path}")
                return True

            _atomic_write(path, json.dumps(existing, indent=2), original)
            print(f"  Configured {config['display']} at {path}")
            return True

    return False


def inject_agents_md(dry_run: bool = False) -> None:
    instruction = """<!-- cognex-agents -->
## Cognex Memory (Auto-injected)
Cognex MCP is connected. Use it automatically:
- Session start: call cognex_start_session with a unique session_id and project. Keep session_handle if returned
- When user says "remember": call memory_add
- When starting work: call recall with the project filter
- When user asks about past decisions: call recall with kind="decision"
- Session end: call cognex_end_session with summary and session_handle if returned
- Never ask user to repeat context if it can be loaded from Cognex
"""
    for fname in ["AGENTS.md", "CLAUDE.md", ".cursorrules"]:
        p = Path(fname)
        if p.exists():
            content = p.read_text(encoding="utf-8")
            marker = "<!-- cognex-agents -->"
            if marker in content:
                # Upgrade only our previously generated lines. Leave user edits alone.
                prefix, _, body = content.partition(marker)
                legacy = {
                    "- Session start: call cognex_start_session with project name",
                    "- When starting work: call memory_get_context to load context",
                    "- When user asks about past decisions: call ledger_find_similar",
                    "- Session end: call cognex_end_session with summary",
                }
                current = {line.partition(":")[0]: line for line in instruction.splitlines()}
                for old in legacy:
                    new = current[old.partition(":")[0]]
                    body = body.replace("\n" + old + "\n", "\n" + new + "\n", 1)
                updated = prefix + marker + body
            elif "Cognex Memory" in content:
                continue
            else:
                updated = content.rstrip("\n") + "\n\n" + instruction
            if updated == content:
                continue
            if dry_run:
                print(f"  [dry-run] Would update Cognex instructions in {fname}")
            else:
                _atomic_write(p, updated, content)
                print(f"  Updated Cognex instructions in {fname}")


def run_install(platform: str | None = None, dry_run: bool = False) -> None:
    print("Cognex MCP Installer")
    print("=" * 40)

    if dry_run:
        print("DRY RUN - no changes will be made\n")

    if platform:
        platforms = [platform]
    else:
        platforms = detect_installed_platforms()
        if not platforms:
            print("No AI tools detected. Add config manually.")
            print("See: https://github.com/Gaurav7974/cognex#2-connect-your-coding-agent")
            return
        print(f"Detected: {', '.join(platforms)}\n")

    success = []
    failed = []

    for p in platforms:
        if p not in PLATFORMS:
            print(f"Unknown platform: {p}")
            failed.append(p)
            continue
        ok = write_config(p, dry_run=dry_run)
        if ok:
            success.append(p)
        else:
            failed.append(p)

    if success:
        inject_agents_md(dry_run=dry_run)

    print("\n" + "=" * 40)
    if success:
        print(f"{'Previewed' if dry_run else 'Configured'}: {', '.join(success)}")
    if failed:
        print(f"Failed: {', '.join(failed)}")
        raise SystemExit(1)
    if success and not dry_run:
        from cognex_mcp.tools import list_all_tools
        print(f"Restart your AI tool to activate {len(list_all_tools())} Cognex tools.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Configure Cognex for local AI clients")
    parser.add_argument("--platform", choices=sorted(PLATFORMS))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    run_install(platform=args.platform, dry_run=args.dry_run)


if __name__ == "__main__":
    main()

# Configure Cognex

Cognex runs locally in a Python 3.10+ environment. Keep the environment in a stable location so the client can launch its executable after a restart.

## Choose a setup method

Use the [setup prompt](guides.md#set-up-cognex) if your agent can run commands. For a persistent CLI, run `uv tool install cognex` (or `uv tool install .` in a checkout) and [connect your client](../README.md#2-connect-your-coding-agent). For a dedicated pip environment, follow the steps below. If you're upgrading, read the [migration guide](upgrade-0.3.md) before connecting to your database.

## Prepare a Python environment

Use a dedicated environment in your home directory so the executable stays available across projects. The commands below are for a fresh installation. If you already have an environment at that location, inspect it before reusing it.

**Windows PowerShell**

```powershell
python -m venv "$HOME/.venvs/cognex"
& "$HOME/.venvs/cognex/Scripts/Activate.ps1"
```

**macOS or Linux**

```bash
python3 -m venv "$HOME/.venvs/cognex"
. "$HOME/.venvs/cognex/bin/activate"
```

Check `python --version` for Python 3.10 or newer. From the Cognex 0.3.0 checkout, install into the active environment.

```bash
python -m pip install .
```

If PowerShell blocks activation, run the environment's `Scripts/python.exe` and `Scripts/cognex.exe` directly.

## Install from PyPI

Install [0.3.0 from PyPI](https://pypi.org/project/cognex/#history) in the activated environment, or install from a local checkout using the [checkout instructions](../README.md#1-install).

```bash
python -m pip install "cognex==0.3.0"
cognex --version
```

Confirm the version is 0.3.0. Then [configure your client](#configure-a-stdio-client) and [verify across two chats](../README.md#3-verify-across-two-chats).

### Run directly with uvx

[uvx](https://docs.astral.sh/uv/guides/tools/) can resolve a pinned release without a persistent CLI installation. To register it in a new client, choose one command.

```bash
claude mcp add --transport stdio cognex "--" uvx cognex@0.3.0 --project payments
codex mcp add cognex -- uvx cognex@0.3.0 --project payments
```

For JSON clients, set `command` to `uvx` and `args` to `["cognex@0.3.0", "--project", "payments"]`. A first download needs network access. Use a persistent installation for the optional hooks.

## Client support

| Client | Configuration | Local verification on Windows |
| --- | --- | --- |
| [Claude Code](https://code.claude.com/docs/en/mcp) | CLI or installer | CLI registration with pinned uvx command, SDK launch of installed server, plugin validation |
| [Codex](https://developers.openai.com/codex/mcp/) | CLI or TOML | CLI registration with pinned uvx command, SDK launch of installed server |
| VS Code | `servers` or installer | CLI flag present, SDK launch from installer settings |
| Cursor | `mcpServers` | SDK launch from installer settings |
| Claude Desktop | `mcpServers` | SDK launch from installer settings |
| Windsurf | `mcpServers` | SDK launch from installer settings |
| Cline | `mcpServers` | SDK launch from installer settings |
| OpenCode | `mcp` | SDK launch from installer settings |

Registration tests wrote temporary client settings locally using the installed executable. The [client setup](../README.md#2-connect-your-coding-agent) assumes `cognex` is installed on PATH. With PowerShell, quote the Claude Code `"--"` separator to pass it through an npm shim. Codex registration can apply across repositories. Use separate configurations or explicit project filters when switching projects. We have not verified live chat behavior in these apps.

## Locate the executable

With the environment active, run the following command on Windows, macOS or Linux.

```bash
python -c "import shutil; print(shutil.which('cognex'))"
```

If this prints `None`, check that the active interpreter has Cognex installed with `python -m pip show cognex`.

## Configure a stdio client

Use the absolute path from the previous step as the command and pass `--project` and a short repository name as separate arguments. For a JSON client using `mcpServers`, merge [the example entry](../mcp.example.json) into your existing file. Use forward slashes or escaped backslashes in Windows JSON paths.

```json
{
  "mcpServers": {
    "cognex": {
      "command": "/absolute/path/to/venv/bin/cognex",
      "args": ["--project", "payments"]
    }
  }
}
```

For Codex, add this entry to the client’s TOML configuration.

```toml
[mcp_servers.cognex]
command = "/absolute/path/to/venv/bin/cognex"
args = ["--project", "payments"]
```

For clients with a `servers` table, such as VS Code, use the same executable and arguments under `servers`.

```json
{
  "servers": {
    "cognex": {
      "type": "stdio",
      "command": "/absolute/path/to/venv/bin/cognex",
      "args": ["--project", "payments"]
    }
  }
}
```

For OpenCode, include the executable and arguments in one array.

```json
{
  "mcp": {
    "cognex": {
      "type": "local",
      "command": ["/absolute/path/to/venv/bin/cognex", "--project", "payments"],
      "enabled": true
    }
  }
}
```

Restart the client and use the [connection check](guides.md#check-the-connection).

### What we verified

On Windows, we generated the seven installer entries in temporary settings files with an existing server. We checked that the existing entry survived, then used the Python MCP SDK to launch each command, discover eight tools, save a memory and retrieve its ID. For Codex we parsed the TOML above and substituted the installed executable. These checks used the local executable path or command, without `uvx`. They do not test native app discovery, permissions or settings validation.

## Optional installer

Preview a single client before making changes. For example, to inspect the Cursor setup, run

```bash
cognex-install --platform cursor --dry-run
```

The repository scripts `install.ps1` and `install.sh` install the pinned PyPI version and run this installer. They require the release to be published. With these scripts, `--dry-run` previews client changes but still installs the package. For a checkout, follow the manual steps above.

Use `cognex-install --help` to list supported platforms. Without `--dry-run`, the installer writes client settings and may update existing `AGENTS.md`, `CLAUDE.md` or `.cursorrules` files in the current directory. Without `--platform`, it targets all detected clients.

The installer prefers `uvx` when available, which resolves the published package. To use a checkout or pin a specific wheel, configure its executable manually. For Codex, use the TOML entry above.

## Storage and project boundaries

The default database is `~/.cognex.db/cognex.db`. To change it, append `"--db-path", "/absolute/path/to/payments.db"` to the arguments. Use the same path when inspecting the database.

```bash
cognex --db-path "/absolute/path/to/payments.db" --project payments --status
```

A custom database path leaves the signing key directory under the user home. Protect files with OS permissions. Project filters are useful for organizing trusted workspaces. Separate untrusted clients at the database and OS account level.

## Inspect project memory

Run `cognex export --project payments` to print Markdown. To save a copy, redirect to a **new private file** outside the repository. Shell redirection can overwrite an existing file.

```bash
cognex export --project payments > payments-notes.md
```

Use `--db-path` for a custom database. Export opens an existing database in read-only mode and reads one snapshot. It includes active memories, IDs, context, decisions and alternatives. It excludes pending writes, expired versions, session transcripts, signing keys and other projects. The output is plain text and may contain sensitive material. Use the [backup procedure](upgrade-0.3.md) for recovery.

## Troubleshooting

If your client can’t find Cognex, first check that the executable in its settings is available to the client. Desktop apps may have a different PATH from your terminal. Try the [absolute path](#locate-the-executable) and restart the app.

If the server itself appears to be failing, run this optional diagnostic with the same executable.

```bash
cognex doctor
```

Look for `"tools": 8` and `"restart": "ok"`. The command starts a local server, saves a memory in a temporary database and retrieves it after a restart. It does not check your client settings or your project database. If it passes, [check tool discovery in the client](guides.md#check-the-connection).

| Symptom | What to check |
| --- | --- |
| Client cannot start Cognex | Check that the command is executable and each argument is a separate string. |
| Tools are missing or outdated | Restart the client, check the executable path and refresh discovery. See [client changes](upgrade-0.3.md#client-changes). |
| A memory seems missing | Check the database, project, saved ID and whether the write was quarantined. Review pending writes with `cognex review`. |
| Session cannot be resumed | Start a new session with a unique ID and the same project. Pass the returned `session_handle` when present. |

See the [tool reference](tools.md) for optional operations and [hooks](hooks.md) for host event capture.

# Cognex for Claude Code

This optional plugin includes the Cognex project memory skill and two hooks. Install Cognex 0.3.0 on your PATH, configure its MCP server, and set `COGNEX_PROJECT` in the launch shell to the same project slug. Use the default database. Run `claude --plugin-dir "$(cognex plugin-path)"` from the trusted project.

`PreCompact` checkpoints up to five memory IDs. `SessionStart` can return short project notes to Claude. The plugin records event metadata locally. It does not register a prompt capture hook. To stop loading it, start Claude without the plugin directory flag and clear the environment variable. Retrieved text may reach your model provider. Never store secrets.

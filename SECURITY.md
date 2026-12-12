# Reporting security issues

If you suspect a vulnerability, check the repository’s [Security tab](https://github.com/Gaurav7974/cognex/security) for a private reporting option. If it is unavailable, open a public issue asking for a private contact channel. Keep the technical details private until a fix is available.

In the private report, include the affected version, operating system, client, expected behavior and a minimal example using synthetic data. Remove credentials, private code and identifying paths. Never attach a real memory database, signing keys or a session transcript.

## Local data

Treat any client that can run Cognex as trusted. Project labels organize records within a database. Use separate OS accounts and database permissions to isolate untrusted clients. A signed handoff protects the integrity of its manifest. Anyone who can read the manifest can read its contents.

See [storage and project boundaries](docs/configuration.md#storage-and-project-boundaries) and the [backup guide](docs/upgrade-0.3.md).

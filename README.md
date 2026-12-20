# Obsidian Vault MCP

Give a trusted MCP client access to a local Obsidian vault over Streamable HTTP. A separate sync process can replicate changes to other devices. The server needs no Obsidian desktop session, database password, or model API.

## Try an empty vault

On Linux with Docker, from this checkout, run the following in a shell. Keep the token private.

```sh
export MCP_TOKEN="$(openssl rand -hex 32)"
mkdir -p demo
docker build -t vault-mcp .
docker run --rm --read-only --cap-drop ALL --user "$(id -u):$(id -g)" \
  -p 127.0.0.1:8000:8000 -e HOST=0.0.0.0 -e MCP_TOKEN \
  -v "$PWD/demo:/vault" -e VAULT_ROOT=/vault vault-mcp
```

Connect a trusted client to `http://127.0.0.1:8000/mcp` with `Authorization: Bearer <MCP_TOKEN>`. A private tunnel agent may inject `X-Vault-Token` instead. Use TLS between hosts. Only `/healthz` is unauthenticated. Requests with an Origin header are rejected. A shared limit permits 120 requests per minute.

## Example workflow

1. Ask the client to create a project brief with `create_note`. Include YAML frontmatter in the content. The default path is `notes/YYYY-MM-DD Title.md` using the server date.
2. Find it with `search` by text, approximate filename, tag or wikilink target. Use `list_folder` to browse.
3. Call `read_note` and pass its revision to `edit_note` with one unique passage and the replacement text. If the revision changed, reread and reconcile. Use `replace_note` for complete rewrites.
4. Preview `batch_edit` on up to 20 distinct files, then confirm. Batches can partially complete. Inspect the reported paths before retrying.
5. Use `upload_attachment` and `read_attachment` for base64 data. Use `create_folder`, `move_file` and `delete` to organize files. Moves leave existing links untouched.

Set `NOTES_DIR`, `ATTACHMENTS_DIR`, `VAULT_INSTRUCTIONS`, comma-separated `EXCLUDE` paths and `MAX_BYTES` (default 8 MiB per file) as needed. Markdown, Canvas and Base files support text editing. Read `vault://instructions` for client guidance.

## Trust and recovery

- One token grants full content access including **permanent deletion**. Tool hints and confirmation parameters are client safeguards. They cannot enforce human approval. Treat synced content as untrusted and enable client-side approval for writes. Use a separate test vault first.
- Mount only the vault. Hidden components, symlinks, hard-linked files and traversal are blocked. Binary uploads may include active content. Avoid plugins that execute synced files. Keep backups separately.
- Run a single worker and replica on a local filesystem supporting hard links. Creates refuse different existing content. Replacement checks SHA-256 immediately before atomic rename. External writers can still race the final check, and offline edits can still conflict during sync. A move uses link then unlink and can leave two links after a crash.
- Keep the endpoint private. Restrict tunnel access to trusted principals because every caller routed through an injecting proxy inherits its access. Rotate the token at both ends and restart. Application audit entries record tool names and outcomes. Keep HTTP body tracing disabled.

## Development

Use Python 3.13 and uv. Run `uv sync --locked`, `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .`. CI reports image vulnerabilities and publishes commit-tagged Linux images to GHCR on main.

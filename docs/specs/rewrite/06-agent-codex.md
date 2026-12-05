```braid
complexity: standard
setup: no
blocked-by: 03-plugin-system
```

# The codex agent plugin

Builds on the `Agent` base class of #03-plugin-system.

## What to build

`plugins/agent/codex/`: the command line (UTF-8 safe), the skill prefix (`$`), and its optional members:

- **turns**: the worker's sessions read off `~/.codex/sessions/` by their `cwd` (port `lib/agents/codex_session.py` and `test/codex_session.py`);
- **archive**: `codex archive <id>` for each of a reaped worker's sessions;
- **models**: the catalog in `~/.codex/models_cache.json` — visible slugs, efforts each accepts, and `upgrade` (replacement and retirement date). A missing or unreadable cache returns "unknown", never an error;
- **checkout probe**: the folder-trust prompt, and an `AGENTS.md` larger than `project_doc_max_bytes`.

Ports `test/e2e.sh`: "the two halves of an agent CLI" (codex parts), "the contract reaches an agent that has no hooks", "a worker whose CLI never exits". Also `test/agents.sh` (codex cases).

## Done when

Those scenarios pass, and `braid plugin test agent codex` is green with the cache present and absent.

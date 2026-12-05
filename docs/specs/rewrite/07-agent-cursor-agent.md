```braid
complexity: low
setup: no
blocked-by: 03-plugin-system
```

# The cursor-agent plugin

Builds on the `Agent` base class of #03-plugin-system.

## What to build

`plugins/agent/cursor-agent/`, ported from `lib/agents/cursor-agent.sh`: the command line, the skill prefix, no model catalog (it names no models), no effort unless configured.

## Done when

`braid plugin test agent cursor-agent` is green and `test/agents.sh`'s cursor-agent cases pass.

The old README listed Cursor model defaults the adapter never set; nothing is listed that the plugin does not do.

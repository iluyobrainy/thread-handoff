# Thread Handoff

`thread-handoff` is a local Codex skill that creates `HANDOFF_DOCUMENTS/` so a new Codex thread can continue a project with the important context from a prior thread.

## Install

In Codex, install the skill from this GitHub repo:

```text
https://github.com/iluyobrainy/thread-handoff
```

You can also install it manually by copying `thread-handoff/` into your Codex skills directory.

After installing, invoke:

```text
Use thread-handoff for this project.
```

You can also provide a Codex session ID or deeplink:

```text
Use thread-handoff for session 019e2360-3c4f-7e63-a651-7d0833346b9c.
```

The bundled Python script uses only the standard library. It collects local project/session facts, redacts likely secrets, and generates draft handoff documents for the active Codex model to polish.

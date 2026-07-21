# Security & Correctness Review — sd-webui-prompt-all-in-one

## HIGH — 2 postMessage vulnerabilities

1. **No origin check in bridge listener** (`prompt_all_in_one.js:291`)
   Validates `event.source` but never `event.origin`. A compromised same-domain page could inject `pai_update_prompt` messages and overwrite node widgets.

2. **Zero validation in iframe listener** (`static/index.html:907`)
   Accepts *any* `message` event with only `if (!data.type) return`. Any webpage can send `{type:'pai_set_prompt', positive:'...'}` and silently overwrite textareas. No `origin` or `source` check.

3. **Both sides postMessage to `'*'`** (`prompt_all_in_one.js:283`, `index.html:889`)
   Wildcard target origin leaks prompt data to any cross-origin listener.

**Fix:** Validate `event.origin` against `http://127.0.0.1:17861`. Use actual API URL as target origin.

---

## MEDIUM — Logic bug

**`findSelectedPromptBuilderNode` ignores selection** (line 410-420)
Despite the name, it returns the *first* `PromptBuilder` — never checks `isSelected`. The floating button + Ctrl+Alt always target the wrong node with multiple PromptBuilders.

---

## LOW (5 items)

- **`iframe sandbox` allows `same-origin`** — negates sandbox; iframe can access parent DOM.
- **Redundant sync** — postMessage (800ms) + HTTP polling (2000ms) run simultaneously, risking races.
- **`X-Frame-Options: ALLOWALL`** is non-standard; CSP `frame-ancestors` already covers framing.
- **API server crashes silently** — `__init__.py:49` pipes stderr to `DEVNULL`.
- **`/api/health` behind Basic Auth** — JS health check gets 401, extension silently falls back.

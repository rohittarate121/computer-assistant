# Project state: Computer Assistant

For an AI assistant reading this repository: read this file first. It says where the
project is, how we work, and which rules must never be broken. The owner updates it at
the end of every step. "Planned" means the code does not exist yet.

## 1. What we are building

A safe, read-only assistant that answers questions about the user's own computer in
plain language ("Do I need more RAM?"), on Windows and Linux. The AI only chooses from
a fixed menu of read-only tools and explains the results. Normal Python code runs the
tools, checks permission, hides private data and builds the evidence. This is a
portfolio and interview project, so the owner must understand and be able to defend
every part. Owner: Rohit (B.Tech CSE, CDAC; knows Java, Spring Boot, React, SQL).

## 2. Technologies

- Python 3.11+ (the owner uses 3.12), Pydantic, psutil, pytest, ruff.
- GitHub Actions on Windows and Ubuntu (Python 3.11 and 3.12), pip-audit, Dependabot
  for Actions. Dependencies are pinned in constraints-dev.txt.
- Planned: Gemini free tier and Ollama (local model) behind one adapter interface;
  optional Chroma for RAG notes.
- Not used on purpose: LangChain, Docker for the app, a database, Claude Code.
- Owner's machine: Windows 11, VS Code, PowerShell. Linux is tested through saved
  command outputs and CI machines.

## 3. Status

### Done and merged

- Phase 0: project skeleton, CI, pinned dependencies, pip-audit, Dependabot, STRIDE
  threat model, branch and pull request workflow.
- Phase 1 (safety core):
  - models.py: ToolResult with 7 statuses and static/live marking.
  - security/policy.py: Gate 1 allow-list of 8 get\_\* tools (fails closed).
  - security/redaction.py and field_rules.py: Gate 2 field allow-list, text cleaning,
    size cap, AiView (the only thing an AI may see).
  - security/consent.py: two scopes (computer_data, cloud_ai), per provider, model and
    policy version, read on every check, revocation is immediate.
  - security/message_screen.py: blocks obvious secrets in messages before a cloud send.
  - tools/: registry, executor (the single door), limits (CallLimiter, QuestionBudget).
  - collectors/runner.py: safe command runner (no shell, timeout, size cap, tree kill).
  - audit.py (metadata-only log, 30-day retention), logging_setup.py (scrubbed, no
    tracebacks by default), paths.py.
  - Architecture tests (only runner starts programs, only llm/ uses the network, only
    cli.py prints) and hostile-output tests.
- Step 2.1: get_os_info tool (no command needed), tools/builtin.py (build_registry),
  cli.py (consent status|grant|revoke, specs [--ai-view]), policy-version guard test.
  Verified on the owner's laptop: Windows 11 Home Single Language 10.0.26300 AMD64.
- Tests: 281 passed on Linux; on Windows 278 passed + 3 skipped (Linux-only file
  permission tests). Ruff clean.

### In progress

Step 2.2: CPU information tool (model name, cores, threads, architecture). First tool
to use run_command: lscpu on Linux and a read-only Windows query. Parsers are tested on
saved sample outputs. Also add a guard test that forbidden field names (see section 4)
can never appear in the Gate 2 rules or tool data models.

### Remaining

- Phase 2: 2.3 memory (total, usage, slots, firmware-reported maximum) and the RAM
  advice rules in code; 2.4 disks (type, size, free space), GPU name, battery.
- Phase 3: LLM adapters (Gemini, Ollama), agent loop with QuestionBudget, memory kept
  in RAM only, chat CLI, /privacy, /forget, /refresh, evidence line built by code,
  separate asks for sensitive categories, audit entries for consent and cloud sends.
- Phase 4: eval set (30-50 questions on saved machine snapshots), injection and leak
  suites, fix what they find.
- Phase 5: README, packaging (pipx), demo, release.
- Feature freeze: nothing else is added until the MVP has had manual testing.
  Later ideas, in order: health summary, "why is my computer slow?", RAG notes,
  computer model lookup, macOS, dashboard, desktop UI, voice, MCP.

## 4. Privacy tiers (design decision)

1. Basic facts: OS, CPU model and cores, RAM size and usage, memory slots, disk type,
   size and free space, GPU name. Covered by the one-time consent screen.
2. Ask first (planned, Phase 3): categories such as battery details and the computer
   model name. The assistant's own code (never the AI) asks "Share this with the AI?"
   with once / always / no, and it can be revoked. With a local model no question is
   needed because data stays on the machine.
3. Never collected, never sent, never asked: passwords, keys, tokens, files, browser
   data, usernames, computer name, serial numbers, UUIDs, MAC and IP addresses, Wi-Fi
   names, installed program lists, running program names, clipboard, screenshots,
   location. No tool exists for them. The assistant says it cannot access them by design.

## 5. Coding rules (do not break)

- Fail closed: if a check cannot be completed, deny, block or share nothing.
- Allow-lists, not block-lists. Gate 2 walks the rules, never the data.
- The AI never writes commands or arguments. Tools take no free text (NoArguments).
- Only collectors/runner.py starts programs. No shell. Fixed argument lists only.
- Only llm/ may use the network. Only cli.py may print. No eval, exec or pickle.
- Every tool follows one pattern: collector, pure parser tested on saved samples,
  Pydantic model, ToolSpec, Gate 2 rules in field_rules.py, registered in builtin.py.
- Changing field_rules.py needs a POLICY_VERSION bump and a new fingerprint in
  tests/test_policy_version.py.
- Never log or store messages or tool data. Logs are scrubbed. The audit log holds
  metadata only.
- Every new function has a test in the same commit. Never claim something works
  unless it was run.

## 6. How we work

- One small step at a time, on its own branch, with a pull request. 5 green checks
  (4 test jobs plus pip-audit), Squash and merge, delete the branch, pull main.
- After changing dependencies: cmd /c "pip freeze --exclude-editable > constraints-dev.txt".
- Explain each new concept first in simple English (what, why, how, where used, what
  if missing, interview line). Give whole-file replacements when a file changes a lot,
  because the owner's formatter re-wraps lines. Keep replies short; paste only the
  last lines of test output.
- At the end of each step, update this file.

## 7. How to resume in a new AI chat

Say: "Read docs/PROJECT_STATE.md in my repository rohittarate121/computer-assistant
first, then continue with the step under 'In progress' and follow section 6."
If the AI cannot read the repository, paste this file into the chat.

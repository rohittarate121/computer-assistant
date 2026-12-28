# Project state: Computer Assistant

For an AI assistant reading this repository: read this file first. It says where the
project is, how we work, and which rules must never be broken. The owner updates it
before moving to a new chat. "Planned" means the code does not exist yet.
Last updated: 28 December 2026.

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
- Ollama (local model) behind the LLMProvider interface in llm/base.py, called with the
  standard library only. Default model qwen3.5:4b; qwen3.5:2b-q4_K_M also works.
- Planned: Gemini free tier behind the same interface; optional Chroma for RAG notes.
- Not used on purpose: LangChain, Docker for the app, a database, Claude Code.
- Owner's machine: Windows 11 laptop with 16 GB RAM (large local models are tight),
  VS Code, Command Prompt or PowerShell. Linux is tested through saved samples and CI.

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
- Phase 2 tools (in collectors/, registered in tools/builtin.py):
  - get_os_info: platform and /etc/os-release, no command.
  - get_cpu_info: lscpu on Linux, Win32_Processor on Windows.
  - get_memory_info: psutil.
  - get_memory_slots: Windows only. Linux says unavailable, because it needs root.
  - get_disks: system drive space, and SSD or HDD per built-in disk.
  - A guard test keeps forbidden field names out of the rules and models.
  - POLICY_VERSION is 5.
- RAM advice (advice/ram.py): fixed rules (70% busy, 85% very full), verdict first, and
  YES or NO on adding RAM without removing any. One reading never proves an upgrade.
- Phase 3, local AI:
  - llm/base.py (a tool call has no arguments), llm/fake.py, llm/ollama.py (loopback
    address only, no proxy or redirect, cloud models refused).
  - agent.py: loop limited by QuestionBudget, only AiView reaches the model, evidence
    and RAM verdict built by code, non-local providers refused.
  - grounding.py: warns about GB, % and MHz figures that are not in the facts, and about
    claims that the assistant did something.
  - history.py: last 3 exchanges, in memory only, no tool results.
  - cli.py: consent status|grant|revoke, specs [--ai-view], ram, demo, ask,
    chat (/privacy /forget /refresh /exit), eval [--model] [--category] [--show-all].
- Phase 4, started: evaluation.py, 33 questions on 3 made-up computers.
- Tests: 487 passed + 1 skipped on Linux; 485 passed + 3 skipped on Windows (Linux-only
  file permission tests). Ruff clean.
- Verified on the owner's laptop: all five tools, ask, chat and eval.

### Evaluation results

Both runs used the same 32 questions, before the two disk questions replaced one.

- qwen3.5:4b: 31 of 32 in 1.7 minutes. The one failure was a correct answer taken from
  chat history.
- qwen3.5:2b-q4_K_M: 29 of 32, but reading the answers showed at least 6 wrong ones.
- The current 33 questions have not been run with a real model yet.

### Known issues

1. A follow-up that repeats a figure from an earlier turn gets a false "not found in
   your computer's facts" warning.
2. The model calls usable memory (total_gb) "installed". Installed is modules_total_gb.
3. Asked why the computer is slow, qwen3.5:4b suggests more RAM from one reading.
4. The figure check misses a real number with the wrong label. The action warning only
   catches common phrases. Evaluation checks are word matching.
5. Memory readings during ask or chat include the loaded model. To read without it, run
   `ollama stop <model>`, then `ram`.
6. Virtual machines can report the wrong disk type.
7. security/message_screen.py is not used yet. It is for cloud sends.

### In progress

Step 4.3 (not started): correct memory facts, whatever the model says.

- 4.3a: code prints the facts with clear labels (in use, available, usable, installed,
  maximum) above the AI text. Consider renaming total_gb to usable_gb (policy bump).
- 4.3b: no false warning when a follow-up repeats an earlier, verified figure.
- Then run `eval --show-all` and read the answers.

Start with 4.3a, as its own pull request.

### Remaining (suggested order)

- Memory and CPU sampling over a few minutes of normal work (for example
  `ram --minutes 5`): no background service, nothing stored. Single readings on the
  owner's laptop have ranged from 67% to 93%.
- Phase 2: GPU name; battery and computer model (both ask-first).
- Phase 3: Gemini adapter with cloud_ai consent and message screening, separate asks for
  sensitive categories, audit entries for consent and cloud sends.
- Phase 4: injection and leak suites, new questions that nothing was tuned on, fix what
  they find.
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
- Python does the calculations and gives the verdicts; the AI explains. Never rely on
  the system prompt alone for safety or correctness.
- Compare evaluation scores only between runs with the same questions and checks, and
  change one thing at a time. Read the answers as well as the score.

## 6. How we work

- One small step at a time, on its own branch, with a pull request. 5 green checks
  (4 test jobs plus pip-audit), Squash and merge, delete the branch, pull main.
- Make the branch before editing, and never push straight to main.
- After changing dependencies: cmd /c "pip freeze --exclude-editable > constraints-dev.txt".
- Explain each new concept first in simple English (what, why, how, where used, what
  if missing, interview line). Give whole files or whole functions, because small edits
  have been easy to misplace and the owner's formatter re-wraps lines. Keep replies
  short; paste only the last lines of test output.
- Update this file only before moving to a new chat.

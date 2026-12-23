# Threat model: Computer Assistant

Status: v0.2, end of Phase 1 (the safety core). "Done" means the code and its tests
exist and pass. "Planned" means it does not exist yet. Built and tested here does not
yet mean wired into a running chat: the chat arrives in Phase 3.
We update this file at the end of every phase.

## What we protect

- Private information about the user's computer and anything that identifies the user.
- The machine itself: the assistant must never change or damage it.
- Secrets: API keys and the user's consent choices.
- Correct answers: wrong specs can lead to wrong decisions.

## Who or what could attack

1. Hostile text inside data, for example a device name that says "ignore your rules".
2. A confused or manipulated LLM that asks for tools it should not use.
3. A compromised dependency or CI action.
4. Another program or user on the same computer reading our logs or settings.
5. Someone watching the network, or the cloud AI provider, seeing what we send.
6. The user, by accident, typing a password or key into the chat.

Out of scope: an attacker who already has admin or root rights, or malware running
as the same user. It can do anything the assistant can do. We also do not defend
against a compromised operating system.

## Trust boundaries

- LLM output is untrusted. Python code decides what runs.
- Tool output is untrusted data, never instructions.
- User messages are untrusted: they may hold secrets, and they reach a cloud model
  only after the message screen.
- Anything sent to a cloud model leaves the machine and cannot be recalled.

## STRIDE

| Threat                 | Example                                                                                | Done                                                                                                                                                                                                                                | Planned                                                                                                                     |
| ---------------------- | -------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| Spoofing               | A lookalike program runs instead of a real command; a fake AI server answers           | Tool names must match exactly, and anything unexpected is denied (Gate 1)                                                                                                                                                           | Run commands from full trusted paths (Phase 2); fixed HTTPS endpoints and Ollama on localhost only (Phase 3)                |
| Tampering              | Consent file edited; a package or CI action replaced; tool output used to steer the AI | Consent file validated on every read, invalid means no consent, atomic writes; pinned dependencies, pip-audit, Dependabot for Actions, read-only CI token; tool output allow-listed and cleaned (Gate 2)                            | Pin Actions to commit SHAs, hash-checked installs, signed releases                                                          |
| Repudiation            | Nobody can tell what ran or what was sent                                              | Metadata-only audit log of tool calls with 30-day retention                                                                                                                                                                         | Record consent changes and cloud sends (Phase 3); refuse a cloud send if its audit entry cannot be saved                    |
| Information disclosure | Private data reaches the cloud, logs or reports; prompt injection tries to leak data   | No identifiers collected; Gate 2 default-deny field allow-list with text cleaning; separate consent per provider, model and policy version; outgoing message screen; scrubbed logs with no tracebacks by default; fake-secret tests | Wire Gate 2 and the message screen into the agent (Phase 3); privacy command and payload preview; consent text per provider |
| Denial of service      | A command hangs or floods output; the AI loops                                         | Command timeouts, output caps, process-tree kill; run limits, result reuse and failure memory; per-question budget (built)                                                                                                          | Use the budget in the agent loop (Phase 3)                                                                                  |
| Elevation of privilege | The AI runs arbitrary commands, or the app runs as admin                               | No shell; fixed command lists; no free-text tool arguments; no write tools; architecture tests allow only the runner to start programs and only AI adapters to use the network; no elevation code                                   | Optional sudo rule for one Linux command (Phase 2)                                                                          |

## Known limitations

- There are no collectors or chat yet, so this model covers the safety core.
- Linux is tested on CI machines (virtual hardware), not on real Linux laptops.
- The message screen is heuristic. It misses secrets in ordinary sentences, emails,
  phone numbers and ID numbers.
- Text cleaning cannot stop plain-English prompt injection. We limit what a tricked
  AI can do and measure the rest with evals (Phase 4).
- Time limits cover external commands. In-process calls such as psutil have none.
- Free-tier cloud models may use data to improve their products. Local mode is the
  most private option.
- On Windows, file privacy relies on the per-user folder. On Linux, files are owner-only.
- GitHub Actions are pinned by version tag, not commit. There are no signed releases
  or software bill of materials yet.

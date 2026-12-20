# Threat model: Computer Assistant

Status: draft v0.1 (Phase 0). Items marked "Planned" are not built yet.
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

Out of scope: an attacker who already has admin or root rights, or malware running
as the same user. It can do anything the assistant can do. We also do not defend
against a compromised operating system.

## Trust boundaries

- LLM output is untrusted. Python code decides what runs.
- Tool output is untrusted data, never instructions.
- Anything sent to a cloud model leaves the machine.

## STRIDE

| Threat                 | Example                                                                              | Mitigation                                                                                                                                                     | Status                                                   |
| ---------------------- | ------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------- |
| Spoofing               | A lookalike program runs instead of the real command, or a fake AI server answers    | Run commands from fixed trusted paths, fixed HTTPS endpoints, Ollama on localhost only                                                                         | Planned (Phases 1-3)                                     |
| Tampering              | A program edits the consent file or settings; a package or CI action is replaced     | Validate files on every read and treat invalid as denied; pinned dependencies, pip-audit, Dependabot, read-only CI token                                       | Pins, audit, CI token: Done. Rest: Planned (Phase 1)     |
| Repudiation            | Nobody can tell what ran or what was sent                                            | Audit log of every decision, tool, status and consent change, without private data                                                                             | Planned (Phase 1)                                        |
| Information disclosure | Private data reaches the cloud, logs or reports; prompt injection tries to leak data | Collect no usernames, hostnames, serials or MACs; Gate 2 field allow-list; consent per provider and model; block on redaction failure; tests with fake secrets | Planned (Phase 1)                                        |
| Denial of service      | A tool hangs, floods output, or the LLM loops                                        | Timeouts, output size caps, tool-round limit, call-rate limit                                                                                                  | Planned (Phase 1)                                        |
| Elevation of privilege | LLM runs arbitrary commands; app runs as admin; command injection                    | No shell, fixed commands, no free-text arguments, no write tools, run as a normal user                                                                         | Guard test for shell=True: Done. Rest: Planned (Phase 1) |

## Known limitations

- Linux is tested on CI machines (virtual hardware), not on real Linux laptops.
- No signed releases or software bill of materials yet.
- Free-tier cloud models may use data to improve their products. We send minimal
  fields, and local mode is the most private option.

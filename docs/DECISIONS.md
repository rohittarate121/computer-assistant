# Design decisions

Each entry says what we chose, why, and what it costs.

1. **Fail closed.** If a check cannot be completed, the answer is no (deny, block,
   send nothing). Cost: sometimes a harmless request is refused.
2. **Allow-lists, not block-lists.** Gate 1 lists tool names and Gate 2 lists fields,
   and Gate 2 walks the rules, not the data, so unlisted data is never even read.
   Cost: every new tool needs its fields reviewed before the AI can see anything.
3. **The AI never writes commands or arguments.** Tools take no free text and each
   runs a fixed command with no shell. Cost: less flexible than a "run command" tool,
   but the risk of such a tool has no upper limit.
4. **Typed results with honest statuses.** Seven statuses, and impossible states
   cannot be built, so "unknown" is never confused with "zero".
5. **Consent is explicit, separate and revocable.** Two scopes, tied to provider,
   model and policy version, read from the file on every check. The executor requires
   a consent object, because an optional one would fail open.
6. **Metadata-only audit log.** Dates, numbers and short identifiers only. Local tool
   calls continue if it cannot be written; cloud sends will not.
7. **Limits live inside the door.** Reuse, a rate limit and failure memory sit after
   the consent check, so a cached result can never outlive a revoked consent.
8. **The secret screen is a safety net.** Plain patterns, no heavy library. It will
   have false positives and misses, and it never repeats what it found.
9. **Python for the core.** Best libraries for system information, AI and later MCP.
   Java and Spring AI are possible but add install weight for a local tool.
10. **No agent framework.** There are only a few LLM calls, so plain code is easier to
    test and to explain.
11. **Windows first, Linux through saved outputs and CI.** I own a Windows laptop. The
    README will say exactly what was tested where.
12. **Rules as tests.** Architecture tests fail if code starts programs, uses the
    network or prints outside its allowed place.
13. **Pinned dependencies with a constraints file and pip-audit.** Simple and
    reproducible. Cost: no install hashes yet.

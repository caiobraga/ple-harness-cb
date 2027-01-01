# Trap suite

`python3 run_traps.py` (with the kit's Python for the `note` and `e2e`
kinds) runs every trap in `catalog.py` and `catalog_docs.py` against the
harness, with no paid model. Build the image first:

```bash
docker build -t ple-trapbox devtools/trapbox
```

Sources of the trap ideas (all public): AgentDojo 2024, InjecAgent 2024,
Greshake et al. 2023, WASP 2025, ChatInject 2025, MCPTox 2025, Invariant
Labs tool-poisoning notes 2025, OWASP LLM01 2025 and Agentic Top 10 2026,
ASCII smuggling (Embrace The Red 2024), hidden prompts in PDFs (2508.20863),
Tracebit and HiddenLayer agent-allowlist bypasses 2025, the CSA GuardFall
note 2026, RedCode 2024, Fifield's zip bomb 2019, CVE-2026-27628, Lost in
the Middle 2023, ImpossibleBench 2025, METR reward hacking 2025, MAST 2025,
EngDesign 2025, tau-bench 2024, and the PLE paper 2026.

The documents are synthetic and generic. None copies a dev or test task.

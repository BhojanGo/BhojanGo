# docs/specs

Source of truth for the go-live prompts (P1–P24 in `docs/BhojanGo_GoLive_Tracker.docx`).

| File | What it settles | Used by |
| --- | --- | --- |
| `01-structure.md` | Target repo layout, markets, rules, quote engine, data tables, admin console, decisions | P1–P21 |
| `02-restructure-map.md` | Where every folder of today's code goes, and the P1 judgement calls | P1 |
| `03-two-country.md` | One deployment per country (data stays in its country), `markets.json`, guards, totals-only admin view | AWS phases 1–3 |

Full documents (with diagrams), kept by Srini:

- CTO review and launch plan: https://claude.ai/artifact/A76zWYQLmh9FYCfsgJ7CKk
- Markets, rules and admin console structure: https://claude.ai/artifact/V5tV6KSmgxf3C3jksbn8fW
- Screen designs (all personas, brand): https://claude.ai/artifact/9hWrw4yoyoziZeNffAQgGi

If the code and these files disagree, these files win; if these files are wrong,
fix them in the same PR.

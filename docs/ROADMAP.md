# Yahoo Fantasy Basketball Analytics Roadmap

The first release should let a reviewer answer a concrete question with synthetic data. Did a weekly loss reflect weak performance or a difficult matchup?

| Horizon | User outcome | Evidence required |
| --- | --- | --- |
| Current · v0.9 | Inspect a validated SQLite snapshot and compare weekly categories | Existing All-Play example, schema, offline rehearsal and quality warnings |
| Now · v1.0 | Reproduce a descriptive report without a Yahoo account | Clean-install transcript, synthetic BI dataset, dashboard, CI and a documented degraded mode |
| Next · v1.x | Understand why player minutes changed | Injury and lineup history, timestamped sources, teammate return case studies and a decision journal |
| Later · v2.x | Compare legal lineup moves and outcome probabilities | Date-aware lineup tests, calibration by week, and comparison against holding the roster |

## v1.0 delivery plan
These are acceptance criteria, not claims of completed work. Track dates and owners in GitHub Projects.

1. **Feed reliability** — Diagnose NBA history failures. Surface freshness and fallback coverage in both SQL and the report.
2. **Onboarding** — Verify a fresh Windows checkout with Python 3.11. Keep live credentials optional for reviewers. Document the existing warehouse prerequisite separately.
3. **Regression coverage** — Run the existing offline rehearsal and new collection tests. Check snapshot row counts, duplicate keys and failure preservation.
4. **BI demo** — Build one Tableau or Power BI report with synthetic data. Include a weekly matchup, All-Play, category ranks, source and refresh timestamp. Reconcile two filter selections to saved SQL results. Provide a screenshot and a short walkthrough.
5. **Release** — Tag v1.0.0 only after the checklist passes, or explicitly document approved scope changes. Publish release notes, sample data provenance, known limitations and reproduction instructions.

## Design decisions
- Keep SQLite while the product serves a single analyst. Revisit when concurrent writes or hosted access are required.
- Preserve decision-time inputs separately from outcomes. Track published time, ingestion time and decision time to avoid look-ahead bias.
- Separate a player's missing data from a recorded zero. A complete weekly team comparison does not guarantee complete game history.
- Keep auction and draft valuation in a separate project.

## Maintaining this document
Update scope and rationale through a pull request. Use one issue per deliverable and one milestone per release. Avoid duplicating live task status here.

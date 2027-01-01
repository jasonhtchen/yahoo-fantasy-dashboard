# Yahoo Fantasy Basketball Analytics Roadmap

**Did I lose because my team played poorly, or because my opponent had an unusually strong week?**

The [All-Play example](../README.md#what-one-loss-can-hide) compares one team's weekly totals against every opponent. In v1.0, a reviewer should be able to reproduce that comparison with synthetic data and no Yahoo account.

## Product roadmap

```mermaid
flowchart TD
    baseline("✅ v0.9 · Descriptive Analytics") --> review("🟡 Engineering Review & Deep Dive")
    review --> data("`Data Reliability
NBA Game Log`")
    review --> docs("`Documentation
Installation & Testing`")
    review --> bi("`BI Dashboard
Tableau / Power BI`")
    data --> launch("🚀 v1.0 · Portfolio Release")
    docs --> launch
    bi --> launch
    launch --> diagnostic("v1.x · Diagnostic Analytics")
    diagnostic --> rotation("Injury & Rotation Analysis")
    diagnostic --> news("News Integration")
    diagnostic --> journal("Decision Journal")
    rotation --> forecast("v2.x · Predictive Analytics")
    news --> forecast
    journal --> forecast
    forecast --> simulation("Monte Carlo & Optimization")
    simulation --> engine("Recommendation Engine")

    classDef shipped fill:#dcfce7,stroke:#4d9971,color:#14532d
    classDef current fill:#fef3c7,stroke:#ca8a04,color:#854d0e
    classDef work fill:#e0f2fe,stroke:#7aacc9,color:#075985
    classDef release fill:#dbeafe,stroke:#6896df,color:#1e40af
    classDef future fill:#ede9fe,stroke:#a78bfa,color:#5b21b6
    class baseline shipped
    class review current
    class data,docs,bi,rotation,news,journal,simulation,engine work
    class launch release
    class diagnostic,forecast future
```

**Current focus** — Trace a weekly report back to its source data during the engineering review. Three parallel efforts support the v1.0 release. The later phases build on the evidence recorded at decision time.

## v1.0 delivery plan

The v0.9 baseline includes a validated SQLite snapshot, a documented schema, an offline rehearsal and data quality warnings. The following checks define the target for v1.0.

| Workstream | Acceptance criteria |
| --- | --- |
| Data reliability | Diagnose NBA Game Log failures. Show data freshness and fallback coverage in both SQL and the report. Document what remains available during an outage. |
| Installation | Record a clean Windows installation with Python 3.11. Verify the offline path without credentials and document the existing warehouse required for live mode. |
| Testing | Run the offline rehearsal and collection regression tests in CI. Check snapshot row counts, duplicate keys and preservation of prior data after a failed refresh. |
| BI dashboard | Build one Tableau or Power BI report with synthetic data. Include a weekly matchup, All-Play, category ranks, source and refresh time. Reconcile two filter selections against saved SQL results. Provide a screenshot and a short walkthrough. |

**Release decision** — Tag `v1.0.0` once the checks pass or approved scope changes are documented. Publish release notes, sample data provenance, known limitations and reproduction instructions.

## After v1.0

### v1.x · Diagnostic analytics

**Why did a player's minutes change?** Match injury and lineup history to timestamped reports. Use a teammate's return as a case study. Record the available alternatives and the reasoning behind each roster move in a decision journal.

### v2.x · Predictive and prescriptive analytics

**Would a roster move improve my odds?** Simulate category outcomes for moves that are legal on the relevant lineup date. Compare each move with holding the current roster. Backtest against historical weeks and check probability calibration before using the results to rank recommendations.

## Design decisions

- Keep SQLite while the product serves a single analyst. Revisit when concurrent writes or hosted access are required.
- Preserve decision-time inputs separately from outcomes. Track published time, ingestion time and decision time to avoid look-ahead bias.
- Separate a player's missing data from a recorded zero. A complete weekly team comparison does not guarantee complete game history.
- Keep auction and draft valuation in a separate project.

## Maintaining this document

Track dates and owners in GitHub Projects. Update scope and rationale through a pull request. Use one issue per deliverable and one milestone per release. Avoid duplicating live task status here.

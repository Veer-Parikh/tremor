# Architecture overview

Six layers plus a shared foundation. Data moves **down** the layers: sources become raw files,
raw files become a labelled dataset, models are trained and scored inside walk-forward folds,
and only saved outputs reach the dashboard and reports. One folder per layer, so the diagram
and the file tree match.

```mermaid
flowchart TD
    subgraph L1["1 · Ingest  (src/tremor/ingest)"]
        A[announcements.py<br/>BSE / NSE feed] --> RAW
        P[pdfs.py<br/>download + parse] --> RAW
        PR[prices.py<br/>OHLCV raw + adj] --> RAW
        M[master.py<br/>point-in-time company master] --> RAW
    end
    RAW[(data/raw<br/>Parquet, never edited)]

    subgraph L2["2 · Prep  (src/tremor/prep)"]
        C[clean.py] --> AL[align.py<br/>t0 rule 15:30 IST] --> LB[labels.py<br/>ar_1d ar_5d label_1d label_5d]
    end
    RAW --> C
    LB --> EV[(data/processed/events)]

    subgraph L3["3 · Features  (src/tremor/features)"]
        FS[structured.py<br/>history < t0 only]
        FT[text.py<br/>TF-IDF per fold, cached embeddings]
    end
    EV --> FS & FT

    subgraph L4["4 · Models + Validation"]
        WF[validation/walkforward.py<br/>expanding, purge, embargo]
        MD[models/*<br/>ProbabilisticClassifier]
        MT[validation/metrics.py]
    end
    FS & FT --> WF --> MD --> MT
    MD --> OOF[(artifacts/<br/>fold predictions, models)]

    subgraph L5["5 · Evaluate"]
        CA[validation/calibration.py]
        SH[explain/shap_report.py + ablations.py]
        BT[backtest/engine.py + costs.py]
    end
    OOF --> CA --> BT
    OOF --> SH
    CA & SH & BT --> REP[(reports/results.csv<br/>reports/figures)]

    subgraph L6["6 · Present  (app/)"]
        ST[Streamlit, read-only]
    end
    REP --> ST
    OOF --> ST

    FOUND["Foundation (src/tremor/core): config · logging · paths · seeds · timing<br/>+ leakage tests (tests/leakage) cutting across every layer"]
```

## Runtime topology

```text
           host filesystem (bind-mounted)
  config/  data/  artifacts/  reports/  logs/
     │       │        │          │        │
┌────┴───────┴────────┴──────────┴────────┴───┐
│ pipeline container  (tremor data|train|eval)│  writes data, artifacts, reports, logs
└─────────────────────────────────────────────┘
┌─────────────────────────────────────────────┐
│ app container  (Streamlit :8501)            │  reads artifacts + reports (ro)
└─────────────────────────────────────────────┘
┌─────────────────────────────────────────────┐
│ dev container  (pytest, ruff, mypy, make)   │  mounts whole repo
└─────────────────────────────────────────────┘
```

Details: [`../../infra/README.md`](../../infra/README.md), ADR-0008.

## Command → layer mapping

| Command | Layers | Phases | Reads | Writes |
| --- | --- | --- | --- | --- |
| `tremor data` | 1, 2 | 1, 2 | internet (cached), `data/raw` | `data/raw`, `data/interim`, `data/processed` |
| `tremor train` | 3, 4 | 3, 4, 5 | `data/processed` | `artifacts/`, `reports/results.csv` |
| `tremor eval` | 5 | 6 | `artifacts/`, `data/processed` | `reports/`, `artifacts/` |
| `streamlit` | 6 | 7 | `reports/`, `artifacts/` | nothing |

See also: [`data-contracts.md`](data-contracts.md), [`repository-layout.md`](repository-layout.md).

# OncoImmunoRAG

A Retrieval-Augmented Generation (RAG) system for **oncology immunotherapy** literature.

## Features
- **Ingestion**: load & clean PDF papers from `data/raw/`.
- **Retrieval**: vector search over `data/vector_db/` (ChromaDB).
- **Grading**: evidence-level scoring of retrieved passages.
- **Evaluation**: harness for retrieval & answer quality.

## Project Layout
```
OncoImmunoRAG/
├── data/
│   ├── raw/           # source PDFs
│   └── vector_db/     # persistent Chroma store
├── src/
│   ├── ingestion/     # load + clean PDFs
│   ├── retrieval/     # vector search
│   ├── grading/       # evidence grading
│   └── evaluation/    # evaluation scripts
├── tests/
└── pyproject.toml
```

## Setup and launch

Use Python 3.12 (the CI-tested version) and Poetry 2. Run from the repository root:

```bash
poetry env use 3.12
poetry check --lock
poetry install
poetry run python -m streamlit run app.py
```

If Poetry cannot locate Python 3.12, give `poetry env use` the absolute path to
that interpreter. Open the local URL printed by Streamlit (normally
`http://localhost:8501`). There is no `oncoimmuno-rag` console command.

The page can render without an API key. For live model calls, set
`OPENAI_API_KEY` in the launching shell; never put a real key in the tracked
`config.yaml`. See `.env.example` for configuration and precedence. The app
does not automatically read `.env`. Full local retrieval also needs an
authorized PDF collection, a built Chroma index, and the embedding model
available locally or downloadable. Those data and weights are not shipped in
the Git checkout.

## Offline regression tests

After installing the locked dependencies:

```bash
poetry run python -m pytest
poetry run python -m pytest tests/test_app_smoke.py
```

The app smoke test starts the actual Streamlit entry point without a key,
asserts the three main tabs render, and checks the missing-credential message.
It does not grade a paper or measure retrieval quality. Treat the project's
current per-paper score as an engineering prototype, not a clinically
validated GRADE certainty judgment.


### Data directories and offline checks

Set `ONCO_DATA_DIR` to move `raw/` and `vector_db/` together without moving the
repository. Relative overrides are resolved from the repository, not the
shell's current directory. The verification and holdout catalogues remain
where the existing benchmark scripts expect them. New index builds never
replace a populated destination; use a separate empty output and verify it
before switching the configured data directory.

For fast checks without the model stack at collection time:
`poetry run pytest -o addopts= tests/test_selector.py tests/test_pubmed_client_contract.py tests/test_diagnostics.py`.
Run the full suite for application startup and ingestion. The batch 3/4 and
holdout reranking scripts also accept `--dry-run` to list work without calling
the model or writing results.


Plots are optional. In a separate Python environment install
`requirements-figures.txt` and run e.g. `python scripts/plot_knowledge_graph.py`.
Generated charts go to `result/generated/` (or `ONCO_FIGURE_DIR`) and do not
replace tracked historical outputs. Plotly HTML works offline; Plotly PNG
export is optional and requires Kaleido and a compatible browser. For Chinese
labels install a CJK font such as Noto Sans CJK SC or Microsoft YaHei first.
Existing figure scripts use their embedded demonstration numbers; rerunning
them does not rerun or validate a benchmark.

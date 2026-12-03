# Published-paper audit

`osaudit.toml` audits the complete published PDF, including its tables.
`paper/published.pdf` is the unchanged CC BY 4.0 version of record:
[doi:10.7759/s44389-026-00392-5](https://doi.org/10.7759/s44389-026-00392-5).
Its SHA-256 is `bac6d530c75a069b4422c1144a0d0e86ba53185983d811c8926d8d4ed1aaa589`.

The export adapter recomputes the existing analyses, checks all seven generated
tables against the committed CSVs, and exports named quantities and source
records. It does not rescore responses, edit historical evidence, or extract
results from the paper. Percentage rounding is explicit. Negative quantities
spelled as "minus" in the PDF have magnitude mappings because the auditor's PDF
number parser reads the magnitude.

The allowances in the configuration are individually scoped by PDF page and
occurrence. They describe publisher identifiers and dates, model-version labels,
declared design settings, and cited results from other studies. They do not
exempt empirical results from this study.

Install Python 3.13 or newer, Poppler's `pdftotext`, and the pinned auditor:

```sh
python3 -m pip install 'git+https://github.com/ASSERT-KTH/osaudit.git@79e3bb737266e3162f66e4f213a4e985975bd5fb'
osaudit
osaudit results --inputs --rerun --timeout 120
```

Run those commands from the repository root. All checks are silent and exit 0
when clean. The second command verifies every input hash and reruns the adapter.

To regenerate `analysis/audit/published_results.json`, commit changed analysis
instruments first, then run:

```sh
osaudit run \
  --input data \
  --input prompts/prompt-v1.md \
  --input analysis/consensus \
  --input analysis/verification/tool-model-register.md \
  --input analysis/scoring \
  --input analysis/sensitivity \
  --input analysis/citation-audit/meta-llama-4-urls.csv \
  --input analysis/citation-audit/evidence.csv \
  --input analysis/audit/sources/scores-adjudicated-before-citation-revision.csv \
  -o analysis/audit/published_results.json \
  -- python3 analysis/scripts/export_audit_results.py
```

The historical score CSV is copied unchanged from commit
`d7a3d5da6e1ad61b9527f6ce7c602c8c3139f663`, path
`analysis/scoring/scores-adjudicated-2026-09-01.csv`. It traces the paper's statement
that Meta's adjudicated total was 11 before the citation revision. Current scores
remain in `analysis/scoring/`.

This audit establishes mechanical traceability and reproducibility. The source
coding, historical verification decisions, and scientific conclusions remain
available for review in their original records.

## PDF extraction compatibility

The [endorsement review](https://github.com/monperrus/arxiv-endorsement/pull/74#issuecomment-7368660606)
reported 33 unused numeric entries. Reading-order PDF extraction with hyphens
preserved reproduces that count and all 30 entry locations displayed in the
review. Default reading-order extraction on the Ubuntu versions tested produces
39 findings, including those same entries and six hyphenation-related findings.
Reading-order extraction places some table
cells on isolated numeric lines, which the auditor masks as page or section
numbers. For example, page 20 contains `0.84` in both the prose and Table 9;
reading-order extraction leaves only one auditable occurrence.

The pinned auditor calls `pdftotext -layout`. Its output preserves those table
cells, and the unchanged configuration passes. The comparison identifies an
extraction mode that reproduces the reported findings; it does not establish
which binary or checkout the external checker used.

Run the regression comparison after installing the pinned auditor above:

```sh
python3 -m unittest discover -s analysis/audit/tests -v
```

The comparison checks numeric findings using both extraction modes. CI also runs
the unmodified `osaudit --json` and full reproduction checks separately, on
Ubuntu 22.04, 24.04, and 26.04. The paper, empirical results, and scoped mappings
are retained unchanged.

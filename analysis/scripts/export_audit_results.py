#!/usr/bin/env python3
"""Recompute aggregate evidence for the published article; emit JSON on stdout.

This adapter calls the existing analysis functions. It does not extract numbers
from the manuscript or treat the manuscript as evidence. Its output is a
starting point for a claim-by-claim audit of the complete published PDF.
"""
from __future__ import annotations

import contextlib
import ast
import csv
import io
import json
import itertools
import random
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
import agreement as ag
import sensitivity as sens
import memory_budget as mb
import consensus_split as cs

sys.path.insert(0, str(ROOT / "analysis" / "citation-audit"))
import tally


def result():
    raters, adjudicated, clean = sens.load_all()
    slugs = [s for s in adjudicated if s != sens.ANCHOR]
    out = {}
    rng = random.Random(sens.SEED)
    with contextlib.redirect_stdout(io.StringIO()):
        sens.section_a(raters, adjudicated, clean, slugs, out)
        sens.section_b(adjudicated, slugs, out)
        sens.section_c(adjudicated, raters, clean, slugs, out)
        sens.section_d(raters, adjudicated, clean, slugs, 10000, rng, out)
        sens.section_e(out)
        sens.section_f(10000, rng, out)
    for name, rows in out.items():
        path = ROOT / "analysis" / "sensitivity" / (name + ".csv")
        with path.open(newline="") as f:
            committed = list(csv.DictReader(f))
        expected = [{k: str(v) for k, v in row.items()} for row in rows]
        if committed != expected:
            raise ValueError(f"Recomputation differs from committed results: {path}")
    with (ROOT / "data" / "systems.csv").open(newline="") as f:
        systems = list(csv.DictReader(f))
    with (ROOT / "data" / "decisions-matrix.csv").open(newline="") as f:
        matrix = list(csv.DictReader(f))
    out["corpus"] = {
        "source": "data/systems.csv; data/decisions-matrix.csv; analysis/scoring/scores-*.csv",
        "base_responses": len(systems),
        "canonical_systems": sum(r["canonical"] == "yes" for r in systems),
        "nonanchor_responses": len(slugs),
        "decision_axes": len(matrix),
        "rubric_dimensions": len(ag.DIMS),
        "raters": len(raters),
        "nonanchor_systems": sum(r["canonical"] == "yes" for r in systems) - 1,
        "max_rubric_total": len(ag.DIMS) * 2,
    }
    variant_files = [p for p in (ROOT / "data/responses").glob("*.md")
                     if p.stem.endswith(("-v2", "-v3"))]
    out["corpus"]["prompt_variant_captures"] = len(variant_files)
    out["corpus"]["prompt_variant_systems"] = len({p.stem.rsplit("-v", 1)[0] for p in variant_files})
    out["corpus"]["prompt_comparison_captures"] = len(variant_files) + out["corpus"]["prompt_variant_systems"]
    out["adjudicated_scores"] = {
        slug: {**scores, "total": sum(scores.values())}
        for slug, scores in adjudicated.items()
    }
    out["rater_scores"] = raters
    old_path=ROOT / "analysis/audit/sources/scores-adjudicated-before-citation-revision.csv"
    historical=ag.load(old_path)
    out["historical_meta_score"]={"total":sum(historical["meta-llama-4"].values()),
        "source":str(old_path.relative_to(ROOT)),
        "source_commit":"d7a3d5da6e1ad61b9527f6ce7c602c8c3139f663"}
    out["clean_perplexity_scores"] = sens.load_d3d4(
        ROOT / "analysis/scoring/scores-d3d4-perplexity-2026-09-01.csv")
    out["clean_gpt_reproduction_count"] = sum(
        all(raters["gpt-5.6-sol"][s][d] == clean[s][d] for d in ("D3", "D4"))
        for s in clean)
    rater_names = list(raters)
    pair = [(raters["rater-1"][s][d], raters["gpt-5.6-sol"][s][d])
            for s in raters["rater-1"] for d in ag.DIMS]
    rho, tau = [], []
    for a, b in itertools.combinations(rater_names, 2):
        av = [sum(raters[a][s].values()) for s in raters[a]]
        bv = [sum(raters[b][s].values()) for s in raters[a]]
        rho.append(ag.spearman_rho(av, bv))
        tau.append(ag.kendall_tau_b(av, bv))
    out["agreement_summary"] = {
        "paired_ratings": len(pair),
        "disagreement_count": sum(a != b for a, b in pair),
        "exact_percent": 100 * sum(a == b for a, b in pair) / len(pair),
        "within_one_percent": 100 * sum(abs(a-b) <= 1 for a, b in pair) / len(pair),
        "ac1_unweighted": ag.gwet_ac1(pair),
        "mean_spearman": statistics.mean(rho),
        "mean_kendall": statistics.mean(tau),
        "llm_alpha": ag.krippendorff_alpha_ordinal(
            [[raters[r][s][d] for r in rater_names if r != "rater-1"]
             for s in raters["rater-1"] for d in ag.DIMS]),
    }
    out["consensus_axes"] = {
        "structural": cs.summarise("structural"),
        "product": cs.summarise("product"),
        "total": len(cs.AXES),
    }
    out["consensus_count_records"] = {}
    consensus_path = ROOT / "analysis/consensus/consensus-matrix.md"
    for line in consensus_path.read_text().splitlines():
        if not line.startswith("| `"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        match = re.search(r"\*\*(\d+)/10", cells[2])
        if match:
            out["consensus_count_records"][cells[0].strip("`")] = {
                "count": int(match.group(1)), "source": str(consensus_path.relative_to(ROOT)),
                "record": line,
            }
    out["agreement_summary"]["llm_strong_dimension_min"] = min(
        r["kappa"] for r in out["dimension_agreement_by_pair"]
        if r["dim"] in ("D2", "D3", "D5") and not r["pair"].startswith("rater-1")
        and isinstance(r["kappa"], (int, float)))
    out["agreement_summary"]["llm_strong_dimension_max"] = max(
        r["kappa"] for r in out["dimension_agreement_by_pair"]
        if r["dim"] in ("D2", "D3", "D5") and not r["pair"].startswith("rater-1")
        and isinstance(r["kappa"], (int, float)))
    for row in out["rater_exclusion"] + out["dimension_sensitivity"]:
        row["moved_count"] = len(row["moved"].split(";")) if row["moved"] else 0
    single = [r["moved_count"] for r in out["dimension_sensitivity"]
              if r["dimension_set"].startswith("leave out ")]
    out["single_dimension_movement"] = {"min": min(single), "max": max(single)}
    rows = tally.load(ROOT / "analysis" / "citation-audit" / "meta-llama-4-urls.csv")
    tally.check(rows, "first coder")
    unknown = {n: r for n, r in rows.items() if r["resolves"] == "unknown-at-capture"}
    judged = {n: r for n, r in rows.items() if n not in unknown}
    failures = sum(tally.failing(r) for r in judged.values())
    lo, hi = tally.wilson(failures, len(judged))
    out["citation_audit"] = {
        "source": "analysis/citation-audit/meta-llama-4-urls.csv",
        "references": len(rows), "unknown_at_capture": len(unknown),
        "judged": len(judged), "failures": failures,
        "failure_fraction": failures / len(judged), "wilson_lo": lo, "wilson_hi": hi,
        "resolves": dict(Counter(r["resolves"] for r in judged.values())),
        "supports": dict(Counter(r["supports"] for r in judged.values())),
        "source_tier": dict(Counter(r["source_tier"] for r in judged.values())),
        "forks": sum(bool(re.search(r"\bfork\b", r["notes"], re.I)) for r in judged.values()),
        "inclusive_failures": failures + len(unknown),
        "inclusive_fraction": (failures + len(unknown)) / len(rows),
        "inclusive_wilson_lo": tally.wilson(failures + len(unknown), len(rows))[0],
        "inclusive_wilson_hi": tally.wilson(failures + len(unknown), len(rows))[1],
    }
    with (ROOT / "analysis" / "citation-audit" / "evidence.csv").open(newline="") as f:
        evidence = list(csv.DictReader(f))
    out["citation_audit"]["wayback_snapshots"] = sum(bool(r["snapshot_url"]) for r in evidence)
    for key in ("wilson_lo", "wilson_hi", "inclusive_wilson_lo", "inclusive_wilson_hi",
                "failure_fraction", "inclusive_fraction"):
        out["citation_audit"][key + "_whole_percent"] = round(100 * out["citation_audit"][key])
    out["wilson_intervals"] = {
        str(k): {"count": k, "denominator": 10, "lo_percent": 100 * tally.wilson(k, 10)[0],
                 "hi_percent": 100 * tally.wilson(k, 10)[1]} for k in range(1, 11)
    }
    out["third_stability_percent"] = {
        r["statistic"].removeprefix("third kept "): 100 * r["point"]
        for r in out["bootstrap"] if r["statistic"].startswith("third kept ")
    }
    out["third_stability_whole_percent"] = {k: round(v) for k, v in out["third_stability_percent"].items()}
    for row in out["wilson_intervals"].values():
        row["lo_whole_percent"] = round(row["lo_percent"])
        row["hi_whole_percent"] = round(row["hi_percent"])
    defaults = {}
    for node in ast.walk(ast.parse((HERE / "memory_budget.py").read_text())):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add_argument":
            if not node.args or not isinstance(node.args[0], ast.Constant):
                continue
            for kw in node.keywords:
                if kw.arg == "default" and isinstance(kw.value, ast.Constant):
                    defaults[node.args[0].value] = kw.value.value
    out["memory_settings"] = {
        "source": "analysis/scripts/memory_budget.py argparse defaults and TOTAL_GB",
        "total_gb": mb.TOTAL_GB,
        "os_gb": defaults["--os"], "workers_gb": defaults["--proc"],
        "db_gb": defaults["--db"], "browser_gb": defaults["--browser-gb"],
        "reserve_gb": sum(defaults[k] for k in ("--os", "--proc", "--db", "--browser-gb")),
        "headroom_gb": defaults["--headroom"],
        "headless_reserve_gb": sum(defaults[k] for k in ("--os", "--proc", "--db")),
    }
    source = ROOT / "data" / "responses" / "claude-sonnet-5.md"
    match = re.search(r"~(\d+) URLs", source.read_text())
    if not match:
        raise ValueError("Anchor citation-count record missing")
    out["recorded_anchor_citation_count"] = {"source": str(source.relative_to(ROOT)),
                                              "approximate_urls": int(match.group(1))}
    records = [
        ("verified_bandwidth", "analysis/verification/tool-model-register.md", r"\*\*(170) GB/s\*\*"),
        ("verified_low_memory_bandwidth", "analysis/verification/tool-model-register.md", r"GB; (153) GB/s"),
        ("verified_primary_parameters_billions", "analysis/verification/tool-model-register.md", r"Qwen3-Coder-Next\*\* . (80)B MoE"),
        ("meta_claimed_bandwidth", "data/responses/meta-llama-4.md", r"M6 expected ~(300)\+ GB/s"),
        ("deepseek_upgrade_ram", "data/responses/deepseek-instant-deepthink.md", r"To 96.(128)GB Unified"),
        ("internal_ssd_gb", "prompts/prompt-v1.md", r"- (512) GB internal SSD"),
        ("logical_agents", "prompts/prompt-v1.md", r"manage (100)\+ logical subagents"),
        ("flagged_names", "analysis/verification/tool-model-register.md", r"Of the (19) names the study-internal rater flagged"),
        ("mistral_source_entries", "data/responses/mistral-large-3.md", r"with ~(36) entries"),
        ("mistral_search_urls", "data/responses/mistral-large-3.md", r"roughly (6) of the ~36 entries"),
        ("perplexity_sources", "data/responses/perplexity.md", r"Sources \| ~(17)"),
        ("gpt_inline_attributions", "data/responses/gpt-5.md", r"but ~(20) specific inline factual attributions"),
        ("gpt_urls", "data/responses/gpt-5.md", r"inline attributions, (0) URLs"),
        ("deepseek_stated_ram_upper", "analysis/verification/tool-model-register.md", r"~32.(34) GB always-loaded"),
        ("deepseek_kv_lower", "analysis/verification/tool-model-register.md", r"256K context claim vs (1).2 GB KV"),
        ("deepseek_kv_upper", "analysis/verification/tool-model-register.md", r"256K context claim vs 1.(2) GB KV"),
        ("recency_lag_months_lower", "analysis/consensus/README.md", r"~(12).18 months behind"),
        ("recency_lag_months_upper", "analysis/consensus/README.md", r"~12.(18) months behind"),
        ("zai_primary_stated_gb", "data/responses/z-ai.md", r'Qwen3-Coder-Next 8B is "~(5) GB"'),
        ("zai_other_stated_gb", "data/responses/z-ai.md", r"Model Weights . ~(14) GB"),
        ("zai_instances", "data/responses/z-ai.md", r"(3)-instance concurrent"),
        ("zai_utility_stated_gb", "data/responses/z-ai.md", r"GLM-4\.5-Air 4-bit \| ~(4)GB"),
    ]
    out["source_records"] = {}
    for name, path, pattern in records:
        match = re.search(pattern, (ROOT / path).read_text())
        if not match:
            raise ValueError(f"Missing source record: {name}: {path}")
        out["source_records"][name] = {"value": int(match.group(1)), "source": path,
                                         "matched_record": match.group()}
    choice_records = [
        ("heavy_dense", r"dense appears in (2)"),
        ("heavy_qwen36", r"Qwen3\.6-35B-A3B in (1)"),
        ("vector_chroma", r"ChromaDB (4)/10"),
        ("vector_qdrant", r"Qdrant embedded (1)/10"),
        ("vector_lance", r"LanceDB/Chroma (1)/10"),
        ("vector_no_daemon", r"no standalone vector-DB daemon initially\*\* \((8)/10\)"),
    ]
    for name, pattern in choice_records:
        match = re.search(pattern, consensus_path.read_text())
        if not match:raise ValueError(f"Missing consensus record: {name}")
        out["source_records"][name] = {"value":int(match.group(1)),
            "source":str(consensus_path.relative_to(ROOT)), "matched_record":match.group()}
    monitoring=[]
    for system in systems:
        if system["canonical"] != "yes" or system["slug"] == sens.ANCHOR:continue
        text=(ROOT / "data/responses" / (system["slug"]+".md")).read_text().split("## Reviewer notes")[0]
        match=re.search(r"\|\s*\*\*Monitoring\*\*\s*\|\s*([^|]+)\|",text)
        if match and "Prometheus" in match.group(1) and "Grafana" in match.group(1):
            monitoring.append(system["slug"])
    out["monitoring_primary_choices"]={"count":len(monitoring),"slugs":monitoring,
        "rule":"Both names in the chosen Monitoring column of the raw response, not alternatives or do-not-install lists"}
    register=(ROOT / "analysis/verification/tool-model-register.md").read_text()
    for key,prefix in [("rapid_vendors","| **Rapid-MLX**"),("gemma_vendors","| **Gemma 4**")]:
        row=next(l for l in register.splitlines() if l.startswith(prefix))
        respondents=row.split("|")[2].strip().split(",")
        out[key]={"count":len(respondents),"respondents":respondents,
                  "source":"analysis/verification/tool-model-register.md", "record":row}
    text=(ROOT / "data/responses/perplexity.md").read_text()
    excerpt=re.search(r"Two arXiv IDs.*?\((.*?)\)",text).group(1)
    out["perplexity_unverified_arxiv_ids"]={"count":len(re.findall(r"\d{4}\.\d{4,5}",excerpt)),
        "source":"data/responses/perplexity.md", "record":excerpt}
    return out


if __name__ == "__main__":
    json.dump(result(), sys.stdout, indent=2, allow_nan=False)
    print()

"""Review artifacts: one folder per success, meant to be read before deciding anything.

    artifacts/A123456/attempt-17/
        README.md          what happened, and the questions to answer before submitting
        b123456.txt        OEIS b-file format: known terms + new terms
        program.gp|.py     the program as it appears in the entry (or as generated)
        executed.gp|.py    exactly what ran, driver included
        verification.md    which known terms were reproduced, and from where
        timing.csv         per-term wall/CPU/work/memory for every term, known and new
        predictions.csv    projected vs actual cost of each new term
        run.json           sandbox result and budgets

A new folder holds an `.incomplete` marker until the caller has recorded the win (`mark_complete`). A
folder that still has one was left by an interrupted attempt to record the same win and is replaced; any
other existing folder is never overwritten.
"""
from __future__ import annotations

import csv
import json
import shutil
from dataclasses import asdict
from pathlib import Path

from . import config, guard
from .config import Budgets
from .strategies import codegen, pari
from .terms import format_bfile
from .verify import ALREADY_FAILED_NOTE, AttemptResult, Stop

EXT = {"gp": "gp", "python": "py"}
INCOMPLETE = ".incomplete"


def write(result: AttemptResult, attempt_id: int, entry_name: str, budgets: Budgets,
          recheck_note: str, root: Path | None = None) -> Path:
    a = result.known.a_number
    folder = (root or config.ARTIFACTS) / a / f"attempt-{attempt_id}"
    guard.refuse_if_real(folder, "writing an artifact folder")  # never from a test (oeisbot.guard)
    if (folder / INCOMPLETE).exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True, exist_ok=False)
    (folder / INCOMPLETE).touch()
    new = result.new_terms
    ext = EXT[result.program.language]

    values = dict(result.known.values)
    values.update({t.n: t.value for t in new})
    # The trailing blank line is required, not cosmetic: https://oeis.org/SubmitB.html says in capitals
    # that a b-file should end with one, "OTHERWISE THE LAST DATA LINE MAY BE IGNORED" -- and the last
    # data line is the highest new term, the one the whole run was for. `format_bfile` newline-terminates
    # each line but adds no blank one, so it is added here rather than in the helper: the README written
    # at the end of this function formats the new terms with the same helper inside a ``` fence, whose
    # closing fence sits directly on the helper's own trailing newline -- a blank line in the helper
    # would push it apart. Added 2026-09-28 after review #1's b-file was checked against the rules.
    (folder / f"b{a[1:]}.txt").write_text(format_bfile(values) + "\n", encoding="utf-8")
    (folder / f"program.{ext}").write_text(result.program.source + "\n", encoding="utf-8")
    (folder / f"executed.{ext}").write_text(result.program.executed, encoding="utf-8")

    with open(folder / "timing.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["n", "kind", "digits", "wall_s", "cpu_s", "work", "peak_mem_bytes", "arrived_at_s"])
        for r in result.records:
            w.writerow([r.n, r.kind, len(str(abs(r.value))), f"{r.dt:.6f}", f"{r.dcpu:.6f}", r.dwork, r.mem, f"{r.t:.3f}"])
    with open(folder / "predictions.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["n", "unit", "model", "trustworthy", "feasible", "predicted_s", "predicted_s_low",
                    "predicted_s_high", "predicted_mem", "actual_s", "actual_mem", "censored_s",
                    "fit_trustworthy", "fit_npoints", "fit_disagreement", "fit_climbing", "rate_drift", "reasons"])
        for p in result.predictions:
            w.writerow([p.n, p.unit, p.model, p.trustworthy, p.feasible, p.seconds, p.seconds_low, p.seconds_high,
                        p.mem_high, p.actual_s, p.actual_mem, p.censored_s,
                        p.fit_trustworthy, p.fit_npoints, p.fit_disagreement, p.fit_climbing, p.rate_drift,
                        " | ".join(p.reasons)])

    k = result.known
    (folder / "verification.md").write_text(f"""# Verification: {a}

- Known terms: {k.describe()}
- Offset (%O): {k.offset}; program's first emitted index: {result.records[0].n if result.records else '-'}
- Reproduced: {result.reproduced} of {k.count} known terms, every one compared as an (index, value) pair
- Notes on the known terms: {'; '.join(k.notes) or 'none'}
- Program origin: {result.program.origin} ({result.program.strategy})
- Program sha256 (executed file, first 16 hex): {result.program.sha}
- All known terms reproduced after {result.verified_at_s:.2f} s
- Re-check against oeis.org just before writing this: {recheck_note}
""", encoding="utf-8")

    run = asdict(result.run)
    run["status"] = result.run.status.value
    (folder / "run.json").write_text(json.dumps({
        "a_number": a, "attempt_id": attempt_id, "strategy": result.program.strategy, "stop": result.stop.value,
        "detail": result.detail, "cost_unit": result.cost_unit, "run": run, "budgets": asdict(budgets),
    }, indent=2), encoding="utf-8")

    first, last = new[0], new[-1]
    notes = []
    if result.weak_verification:
        notes.append(f"**Weak verification:** only {k.count} known terms were available to check against.")
    if result.program.strategy == "python:model":
        notes.append(f"**AI-generated program** ({result.program.origin}). OEIS does not accept AI-generated "
                     "programs the submitter does not understand; treat it as a lead, not a result.")
        notes += [f"**Numbered by the runner ({n}):** read `executed.{ext}` too, where the driver sits."
                  for n in result.program.notes if n.startswith(codegen.MEMBERS_NOTE)]
        notes += [f"**Hard-coded {n}**" for n in result.program.notes if n.startswith("fixed bound")]
        notes += [f"**Compare with the entry's program:** {n}" for n in result.program.notes
                  if n.startswith(codegen.ENTRY_PROGRAM_NOTE)]
    else:
        notes += [f"**Program was rewritten:** {n}" for n in result.program.notes]
    if result.below_bound:
        # the safe direction of invariant 10: a published search can cast doubt on a term, never confirm one
        b = result.below_bound
        hits = ", ".join(f"a({t.n}) = {t.value}" for t in new if t.n in b["indices"])
        notes.append(f"**A term lands below a published bound ({b['bound']}):** {hits}, while the entry says "
                     f"\"{b['quote']}\". Either that search or this program is wrong. Find out which before "
                     "submitting; a term inside a range a human reported empty needs the disagreement resolved.")
    if result.stop is Stop.ENDED_IN_ERROR or result.detail.endswith(ALREADY_FAILED_NOTE):
        # the second case: we stopped the run, and the program had failed by itself just before
        notes.append("**The program stopped on an error after its last term** (see \"Why it stopped\", and "
                     "`stderr_tail` in `run.json`). A resource limit, such as a stack overflow, leaves the terms "
                     "before it as they were; any other error is a reason to doubt the last of them. Find out "
                     "which it was.")
    if result.program.language == "gp" and (reals := pari.real_arithmetic(result.program.source)):
        # a program that also rounds is refused before it runs (item 59); this is the rest
        notes.append(f"**Computes with real numbers** ({', '.join(reals)}). gp works at a fixed precision (38 "
                     "digits unless the program sets more), and reproducing the known terms does not show that a "
                     "comparison, a test or a loop bound taken from a real came out right for the new ones. "
                     "Recompute at a higher precision.")
    warnings = "\n" + "\n\n".join(notes) + "\n" if notes else ""
    memory, searched = memory_line(result), searched_line(result)
    total_new_s = sum(t.dt for t in new)
    (folder / "README.md").write_text(f"""# {a}: {len(new)} new term(s), a({first.n})..a({last.n})

**{entry_name}**

Nothing has been submitted. OEIS policy: no bulk or automated submissions, and no programs
you do not understand. This folder exists so you can decide.

| | |
|---|---|
| Strategy | `{result.program.strategy}` from {result.program.origin} |
| Known terms reproduced | {result.reproduced} of {k.count} ({k.describe()}) |
| New terms | a({first.n})..a({last.n}), largest {max(len(str(abs(t.value))) for t in new)} digits |
| Time on new terms | {total_new_s:.1f} s wall |
| Peak memory | {memory} |
{searched}| Why it stopped | {result.stop.value}: {result.detail.replace("|", chr(92) + "|")} |
{warnings}
## Before submitting, check

1. Read `program.{ext}` and be able to explain why it computes this sequence.
2. Confirm the index convention: the entry's offset is {k.offset} and the first new index is {first.n}.
3. Look at `timing.csv`: do the new terms' costs follow the trend of the known ones?
4. Re-open https://oeis.org/{a} and make sure nobody has extended it since this run.
5. Consider an independent check of the new terms (a different program or method).

## New terms

```
{format_bfile({t.n: t.value for t in new})}```
""", encoding="utf-8")
    return folder


def mark_complete(folder: Path) -> None:
    (folder / INCOMPLETE).unlink(missing_ok=True)


def memory_line(result: AttemptResult) -> str:
    """The README's "Peak memory" cell. For gp it names both figures, because each alone misleads:
    `peak_mem_bytes` is the driver's reading of gp's stack *between terms* (8 MiB for attempts #741 and
    #886, whose jobs peaked near 5 GiB and the second of which died of a stack overflow), and the job's
    peak includes the stack gp reserves up front, so it is an upper bound and not what the program used."""
    stack = f"{result.peak_mem_bytes / 2**20:.0f} MiB"
    if result.program.language != "gp":
        return stack
    return (f"{stack} of gp stack between terms (the driver's figure: what a term needed while it was being "
            f"computed is not in it); the whole job peaked at {result.run.peak_mem_bytes / 2**20:.0f} MiB, "
            "which includes the stack gp reserves up front")


def searched_line(result: AttemptResult) -> str:
    """The README's "Searched to" row, for a predicate run only (elsewhere the loop variable is not the
    term, and the row is the empty string). It says how far the scan is *reported* to have reached, or
    that nothing says: the driver reports after each block of candidates, and a run of a slow predicate
    can end before its first report. Until 2026-12-08 the README was silent either way, and "no further
    term up to X" was claimed for such a run from nothing."""
    if result.program.strategy != "pari:predicate":
        return ""
    if result.scan_reached is not None:
        return (f"| Searched to | every k up to {result.scan_reached} was tested, by the driver's own progress "
                "report (reported, not witnessed) |\n")
    if result.heartbeats_ignored:
        return (f"| Searched to | not recorded: the driver sent {result.heartbeats_ignored} progress report(s) and "
                "none could be believed (`heartbeats_ignored` in the run's row). Nothing here says how far past the "
                "last term the search went, so no bound on the next term can be taken from this run |\n")
    return ("| Searched to | not recorded: the run ended before the driver's first progress report "
            f"({pari.HEARTBEAT_BLOCK0:,} candidates). Nothing here says how far past the last term the search "
            "went, so no bound on the next term can be taken from this run |\n")

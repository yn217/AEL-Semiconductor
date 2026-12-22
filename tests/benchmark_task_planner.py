"""Synthetic 500/1000/2000-page planning benchmark (no AI/API). Sizes are assumptions, not measurements of real specs."""
from pathlib import Path
import platform
import sys
import time
import tracemalloc

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ai_task_planner as P

TOKENS_PER_PAGE, GROUP_TOKENS, PERSPECTIVES = 800, 1000, 6


def fixture(pages):
    groups = pages * TOKENS_PER_PAGE // GROUP_TOKENS
    occurrences = [dict(occurrenceId=f"OCC-{i:06d}", order=i, tokens=GROUP_TOKENS, groupId=f"G-{i:06d}",
                        requires=[dict(occurrenceId="OCC-DEF", reason="TERMS", required=True)] if i % 7 == 0 else [])
                   for i in range(groups)]
    occurrences.append(dict(occurrenceId="OCC-DEF", order=groups, tokens=400, groupId="G-DEF"))
    obligations = [dict(occurrenceId=f"OCC-{i:06d}", perspectiveId=f"PER-{p}", revision=1)
                   for i in range(groups) for p in range(PERSPECTIVES)]
    return dict(scopeId="COV-BENCH", occurrences=occurrences, obligations=obligations,
                model=dict(contextLimit=32000, outputLimit=8000))


def main():
    print(f"python {platform.python_version()} {platform.platform()} (peak = tracemalloc Python heap, not RSS)")
    for pages in (500, 1000, 2000):
        inputs = fixture(pages)
        tracemalloc.start()
        start = time.perf_counter()
        plan = P.plan_tasks(inputs)
        planned = time.perf_counter() - start
        findings = P.check_assignment(plan)
        total = time.perf_counter() - start
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        s = plan["summary"]
        print(f"pages={pages} obligations={s['obligationCount']} tasks={s['taskCount']} blocked={s['blockedCount']} "
              f"plan_s={planned:.2f} check_total_s={total:.2f} peak_MiB={peak / 2**20:.1f} "
              f"in_tokens={s['primaryTokensEstimate'] + s['supplementaryTokensEstimate']} "
              f"out_tokens={s['outputTokensReserve']} findings={len(findings)}")
        if findings:
            sys.exit(1)


if __name__ == "__main__":
    main()

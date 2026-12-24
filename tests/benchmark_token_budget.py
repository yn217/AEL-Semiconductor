"""Synthetic 500/1000/2000-page token-budget benchmark (no AI/API). Pages are generated text, not real specs.

The reference count is an independent regex word/punctuation counter standing in for a tokenizer; the error
figures therefore compare the format estimate with that stand-in only. One subprocess per size for peak RSS."""
from pathlib import Path
import platform
import re
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from benchmark_task_planner import peak_rss_bytes
import token_budget as T

PROFILE = dict(profileId='BENCH', revision=1, contextLimit=32768, inputLimit=None, outputLimit=8192,
               reasoningAccounting='IN_OUTPUT', status='UNVERIFIED')
EST = dict(system=800, instruction=900, context=1000, schema=500, tool=300, primary=2000, output=4000,
           reasoning=None, safety=2000)
TOKEN = re.compile(r'\w+|[^\w\s]')
PERSPECTIVES = 6


def page(i):
    kind = ('ENGLISH', 'SYSTEMVERILOG', 'JAPANESE', 'TABLE')[i % 4]
    seed = {'ENGLISH': 'The FIFO asserts full when the write pointer reaches the read pointer. ',
            'SYSTEMVERILOG': 'always_ff @(posedge clk) if (!rst_n) wptr <= 0; else if (wr_en) wptr <= wptr + 1; ',
            'JAPANESE': '書き込みポインタが読み出しポインタに達したときにfullを出力する。',
            'TABLE': '| mode | wr_en | rd_en | full | empty |\n| 0 | 1 | 0 | 0 | 1 |\n'}[kind]
    reps = 18 + (i * 7) % 11 + (60 if i % 97 == 96 else 0)
    return kind, seed * reps


def run_one(pages):
    started = time.perf_counter()
    units, est_total, ref_total, abs_err, under = [], 0, 0, 0, 0
    for i in range(pages):
        kind, text = page(i)
        est = T.estimate_tokens(text, kind)['tokens']
        ref = len(TOKEN.findall(text))
        est_total += est
        ref_total += ref
        abs_err += abs(est - ref)
        under += est < ref
        units.append(('P%05d' % i, est, {('P%05d' % i, 'PER-%d' % p) for p in range(PERSPECTIVES)}))
    policies = T.WorkloadPolicies()
    manifest = T.plan_manifest(PROFILE, 'BENCH', 'SIMPLE_TEXT', EST, policies)
    split = T.split_units(units, manifest['primaryLimit'])
    store = T.BudgetStore()
    store.save_manifest(manifest)
    blocked_obligations = store.ledger_blocked('BENCH', units, split)
    elapsed = time.perf_counter() - started
    rss = peak_rss_bytes()
    print(f"pages={pages} tasks={len(split['tasks'])} blocked={len(split['blocked'])} "
          f"blocked_obligations={blocked_obligations} primary_limit={manifest['primaryLimit']} "
          f"est_tokens={est_total} ref_tokens={ref_total} total_err={abs(est_total - ref_total) / ref_total:.1%} "
          f"mean_page_abs_err={abs_err / ref_total:.1%} underestimated_pages={under} elapsed_s={elapsed:.2f} "
          f"peak_rss_MiB={'n/a' if rss is None else f'{rss / 2**20:.1f}'}", flush=True)


def main():
    if len(sys.argv) > 1:
        run_one(int(sys.argv[1]))
        return
    print(f"python {platform.python_version()} {platform.platform()} (peak_rss = process peak working set; "
          f"reference = regex stand-in, not a real tokenizer)")
    for pages in (500, 1000, 2000):
        if subprocess.call([sys.executable, __file__, str(pages)]):
            sys.exit(1)


if __name__ == '__main__':
    main()

"""Compare different t: python compare_t.py

Uses the 8,000 responses measured on the FPGA board. A BCH code with a given t recovers a response
when the number of wrong bits is at most t. t = 14 is also checked against the board's own results;
the other values of t are computed from the same measurements, not run on the board.
"""
import csv

from run_demo import LOGS, load, path
from bch_model import BCH128

READ_CYCLES = 4096      # reading the PUF once, before decoding starts
TARGET = 99.0           # our own requirement for the hottest condition, in percent


def errors_of(name):
    return [bin(raw ^ ref).count("1") for raw, _, ref, _, _ in load(name)[0]]


def main():
    errors = {name: errors_of(name) for name in LOGS}
    board_failed = sum(cor != ref for name in LOGS for _, cor, ref, _, _ in load(name)[0])
    model_failed = sum(e > 14 for es in errors.values() for e in es)
    hot = errors["65-69C"]
    cool = [e for name in LOGS if name != "65-69C" for e in errors[name]]

    print(f"t = 14 check: {model_failed} failures computed, {board_failed} failures on the board:",
          "PASS" if model_failed == board_failed else "FAIL")
    print(f"\n{'':>6}{'65-69C (' + str(len(hot)) + ')':>20}{'53C or below (' + str(len(cool)) + ')':>24}"
          f"{'helper':>9}{'secret bits':>13}{'decoder':>9}{'cycles per':>12}")
    print(f"{'t':>6}{'success':>12}{'failed':>8}{'failed':>24}{'bits':>9}{'(at most)':>13}{'LUT':>9}{'response':>12}")
    best = None
    for r in csv.DictReader(open(path("hardware_reports", "vivado_summary.csv"))):
        t = int(r["t"])
        helper = BCH128(t).P
        n = 128 + helper
        failed = sum(e > t for e in hot)
        success = 100 * (1 - failed / len(hot))
        cycles = READ_CYCLES + (n + 1) // 2 + 3 * t + 1 + n + 3
        if best is None and success > TARGET:
            best = t
        print(f"{t:>6}{success:>11.2f}%{failed:>8}{sum(e > t for e in cool):>24}{helper:>9}{128 - helper:>13}"
              f"{r['dec_LUT']:>9}{cycles:>12}")
    print(f"\nSmallest tested t with more than {TARGET:.0f}% success at 65-69C: t = {best}")


if __name__ == "__main__":
    main()

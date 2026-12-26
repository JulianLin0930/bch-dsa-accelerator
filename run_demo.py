"""One-command demo: python run_demo.py   (add --cpu-ghz 4.5 to also estimate CPU cycles)

1. Reference model  - replays 8,000 responses measured on the FPGA board and checks the board's answers
2. RTL simulation   - simulates the accelerator (needs Icarus Verilog)
3. Software         - times the same work on this computer's CPU (needs a C compiler)
4. Analysis         - compares hardware and software, applies Amdahl's Law, prints the cost of each t
"""
import argparse
import csv
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "model"))
from bch_model import BCH128  # noqa: E402
import make_vectors  # noqa: E402

T, P, N = 14, 108, 236
CLOCK_MHZ = 100
LOGS = ["40C", "50-53C", "65-69C", "back_40-41C"]
BUILD = os.path.join(ROOT, "build")


def path(*parts):
    return os.path.join(ROOT, *parts)


def title(text):
    print("\n" + "=" * 72 + "\n" + text + "\n" + "=" * 72, flush=True)


def load(name):
    """Rows (raw, corrected, reference, helper, status) of complete dumps, and cycles per response."""
    rows, dump, cycles = [], None, set()
    for line in open(path("board_data", name + ".log"), errors="replace"):
        f = line.strip().split(",")
        if f[0] == "H":
            dump, total = [], int(f[3], 16)
        elif f[0] == "D" and len(f) == 8 and dump is not None:
            dump.append(tuple(int(f[i], 16) for i in (2, 3, 4, 5, 7)))
        elif f[0] == "F" and dump is not None:
            if len(dump) == 100:
                rows += dump
                cycles.add(total // 100)
            dump = None
    return rows, cycles


def step_model():
    title("1. Reference model vs. the FPGA board")
    code, ok, cycles = BCH128(T), True, set()
    print(f"{'condition':14}{'responses':>10}{'mean err':>10}{'max err':>9}{'failed':>8}{'same as board':>15}")
    for name in LOGS:
        rows, c = load(name)
        cycles |= c
        errors = [bin(raw ^ ref).count("1") for raw, _, ref, _, _ in rows]
        same = all((r := code.decode(raw, h))["data"] == cor and r["status"] == st
                   for raw, cor, _, h, st in rows)
        ok &= same
        failed = sum(cor != ref for _, cor, ref, _, _ in rows)
        print(f"{name:14}{len(rows):>10}{sum(errors) / len(rows):>10.2f}{max(errors):>9}{failed:>8}"
              f"{'yes' if same else 'NO':>15}")
    print("cycles per response on the board:", sorted(cycles))
    print("MODEL_RESULT:", "PASS" if ok else "FAIL")
    return ok, max(cycles)


def step_rtl():
    title("2. RTL simulation of the accelerator")
    if not (shutil.which("iverilog") and shutil.which("vvp")):
        print("SKIPPED: Icarus Verilog (iverilog) is not installed. See README.md")
        return None, None
    vectors, out = os.path.join(BUILD, "vectors_t14.hex"), os.path.join(BUILD, "tb_bch.out")
    make_vectors.main(vectors, T)
    print("simulating 210 test cases with 0 to 20 error bits (about 20 seconds) ...", flush=True)
    subprocess.run(["iverilog", "-g2012", "-I", path("rtl"), "-P", f"tb_bch.T={T}", "-o", out,
                    path("rtl", "bch_encoder.v"), path("rtl", "bch_decoder.v"), path("sim", "tb_bch.v")],
                   check=True)
    text = subprocess.run(["vvp", out, "+TV=build/vectors_t14.hex"], cwd=ROOT, capture_output=True, text=True).stdout
    print("\n".join(l for l in text.splitlines() if l.startswith(("TB_", "SIM_", "[FAIL]"))))
    m = re.search(r"dec_cycles=(\d+)", text)
    return "SIM_RESULT: PASS" in text, int(m.group(1)) if m else None


def step_software():
    title("3. The same decoding in software on this CPU")
    cc = next((c for c in ("gcc", "clang", "cc") if shutil.which(c)), None)
    if not cc:
        print("SKIPPED: no C compiler (gcc or clang) found. See README.md")
        return None, {}
    exe = os.path.join(BUILD, "bch_sw.exe" if os.name == "nt" else "bch_sw")
    build = subprocess.run([cc, "-O3", "-o", exe, path("software", "bch_sw.c")], capture_output=True, text=True)
    if build.returncode:
        print(build.stderr.strip())
        print("SKIPPED: the C compiler is incomplete. On Ubuntu or WSL run: sudo apt-get install -y build-essential")
        return None, {}

    def run(names):
        text = subprocess.run([exe] + [path("board_data", n + ".log") for n in names],
                              capture_output=True, text=True).stdout
        return text, {k: float(v) for k, v in re.findall(r"SW (\w+) us_per_response=([\d.]+)", text)}

    text, times = run(LOGS)
    print(text.strip())
    cool, hot = run(["40C"])[1]["optimized"], run(["65-69C"])[1]["optimized"]
    print(f"optimized version, by temperature: 40C {cool:.2f} us, 65-69C {hot:.2f} us "
          "(more errors take longer)")
    return "SW_RESULT: PASS" in text, times


def step_analysis(response_cycles, decode_cycles, times, ghz):
    title("4. Architecture analysis")
    hw_us = decode_cycles / CLOCK_MHZ
    print(f"{'decoder':34}{'time per response':>20}{'vs. hardware':>16}")
    print(f"{'hardware, FPGA at 100 MHz':34}{hw_us:>17.2f} us{'1.0x':>16}")
    for name, us in times.items():
        ratio = us / hw_us
        text = f"{ratio:.1f}x slower" if ratio >= 1 else f"{1 / ratio:.1f}x faster"
        print(f"{'software, ' + name:34}{us:>17.2f} us{text:>16}")
        if ghz:
            print(f"{'':34}{us * ghz * 1000:>14.0f} CPU cycles vs. {decode_cycles} hardware cycles")

    syndrome, bm, chien = N // 2 * T, 3 * T * (T + 1), N * T
    total = syndrome + bm + chien
    print(f"\nGF(2^8) multiplications per response: {syndrome} syndrome + {bm} Berlekamp-Massey "
          f"+ {chien} Chien = {total}")
    print(f"average work per clock cycle: {total / decode_cycles:.1f} multiplications")

    share = decode_cycles / response_cycles
    print(f"\nAmdahl's Law: decoding is {decode_cycles} of {response_cycles} cycles = {share:.1%} of a reconstruction")
    print(f"  decoder 4x faster          -> whole reconstruction {1 / (1 - share + share / 4):.3f}x faster")
    print(f"  decoder infinitely fast    -> whole reconstruction {1 / (1 - share):.3f}x faster (upper limit)")

    print("\nCost of each t (Vivado 2024.1, whole design including the PUF):")
    print(f"{'t':>4}{'LUT':>8}{'FF':>8}{'decoder LUT':>13}{'WNS (ns)':>10}{'power (W, estimate)':>21}")
    for r in csv.DictReader(open(path("hardware_reports", "vivado_summary.csv"))):
        print(f"{r['t']:>4}{r['LUT']:>8}{r['FF']:>8}{r['dec_LUT']:>13}{r['WNS']:>10}{r['power_W']:>21}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cpu-ghz", type=float, help="CPU clock in GHz, to estimate CPU cycles")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # never stop on a console that cannot show Chinese
    os.makedirs(BUILD, exist_ok=True)
    model_ok, response_cycles = step_model()
    rtl_ok, cycles = step_rtl()
    sw_ok, times = step_software()
    step_analysis(response_cycles, cycles or response_cycles - 4096, times, args.cpu_ghz)
    title("Summary")
    results = [
        (model_ok, "Reference model (Python) and FPGA board give the same answers",
         "參考模型（Python）和板子，修正後的答案相同"),
        (rtl_ok, "RTL simulation gives the expected answers",
         "電路模擬的結果，都符合預期的答案"),
        (sw_ok, "Software (C) and FPGA board give the same answers",
         "C 程式和板子，修正後的答案相同"),
    ]
    for ok, english, chinese in results:
        print(f"{'SKIPPED' if ok is None else 'PASS' if ok else 'FAIL':9}{english}\n{'':9}{chinese}")
    sys.exit(any(ok is False for ok, _, _ in results))


if __name__ == "__main__":
    main()

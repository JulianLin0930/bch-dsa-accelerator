"""Make random test vectors for the RTL simulation (fixed seed, so results repeat).

For each error count 0..t+6 it makes 10 responses: random 128-bit data with that many wrong bits.
The expected answers come from the reference model in bch_model.py.
"""
import random
import sys
from bch_model import BCH128


def main(path, t=14, per_count=10, seed=7):
    rng = random.Random(seed)
    code = BCH128(t)
    digits = (code.P + 3) // 4
    with open(path, "w") as f:
        for errors in range(t + 7):
            for _ in range(per_count):
                ref = rng.getrandbits(128)
                helper = code.encode(ref)
                noisy = ref
                for bit in rng.sample(range(128), errors):
                    noisy ^= 1 << bit
                r = code.decode(noisy, helper)
                f.write(f"{ref:032x} {helper:0{digits}x} {noisy:032x} {r['data']:032x} "
                        f"{r['status']:x} {r['n_fixed']:02x}\n")


if __name__ == "__main__":
    main(sys.argv[1])

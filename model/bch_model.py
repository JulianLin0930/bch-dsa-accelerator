#!/usr/bin/env python3
"""
bch_model.py — 128-bit PUF 回應用的 BCH 錯誤更正碼「黃金模型」(golden model)

用途
----
1. 讓人看懂 BCH 每一步在做什麼（註解刻意寫得很細）。
2. 當成硬體 (Verilog) 的對照標準：之後 testbench 的期望值都由這支程式產生。

只用 Python 標準函式庫，不依賴 galois 等套件，這樣每個運算都看得到，
也比較容易一對一改寫成 Verilog。（galois 只在 --selftest 時拿來交叉驗證，沒裝也能跑。）

碼的設定
--------
- 有限體 GF(2^8)，本原多項式 x^8 + x^4 + x^3 + x^2 + 1 (0x11D)，α = 2。
- 原始 BCH 碼長 n = 2^8 - 1 = 255；我們只用其中 128 + P 個位置（縮短碼, shortened code）。
- 資料 = 128-bit PUF 回應；helper = P 個同位元 (parity)，P = deg g(x)，由 t 決定：
      t = 10 -> P = 76     t = 12 -> P = 92     t = 14 -> P = 108    t = 18 -> P = 124
- 系統碼 (systematic)：碼字 c(x) = d(x)·x^P + r(x)，r(x) = d(x)·x^P mod g(x)。
  也就是「資料原封不動」，helper 就是 r(x)。這和同學 SECDED 的做法一樣：
  註冊時把 r 存起來，重建時用新量到的 noisy 資料 + 存好的 r 拼回碼字再解碼。

位元順序（和 RTL 的 full_response_reg[127:0] 一致）
----------------------------------------------------
- data 的 bit i（i = 0..127，bit 0 = 最低位）→ 多項式 x^(P+i) 的係數
- helper 的 bit j（j = 0..P-1）              → 多項式 x^j 的係數
- 碼字整數 cw = (data << P) | helper，cw 的 bit i 就是 x^i 的係數。

用法
----
    python bch_model.py --selftest          # 自我測試（建議先跑這個）
    python bch_model.py --demo              # 一步一步印出一個例子
"""

import random
import sys

# ==============================================================================
# 第 1 部分：有限體 GF(2^8) 的運算
# ------------------------------------------------------------------------------
# GF(2^8) 有 256 個元素，可以把每個元素看成 8-bit 整數 (0..255)。
#   加法 = XOR（所以加法和減法是同一件事）
#   乘法 = 多項式相乘後對本原多項式取餘數
# 硬體上加法就是 XOR 閘；乘法通常用查表或一片 XOR/AND 網路實現。
# 這裡用「指數表 / 對數表」：每個非零元素都可以寫成 α^k (k = 0..254)。
# ==============================================================================

M = 8                     # 每個元素 8 bit
N_FULL = (1 << M) - 1     # 255：原始 BCH 碼長，也是 α 的階 (α^255 = 1)
PRIM_POLY = 0x11D         # x^8 + x^4 + x^3 + x^2 + 1

EXP = [0] * (2 * N_FULL)  # EXP[k] = α^k（長度加倍，免得乘法時還要 mod 255）
LOG = [0] * (N_FULL + 1)  # LOG[α^k] = k；LOG[0] 沒有定義

_x = 1
for _k in range(N_FULL):
    EXP[_k] = _x
    LOG[_x] = _k
    _x <<= 1              # 乘以 α（α = x，也就是左移一位）
    if _x & 0x100:        # 超過 8 bit 就減掉（XOR）本原多項式
        _x ^= PRIM_POLY
for _k in range(N_FULL, 2 * N_FULL):
    EXP[_k] = EXP[_k - N_FULL]


def gf_mul(a, b):
    """GF(2^8) 乘法：α^i · α^j = α^(i+j)。"""
    if a == 0 or b == 0:
        return 0
    return EXP[LOG[a] + LOG[b]]


def gf_inv(a):
    """GF(2^8) 倒數：(α^i)^-1 = α^(255-i)。"""
    if a == 0:
        raise ZeroDivisionError("0 沒有倒數")
    return EXP[N_FULL - LOG[a]]


def gf_pow_alpha(e):
    """回傳 α^e（e 可以是任意整數，包含負數）。"""
    return EXP[e % N_FULL]


# ==============================================================================
# 第 2 部分：GF(2) 上的多項式（係數只有 0/1）
# ------------------------------------------------------------------------------
# 用 Python 整數表示：bit k = x^k 的係數。例如 0b1011 = x^3 + x + 1。
# 生成多項式 g(x)、編碼時的除法都是在 GF(2) 上做的。
# ==============================================================================

def gf2_poly_mul(a, b):
    """GF(2) 多項式相乘（無進位乘法 carry-less multiply）。"""
    result = 0
    while b:
        if b & 1:
            result ^= a
        a <<= 1
        b >>= 1
    return result


def gf2_poly_mod(a, m):
    """GF(2) 多項式除法取餘數：a(x) mod m(x)。
    這正是硬體裡 LFSR 編碼器在做的事：一次處理一個 bit，看最高位是 1 就 XOR 一次 m(x)。"""
    dm = m.bit_length() - 1
    while a.bit_length() - 1 >= dm:
        a ^= m << (a.bit_length() - 1 - dm)
    return a


def minimal_polynomial(i):
    """α^i 的最小多項式：在 GF(2) 上、以 α^i 為根、次數最低的多項式。

    α^i 的「共軛」是 α^(2i), α^(4i), ...（指數 mod 255），合稱一個 cyclotomic coset。
    最小多項式 = ∏ (x - α^j)，j 跑遍這個 coset。乘出來的係數一定只有 0 和 1。"""
    coset = []
    j = i % N_FULL
    while j not in coset:
        coset.append(j)
        j = (2 * j) % N_FULL
    # 在 GF(2^8) 上把 (x - α^j) 全部乘起來；poly[k] = x^k 的係數（GF(2^8) 元素）
    poly = [1]
    for j in coset:
        root = gf_pow_alpha(j)
        new = [0] * (len(poly) + 1)
        for k, c in enumerate(poly):
            new[k + 1] ^= c                 # c · x
            new[k] ^= gf_mul(c, root)       # c · α^j  （減法 = 加法 = XOR）
        poly = new
    assert all(c in (0, 1) for c in poly), "最小多項式的係數應該都在 GF(2)"
    return sum(c << k for k, c in enumerate(poly))


def generator_polynomial(t):
    """BCH 生成多項式 g(x) = lcm(α^1, α^2, ..., α^(2t) 的最小多項式)。

    為什麼這樣定義：只要碼字 c(x) 是 g(x) 的倍數，就有 c(α^1) = ... = c(α^2t) = 0。
    有了這 2t 個「等於 0」的條件，最多就能找出並修正 t 個錯。
    偶數次方的最小多項式和某個奇數的一樣（α^2 和 α 同一個 coset），所以只要看奇數。"""
    g = 1
    used = set()
    for i in range(1, 2 * t + 1):
        mp = minimal_polynomial(i)
        if mp not in used:
            used.add(mp)
            g = gf2_poly_mul(g, mp)
    return g


# ==============================================================================
# 第 3 部分：BCH 編碼器與解碼器
# ==============================================================================

STATUS_CLEAN = 0      # syndrome 全為 0：沒有偵測到錯誤
STATUS_CORRECTED = 1  # 找到 L 個錯誤位置並修正（L ≤ t）
STATUS_FAIL = 2       # 偵測到錯誤但修不了（錯誤 > t 的大多數情況），資料原樣輸出

STATUS_NAME = {STATUS_CLEAN: "clean", STATUS_CORRECTED: "corrected", STATUS_FAIL: "fail"}


class BCH128:
    """128-bit 資料的縮短 BCH 碼，t 可以設定。"""

    def __init__(self, t, k_data=128):
        self.t = t
        self.k_data = k_data
        self.g = generator_polynomial(t)
        self.P = self.g.bit_length() - 1          # helper 長度 = deg g(x)
        self.n = k_data + self.P                  # 縮短後的碼長
        if self.n > N_FULL:
            raise ValueError(f"t={t} 時 128 + {self.P} = {self.n} > 255，GF(2^8) 放不下")

    # ------------------------------------------------------------------
    # 編碼（註冊時用）：helper = d(x)·x^P mod g(x)
    # ------------------------------------------------------------------
    def encode(self, data):
        """輸入 128-bit 資料，回傳 P-bit helper。"""
        return gf2_poly_mod(data << self.P, self.g)

    # ------------------------------------------------------------------
    # 解碼（重建時用）
    # ------------------------------------------------------------------
    def syndromes(self, cw):
        """S_j = c(α^j)，j = 1..2t。

        沒有錯時碼字是 g(x) 的倍數，所以全部為 0。
        有錯時 c = 正確碼字 + e，S_j = e(α^j) = Σ (α^位置)^j，只跟錯誤位置有關。
        硬體提示：二元碼有 S_2j = (S_j)^2，所以其實只要算奇數的 S_j。"""
        S = []
        for j in range(1, 2 * self.t + 1):
            s = 0
            x = cw
            pos = 0
            while x:
                if x & 1:
                    s ^= gf_pow_alpha(pos * j)
                x >>= 1
                pos += 1
            S.append(s)
        return S

    def berlekamp_massey(self, S):
        """由 syndrome 求錯誤位置多項式 Λ(x) = ∏ (1 - X_k·x)，X_k = α^(第 k 個錯誤的位置)。

        回傳 (Λ 的係數 list, L)；Λ[0] = 1，L = 推估的錯誤個數。
        概念：找一個最短的「線性遞迴」能產生 S_1, S_2, ...；遞迴的係數就是 Λ。
        每一輪算一個 discrepancy d（預測值和實際 S 的差），d ≠ 0 就修正 Λ。"""
        C = [1] + [0] * (2 * self.t)   # 目前的 Λ(x)
        B = [1] + [0] * (2 * self.t)   # 上一次長度改變前的 Λ(x)
        L = 0                          # 目前 Λ 的次數（= 推估的錯誤數）
        m = 1                          # 距離上次更新 B 經過幾輪
        b = 1                          # 上次更新 B 時的 discrepancy
        for r in range(2 * self.t):
            # discrepancy：用目前的 Λ 預測 S_(r+1)，看差多少
            d = S[r]
            for i in range(1, L + 1):
                d ^= gf_mul(C[i], S[r - i])
            if d == 0:
                m += 1
                continue
            coef = gf_mul(d, gf_inv(b))
            T = C[:]
            for i in range(len(B) - m):
                C[i + m] ^= gf_mul(coef, B[i])     # C(x) -= (d/b)·x^m·B(x)
            if 2 * L <= r:
                L = r + 1 - L
                B = T
                b = d
                m = 1
            else:
                m += 1
        return C[:L + 1], L

    def chien_search(self, Lam):
        """把每個位置 i = 0..n-1 代進去，Λ(α^-i) = 0 就表示位置 i 錯了。

        硬體上通常每個 clock 檢查 1 個（或數個）位置，這是解碼延遲的主要來源。"""
        positions = []
        for i in range(self.n):
            v = 0
            for j, c in enumerate(Lam):
                if c:
                    v ^= gf_mul(c, gf_pow_alpha(-i * j))
            if v == 0:
                positions.append(i)
        return positions

    def decode(self, noisy_data, helper):
        """輸入重新量到的 128-bit 資料 + 註冊時存的 helper。

        回傳 dict：
          data      修正後的 128-bit 資料（失敗時 = 原本的 noisy_data）
          status    STATUS_CLEAN / STATUS_CORRECTED / STATUS_FAIL
          n_fixed   修正了幾個 bit（含 helper 區的；helper 是存起來的，正常不會錯）
          positions 被修正的碼字位置（< P 是 helper 區，≥ P 是資料區）"""
        cw = (noisy_data << self.P) | helper
        S = self.syndromes(cw)
        if not any(S):
            return dict(data=noisy_data, status=STATUS_CLEAN, n_fixed=0, positions=[])
        Lam, L = self.berlekamp_massey(S)
        pos = self.chien_search(Lam) if L <= self.t else []
        # 找到的根數量要剛好等於 L，否則代表錯誤超過 t（或根落在被縮短掉的位置）
        if L > self.t or len(pos) != L:
            return dict(data=noisy_data, status=STATUS_FAIL, n_fixed=0, positions=[])
        for p in pos:
            cw ^= 1 << p
        return dict(data=cw >> self.P, status=STATUS_CORRECTED, n_fixed=L, positions=pos)


# ==============================================================================
# 第 4 部分：示範與自我測試
# ==============================================================================

def popcount(x):
    return bin(x).count("1")


def demo(t=10, seed=1):
    rng = random.Random(seed)
    code = BCH128(t)
    print(f"BCH 縮短碼：資料 128 bit，helper P = {code.P} bit，碼長 n = {code.n}，可修 t = {t} 個錯")
    print(f"g(x) 次數 {code.P}，十六進位 = {code.g:x}\n")
    ref = rng.getrandbits(128)
    helper = code.encode(ref)
    print(f"[註冊] PUF 回應 ref    = {ref:032x}")
    print(f"[註冊] 存下的 helper   = {helper:0{(code.P + 3) // 4}x}\n")
    err_pos = rng.sample(range(128), 6)
    noisy = ref
    for p in err_pos:
        noisy ^= 1 << p
    print(f"[重建] 新量到的 noisy  = {noisy:032x}   （故意翻轉 bit {sorted(err_pos)}）")
    cw = (noisy << code.P) | helper
    S = code.syndromes(cw)
    print(f"[解碼 1] syndrome S1..S{2 * t} = {[f'{s:02x}' for s in S]}")
    Lam, L = code.berlekamp_massey(S)
    print(f"[解碼 2] Berlekamp–Massey：Λ(x) 次數 L = {L}，係數 = {[f'{c:02x}' for c in Lam]}")
    pos = code.chien_search(Lam)
    print(f"[解碼 3] Chien search 找到碼字位置 {pos} → 資料 bit {[p - code.P for p in pos]}")
    out = code.decode(noisy, helper)
    print(f"[結果]  修正後          = {out['data']:032x}  status = {STATUS_NAME[out['status']]}")
    print(f"        和 ref 相同？    {out['data'] == ref}")


def selftest(n_random=300, seed=12345):
    rng = random.Random(seed)
    ok = True

    # (1) 已知的參數：t 與 helper 長度
    expected_P = {1: 8, 2: 16, 4: 32, 8: 64, 10: 76, 12: 92, 14: 108, 16: 124, 18: 124}
    for t, P in expected_P.items():
        got = BCH128(t).P
        flag = "OK" if got == P else "MISMATCH"
        ok &= got == P
        print(f"[P]   t={t:2d}: helper {got:3d} bit (expected {P})  {flag}")

    # (2) 和 galois 交叉驗證 g(x) 與 helper（有裝 galois 才跑）
    try:
        import galois
        import numpy as np
        for t in (10, 12, 18):
            code = BCH128(t)
            ref_code = galois.BCH(N_FULL, d=2 * t + 1)
            g_ref = int("".join(str(int(c)) for c in ref_code.generator_poly.coeffs), 2)
            same_g = g_ref == code.g
            mism = 0
            for _ in range(50):
                d = rng.getrandbits(128)
                msg = np.array([(d >> i) & 1 for i in range(127, -1, -1)], dtype=int)  # 高次在前
                cw = ref_code.encode(galois.GF2(msg))                              # 縮短碼：輸入較短的訊息
                par = int("".join(str(int(b)) for b in cw[128:]), 2)
                mism += par != code.encode(d)
            ok &= same_g and mism == 0
            print(f"[galois] t={t}: g(x) {'相同' if same_g else '不同'}，50 筆 helper 不一致 {mism} 筆")
    except ImportError:
        print("[galois] 沒有安裝 galois，略過交叉驗證（不影響其他測試）")

    # (3) 隨機錯誤：≤ t 個錯一定要修好；> t 個錯統計失敗 / 誤修正
    for t in (10, 18):
        code = BCH128(t)
        bad = 0
        for _ in range(n_random):
            d = rng.getrandbits(128)
            h = code.encode(d)
            e = rng.randint(0, t)
            noisy = d
            for p in rng.sample(range(128), e):
                noisy ^= 1 << p
            out = code.decode(noisy, h)
            exp_status = STATUS_CLEAN if e == 0 else STATUS_CORRECTED
            if out["data"] != d or out["status"] != exp_status or out["n_fixed"] != e:
                bad += 1
        ok &= bad == 0
        print(f"[≤t]  t={t}: {n_random} 筆 0..{t} 個錯，修錯 {bad} 筆  {'OK' if bad == 0 else 'FAIL'}")

        fail = mis = 0
        trials = 100
        for _ in range(trials):
            d = rng.getrandbits(128)
            h = code.encode(d)
            noisy = d
            for p in rng.sample(range(128), t + 1 + rng.randint(0, 4)):
                noisy ^= 1 << p
            out = code.decode(noisy, h)
            if out["status"] == STATUS_FAIL:
                fail += 1
            elif out["data"] != d:
                mis += 1
        print(f"[>t]  t={t}: {trials} 筆超過 t 個錯 → 偵測到失敗 {fail}，靜默誤修正 {mis}")

    # (4) 錯在 helper 區（理論上不會發生，因為 helper 是存起來的）也要能修
    code = BCH128(10)
    d = rng.getrandbits(128)
    h = code.encode(d)
    out = code.decode(d ^ 0b101, h ^ 0b11)
    ok &= out["data"] == d and out["n_fixed"] == 4
    print(f"[helper 區錯誤] 資料 2 錯 + helper 2 錯 → {'OK' if out['data'] == d else 'FAIL'}")

    print("\nSELFTEST:", "PASS" if ok else "FAIL")
    return ok


if __name__ == "__main__":
    if "--demo" in sys.argv:
        demo()
    else:
        sys.exit(0 if selftest() else 1)

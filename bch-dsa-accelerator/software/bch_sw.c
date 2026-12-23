/* BCH(236,128), t = 14, decoder in software: the CPU side of the comparison.
 *
 * It decodes the responses that the FPGA measured and corrected on the board, checks that every
 * result equals the board's result, and reports the time per response for two versions:
 *   simple    - follows the textbook algorithm, with log tables for GF(2^8)
 *   optimized - table lookup for the syndromes, early exit in the Chien search
 *
 * Build: cc -O3 -o bch_sw bch_sw.c        Run: ./bch_sw log1 [log2 ...]
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define T 14
#define P 108
#define N (128 + P)
#define NB 30                       /* bytes in a code word: 236 bits, padded to 240 */
#define MAXR 20000

typedef struct { uint8_t cw[NB]; uint8_t want[16]; int status; } item;   /* bit i of cw = x^i */

static uint8_t gexp[1024], glog[256];
static uint8_t syn_tab[NB][256][16];              /* odd syndromes added by each byte value */
static item items[MAXR];

static uint8_t mul(uint8_t a, uint8_t b) { return (a && b) ? gexp[glog[a] + glog[b]] : 0; }

static void init(void) {
    int x = 1;
    for (int i = 0; i < 255; i++) {
        gexp[i] = (uint8_t)x; glog[x] = (uint8_t)i;
        x <<= 1; if (x & 0x100) x ^= 0x11D;
    }
    for (int i = 255; i < 1024; i++) gexp[i] = gexp[i - 255];
    for (int p = 0; p < NB; p++)
        for (int v = 0; v < 256; v++)
            for (int m = 0; m < T; m++) {
                uint8_t s = 0;
                for (int b = 0; b < 8; b++)
                    if (v >> b & 1) s ^= gexp[(p * 8 + b) * (2 * m + 1) % 255];
                syn_tab[p][v][m] = s;
            }
}

/* Berlekamp-Massey for binary codes; returns L, fills lam[0..T] (lam is only valid if L <= T) */
static int bm(const uint8_t *S, uint8_t *lam) {
    uint8_t C[2 * T + 2] = {1}, B[2 * T + 2] = {1}, tmp[2 * T + 2];
    int L = 0, m = 1; uint8_t b = 1;
    for (int r = 0; r < 2 * T; r++) {
        uint8_t d = S[r + 1];
        for (int i = 1; i <= L; i++) d ^= mul(C[i], S[r + 1 - i]);
        if (!d) { m++; continue; }
        uint8_t coef = gexp[glog[d] + 255 - glog[b]];
        memcpy(tmp, C, sizeof C);
        for (int i = 0; i + m < 2 * T + 2; i++) C[i + m] ^= mul(coef, B[i]);
        if (2 * L <= r) { L = r + 1 - L; memcpy(B, tmp, sizeof B); b = d; m = 1; } else m++;
    }
    memcpy(lam, C, T + 1);
    return L;
}

static int decode_simple(const uint8_t *cw, uint8_t *out) {
    uint8_t S[2 * T + 1] = {0}, lam[T + 1], any = 0, fix[NB];
    memcpy(fix, cw, NB);
    for (int j = 1; j <= 2 * T; j++) {
        for (int i = 0; i < N; i++) if (cw[i >> 3] >> (i & 7) & 1) S[j] ^= gexp[i * j % 255];
        any |= S[j];
    }
    int status = 0;
    if (any) {
        int L = bm(S, lam), roots = 0;
        if (L <= T)
            for (int i = 0; i < N; i++) {
                uint8_t v = 0;
                for (int j = 0; j <= L; j++) if (lam[j]) v ^= gexp[glog[lam[j]] + (255 - i) * j % 255];
                if (!v) { fix[i >> 3] ^= (uint8_t)(1 << (i & 7)); roots++; }
            }
        status = (L <= T && roots == L) ? 1 : 2;
    }
    const uint8_t *src = status == 2 ? cw : fix;         /* data = bits P .. N-1 */
    for (int i = 0; i < 16; i++) out[i] = (uint8_t)(src[13 + i] >> 4 | src[14 + i] << 4);
    return status;
}

static int decode_optimized(const uint8_t *cw, uint8_t *out) {
    uint64_t a0 = 0, a1 = 0, w[2];
    for (int p = 0; p < NB; p++) { memcpy(w, syn_tab[p][cw[p]], 16); a0 ^= w[0]; a1 ^= w[1]; }
    uint8_t fix[NB]; memcpy(fix, cw, NB);
    int status = 0;
    if (a0 | a1) {
        uint8_t odd[16], S[2 * T + 1] = {0}, lam[T + 1];
        memcpy(odd, &a0, 8); memcpy(odd + 8, &a1, 8);
        for (int j = 1; j <= 2 * T; j++)
            S[j] = j & 1 ? odd[j >> 1] : (S[j / 2] ? gexp[2 * glog[S[j / 2]]] : 0);
        int L = bm(S, lam), roots = 0;
        if (L <= T) {
            int e[T], st[T], n = 0;                       /* exponents of the non-zero terms */
            for (int j = 1; j <= L; j++) if (lam[j]) { e[n] = glog[lam[j]]; st[n++] = 255 - j; }
            for (int i = 0; i < N && roots < L; i++) {
                uint8_t v = lam[0];
                for (int k = 0; k < n; k++) {
                    v ^= gexp[e[k]];
                    e[k] += st[k]; if (e[k] >= 255) e[k] -= 255;
                }
                if (!v) { fix[i >> 3] ^= (uint8_t)(1 << (i & 7)); roots++; }
            }
        }
        status = (L <= T && roots == L) ? 1 : 2;
    }
    const uint8_t *src = status == 2 ? cw : fix;
    for (int i = 0; i < 16; i++) out[i] = (uint8_t)(src[13 + i] >> 4 | src[14 + i] << 4);
    return status;
}

static int hexval(char c) { return c <= '9' ? c - '0' : (c | 32) - 'a' + 10; }
/* put a big-endian hex string into buf at bit offset off (off is a multiple of 4) */
static void put_hex(uint8_t *buf, int off, const char *h) {
    for (int n = (int)strlen(h) - 1, i = 0; n >= 0; n--, i++) {
        int bit = off + 4 * i;
        buf[bit >> 3] |= (uint8_t)(hexval(h[n]) << (bit & 7));
    }
}

static int load(const char *path, int n) {
    char line[512], raw[64], corr[64], ref[64], helper[64]; int idx, sec, st, start = n, in = 0;
    FILE *f = fopen(path, "r");
    if (!f) { fprintf(stderr, "cannot open %s\n", path); exit(2); }
    while (fgets(line, sizeof line, f)) {
        if (line[0] == 'H') { if (in) n = start; start = n; in = 1; }  /* H while in a dump: drop it */
        else if (line[0] == 'D' && in && n < MAXR &&
                 sscanf(line, "D,%x,%63[^,],%63[^,],%63[^,],%63[^,],%x,%x", &idx, raw, corr, ref, helper, &sec, &st) == 7) {
            memset(&items[n], 0, sizeof(item));
            put_hex(items[n].cw, 0, helper); put_hex(items[n].cw, P, raw);
            put_hex(items[n].want, 0, corr); items[n++].status = st;
        } else if (line[0] == 'F') { if (n - start != 100) n = start; in = 0; }
    }
    if (in) n = start;                                    /* drop an incomplete dump */
    fclose(f);
    return n;
}

static double now(void) { struct timespec t; timespec_get(&t, TIME_UTC); return t.tv_sec + 1e-9 * t.tv_nsec; }
static int cmp(const void *a, const void *b) { double x = *(double *)a, y = *(double *)b; return (x > y) - (x < y); }

static int run(const char *name, int (*dec)(const uint8_t *, uint8_t *), int n, int loops) {
    uint8_t out[16]; int bad = 0; double t[15]; volatile unsigned sink = 0;
    for (int i = 0; i < n; i++) { int s = dec(items[i].cw, out); bad += s != items[i].status || memcmp(out, items[i].want, 16); }
    for (int r = 0; r < 15; r++) {
        double t0 = now();
        for (int k = 0; k < loops; k++) for (int i = 0; i < n; i++) sink += (unsigned)dec(items[i].cw, out) + out[0];
        t[r] = (now() - t0) / ((double)n * loops) * 1e6;
    }
    qsort(t, 15, sizeof(double), cmp);
    printf("SW %s us_per_response=%.4f responses=%d mismatches_with_board=%d\n", name, t[7], n, bad);
    return bad;
}

int main(int argc, char **argv) {
    int n = 0, bad = 0;
    init();
    for (int i = 1; i < argc; i++) n = load(argv[i], n);
    if (!n) { fprintf(stderr, "no responses\n"); return 2; }
    bad += run("simple", decode_simple, n, 1);
    bad += run("optimized", decode_optimized, n, 5);
    printf("SW_RESULT: %s\n", bad ? "FAIL" : "PASS");
    return bad != 0;
}

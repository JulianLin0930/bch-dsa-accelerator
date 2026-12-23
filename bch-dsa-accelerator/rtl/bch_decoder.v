// bch_decoder.v — 128-bit 資料的縮短 BCH 解碼器（重建時修正 PUF 回應），省面積版
//
// 輸入：noisy（新量到的 128-bit 回應）、helper（註冊時存下的 P bit）
// 輸出：data_out、status（0 = clean, 1 = corrected, 2 = fail）、n_fixed（修了幾個 bit）
//
// 四個階段（對照 model/bch_model.py）：
//   S_SYN   N/2 clocks  每 clock 吃 2 個碼字 bit，算奇數 syndrome S1, S3, ..., S(2T-1)
//   S_BMI   1 clock     偶數 syndrome 用平方得到，載入 BM 的初值
//   S_BM    3T clocks   無除法 Berlekamp–Massey，T 輪，每輪 3 clocks 共用 T+1 個 GF 乘法器
//   S_CHIEN N clocks    Chien search，每 clock 檢查 1 個位置，同時組出修正後的資料
//   S_FIN   1 clock     判斷 status，拉高 done
// 不論有幾個錯，延遲都固定：N/2 + 3T + N + 2 clocks（T=10、N=204 時 = 338），沒有時間側通道。
//
// 輸出從 done 那一拍開始有效，直到下一次 start。

`timescale 1ns / 1ps

module bch_decoder (clk, rst, start, noisy, helper, busy, done, data_out, status, n_fixed);
    parameter integer T = 10;

`include "bch_params.vh"
`include "bch_gf.vh"

    localparam integer P = BCH_P(T);
    localparam integer N = 128 + P;           // 縮短後的碼長（一定是偶數）
    localparam integer W = T + 1;             // Λ(x)、B(x) 的係數個數

    localparam [2:0] S_IDLE  = 3'd0,
                     S_SYN   = 3'd1,
                     S_BMI   = 3'd2,
                     S_BM    = 3'd3,
                     S_CHIEN = 3'd4,
                     S_FIN   = 3'd5;

    input              clk;
    input              rst;       // 同步、高電位有效
    input              start;     // 一個 clock 的脈衝；busy 時忽略
    input      [127:0] noisy;     // start 當拍取樣
    input      [P-1:0] helper;    // start 當拍取樣
    output reg         busy;
    output reg         done;
    output     [127:0] data_out;
    output reg [1:0]   status;
    output reg [7:0]   n_fixed;

    reg [2:0]   state;
    reg [8:0]   cnt;              // 各階段內的計數
    reg [1:0]   sub;              // BM 每輪的第幾拍（0, 1, 2）
    reg [N-1:0] cw;               // 碼字 {noisy, helper}；bit i = x^i 的係數。全程只旋轉、不修改
    reg [127:0] d_corr;           // Chien 階段組出的修正後資料

    // ---------------- syndrome ----------------
    reg  [7:0] s_odd [0:T-1];     // s_odd[m] = S(2m+1)
    wire [7:0] S     [1:2*T];     // 全部 S1..S2T（偶數由平方得到，純組合邏輯）

    // ---------------- Berlekamp–Massey ----------------
    reg  [7:0] lam   [0:T];       // Λ(x)；Chien 階段直接拿來當 R_j 暫存器
    reg  [7:0] bb    [0:T];       // B(x)
    reg  [7:0] tmp   [0:T];       // γ·Λ 的暫存
    reg  [7:0] win   [0:T];       // win[i] = S(r+1-i)，r 為目前輪次（索引 ≤ 0 時為 0）
    reg  [7:0] que   [0:2*T-1];   // 還沒送進 win 的 syndrome：que[0] = S(r+2), que[1] = S(r+3), ...
    reg  [7:0] gamma;
    reg  [7:0] delta;
    reg  [7:0] L;
    reg  [7:0] r;

    // 共用的 W 個 GF 乘法器
    reg  [7:0] mul_a [0:T];
    reg  [7:0] mul_b [0:T];
    wire [7:0] prod  [0:T];

    // ---------------- Chien ----------------
    wire [7:0] chien_next [0:T];  // lam[j]·α^(-j)
    wire [7:0] chien_sum;         // Σ lam[j] = Λ(α^-i)
    wire       is_root = (chien_sum == 8'h00);
    reg  [7:0] roots;

    wire [7:0] delta_sum;         // Σ prod[i]（BM 第 0 拍的 δ）

    genvar g;

    // 偶數 syndrome：S(2k) = S(k)^2
    generate
        for (g = 1; g <= 2 * T; g = g + 1) begin : g_syn
            if (g % 2 == 1) begin : g_odd
                assign S[g] = s_odd[(g - 1) / 2];
            end else begin : g_even
                assign S[g] = gf_mul(S[g / 2], S[g / 2]);
            end
        end
    endgenerate

    // 乘法器輸入選擇：sub 0 → Λ_i·win_i（算 δ）；sub 1 → γ·Λ_i；sub 2 → δ·B_(i-1)
    integer k;
    always @(*) begin
        for (k = 0; k <= T; k = k + 1) begin
            case (sub)
                2'd0:    begin mul_a[k] = lam[k]; mul_b[k] = win[k]; end
                2'd1:    begin mul_a[k] = gamma;  mul_b[k] = lam[k]; end
                default: begin mul_a[k] = delta;  mul_b[k] = (k >= 1) ? bb[k - 1] : 8'h00; end
            endcase
        end
    end

    generate
        for (g = 0; g <= T; g = g + 1) begin : g_mul
            assign prod[g] = gf_mul(mul_a[g], mul_b[g]);
        end
    endgenerate

    // XOR 加總（δ 與 Chien 的 Σ）
    generate
        for (g = 0; g <= T; g = g + 1) begin : g_sum
            wire [7:0] acc_d;
            wire [7:0] acc_c;
            if (g == 0) begin : g_first
                assign acc_d = prod[0];
                assign acc_c = lam[0];
            end else begin : g_rest
                assign acc_d = g_sum[g - 1].acc_d ^ prod[g];
                assign acc_c = g_sum[g - 1].acc_c ^ lam[g];
            end
        end
    endgenerate
    assign delta_sum = g_sum[T].acc_d;
    assign chien_sum = g_sum[T].acc_c;

    // Chien 的常數乘法 R_j ← R_j·α^(-j)
    generate
        for (g = 0; g <= T; g = g + 1) begin : g_chien
            localparam [7:0] AINV = gf_alpha_pow(-g);
            assign chien_next[g] = gf_mul(lam[g], AINV);
        end
    endgenerate

    // syndrome 更新：S ← S·α^(2j) ⊕ hi·α^j ⊕ lo（j = 2m+1）
    wire hi_bit = cw[N - 1];
    wire lo_bit = cw[N - 2];
    wire [7:0] s_next [0:T-1];
    generate
        for (g = 0; g < T; g = g + 1) begin : g_sodd
            localparam [7:0] AJ  = gf_alpha_pow(2 * g + 1);
            localparam [7:0] A2J = gf_alpha_pow(2 * (2 * g + 1));
            assign s_next[g] = gf_mul(s_odd[g], A2J) ^ (hi_bit ? AJ : 8'h00) ^ {7'd0, lo_bit};
        end
    endgenerate

    // 失敗時輸出原本的 noisy（cw 只旋轉、沒被改過）
    assign data_out = (status == 2'd1) ? d_corr : cw[N-1:P];

    integer i;
    always @(posedge clk) begin
        if (rst) begin
            state   <= S_IDLE;
            busy    <= 1'b0;
            done    <= 1'b0;
            status  <= 2'd0;
            n_fixed <= 8'd0;
            cnt     <= 9'd0;
            sub     <= 2'd0;
            cw      <= {N{1'b0}};
            d_corr  <= 128'd0;
            gamma   <= 8'h01;
            delta   <= 8'h00;
            L       <= 8'd0;
            r       <= 8'd0;
            roots   <= 8'd0;
            for (i = 0; i < T; i = i + 1) s_odd[i] <= 8'h00;
            for (i = 0; i <= T; i = i + 1) begin
                lam[i] <= 8'h00; bb[i] <= 8'h00; tmp[i] <= 8'h00; win[i] <= 8'h00;
            end
            for (i = 0; i < 2 * T; i = i + 1) que[i] <= 8'h00;
        end else begin
            done <= 1'b0;
            case (state)
                S_IDLE: begin
                    sub <= 2'd0;
                    if (start) begin
                        busy  <= 1'b1;
                        cw    <= {noisy, helper};
                        cnt   <= 9'd0;
                        for (i = 0; i < T; i = i + 1) s_odd[i] <= 8'h00;
                        state <= S_SYN;
                    end
                end

                // ---- 1. syndrome：N/2 clocks，cw 左旋 2 位，結束時回到原位 ----
                S_SYN: begin
                    for (i = 0; i < T; i = i + 1) s_odd[i] <= s_next[i];
                    cw  <= {cw[N-3:0], cw[N-1:N-2]};
                    cnt <= cnt + 9'd1;
                    if (cnt == N / 2 - 1) state <= S_BMI;
                end

                // ---- 2. BM 初值 ----
                S_BMI: begin
                    for (i = 0; i <= T; i = i + 1) begin
                        lam[i] <= (i == 0) ? 8'h01 : 8'h00;
                        bb[i]  <= (i == 0) ? 8'h01 : 8'h00;
                        win[i] <= (i == 0) ? S[1]  : 8'h00;
                    end
                    for (i = 0; i < 2 * T - 1; i = i + 1) que[i] <= S[i + 2];
                    que[2 * T - 1] <= 8'h00;
                    gamma <= 8'h01;
                    L     <= 8'd0;
                    r     <= 8'd0;
                    sub   <= 2'd0;
                    state <= S_BM;
                end

                // ---- 3. Berlekamp–Massey：T 輪 × 3 clocks ----
                S_BM: begin
                    case (sub)
                        2'd0: begin                          // δ = Σ Λ_i·S(r+1-i)
                            delta <= delta_sum;
                            sub   <= 2'd1;
                        end
                        2'd1: begin                          // tmp = γ·Λ
                            for (i = 0; i <= T; i = i + 1) tmp[i] <= prod[i];
                            sub <= 2'd2;
                        end
                        default: begin                       // Λ = γ·Λ + δ·x·B，更新 B、L、γ
                            for (i = 0; i <= T; i = i + 1) lam[i] <= tmp[i] ^ prod[i];
                            if (delta != 8'h00 && {L, 1'b0} <= {1'b0, r}) begin
                                bb[0] <= 8'h00;              // B = x·Λ(舊)
                                for (i = 1; i <= T; i = i + 1) bb[i] <= lam[i - 1];
                                L     <= r + 8'd1 - L;
                                gamma <= delta;
                            end else begin
                                bb[0] <= 8'h00;              // B = x²·B
                                bb[1] <= 8'h00;
                                for (i = 2; i <= T; i = i + 1) bb[i] <= bb[i - 2];
                            end
                            // 下一輪的 syndrome 視窗：r 加 2
                            win[0] <= que[1];
                            win[1] <= que[0];
                            for (i = 2; i <= T; i = i + 1) win[i] <= win[i - 2];
                            for (i = 0; i < 2 * T - 2; i = i + 1) que[i] <= que[i + 2];
                            que[2 * T - 2] <= 8'h00;
                            que[2 * T - 1] <= 8'h00;
                            r   <= r + 8'd2;
                            sub <= 2'd0;
                            if (r == 2 * T - 2) begin
                                cnt   <= 9'd0;
                                roots <= 8'd0;
                                state <= S_CHIEN;
                            end
                        end
                    endcase
                end

                // ---- 4. Chien search：N clocks，cw 右旋 1 位，結束時回到原位 ----
                S_CHIEN: begin
                    if (is_root) roots <= roots + 8'd1;
                    if (cnt >= P) d_corr <= {cw[0] ^ is_root, d_corr[127:1]};
                    for (i = 0; i <= T; i = i + 1) lam[i] <= chien_next[i];
                    cw  <= {cw[0], cw[N-1:1]};
                    cnt <= cnt + 9'd1;
                    if (cnt == N - 1) state <= S_FIN;
                end

                // ---- 5. 判斷結果 ----
                S_FIN: begin
                    if (L == 8'd0) begin
                        status  <= 2'd0;
                        n_fixed <= 8'd0;
                    end else if (L > T || roots != L) begin
                        status  <= 2'd2;
                        n_fixed <= 8'd0;
                    end else begin
                        status  <= 2'd1;
                        n_fixed <= L;
                    end
                    busy  <= 1'b0;
                    done  <= 1'b1;
                    state <= S_IDLE;
                end

                default: state <= S_IDLE;
            endcase
        end
    end
endmodule

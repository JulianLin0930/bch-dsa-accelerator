// tb_bch.v — BCH 編碼器 / 解碼器的單獨測試
//
// 讀 sim/vectors_t<T>.hex（由 model/make_vectors.py 產生），每一行：
//   <ref 128b> <helper Pb> <noisy 128b> <expected_data 128b> <expected_status> <expected_n_fixed>
// 對每一筆：
//   1. 編碼器吃 ref → helper 必須等於檔案裡的 helper
//   2. 解碼器吃 noisy + helper → data_out / status / n_fixed 必須等於期望值
// 並記錄編碼、解碼各花幾個 clock（start 到 done）。
//
// 執行：python run_demo.py，或直接用 iverilog；向量檔路徑用 +TV=<path> 指定。
// 最後一行印出 SIM_RESULT: PASS / FAIL。

`timescale 1ns / 1ps

module tb_bch;
    parameter integer T = 10;

`include "bch_params.vh"

    localparam integer P = BCH_P(T);

    reg clk = 1'b0;
    always #5 clk = ~clk;                 // 100 MHz

    reg          rst = 1'b1;
    reg          enc_start = 1'b0;
    reg          dec_start = 1'b0;
    reg  [127:0] ref_data;
    reg  [P-1:0] exp_helper;
    reg  [127:0] noisy;
    reg  [127:0] exp_data;
    reg  [3:0]   exp_status;
    reg  [7:0]   exp_nfix;

    wire         enc_busy, enc_done;
    wire [P-1:0] enc_helper;
    wire         dec_busy, dec_done;
    wire [127:0] dec_data;
    wire [1:0]   dec_status;
    wire [7:0]   dec_nfix;

    bch_encoder #(.T(T)) u_enc (
        .clk(clk), .rst(rst), .start(enc_start), .data(ref_data),
        .busy(enc_busy), .done(enc_done), .helper(enc_helper));

    bch_decoder #(.T(T)) u_dec (
        .clk(clk), .rst(rst), .start(dec_start), .noisy(noisy), .helper(exp_helper),
        .busy(dec_busy), .done(dec_done), .data_out(dec_data), .status(dec_status), .n_fixed(dec_nfix));

    integer fd, rc, nvec, nfail, enc_cyc, dec_cyc, enc_max, dec_min, dec_max, c;
    integer n_clean, n_corr, n_fail;
    reg [1023:0] tv_path;

    initial begin
        if (!$value$plusargs("TV=%s", tv_path)) begin
            $display("ERROR: 請用 +TV=<path to tv_t%0d.hex> 指定測試向量", T);
            $display("SIM_RESULT: FAIL");
            $finish;
        end
        fd = $fopen(tv_path, "r");
        if (fd == 0) begin
            $display("ERROR: 打不開 %0s", tv_path);
            $display("SIM_RESULT: FAIL");
            $finish;
        end

        nvec = 0; nfail = 0; enc_max = 0; dec_min = 1 << 30; dec_max = 0;
        n_clean = 0; n_corr = 0; n_fail = 0;
        repeat (4) @(posedge clk);
        rst <= 1'b0;
        @(posedge clk);

        while (!$feof(fd)) begin
            rc = $fscanf(fd, "%h %h %h %h %h %h\n", ref_data, exp_helper, noisy, exp_data, exp_status, exp_nfix);
            if (rc == 6) begin
                nvec = nvec + 1;

                // ---- 編碼 ----
                enc_start <= 1'b1;
                @(posedge clk);
                enc_start <= 1'b0;
                c = 1;
                while (!enc_done) begin @(posedge clk); c = c + 1; end
                enc_cyc = c;
                if (enc_cyc > enc_max) enc_max = enc_cyc;
                if (enc_helper !== exp_helper) begin
                    nfail = nfail + 1;
                    if (nfail <= 10)
                        $display("[FAIL] vec %0d helper: got %h exp %h", nvec, enc_helper, exp_helper);
                end

                // ---- 解碼 ----
                dec_start <= 1'b1;
                @(posedge clk);
                dec_start <= 1'b0;
                c = 1;
                while (!dec_done) begin @(posedge clk); c = c + 1; end
                dec_cyc = c;
                if (dec_cyc < dec_min) dec_min = dec_cyc;
                if (dec_cyc > dec_max) dec_max = dec_cyc;
                case (dec_status)
                    2'd0: n_clean = n_clean + 1;
                    2'd1: n_corr  = n_corr + 1;
                    default: n_fail = n_fail + 1;
                endcase
                if (dec_data !== exp_data || dec_status !== exp_status[1:0] || dec_nfix !== exp_nfix) begin
                    nfail = nfail + 1;
                    if (nfail <= 10)
                        $display("[FAIL] vec %0d decode: data %h/%h status %0d/%0d n_fixed %0d/%0d",
                                 nvec, dec_data, exp_data, dec_status, exp_status, dec_nfix, exp_nfix);
                end
                @(posedge clk);
            end
        end
        $fclose(fd);

        $display("TB_BCH_SUMMARY: T=%0d P=%0d vectors=%0d mismatches=%0d clean=%0d corrected=%0d fail=%0d enc_cycles=%0d dec_cycles=%0d..%0d",
                 T, P, nvec, nfail, n_clean, n_corr, n_fail, enc_max, dec_min, dec_max);
        if (nvec > 0 && nfail == 0 && dec_min == dec_max)
            $display("SIM_RESULT: PASS");
        else
            $display("SIM_RESULT: FAIL");
        $finish;
    end
endmodule

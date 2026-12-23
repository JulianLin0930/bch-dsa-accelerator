// bch_encoder.v — 128-bit 資料的縮短 BCH 編碼器（註冊時產生 helper）
//
// 做法：LFSR 多項式除法，helper = data(x)·x^P mod g(x)。
//       每個 clock 吃 1 個資料 bit，bit 127 先進（= 最高次項，也是 PUF 第一個收進來的 bit）。
// 時間：start 之後第 128 個 clock 拉高 done 一個 clock；helper 從 done 開始有效，直到下一次 start。
// 對照：model/bch_model.py 的 hw_encode()。
//
// 參數：T = 最多能修幾個錯（1..18）；helper 寬度 P 由 bch_params.vh 依 T 決定（T=10 → 76）。

`timescale 1ns / 1ps

module bch_encoder (clk, rst, start, data, busy, done, helper);
    parameter integer T = 10;

`include "bch_params.vh"

    localparam integer P = BCH_P(T);
    localparam [127:0] G = BCH_G(T);          // g(x) 去掉最高項 x^P

    input              clk;
    input              rst;      // 同步、高電位有效
    input              start;    // 一個 clock 的脈衝；busy 時忽略
    input      [127:0] data;     // start 當拍取樣
    output reg         busy;
    output reg         done;
    output     [P-1:0] helper;

    reg [127:0] sh;               // 還沒處理的資料 bit（最高位先出）
    reg [P-1:0] rem;              // 目前的餘數
    reg [7:0]   cnt;

    assign helper = rem;

    wire fb = sh[127] ^ rem[P-1];

    always @(posedge clk) begin
        if (rst) begin
            busy <= 1'b0;
            done <= 1'b0;
            rem  <= {P{1'b0}};
            sh   <= 128'd0;
            cnt  <= 8'd0;
        end else begin
            done <= 1'b0;
            if (!busy) begin
                if (start) begin
                    busy <= 1'b1;
                    sh   <= data;
                    rem  <= {P{1'b0}};
                    cnt  <= 8'd0;
                end
            end else begin
                sh  <= {sh[126:0], 1'b0};
                rem <= {rem[P-2:0], 1'b0} ^ (fb ? G[P-1:0] : {P{1'b0}});
                cnt <= cnt + 8'd1;
                if (cnt == 8'd127) begin
                    busy <= 1'b0;
                    done <= 1'b1;
                end
            end
        end
    end
endmodule

// bch_gf.vh — GF(2^8) 運算（本原多項式 x^8 + x^4 + x^3 + x^2 + 1 = 0x11D，α = 2）
// 在 module 內部 `include 使用。和 model/bch_model.py 的 gf_mul / gf_pow_alpha 完全對應。

// GF(2^8) 乘法：shift-and-add，每乘一次 x 就對 0x11D 取餘數。
// 兩個輸入都是變數時合成為一片 AND/XOR 網路；其中一個是常數時會被化簡成少量 XOR。
function [7:0] gf_mul;
    input [7:0] a;
    input [7:0] b;
    integer     i;
    reg   [7:0] r;
    reg   [7:0] x;
    begin
        r = 8'h00;
        x = a;
        for (i = 0; i < 8; i = i + 1) begin
            if (b[i]) r = r ^ x;
            x = {x[6:0], 1'b0} ^ (x[7] ? 8'h1D : 8'h00);
        end
        gf_mul = r;
    end
endfunction

// α^e（e 可為負數），只在 elaboration 時當常數函式使用
function [7:0] gf_alpha_pow;
    input integer e;
    integer       k;
    integer       ee;
    reg     [7:0] x;
    begin
        ee = e % 255;
        if (ee < 0) ee = ee + 255;
        x = 8'h01;
        for (k = 0; k < ee; k = k + 1)
            x = {x[6:0], 1'b0} ^ (x[7] ? 8'h1D : 8'h00);
        gf_alpha_pow = x;
    end
endfunction

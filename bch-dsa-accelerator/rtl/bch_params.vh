// bch_params.vh — BCH 參數表（由 Python 模型計算產生，請勿手動修改）
// BCH 縮短碼（資料 128 bit），GF(2^8)，本原多項式 0x11D
// BCH_P(t) = helper 長度 = deg g(x)；BCH_G(t) = g(x) 去掉最高項 x^P 後的係數（bit k = x^k）

function integer BCH_P;
    input integer t;
    begin
        case (t)
             1: BCH_P = 8;
             2: BCH_P = 16;
             3: BCH_P = 24;
             4: BCH_P = 32;
             5: BCH_P = 40;
             6: BCH_P = 48;
             7: BCH_P = 56;
             8: BCH_P = 64;
             9: BCH_P = 68;
            10: BCH_P = 76;
            11: BCH_P = 84;
            12: BCH_P = 92;
            13: BCH_P = 100;
            14: BCH_P = 108;
            15: BCH_P = 116;
            16: BCH_P = 124;
            17: BCH_P = 124;
            18: BCH_P = 124;
            default: BCH_P = 0;
        endcase
    end
endfunction

function [127:0] BCH_G;
    input integer t;
    begin
        case (t)
             1: BCH_G = 128'h0000000000000000000000000000001d;
             2: BCH_G = 128'h00000000000000000000000000006f63;
             3: BCH_G = 128'h00000000000000000000000000bba1b5;
             4: BCH_G = 128'h000000000000000000000000ee5b42fd;
             5: BCH_G = 128'h0000000000000000000000337dd3ad11;
             6: BCH_G = 128'h00000000000000000000c7eb85df3c97;
             7: BCH_G = 128'h000000000000000000f36195c443a4e1;
             8: BCH_G = 128'h00000000000000006ce707e26b6f9977;
             9: BCH_G = 128'h00000000000000057b5976000b493ce9;
            10: BCH_G = 128'h00000000000002ca7239ee08d439812d;
            11: BCH_G = 128'h00000000000b0e46229c4ee1f8c7319f;
            12: BCH_G = 128'h000000000e810da40f70569be7529981;
            13: BCH_G = 128'h0000000fbe960583ed41bd2a34d37f9b;
            14: BCH_G = 128'h00000d1160f75f3ad55887562c8413c9;
            15: BCH_G = 128'h0003180f68607db8de3a5d853caeef25;
            16: BCH_G = 128'h01bcb6cce6906958aa17f2231050eb39;
            17: BCH_G = 128'h01bcb6cce6906958aa17f2231050eb39;
            18: BCH_G = 128'h01bcb6cce6906958aa17f2231050eb39;
            default: BCH_G = 128'h0;
        endcase
    end
endfunction

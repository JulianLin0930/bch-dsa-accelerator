# BCH 錯誤更正硬體加速器：t 該選多少？

計算機結構 Bonus Demo，對應 Lecture 1 的設計取捨與 Amdahl's Law，以及 Chapter 7: Domain-Specific Architectures。

這個專案是一個只做一件事的硬體：修正 PUF（晶片指紋）讀取時的錯誤 bit。它使用 BCH 碼，每 128 bit 最多修正 14 個錯誤，已在 Nexys A7-50T FPGA 上以 100 MHz 測試。專案要回答的問題是：BCH 最多能修正的錯誤數 t 該選多少？t 越大越可靠，但電路越大、要存的 helper 也越多。選好 t 之後，再比較硬體和軟體的時間，並用 Chapter 7 的設計原則分析。

## 執行

```bash
python3 run_demo.py
```

約 30 秒，會依序執行：

1. **參考模型**：重算板子上量到的 8,000 組 response，確認和板子的結果相同
2. **RTL 模擬**：模擬加速器電路，確認答案和每次 400 cycles
3. **軟體版本**：在這台電腦的 CPU 上做同樣的工作並計時
4. **架構分析**：軟硬體比較、Amdahl's Law、不同 t 的硬體成本

最後三項都顯示 `PASS` 就是成功。加上 `--cpu-ghz 4.5`（換成你的 CPU 時脈）可以估算 CPU cycles。

比較不同的 t（約幾秒，只需要 Python）：

```bash
python3 compare_t.py
```

## 安裝

需要 Python 3.8 以上，不需要額外套件，也不需要 FPGA 板子。第 2 步需要 Icarus Verilog，第 3 步需要 C 編譯器；沒安裝時會顯示 `SKIPPED`，其他步驟照常執行。

| 環境 | 安裝方式 |
| --- | --- |
| GitHub Codespaces、Ubuntu、WSL | `sudo apt-get update && sudo apt-get install -y iverilog build-essential` |
| macOS | `xcode-select --install`，再執行 `brew install icarus-verilog` |

## t 該選多少

| | t = 10 | t = 13 | **t = 14** | t = 16 | t = 18 |
| --- | --- | --- | --- | --- | --- |
| 65～69 °C 成功率 | 91.15% | 98.65% | **99.45%** | 99.90% | 100% |
| 2,000 組中的失敗數 | 177 | 27 | **11** | 2 | 0 |
| Helper bits | 76 | 100 | **108** | 124 | 124 |
| 剩餘秘密上限（bit） | 52 | 28 | **20** | 4 | 4 |
| 解碼器 LUT | 1,672 | 2,020 | **2,183** | 2,447 | 2,702 |

選 t = 14，因為它是測過的 t 裡面，高溫成功率超過 99% 的最小值。再加大到 16，2,000 組只再少 9 組失敗，秘密上限卻從 20 bit 降到 4 bit。

99% 是自訂的門檻。t = 14 是板子上實際修正的結果；其他 t 的成功率由同一批上板 response 計算。

## 硬體和軟體的時間

硬體時間由 cycles 和 100 MHz 時脈算出。軟體時間在 GitHub Codespaces（AMD EPYC 7763）單一執行緒上量測，換一台電腦數字會不同。

| 解碼方式 | 每組時間 | 和硬體比較 |
| --- | --- | --- |
| 硬體，FPGA 100 MHz | 4.00 µs | 基準 |
| 軟體，一般寫法 | 9.27 µs | 慢 2.3 倍 |
| 軟體，最佳化寫法 | 1.02 µs | 快 3.9 倍 |

最佳化的軟體比較快，因為 CPU 時脈高很多。硬體的優勢是每個 cycle 做的事較多，而且不管錯幾個 bit，時間都固定是 400 cycles。

解碼只佔一次重建的 8.9%（400 / 4,496 cycles）。依 Amdahl's Law，就算解碼時間變成 0，整體也只會快 1.098 倍，所以設計上選擇省面積，而不是再加速。

## 和 Chapter 7 的五個原則對照

| 原則 | 這個設計 |
| --- | --- |
| 1. 專用記憶體 | 部分符合：整個系統用 Block RAM（在同學的主電路），沒有 cache；解碼器本身只用暫存器 |
| 2. 省下的資源用在運算 | 不取指令、不做分支預測，面積用在 GF(2⁸) 乘法器 |
| 3. 簡單的平行化 | 15 個乘法器同時運作，syndrome 每 cycle 處理 2 bit |
| 4. 縮小資料寬度 | 運算都是 8 bit |
| 5. 專用語言 | 沒有支援，只能在合成前用參數 `T` 改變修正能力 |

它不能執行程式，所以是遵循 DSA 原則的固定功能加速器，不是可程式化的 DSA 處理器。

## 和課程的關係

| 設計時的問題 | 課程觀念 | 這個設計的答案 |
| --- | --- | --- |
| t 該選多少？ | 在成本、功耗、可用性的限制下設計（Lecture 1） | t = 14，可靠度和成本的平衡 |
| 為什麼能修正錯誤？ | 用多餘的 bit 提升可靠度，ECC（Lecture 1） | 多存 108 bit 的 helper |
| 解碼要再加速嗎？ | Amdahl's Law（Lecture 1） | 不用，整體最多只快 1.098 倍，所以選擇省面積 |
| 時脈能跑多快？ | 最長路徑決定時脈（Lecture 4-2） | 100 MHz 下還有 0.468 ns 餘裕 |
| 專用硬體怎麼設計？ | 五個 DSA 原則（Chapter 7） | 三個符合，一個部分符合，一個不符合 |

## 檔案

| 路徑 | 內容 |
| --- | --- |
| `run_demo.py` | 一次執行所有檢查 |
| `compare_t.py` | 比較不同 t 的成功率和成本 |
| `rtl/` | 加速器電路：`bch_encoder.v`、`bch_decoder.v`、GF(2⁸) 運算、參數表 |
| `sim/tb_bch.v` | 模擬用的 testbench |
| `model/` | Python 參考模型、測試向量產生器 |
| `software/bch_sw.c` | C 版本的解碼器，兩種寫法 |
| `board_data/` | 2026-12-21 在板子上量到的 UART 紀錄，四種溫度 |
| `hardware_reports/` | 各個 t 的 Vivado 2024.1 實作結果 |

- 上板測試用的 PUF 電路和主電路有使用到lab同學(Jason Yeh)的設計，沒有放在這裡。`board_data/` 是在他的設計上量到的資料，`hardware_reports/` 的面積和功耗也包含他的電路。

## 參考資料

**論文與書籍**

1. P. H. Nguyen, D. P. Sahoo, C. Jin, K. Mahmood, U. Rührmair, M. van Dijk, "The Interpose PUF: Secure PUF Design against State-of-the-art Machine Learning Attacks", IACR TCHES 2019(4), pp. 243–290. https://doi.org/10.13154/tches.v2019.i4.243-290 （PUF 架構的出處）
   - 論文 PDF（作者公開版）：https://eprint.iacr.org/2018/350.pdf
   - 作者的 GitHub：https://github.com/scluconn/DA_PUF_Library
   - 作者 GitHub 上的教學 PDF：https://github.com/scluconn/DA_PUF_Library/blob/master/IPUF_tutorial.pdf
2. R. C. Bose, D. K. Ray-Chaudhuri, "On a class of error correcting binary group codes", Information and Control 3(1), pp. 68–79, 1960. https://doi.org/10.1016/s0019-9958(60)90287-4 （BCH 碼）
   - 出版社公開頁面，可按 View PDF：https://www.sciencedirect.com/science/article/pii/S0019995860902874
3. E. R. Berlekamp, *Algebraic Coding Theory*, McGraw-Hill, 1968.（解碼第二步：Berlekamp–Massey）
4. J. L. Massey, "Shift-register synthesis and BCH decoding", IEEE Trans. Information Theory 15(1), pp. 122–127, 1969. https://doi.org/10.1109/TIT.1969.1054260 （解碼第二步：Berlekamp–Massey）
   - PDF（Stanford 課程網站）：https://crypto.stanford.edu/~mironov/cs359/massey.pdf
5. R. T. Chien, "Cyclic decoding procedures for Bose-Chaudhuri-Hocquenghem codes", IEEE Trans. Information Theory 10(4), pp. 357–363, 1964. https://doi.org/10.1109/TIT.1964.1053699 （解碼第三步：Chien search）

**參考專案與工具**

- Icarus Verilog：電路模擬。https://github.com/steveicarus/iverilog
- AMD Vivado 2024.1：合成、實作和燒錄。
- lab同學(Jason Yeh)iPUF+SECDED之FPGA專案：上板測試以這個專案為基礎，SECDED換成BCH。

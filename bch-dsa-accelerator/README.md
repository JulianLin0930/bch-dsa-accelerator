# BCH 錯誤更正硬體加速器：用 DSA 的角度分析

計算機結構 Bonus Demo，對應 Chapter 7: Domain-Specific Architectures。

這個專案是一個只做一件事的硬體：修正 PUF（晶片指紋）讀取時的錯誤 bit。它使用 BCH 碼，每 128 bit 最多修正 14 個錯誤，已在 Nexys A7-50T FPGA 上以 100 MHz 測試。專案比較同一件工作用硬體和軟體各要多久，並用 Chapter 7 的設計原則分析結果。

## 一鍵執行

```bash
python3 run_demo.py
```

約 30 秒，會依序執行：

1. **參考模型**：重算板子上量到的 8,000 組 response，確認和板子的結果相同
2. **RTL 模擬**：模擬加速器電路，確認答案和每次 400 cycles
3. **軟體版本**：在這台電腦的 CPU 上做同樣的工作並計時
4. **架構分析**：軟硬體比較、Amdahl's Law、不同 t 的硬體成本

最後三項都顯示 `PASS` 就是成功。加上 `--cpu-ghz 4.5`（換成你的 CPU 時脈）可以估算 CPU cycles。

## 安裝

需要 Python 3.8 以上，不需要額外套件，也不需要 FPGA 板子。第 2 步需要 Icarus Verilog，第 3 步需要 C 編譯器；沒安裝時會顯示 `SKIPPED`，其他步驟照常執行。

| 環境 | 安裝方式 |
| --- | --- |
| GitHub Codespaces、Ubuntu、WSL | `sudo apt-get update && sudo apt-get install -y iverilog gcc` |
| macOS | `xcode-select --install`，再執行 `brew install icarus-verilog` |

## 結果

硬體時間由 cycles 和 100 MHz 時脈算出。軟體時間在 Intel Xeon 2.3 GHz 單一執行緒上量測，換一台電腦數字會不同。

| 解碼方式 | 每組時間 | 和硬體比較 |
| --- | --- | --- |
| 硬體，FPGA 100 MHz | 4.00 µs | 基準 |
| 軟體，一般寫法 | 7.52 µs | 慢 1.9 倍 |
| 軟體，最佳化寫法 | 0.78 µs | 快 5.1 倍 |

最佳化的軟體比較快，因為 CPU 時脈高很多。硬體的優勢是每個 cycle 做的事較多，而且不管錯幾個 bit，時間都固定是 400 cycles。

解碼只佔一次重建的 8.9%（400 / 4,496 cycles）。依 Amdahl's Law，就算解碼時間變成 0，整體也只會快 1.098 倍，所以設計上選擇省面積，而不是再加速。

## 和 Chapter 7 的五個原則對照

| 原則 | 這個設計 |
| --- | --- |
| 1. 專用記憶體 | 板子上的完整系統把 helper、參考值、紀錄分開放在 Block RAM，沒有 cache（這部分在 Jason 的主電路） |
| 2. 省下的資源用在運算 | 不取指令、不做分支預測，面積用在 GF(2⁸) 乘法器 |
| 3. 簡單的平行化 | 15 個乘法器同時運作，syndrome 每 cycle 處理 2 bit |
| 4. 縮小資料寬度 | 運算都是 8 bit |
| 5. 專用語言 | 沒有支援，只能在合成前用參數 `T` 改變修正能力 |

它不能執行程式，所以是遵循 DSA 原則的固定功能加速器，不是可程式化的 DSA 處理器。

## 和其他課程章節的關係

| 課程內容 | 在這個設計裡 |
| --- | --- |
| 執行時間 = cycles × 週期（Lecture 0） | 重建一次 4,496 cycles × 10 ns = 45 µs |
| 移位再相加的乘法器（Lecture 4-1） | GF(2⁸) 乘法做法相同，但加法換成 XOR，沒有進位 |
| Control unit（Lecture 4-2） | 由 6 狀態的狀態機產生控制訊號，不是由指令決定 |
| 最長路徑決定時脈（Lecture 4-2） | 100 MHz 下還有 0.468 ns 餘裕 |
| Structural hazard（Lecture 4-2） | Berlekamp–Massey 的三個步驟共用乘法器，排在不同 cycle |
| Amdahl's Law（Homework 2） | 解碼只佔 8.9%，所以選擇省面積 |

## 檔案

| 路徑 | 內容 |
| --- | --- |
| `rtl/` | 加速器電路：`bch_encoder.v`、`bch_decoder.v`、GF(2⁸) 運算、參數表 |
| `sim/tb_bch.v` | 模擬用的 testbench |
| `model/` | Python 參考模型、測試向量產生器 |
| `software/bch_sw.c` | C 版本的解碼器，兩種寫法 |
| `board_data/` | 2026-12-21 在板子上量到的 UART 紀錄，四種溫度 |
| `hardware_reports/` | 各個 t 的 Vivado 2024.1 實作結果 |

## 來源

- 上板測試用的 PUF 電路和主電路是 Jason 的 (8,8)-iPUF 專案，**沒有放在這裡**。`board_data/` 是在他的設計上量到的資料，`hardware_reports/` 的面積和功耗也包含他的電路。
- BCH 加速器原本是密碼學課程的作業。軟硬體效能比較和架構分析是為這次報告新增的。
- R. Maes, A. Van Herrewege, I. Verbauwhede, "PUFKY: A Fully Functional PUF-Based Cryptographic Key Generator", CHES 2012. [連結](https://link.springer.com/content/pdf/10.1007/978-3-642-33027-8_18.pdf)
- J. L. Hennessy, D. A. Patterson, C. Kozyrakis, *Computer Architecture: A Quantitative Approach*, 7th ed., Chapter 7.

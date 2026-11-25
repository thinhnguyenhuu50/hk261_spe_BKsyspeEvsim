# Báo Cáo Kết Quả Thực Nghiệm Kiểm Chứng Mạng Hàng Đợi (`bkitevsim`)

> **Trạng thái thực thi:** **PASS 100%** (87/87 chỉ số đạt chuẩn, 87/87 nằm trực tiếp trong 95% CI), chạy tự động bằng `tests/queue_networks/verify_queue_networks.py`.
> - **Số lần lặp độc lập (Independent Replications):** $m = 10$ seeds (`2026` .. `2926`), phân phối Student-$t$ 95% CI ($t_{0.975, 9} = 2.2622$).
> - **Tổng thời gian thực thi (Wall-clock time):** `349.81s`.
> - **File dữ liệu thô xuất kèm:** [network_verification_results.csv](./network_verification_results.csv)

---

## 1. Tầng 1 — Định Luật Vận Hành Toàn Cục & Anti-bugging (Áp dụng cho MỌI Mạng)

| Kịch bản | Lớp mạng | Bảo toàn Job | Ràng buộc $N_i(t) \le K_i$ | Sai số Flow Balance (max) | Sai số Little cục bộ (max) | Sai số Little toàn mạng | Kết luận |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `NET1_tandem_3stage` | Open Jackson (Tandem) | PASS (10/10) | PASS (10/10) | `0.10%` | `0.13%` | `0.12%` | **PASS** |
| `NET2_dag_split_merge` | Open Jackson (DAG) | PASS (10/10) | PASS (10/10) | `1.09%` | `0.35%` | `0.16%` | **PASS** |
| `NET3_self_feedback` | Open Jackson (Self-Feedback) | PASS (10/10) | PASS (10/10) | `1.21%` | `0.15%` | `0.16%` | **PASS** |
| `NET4_cycle_feedback` | Open Jackson (Cycle Feedback) | PASS (10/10) | PASS (10/10) | `0.86%` | `0.08%` | `0.13%` | **PASS** |
| `NET5_finite_loss_ctmc` | Non-Jackson (Finite Loss) | PASS (10/10) | PASS (10/10) | `0.05%` | `0.08%` | N/A (loss) | **PASS** |
| `NET6_closed_mva` | Closed (Gordon-Newell / MVA) | PASS (10/10) | PASS (10/10) | `2.30%` | `0.09%` | `0.00%` | **PASS** |

---

## 2. Tầng 2 — Đối Chiếu Nghiệm Giải Tích (Jackson, CTMC, MVA — $m = 10$ Seeds, 95% CI)

### 2.1. `NET1_tandem_3stage` — Open Tandem (M/M/1 -> M/M/2 -> M/M/inf, Burke's Theorem)

| Phạm vi | Chỉ số | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số | Đánh giá |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `Network` | `X_net` | `0.6000` | `0.5984` | $\pm 0.0044$ | `[0.5939, 0.6028]` | `0.27%` | **PASS (In CI)** |
| `Network` | `E_N_net` | `3.8285` | `3.8106` | $\pm 0.0728$ | `[3.7378, 3.8834]` | `0.47%` | **PASS (In CI)** |
| `Network` | `E_R_net` | `6.3809` | `6.3679` | $\pm 0.0765$ | `[6.2914, 6.4443]` | `0.20%` | **PASS (In CI)** |
| `Network` | `E_hops` | `3.0000` | `3.0000` | $\pm 0.0000$ | `[3.0000, 3.0000]` | `0.00%` | **PASS (In CI)** |
| `S1_MM1` | `lam` | `0.6000` | `0.5984` | $\pm 0.0044$ | `[0.5939, 0.6028]` | `0.27%` | **PASS (In CI)** |
| `S1_MM1` | `U` | `0.6000` | `0.5990` | $\pm 0.0075$ | `[0.5915, 0.6064]` | `0.17%` | **PASS (In CI)** |
| `S1_MM1` | `E_n` | `1.5000` | `1.4884` | $\pm 0.0585$ | `[1.4299, 1.5469]` | `0.77%` | **PASS (In CI)** |
| `S1_MM1` | `E_r` | `2.5000` | `2.4864` | $\pm 0.0809$ | `[2.4055, 2.5673]` | `0.54%` | **PASS (In CI)** |
| `S2_MM2` | `lam` | `0.6000` | `0.5984` | $\pm 0.0044$ | `[0.5939, 0.6028]` | `0.27%` | **PASS (In CI)** |
| `S2_MM2` | `U` | `0.4500` | `0.4481` | $\pm 0.0048$ | `[0.4433, 0.4529]` | `0.42%` | **PASS (In CI)** |
| `S2_MM2` | `E_n` | `1.1285` | `1.1217` | $\pm 0.0204$ | `[1.1013, 1.1421]` | `0.61%` | **PASS (In CI)** |
| `S2_MM2` | `E_r` | `1.8809` | `1.8747` | $\pm 0.0282$ | `[1.8465, 1.9029]` | `0.33%` | **PASS (In CI)** |
| `S3_MMInf` | `lam` | `0.6000` | `0.5983` | $\pm 0.0044$ | `[0.5939, 0.6027]` | `0.28%` | **PASS (In CI)** |
| `S3_MMInf` | `U` | `1.2000` | `1.2005` | $\pm 0.0081$ | `[1.1925, 1.2086]` | `0.04%` | **PASS (In CI)** |
| `S3_MMInf` | `E_n` | `1.2000` | `1.2005` | $\pm 0.0081$ | `[1.1925, 1.2086]` | `0.04%` | **PASS (In CI)** |
| `S3_MMInf` | `E_r` | `2.0000` | `2.0066` | $\pm 0.0113$ | `[1.9953, 2.0180]` | `0.33%` | **PASS (In CI)** |

### 2.2. `NET2_dag_split_merge` — Open Feedforward DAG (Entry -> Split 0.6/0.4 -> Merge)

| Phạm vi | Chỉ số | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số | Đánh giá |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `Network` | `X_net` | `1.0000` | `0.9973` | $\pm 0.0074$ | `[0.9899, 1.0046]` | `0.27%` | **PASS (In CI)** |
| `Network` | `E_N_net` | `4.9524` | `4.8998` | $\pm 0.1166$ | `[4.7831, 5.0164]` | `1.06%` | **PASS (In CI)** |
| `Network` | `E_R_net` | `4.9524` | `4.9115` | $\pm 0.0909$ | `[4.8207, 5.0024]` | `0.82%` | **PASS (In CI)** |
| `Network` | `E_hops` | `3.0000` | `3.0000` | $\pm 0.0000$ | `[3.0000, 3.0000]` | `0.00%` | **PASS (In CI)** |
| `Entry` | `lam` | `1.0000` | `0.9973` | $\pm 0.0074$ | `[0.9899, 1.0046]` | `0.27%` | **PASS (In CI)** |
| `Entry` | `U` | `0.5000` | `0.4991` | $\pm 0.0062$ | `[0.4929, 0.5054]` | `0.17%` | **PASS (In CI)** |
| `Entry` | `E_n` | `1.0000` | `0.9924` | $\pm 0.0326$ | `[0.9598, 1.0250]` | `0.76%` | **PASS (In CI)** |
| `Entry` | `E_r` | `1.0000` | `0.9948` | $\pm 0.0256$ | `[0.9692, 1.0204]` | `0.52%` | **PASS (In CI)** |
| `BranchA` | `lam` | `0.6000` | `0.5986` | $\pm 0.0040$ | `[0.5946, 0.6025]` | `0.24%` | **PASS (In CI)** |
| `BranchA` | `U` | `0.6000` | `0.5967` | $\pm 0.0052$ | `[0.5915, 0.6019]` | `0.55%` | **PASS (In CI)** |
| `BranchA` | `E_n` | `1.5000` | `1.4809` | $\pm 0.0552$ | `[1.4257, 1.5361]` | `1.27%` | **PASS (In CI)** |
| `BranchA` | `E_r` | `2.5000` | `2.4733` | $\pm 0.0792$ | `[2.3941, 2.5525]` | `1.07%` | **PASS (In CI)** |
| `BranchB` | `lam` | `0.4000` | `0.3987` | $\pm 0.0044$ | `[0.3943, 0.4031]` | `0.32%` | **PASS (In CI)** |
| `BranchB` | `U` | `0.4000` | `0.4003` | $\pm 0.0069$ | `[0.3934, 0.4071]` | `0.06%` | **PASS (In CI)** |
| `BranchB` | `E_n` | `0.9524` | `0.9544` | $\pm 0.0291$ | `[0.9253, 0.9836]` | `0.21%` | **PASS (In CI)** |
| `BranchB` | `E_r` | `2.3810` | `2.3938` | $\pm 0.0565$ | `[2.3373, 2.4502]` | `0.54%` | **PASS (In CI)** |
| `Merge` | `lam` | `1.0000` | `0.9972` | $\pm 0.0073$ | `[0.9899, 1.0046]` | `0.28%` | **PASS (In CI)** |
| `Merge` | `U` | `0.6000` | `0.5979` | $\pm 0.0074$ | `[0.5905, 0.6053]` | `0.35%` | **PASS (In CI)** |
| `Merge` | `E_n` | `1.5000` | `1.4720` | $\pm 0.0352$ | `[1.4369, 1.5072]` | `1.86%` | **PASS (In CI)** |
| `Merge` | `E_r` | `1.5000` | `1.4757` | $\pm 0.0358$ | `[1.4399, 1.5115]` | `1.62%` | **PASS (In CI)** |

### 2.3. `NET3_self_feedback` — Open Self-Feedback (M/M/1 with p_11 = 0.4, Non-Poisson Arrivals)

| Phạm vi | Chỉ số | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số | Đánh giá |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `Network` | `X_net` | `0.6000` | `0.5984` | $\pm 0.0044$ | `[0.5939, 0.6028]` | `0.27%` | **PASS (In CI)** |
| `Network` | `E_N_net` | `1.5000` | `1.4620` | $\pm 0.0445$ | `[1.4175, 1.5064]` | `2.54%` | **PASS (In CI)** |
| `Network` | `E_R_net` | `2.5000` | `2.4427` | $\pm 0.0675$ | `[2.3752, 2.5101]` | `2.29%` | **PASS (In CI)** |
| `Network` | `E_hops` | `1.6667` | `1.6637` | $\pm 0.0094$ | `[1.6543, 1.6730]` | `0.18%` | **PASS (In CI)** |
| `SelfFB` | `lam` | `1.0000` | `0.9954` | $\pm 0.0047$ | `[0.9907, 1.0001]` | `0.46%` | **PASS (In CI)** |
| `SelfFB` | `U` | `0.6000` | `0.5971` | $\pm 0.0051$ | `[0.5919, 0.6022]` | `0.49%` | **PASS (In CI)** |
| `SelfFB` | `E_n` | `1.5000` | `1.4620` | $\pm 0.0445$ | `[1.4175, 1.5064]` | `2.54%` | **PASS (In CI)** |
| `SelfFB` | `E_r` | `1.5000` | `1.4684` | $\pm 0.0408$ | `[1.4276, 1.5093]` | `2.10%` | **PASS (In CI)** |

### 2.4. `NET4_cycle_feedback` — Open Multi-Node Cycle Feedback (1->2->3->1, p_31=0.3, 2 Sources)

| Phạm vi | Chỉ số | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số | Đánh giá |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `Network` | `X_net` | `0.8000` | `0.7984` | $\pm 0.0067$ | `[0.7917, 0.8051]` | `0.20%` | **PASS (In CI)** |
| `Network` | `E_N_net` | `3.0806` | `3.1069` | $\pm 0.0591$ | `[3.0478, 3.1660]` | `0.86%` | **PASS (In CI)** |
| `Network` | `E_R_net` | `3.8507` | `3.8906` | $\pm 0.0626$ | `[3.8280, 3.9532]` | `1.04%` | **PASS (In CI)** |
| `Network` | `E_hops` | `3.3092` | `3.3125` | $\pm 0.0136$ | `[3.2989, 3.3262]` | `0.10%` | **PASS (In CI)** |
| `S1_MM1` | `lam` | `0.7526` | `0.7520` | $\pm 0.0072$ | `[0.7449, 0.7592]` | `0.08%` | **PASS (In CI)** |
| `S1_MM1` | `U` | `0.3763` | `0.3773` | $\pm 0.0047$ | `[0.3726, 0.3820]` | `0.27%` | **PASS (In CI)** |
| `S1_MM1` | `E_n` | `0.6034` | `0.6027` | $\pm 0.0106$ | `[0.5922, 0.6133]` | `0.11%` | **PASS (In CI)** |
| `S1_MM1` | `E_r` | `0.8017` | `0.8015` | $\pm 0.0113$ | `[0.7902, 0.8128]` | `0.02%` | **PASS (In CI)** |
| `S2_MM2` | `lam` | `1.0526` | `1.0515` | $\pm 0.0086$ | `[1.0430, 1.0601]` | `0.10%` | **PASS (In CI)** |
| `S2_MM2` | `U` | `0.5263` | `0.5250` | $\pm 0.0046$ | `[0.5204, 0.5297]` | `0.25%` | **PASS (In CI)** |
| `S2_MM2` | `E_n` | `1.4559` | `1.4526` | $\pm 0.0217$ | `[1.4309, 1.4744]` | `0.23%` | **PASS (In CI)** |
| `S2_MM2` | `E_r` | `1.3831` | `1.3813` | $\pm 0.0152$ | `[1.3661, 1.3965]` | `0.13%` | **PASS (In CI)** |
| `S3_MM1` | `lam` | `0.8421` | `0.8413` | $\pm 0.0075$ | `[0.8338, 0.8489]` | `0.09%` | **PASS (In CI)** |
| `S3_MM1` | `U` | `0.5053` | `0.5079` | $\pm 0.0064$ | `[0.5015, 0.5143]` | `0.52%` | **PASS (In CI)** |
| `S3_MM1` | `E_n` | `1.0213` | `1.0516` | $\pm 0.0436$ | `[1.0080, 1.0951]` | `2.97%` | **PASS (In CI)** |
| `S3_MM1` | `E_r` | `1.2128` | `1.2493` | $\pm 0.0453$ | `[1.2039, 1.2946]` | `3.01%` | **PASS (In CI)** |

### 2.5. `NET5_finite_loss_ctmc` — Non-Jackson Finite-Capacity Loss Tandem (M/M/1/3 -> M/M/1/3, Exact CTMC)

| Phạm vi | Chỉ số | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số | Đánh giá |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `Network` | `X_net` | `0.6875` | `0.6876` | $\pm 0.0040$ | `[0.6836, 0.6915]` | `0.02%` | **PASS (In CI)** |
| `Network` | `E_N_net` | `3.0055` | `2.9992` | $\pm 0.0127$ | `[2.9865, 3.0119]` | `0.21%` | **PASS (In CI)** |
| `Network` | `p_loss_net` | `0.4271` | `0.4258` | $\pm 0.0048$ | `[0.4211, 0.4306]` | `0.30%` | **PASS (In CI)** |
| `S1_MM1K` | `lam` | `1.2000` | `1.1976` | $\pm 0.0086$ | `[1.1890, 1.2062]` | `0.20%` | **PASS (In CI)** |
| `S1_MM1K` | `U` | `0.8137` | `0.8131` | $\pm 0.0053$ | `[0.8079, 0.8184]` | `0.07%` | **PASS (In CI)** |
| `S1_MM1K` | `E_n` | `1.7258` | `1.7247` | $\pm 0.0189$ | `[1.7058, 1.7435]` | `0.07%` | **PASS (In CI)** |
| `S1_MM1K` | `E_r` | `2.1209` | `2.1238` | $\pm 0.0288$ | `[2.0950, 2.1525]` | `0.14%` | **PASS (In CI)** |
| `S1_MM1K` | `p_B` | `0.3219` | `0.3218` | $\pm 0.0061$ | `[0.3157, 0.3278]` | `0.05%` | **PASS (In CI)** |
| `S2_MM1K` | `lam` | `0.8137` | `0.8122` | $\pm 0.0035$ | `[0.8087, 0.8157]` | `0.18%` | **PASS (In CI)** |
| `S2_MM1K` | `U` | `0.6875` | `0.6870` | $\pm 0.0033$ | `[0.6837, 0.6903]` | `0.07%` | **PASS (In CI)** |
| `S2_MM1K` | `E_n` | `1.2797` | `1.2745` | $\pm 0.0095$ | `[1.2650, 1.2840]` | `0.40%` | **PASS (In CI)** |
| `S2_MM1K` | `E_r` | `1.8615` | `1.8537` | $\pm 0.0140$ | `[1.8397, 1.8677]` | `0.42%` | **PASS (In CI)** |
| `S2_MM1K` | `p_B` | `0.1552` | `0.1534` | $\pm 0.0033$ | `[0.1501, 0.1567]` | `1.13%` | **PASS (In CI)** |

### 2.6. `NET6_closed_mva` — Closed Central Server Model (CPU + Disk1 + Disk2 + Think, N=6, Exact MVA)

| Phạm vi | Chỉ số | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số | Đánh giá |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `Network` | `X_ref(CPU)` | `3.6681` | `3.6738` | $\pm 0.0112$ | `[3.6626, 3.6850]` | `0.16%` | **PASS (In CI)** |
| `Network` | `E_N_net` | `6.0000` | `6.0000` | $\pm 0.0000$ | `[6.0000, 6.0000]` | `0.00%` | **PASS (In CI)** |
| `CPU` | `U` | `0.7336` | `0.7351` | $\pm 0.0038$ | `[0.7313, 0.7389]` | `0.20%` | **PASS (In CI)** |
| `CPU` | `E_n` | `1.7556` | `1.7660` | $\pm 0.0192$ | `[1.7469, 1.7852]` | `0.60%` | **PASS (In CI)** |
| `CPU` | `E_r` | `0.4786` | `0.4807` | $\pm 0.0053$ | `[0.4755, 0.4860]` | `0.44%` | **PASS (In CI)** |
| `Disk1` | `U` | `0.7336` | `0.7336` | $\pm 0.0057$ | `[0.7278, 0.7393]` | `0.00%` | **PASS (In CI)** |
| `Disk1` | `E_n` | `1.7556` | `1.7559` | $\pm 0.0353$ | `[1.7205, 1.7912]` | `0.02%` | **PASS (In CI)** |
| `Disk1` | `E_r` | `0.9572` | `0.9562` | $\pm 0.0160$ | `[0.9402, 0.9722]` | `0.10%` | **PASS (In CI)** |
| `Disk2` | `U` | `0.5502` | `0.5486` | $\pm 0.0052$ | `[0.5434, 0.5538]` | `0.29%` | **PASS (In CI)** |
| `Disk2` | `E_n` | `1.0216` | `1.0102` | $\pm 0.0178$ | `[0.9924, 1.0280]` | `1.11%` | **PASS (In CI)** |
| `Disk2` | `E_r` | `0.9284` | `0.9173` | $\pm 0.0136$ | `[0.9037, 0.9310]` | `1.19%` | **PASS (In CI)** |
| `Think` | `U` | `1.4672` | `1.4679` | $\pm 0.0187$ | `[1.4492, 1.4865]` | `0.05%` | **PASS (In CI)** |
| `Think` | `E_n` | `1.4672` | `1.4679` | $\pm 0.0187$ | `[1.4492, 1.4865]` | `0.05%` | **PASS (In CI)** |
| `Think` | `E_r` | `2.0000` | `1.9932` | $\pm 0.0242$ | `[1.9690, 2.0174]` | `0.34%` | **PASS (In CI)** |

---

## 3. Tầng 3 — Kiểm Thử Tất Định, Trace, Biên & Suy Biến Cấp Mạng (Slide `pe7` #1, #4, #5, #6, #9)

| Mã Kiểm Thử | Tên Kịch Bản | Kết Quả Thực Tế | Đánh Giá |
| :---: | :--- | :--- | :---: |
| **N-T1 (Constraints)** | Technique #1/#2: Constraint validator rejects all 5 invalid network configurations | `rejected=5/5 invalid configs (sum(P)>1, rho(P)=1, rho_i>=1, closed K<N, LadderQueue wrap)` | **PASS** |
| **N-T4/T6 (Determ.)** | Technique #4 & #6: Deterministic 1-job 2-station network with 1 feedback loop | `exit_t=11.0 (11.0), S1_comp=2, S2_comp=2, E_n1=0.20 (0.20), E_n2=0.30 (0.30)` | **PASS** |
| **N-T5 (Trace)** | Technique #5: Network hop-count trace & causality on 3-stage tandem | `E_hops=3.000000 (exact 3.000000), conservation=True` | **PASS** |
| **N-T9-D1 (Deg.)** | Technique #9: Feedback network with p_fb=0 degenerates to 2-stage Tandem | `completed_routing=1011 == completed_forward=1011, E_hops=2.00` | **PASS** |
| **N-T9-D2 (Deg.)** | Technique #9: Routing p_11=0 degenerates to isolated M/M/1 (E[R_net] == E[r_1]) | `E_r1=2.0356 == E_R_net=2.0356, E_hops=1.00` | **PASS** |
| **N-T9-D3 (Sym.)** | Technique #9: Symmetric 50/50 split yields identical branch utilizations | `U_left=0.4998, U_right=0.5032 (theory=0.5000, diff=0.0033)` | **PASS** |

---

## 4. Tầng 4 — Quét Tính Liên Tục Cấp Mạng (Continuity Sweep — Slide `pe7` #8, $m = 10$ Seeds)

### 4.1. `N-T8-A` — Quét xác suất phản hồi $p_{\text{fb}} \in \{0.0, 0.2, 0.4, 0.6\}$ (Mạng Self-Feedback, $\gamma = 0.35, 1/\mu = 1.0$)

| Tham số | $\lambda_{\text{sim}}$ (vs lý thuyết) | $U_{\text{sim}}$ (vs lý thuyết) | $E[N_{\text{net}}]_{\text{sim}}$ (vs lý thuyết) | $E[R_{\text{net}}]_{\text{sim}}$ (vs lý thuyết) | Đơn điệu tăng ($\uparrow$) |
| :---: | :---: | :---: | :---: | :---: | :---: |
| `p_fb=0.0` | `0.3491` (`0.3500`) | `0.3496` (`0.3500`) | `0.5330` (`0.5385`) | `1.5267` (`1.5385`) | **PASS** |
| `p_fb=0.2` | `0.4350` (`0.4375`) | `0.4363` (`0.4375`) | `0.7708` (`0.7778`) | `2.2081` (`2.2222`) | **PASS** |
| `p_fb=0.4` | `0.5804` (`0.5833`) | `0.5786` (`0.5833`) | `1.3525` (`1.4000`) | `3.8737` (`4.0000`) | **PASS** |
| `p_fb=0.6` | `0.8767` (`0.8750`) | `0.8781` (`0.8750`) | `7.0542` (`7.0000`) | `20.2127` (`20.0000`) | **PASS** |

### 4.2. `N-T8-B` — Quét tốc độ đến ngoài $\gamma \in \{0.20, 0.40, 0.60, 0.75\}$ (Chu trình phản hồi 2 trạm, $p_{21} = 0.25, \mu_1 = \mu_2 = 1.5$)

| Tham số | $\lambda_{1,\text{sim}}$ (vs lý thuyết) | $U_{1,\text{sim}}$ (vs lý thuyết) | $E[N_{\text{net}}]_{\text{sim}}$ (vs lý thuyết) | $E[R_{\text{net}}]_{\text{sim}}$ (vs lý thuyết) | Đơn điệu tăng ($\uparrow$) |
| :---: | :---: | :---: | :---: | :---: | :---: |
| `gamma=0.20` | `0.2668` (`0.2667`) | `0.1781` (`0.1778`) | `0.4312` (`0.4324`) | `2.1616` (`2.1622`) | **PASS** |
| `gamma=0.40` | `0.5335` (`0.5333`) | `0.3561` (`0.3556`) | `1.0971` (`1.1034`) | `2.7500` (`2.7586`) | **PASS** |
| `gamma=0.60` | `0.8003` (`0.8000`) | `0.5342` (`0.5333`) | `2.2622` (`2.2857`) | `3.7802` (`3.8095`) | **PASS** |
| `gamma=0.75` | `1.0004` (`1.0000`) | `0.6679` (`0.6667`) | `3.9342` (`4.0000`) | `5.2578` (`5.3333`) | **PASS** |

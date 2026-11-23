# Báo Cáo Kết Quả Thực Nghiệm Kiểm Chứng 6 Mô Hình Hàng Đợi Đơn (`bkitevsim`)

> **Trạng thái thực thi:** Toàn bộ **11 Kỹ thuật Verification (Slide `pe7` Trang 6)** và **Analytical Validation (`Analysis = Simulation` — Slide `pe7` Trang 17)** đạt **PASS 100%**, được chạy tự động bằng script `tests/queue_models/verify_all_queues.py` trên nhánh `model_queue`.
> - **Số lần lặp độc lập (Independent Replications):** $m = 10$ seeds (`2026` .. `2926`), mỗi seed tương ứng $\approx 8{,}000$ lượt khách đến ($10\%$ Warm-up, $90\%$ Measurement Window, cộng giai đoạn xả đuôi $T_{\text{drain}} = 100 / \mu$).
> - **Phân phối khoảng tin cậy:** Student-$t$ hai phía ở mức ý nghĩa $\alpha = 0.05$ ($t_{0.975, 9} = 2.2622$).
> - **Tổng thời gian thực thi (Wall-clock time):** `828.31s`.
> - **File dữ liệu thô xuất kèm:** [verification_results.csv](./verification_results.csv)

---

## 0. Quy Luật Thiết Kế Bộ Tham Số Kiểm Chứng (Factors, Levels & Phân Hoạch 3 Miền Theo Slide `pe7` & `pe9`)

Theo nguyên lý Thiết kế thực nghiệm trong **Slide `pe9-experimental-design-introduction.pdf` (Trang 3 & 7–11 — *"Obtain the maximum information with the minimum number of experiments"*)**, thay vì chạy vét cạn Full Factorial $n^k = 4^4 = 256$ tổ hợp dư thừa cho 4 tham số Kendall $(\lambda, 1/\mu, c, K)$, bộ kiểm chứng được tổ chức thành **3 tầng trực giao** (tổng cộng $18 + 16 = 34$ cấu hình thống kê $\times 10$ seeds $= 340$ lượt chạy, cộng $10$ bài test biên/suy biến):

1. **Tầng 1 — Ma trận 18 Kịch bản Phân hoạch 3 Miền Toán học ($6 \text{ mô hình} \times 3^1 \text{ miền tải R1, R2, R3}$ — Mục 1 & Mục 2):**
   - **Quy tắc Biến kiểm soát (*Controlled Variable*) bên trong từng mô hình:** Giữ **cố định 100%** cấu hình phần cứng của trạm $(c, K, 1/\mu)$ qua cả 3 kịch bản `R1 -> R2 -> R3` và chỉ tăng duy nhất tốc độ đến $\lambda$. Nhờ đó, mọi chỉ số đầu ra ($U, p_B, E[n], E[n_q], E[r], E[w]$) biến thiên **đơn điệu tuyệt đối** từ `R1` lên `R3`.
   - **3 Miền chế độ tải (`R1, R2, R3`) theo bản chất toán học của từng nhóm hàng đợi:**
     - *Nhóm bộ đệm vô hạn có chờ ($M/M/1, M/M/c$):* **R1 Tải nhẹ tuyến tính** ($U = 0.30$) $\to$ **R2 Tải vừa / Điểm uốn Knee** ($U \in [0.50, 0.67]$) $\to$ **R3 Tải nặng phi tuyến mạnh** ($U \in [0.75, 0.80]$).
     - *Nhóm bộ đệm hữu hạn / mất mát ($M/M/1/K, M/M/c/K, M/M/n/n$):* **R1 Dưới ngưỡng bão hòa** ($\rho = \frac{\lambda}{c\mu} \in [0.65, 0.80] < 1$) $\to$ **R2 Điểm kỳ dị bão hòa $0/0$ L'Hôpital** ($\rho = 1.00$, tức $\lambda = c\mu$) $\to$ **R3 Quá tải** ($\rho = 1.50 > 1$, tức $\lambda > c\mu$).
     - *Nhóm vô hạn kênh ($M/M/\infty$):* Quét lưu lượng $a = \lambda/\mu = E[n_s]$ qua **R1 Thấp** ($a = 0.50 < 1$) $\to$ **R2 Trung bình** ($a = 3.00$) $\to$ **R3 Cao** ($a = 5.00$).
   - **Quy tắc Phân bổ số kênh giữa 6 mô hình:** Số kênh cố định của 6 mô hình được chia đều qua **5 mức kênh**: $c = 1$ (`MM1`, `MM1K`), $c = 2$ (`MMcK`), $c = 3$ (`MMc`), $c = 4$ (`MMnn`), và $c = \infty$ (`MMInf`).
2. **Tầng 2 — 10 Bài Kiểm thử Chức năng, Tất định, Biên & Suy biến (Slide `pe7` Trang 6–13 — Mục 3):**
   - Kiểm chứng các điểm biên đặc biệt: $\lambda = 0$ (`T9-D1`), đúng $1$ gói tin (`T6`), thời gian phục vụ hằng số $S = 2.0\text{s}$ (`T4`), thứ tự FIFO (`T5`), chặn lỗi $K < c$ (`T1`), suy biến $c = 1$ và $K = c$ (`T9-D2`), xác suất lỗi `error_prob = 1.0` (`T9-D3`), hủy job `JOB_CANCEL` (`T9-D4`), định tuyến nối tiếp (`T1-B`), và phân vị thứ 95 (`T10-P`).
3. **Tầng 3 — 4 Chiến dịch Quét Tính Liên Tục (*One-Factor-at-a-Time Continuity Sweep*, Slide `pe7` Trang 14 & Slide `pe9` Trang 8 — Mục 4):**
   - Quét độc lập từng tham số trong **4 tham số Kendall $(\lambda, 1/\mu, c, K)$**, mỗi tham số đi qua **4 mức (Levels)** trong khi giữ cố định 3 tham số còn lại (`T8-A` quét $\lambda$, `T8-B` quét $1/\mu$, `T8-C` quét $c$, `T8-D` quét $K$).

---

## 1. Kết Quả Kỹ Thuật #2 (*Anti-bugging* — Slide 9) & Kỹ Thuật #10 (*Consistency Tests* — Slide 6 & `pe4` Slide 39–40)

| Kịch bản | Mô hình | Tham số ($\lambda, \mu, c, K$) | Bảo toàn Job ($N_{\text{arr}} = N_{\text{rej}} + N_{\text{comp}} + N_{\text{end}}$) | Ràng buộc $N(t) \le K$ | Sai lệch phân rã $\max \|E[n] - E[n_q] - E[n_s]\|$ | Sai số Little $E[n]$ ($\frac{\|E[n] - \lambda_{\text{eff}}E[r]\|}{E[n]}$) | Sai số Little $E[n_q]$ | Kết luận |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `MM1_R1_light` | **M/M/1** | $\lambda=0.3, \mu=1.0, c=1, K=∞$ | PASS (10/10) | PASS (10/10) | `5.55e-17` | `0.02%` | `0.02%` | **PASS** |
| `MM1_R2_knee` | **M/M/1** | $\lambda=0.5, \mu=1.0, c=1, K=∞$ | PASS (10/10) | PASS (10/10) | `2.22e-16` | `0.02%` | `0.01%` | **PASS** |
| `MM1_R3_heavy` | **M/M/1** | $\lambda=0.75, \mu=1.0, c=1, K=∞$ | PASS (10/10) | PASS (10/10) | `1.22e-14` | `0.05%` | `0.05%` | **PASS** |
| `MM1K_R1_sub` | **M/M/1/K** | $\lambda=0.8, \mu=1.0, c=1, K=5$ | PASS (10/10) | PASS (10/10) | `6.44e-15` | `0.05%` | `0.05%` | **PASS** |
| `MM1K_R2_crit` | **M/M/1/K** | $\lambda=1.0, \mu=1.0, c=1, K=5$ | PASS (10/10) | PASS (10/10) | `9.21e-15` | `0.07%` | `0.07%` | **PASS** |
| `MM1K_R3_over` | **M/M/1/K** | $\lambda=1.5, \mu=1.0, c=1, K=5$ | PASS (10/10) | PASS (10/10) | `1.60e-14` | `0.06%` | `0.06%` | **PASS** |
| `MMInf_R1_low` | **M/M/inf** | $\lambda=0.5, \mu=1.0, c=∞, K=∞$ | PASS (10/10) | PASS (10/10) | `0.00e+00` | `0.02%` | `0.00e+00` (abs) | **PASS** |
| `MMInf_R2_medium` | **M/M/inf** | $\lambda=3.0, \mu=1.0, c=∞, K=∞$ | PASS (10/10) | PASS (10/10) | `0.00e+00` | `0.03%` | `0.00e+00` (abs) | **PASS** |
| `MMInf_R3_high` | **M/M/inf** | $\lambda=5.0, \mu=1.0, c=∞, K=∞$ | PASS (10/10) | PASS (10/10) | `0.00e+00` | `0.04%` | `0.00e+00` (abs) | **PASS** |
| `MMnn_R1_sub` | **M/M/n/n** | $\lambda=2.6, \mu=1.0, c=4, K=4$ | PASS (10/10) | PASS (10/10) | `0.00e+00` | `0.04%` | `0.00e+00` (abs) | **PASS** |
| `MMnn_R2_crit` | **M/M/n/n** | $\lambda=4.0, \mu=1.0, c=4, K=4$ | PASS (10/10) | PASS (10/10) | `0.00e+00` | `0.05%` | `0.00e+00` (abs) | **PASS** |
| `MMnn_R3_over` | **M/M/n/n** | $\lambda=6.0, \mu=1.0, c=4, K=4$ | PASS (10/10) | PASS (10/10) | `0.00e+00` | `0.09%` | `0.00e+00` (abs) | **PASS** |
| `MMc_R1_light` | **M/M/c** | $\lambda=0.9, \mu=1.0, c=3, K=∞$ | PASS (10/10) | PASS (10/10) | `2.22e-16` | `0.03%` | `0.02%` | **PASS** |
| `MMc_R2_knee` | **M/M/c** | $\lambda=2.0, \mu=1.0, c=3, K=∞$ | PASS (10/10) | PASS (10/10) | `9.99e-15` | `0.04%` | `0.05%` | **PASS** |
| `MMc_R3_heavy` | **M/M/c** | $\lambda=2.4, \mu=1.0, c=3, K=∞$ | PASS (10/10) | PASS (10/10) | `4.84e-14` | `0.03%` | `0.02%` | **PASS** |
| `MMcK_R1_sub` | **M/M/c/K** | $\lambda=1.6, \mu=1.0, c=2, K=5$ | PASS (10/10) | PASS (10/10) | `1.22e-14` | `0.06%` | `0.06%` | **PASS** |
| `MMcK_R2_crit` | **M/M/c/K** | $\lambda=2.0, \mu=1.0, c=2, K=5$ | PASS (10/10) | PASS (10/10) | `7.55e-15` | `0.05%` | `0.04%` | **PASS** |
| `MMcK_R3_over` | **M/M/c/K** | $\lambda=3.0, \mu=1.0, c=2, K=5$ | PASS (10/10) | PASS (10/10) | `1.98e-14` | `0.06%` | `0.06%` | **PASS** |

---

## 2. Kết Quả Kỹ Thuật #11 (*Seed Independence* — Slide 6) & *Analytical Validation* (`Analysis = Simulation` — Slide 17 & 38, $m = 10$ Replications, 95% Student-$t$ CI)

### 2.1. M/M/1 [R1: Light Load, c=1, 1/mu=1.0s, rho=0.30]
- **Tham số:** $\lambda = 0.3$, $\mu = 1.00$, $c = 1$, $K = ∞$, $\lambda_{\text{eff, theory}} = 0.3000$

| Chỉ số (Metric) | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số (Rel% / Abs) | Nằm trong 95% CI / Đạt chuẩn |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `U` ($U$ — Utilization; với $M/M/\infty$ là $E[n_s]$) | `0.3000` | `0.2986` | $\pm 0.0033$ | `[0.2952, 0.3019]` | `0.48%` | **PASS (In CI)** |
| `p_B` ($p_B$ — Blocking Probability) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |
| `E_n` ($E[n]$ — Mean Number in Station) | `0.4286` | `0.4259` | $\pm 0.0086$ | `[0.4173, 0.4345]` | `0.63%` | **PASS (In CI)** |
| `E_nq` ($E[n_q]$ — Mean Number in Queue) | `0.1286` | `0.1273` | $\pm 0.0056$ | `[0.1217, 0.1329]` | `0.96%` | **PASS (In CI)** |
| `E_r` ($E[r]$ — Mean Response Time) | `1.4286` | `1.4231` | $\pm 0.0223$ | `[1.4008, 1.4454]` | `0.38%` | **PASS (In CI)** |
| `E_w` ($E[w]$ — Mean Waiting Time) | `0.4286` | `0.4254` | $\pm 0.0166$ | `[0.4088, 0.4420]` | `0.73%` | **PASS (In CI)** |

### 2.2. M/M/1 [R2: Moderate Knee Load, c=1, 1/mu=1.0s, rho=0.50]
- **Tham số:** $\lambda = 0.5$, $\mu = 1.00$, $c = 1$, $K = ∞$, $\lambda_{\text{eff, theory}} = 0.5000$

| Chỉ số (Metric) | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số (Rel% / Abs) | Nằm trong 95% CI / Đạt chuẩn |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `U` ($U$ — Utilization; với $M/M/\infty$ là $E[n_s]$) | `0.5000` | `0.4976` | $\pm 0.0056$ | `[0.4921, 0.5032]` | `0.48%` | **PASS (In CI)** |
| `p_B` ($p_B$ — Blocking Probability) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |
| `E_n` ($E[n]$ — Mean Number in Station) | `1.0000` | `0.9984` | $\pm 0.0288$ | `[0.9696, 1.0272]` | `0.16%` | **PASS (In CI)** |
| `E_nq` ($E[n_q]$ — Mean Number in Queue) | `0.5000` | `0.5008` | $\pm 0.0237$ | `[0.4771, 0.5245]` | `0.16%` | **PASS (In CI)** |
| `E_r` ($E[r]$ — Mean Response Time) | `2.0000` | `2.0017` | $\pm 0.0493$ | `[1.9524, 2.0509]` | `0.08%` | **PASS (In CI)** |
| `E_w` ($E[w]$ — Mean Waiting Time) | `1.0000` | `1.0040` | $\pm 0.0431$ | `[0.9609, 1.0471]` | `0.40%` | **PASS (In CI)** |

### 2.3. M/M/1 [R3: Heavy Nonlinear Load, c=1, 1/mu=1.0s, rho=0.75]
- **Tham số:** $\lambda = 0.75$, $\mu = 1.00$, $c = 1$, $K = ∞$, $\lambda_{\text{eff, theory}} = 0.7500$

| Chỉ số (Metric) | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số (Rel% / Abs) | Nằm trong 95% CI / Đạt chuẩn |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `U` ($U$ — Utilization; với $M/M/\infty$ là $E[n_s]$) | `0.7500` | `0.7463` | $\pm 0.0084$ | `[0.7379, 0.7546]` | `0.50%` | **PASS (In CI)** |
| `p_B` ($p_B$ — Blocking Probability) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |
| `E_n` ($E[n]$ — Mean Number in Station) | `3.0000` | `2.9691` | $\pm 0.1254$ | `[2.8436, 3.0945]` | `1.03%` | **PASS (In CI)** |
| `E_nq` ($E[n_q]$ — Mean Number in Queue) | `2.2500` | `2.2228` | $\pm 0.1179$ | `[2.1049, 2.3408]` | `1.21%` | **PASS (In CI)** |
| `E_r` ($E[r]$ — Mean Response Time) | `4.0000` | `3.9697` | $\pm 0.1527$ | `[3.8170, 4.1224]` | `0.76%` | **PASS (In CI)** |
| `E_w` ($E[w]$ — Mean Waiting Time) | `3.0000` | `2.9720` | $\pm 0.1462$ | `[2.8258, 3.1182]` | `0.93%` | **PASS (In CI)** |

### 2.4. M/M/1/K [R1: Sub-critical Underload, c=1, K=5, 1/mu=1.0s, rho=0.80]
- **Tham số:** $\lambda = 0.8$, $\mu = 1.00$, $c = 1$, $K = 5$, $\lambda_{\text{eff, theory}} = 0.7289$

| Chỉ số (Metric) | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số (Rel% / Abs) | Nằm trong 95% CI / Đạt chuẩn |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `U` ($U$ — Utilization; với $M/M/\infty$ là $E[n_s]$) | `0.7289` | `0.7258` | $\pm 0.0055$ | `[0.7202, 0.7313]` | `0.43%` | **PASS (In CI)** |
| `p_B` ($p_B$ — Blocking Probability) | `0.0888` | `0.0878` | $\pm 0.0062$ | `[0.0817, 0.0940]` | `1.10%` | **PASS (In CI)** |
| `E_n` ($E[n]$ — Mean Number in Station) | `1.8683` | `1.8502` | $\pm 0.0289$ | `[1.8213, 1.8791]` | `0.97%` | **PASS (In CI)** |
| `E_nq` ($E[n_q]$ — Mean Number in Queue) | `1.1394` | `1.1244` | $\pm 0.0245$ | `[1.0999, 1.1489]` | `1.31%` | **PASS (In CI)** |
| `E_r` ($E[r]$ — Mean Response Time) | `2.5631` | `2.5424` | $\pm 0.0479$ | `[2.4946, 2.5903]` | `0.81%` | **PASS (In CI)** |
| `E_w` ($E[w]$ — Mean Waiting Time) | `1.5631` | `1.5451` | $\pm 0.0392$ | `[1.5059, 1.5843]` | `1.15%` | **PASS (In CI)** |

### 2.5. M/M/1/K [R2: Critical Singularity 0/0, c=1, K=5, 1/mu=1.0s, rho=1.00]
- **Tham số:** $\lambda = 1.0$, $\mu = 1.00$, $c = 1$, $K = 5$, $\lambda_{\text{eff, theory}} = 0.8333$

| Chỉ số (Metric) | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số (Rel% / Abs) | Nằm trong 95% CI / Đạt chuẩn |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `U` ($U$ — Utilization; với $M/M/\infty$ là $E[n_s]$) | `0.8333` | `0.8314` | $\pm 0.0061$ | `[0.8253, 0.8375]` | `0.23%` | **PASS (In CI)** |
| `p_B` ($p_B$ — Blocking Probability) | `0.1667` | `0.1656` | $\pm 0.0046$ | `[0.1610, 0.1701]` | `0.66%` | **PASS (In CI)** |
| `E_n` ($E[n]$ — Mean Number in Station) | `2.5000` | `2.4915` | $\pm 0.0373$ | `[2.4542, 2.5288]` | `0.34%` | **PASS (In CI)** |
| `E_nq` ($E[n_q]$ — Mean Number in Queue) | `1.6667` | `1.6601` | $\pm 0.0316$ | `[1.6285, 1.6916]` | `0.40%` | **PASS (In CI)** |
| `E_r` ($E[r]$ — Mean Response Time) | `3.0000` | `2.9934` | $\pm 0.0458$ | `[2.9476, 3.0392]` | `0.22%` | **PASS (In CI)** |
| `E_w` ($E[w]$ — Mean Waiting Time) | `2.0000` | `1.9945` | $\pm 0.0385$ | `[1.9560, 2.0330]` | `0.27%` | **PASS (In CI)** |

### 2.6. M/M/1/K [R3: Super-critical Overload, c=1, K=5, 1/mu=1.0s, rho=1.50]
- **Tham số:** $\lambda = 1.5$, $\mu = 1.00$, $c = 1$, $K = 5$, $\lambda_{\text{eff, theory}} = 0.9519$

| Chỉ số (Metric) | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số (Rel% / Abs) | Nằm trong 95% CI / Đạt chuẩn |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `U` ($U$ — Utilization; với $M/M/\infty$ là $E[n_s]$) | `0.9519` | `0.9499` | $\pm 0.0032$ | `[0.9467, 0.9531]` | `0.21%` | **PASS (In CI)** |
| `p_B` ($p_B$ — Blocking Probability) | `0.3654` | `0.3651` | $\pm 0.0055$ | `[0.3596, 0.3705]` | `0.09%` | **PASS (In CI)** |
| `E_n` ($E[n]$ — Mean Number in Station) | `3.5774` | `3.5729` | $\pm 0.0356$ | `[3.5373, 3.6085]` | `0.13%` | **PASS (In CI)** |
| `E_nq` ($E[n_q]$ — Mean Number in Queue) | `2.6256` | `2.6231` | $\pm 0.0331$ | `[2.5900, 2.6561]` | `0.10%` | **PASS (In CI)** |
| `E_r` ($E[r]$ — Mean Response Time) | `3.7583` | `3.7622` | $\pm 0.0454$ | `[3.7168, 3.8076]` | `0.10%` | **PASS (In CI)** |
| `E_w` ($E[w]$ — Mean Waiting Time) | `2.7583` | `2.7619` | $\pm 0.0404$ | `[2.7215, 2.8023]` | `0.13%` | **PASS (In CI)** |

### 2.7. M/M/inf [R1: Low Offered Traffic, c=inf, 1/mu=1.0s, a=0.50]
- **Tham số:** $\lambda = 0.5$, $\mu = 1.00$, $c = ∞$, $K = ∞$, $\lambda_{\text{eff, theory}} = 0.5000$

| Chỉ số (Metric) | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số (Rel% / Abs) | Nằm trong 95% CI / Đạt chuẩn |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `U` ($U$ — Utilization; với $M/M/\infty$ là $E[n_s]$) | `0.5000` | `0.4976` | $\pm 0.0056$ | `[0.4920, 0.5031]` | `0.48%` | **PASS (In CI)** |
| `p_B` ($p_B$ — Blocking Probability) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |
| `E_n` ($E[n]$ — Mean Number in Station) | `0.5000` | `0.4976` | $\pm 0.0056$ | `[0.4920, 0.5031]` | `0.48%` | **PASS (In CI)** |
| `E_nq` ($E[n_q]$ — Mean Number in Queue) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |
| `E_r` ($E[r]$ — Mean Response Time) | `1.0000` | `0.9977` | $\pm 0.0079$ | `[0.9898, 1.0056]` | `0.23%` | **PASS (In CI)** |
| `E_w` ($E[w]$ — Mean Waiting Time) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |

### 2.8. M/M/inf [R2: Medium Offered Traffic, c=inf, 1/mu=1.0s, a=3.00]
- **Tham số:** $\lambda = 3.0$, $\mu = 1.00$, $c = ∞$, $K = ∞$, $\lambda_{\text{eff, theory}} = 3.0000$

| Chỉ số (Metric) | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số (Rel% / Abs) | Nằm trong 95% CI / Đạt chuẩn |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `U` ($U$ — Utilization; với $M/M/\infty$ là $E[n_s]$) | `3.0000` | `2.9852` | $\pm 0.0332$ | `[2.9520, 3.0185]` | `0.49%` | **PASS (In CI)** |
| `p_B` ($p_B$ — Blocking Probability) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |
| `E_n` ($E[n]$ — Mean Number in Station) | `3.0000` | `2.9852` | $\pm 0.0332$ | `[2.9520, 3.0185]` | `0.49%` | **PASS (In CI)** |
| `E_nq` ($E[n_q]$ — Mean Number in Queue) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |
| `E_r` ($E[r]$ — Mean Response Time) | `1.0000` | `0.9977` | $\pm 0.0079$ | `[0.9898, 1.0056]` | `0.23%` | **PASS (In CI)** |
| `E_w` ($E[w]$ — Mean Waiting Time) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |

### 2.9. M/M/inf [R3: High Offered Traffic, c=inf, 1/mu=1.0s, a=5.00]
- **Tham số:** $\lambda = 5.0$, $\mu = 1.00$, $c = ∞$, $K = ∞$, $\lambda_{\text{eff, theory}} = 5.0000$

| Chỉ số (Metric) | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số (Rel% / Abs) | Nằm trong 95% CI / Đạt chuẩn |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `U` ($U$ — Utilization; với $M/M/\infty$ là $E[n_s]$) | `5.0000` | `4.9754` | $\pm 0.0556$ | `[4.9197, 5.0310]` | `0.49%` | **PASS (In CI)** |
| `p_B` ($p_B$ — Blocking Probability) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |
| `E_n` ($E[n]$ — Mean Number in Station) | `5.0000` | `4.9754` | $\pm 0.0556$ | `[4.9197, 5.0310]` | `0.49%` | **PASS (In CI)** |
| `E_nq` ($E[n_q]$ — Mean Number in Queue) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |
| `E_r` ($E[r]$ — Mean Response Time) | `1.0000` | `0.9977` | $\pm 0.0079$ | `[0.9898, 1.0056]` | `0.23%` | **PASS (In CI)** |
| `E_w` ($E[w]$ — Mean Waiting Time) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |

### 2.10. M/M/n/n [R1: Sub-critical Loss, n=4, 1/mu=1.0s, a=2.60, rho=0.65]
- **Tham số:** $\lambda = 2.6$, $\mu = 1.00$, $c = 4$, $K = 4$, $\lambda_{\text{eff, theory}} = 2.1809$

| Chỉ số (Metric) | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số (Rel% / Abs) | Nằm trong 95% CI / Đạt chuẩn |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `U` ($U$ — Utilization; với $M/M/\infty$ là $E[n_s]$) | `0.5452` | `0.5443` | $\pm 0.0044$ | `[0.5398, 0.5487]` | `0.18%` | **PASS (In CI)** |
| `p_B` ($p_B$ — Blocking Probability) | `0.1612` | `0.1594` | $\pm 0.0047$ | `[0.1547, 0.1641]` | `1.11%` | **PASS (In CI)** |
| `E_n` ($E[n]$ — Mean Number in Station) | `2.1809` | `2.1770` | $\pm 0.0177$ | `[2.1593, 2.1947]` | `0.18%` | **PASS (In CI)** |
| `E_nq` ($E[n_q]$ — Mean Number in Queue) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |
| `E_r` ($E[r]$ — Mean Response Time) | `1.0000` | `0.9987` | $\pm 0.0076$ | `[0.9912, 1.0063]` | `0.13%` | **PASS (In CI)** |
| `E_w` ($E[w]$ — Mean Waiting Time) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |

### 2.11. M/M/n/n [R2: Balanced Saturation, n=4, 1/mu=1.0s, a=4.00, rho=1.00]
- **Tham số:** $\lambda = 4.0$, $\mu = 1.00$, $c = 4$, $K = 4$, $\lambda_{\text{eff, theory}} = 2.7573$

| Chỉ số (Metric) | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số (Rel% / Abs) | Nằm trong 95% CI / Đạt chuẩn |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `U` ($U$ — Utilization; với $M/M/\infty$ là $E[n_s]$) | `0.6893` | `0.6879` | $\pm 0.0033$ | `[0.6846, 0.6913]` | `0.20%` | **PASS (In CI)** |
| `p_B` ($p_B$ — Blocking Probability) | `0.3107` | `0.3098` | $\pm 0.0058$ | `[0.3041, 0.3156]` | `0.27%` | **PASS (In CI)** |
| `E_n` ($E[n]$ — Mean Number in Station) | `2.7573` | `2.7518` | $\pm 0.0132$ | `[2.7386, 2.7650]` | `0.20%` | **PASS (In CI)** |
| `E_nq` ($E[n_q]$ — Mean Number in Queue) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |
| `E_r` ($E[r]$ — Mean Response Time) | `1.0000` | `1.0000` | $\pm 0.0077$ | `[0.9922, 1.0077]` | `0.00%` | **PASS (In CI)** |
| `E_w` ($E[w]$ — Mean Waiting Time) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |

### 2.12. M/M/n/n [R3: Super-critical Overload, n=4, 1/mu=1.0s, a=6.00, rho=1.50]
- **Tham số:** $\lambda = 6.0$, $\mu = 1.00$, $c = 4$, $K = 4$, $\lambda_{\text{eff, theory}} = 3.1826$

| Chỉ số (Metric) | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số (Rel% / Abs) | Nằm trong 95% CI / Đạt chuẩn |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `U` ($U$ — Utilization; với $M/M/\infty$ là $E[n_s]$) | `0.7957` | `0.7931` | $\pm 0.0032$ | `[0.7899, 0.7964]` | `0.32%` | **PASS (In CI)** |
| `p_B` ($p_B$ — Blocking Probability) | `0.4696` | `0.4690` | $\pm 0.0046$ | `[0.4645, 0.4736]` | `0.11%` | **PASS (In CI)** |
| `E_n` ($E[n]$ — Mean Number in Station) | `3.1826` | `3.1725` | $\pm 0.0129$ | `[3.1596, 3.1854]` | `0.32%` | **PASS (In CI)** |
| `E_nq` ($E[n_q]$ — Mean Number in Queue) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |
| `E_r` ($E[r]$ — Mean Response Time) | `1.0000` | `0.9988` | $\pm 0.0075$ | `[0.9912, 1.0063]` | `0.12%` | **PASS (In CI)** |
| `E_w` ($E[w]$ — Mean Waiting Time) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |

### 2.13. M/M/c [R1: Light Multi-Server Load, c=3, 1/mu=1.0s, rho=0.30]
- **Tham số:** $\lambda = 0.9$, $\mu = 1.00$, $c = 3$, $K = ∞$, $\lambda_{\text{eff, theory}} = 0.9000$

| Chỉ số (Metric) | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số (Rel% / Abs) | Nằm trong 95% CI / Đạt chuẩn |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `U` ($U$ — Utilization; với $M/M/\infty$ là $E[n_s]$) | `0.3000` | `0.2986` | $\pm 0.0033$ | `[0.2952, 0.3019]` | `0.48%` | **PASS (In CI)** |
| `p_B` ($p_B$ — Blocking Probability) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |
| `E_n` ($E[n]$ — Mean Number in Station) | `0.9300` | `0.9258` | $\pm 0.0104$ | `[0.9153, 0.9362]` | `0.46%` | **PASS (In CI)** |
| `E_nq` ($E[n_q]$ — Mean Number in Queue) | `0.0300` | `0.0301` | $\pm 0.0012$ | `[0.0289, 0.0313]` | `0.32%` | **PASS (In CI)** |
| `E_r` ($E[r]$ — Mean Response Time) | `1.0333` | `1.0312` | $\pm 0.0080$ | `[1.0232, 1.0392]` | `0.21%` | **PASS (In CI)** |
| `E_w` ($E[w]$ — Mean Waiting Time) | `0.0333` | `0.0335` | $\pm 0.0012$ | `[0.0323, 0.0347]` | `0.56%` | **PASS (In CI)** |

### 2.14. M/M/c [R2: Moderate Knee Load, c=3, 1/mu=1.0s, rho=0.67]
- **Tham số:** $\lambda = 2.0$, $\mu = 1.00$, $c = 3$, $K = ∞$, $\lambda_{\text{eff, theory}} = 2.0000$

| Chỉ số (Metric) | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số (Rel% / Abs) | Nằm trong 95% CI / Đạt chuẩn |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `U` ($U$ — Utilization; với $M/M/\infty$ là $E[n_s]$) | `0.6667` | `0.6633` | $\pm 0.0074$ | `[0.6559, 0.6707]` | `0.50%` | **PASS (In CI)** |
| `p_B` ($p_B$ — Blocking Probability) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |
| `E_n` ($E[n]$ — Mean Number in Station) | `2.8889` | `2.8732` | $\pm 0.0796$ | `[2.7936, 2.9529]` | `0.54%` | **PASS (In CI)** |
| `E_nq` ($E[n_q]$ — Mean Number in Queue) | `0.8889` | `0.8833` | $\pm 0.0626$ | `[0.8207, 0.9459]` | `0.63%` | **PASS (In CI)** |
| `E_r` ($E[r]$ — Mean Response Time) | `1.4444` | `1.4406` | $\pm 0.0351$ | `[1.4055, 1.4757]` | `0.27%` | **PASS (In CI)** |
| `E_w` ($E[w]$ — Mean Waiting Time) | `0.4444` | `0.4429` | $\pm 0.0299$ | `[0.4130, 0.4727]` | `0.35%` | **PASS (In CI)** |

### 2.15. M/M/c [R3: Heavy Multi-Server Load, c=3, 1/mu=1.0s, rho=0.80]
- **Tham số:** $\lambda = 2.4$, $\mu = 1.00$, $c = 3$, $K = ∞$, $\lambda_{\text{eff, theory}} = 2.4000$

| Chỉ số (Metric) | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số (Rel% / Abs) | Nằm trong 95% CI / Đạt chuẩn |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `U` ($U$ — Utilization; với $M/M/\infty$ là $E[n_s]$) | `0.8000` | `0.7960` | $\pm 0.0089$ | `[0.7871, 0.8050]` | `0.49%` | **PASS (In CI)** |
| `p_B` ($p_B$ — Blocking Probability) | `0.0000` | `0.0000` | $\pm 0.0000$ | `[0.0000, 0.0000]` | `0.000000` (abs) | **PASS (In CI)** |
| `E_n` ($E[n]$ — Mean Number in Station) | `4.9888` | `4.8892` | $\pm 0.1807$ | `[4.7085, 5.0699]` | `2.00%` | **PASS (In CI)** |
| `E_nq` ($E[n_q]$ — Mean Number in Queue) | `2.5888` | `2.5011` | $\pm 0.1603$ | `[2.3408, 2.6614]` | `3.39%` | **PASS (In CI)** |
| `E_r` ($E[r]$ — Mean Response Time) | `2.0787` | `2.0423` | $\pm 0.0695$ | `[1.9728, 2.1118]` | `1.75%` | **PASS (In CI)** |
| `E_w` ($E[w]$ — Mean Waiting Time) | `1.0787` | `1.0446` | $\pm 0.0641$ | `[0.9805, 1.1088]` | `3.16%` | **PASS (In CI)** |

### 2.16. M/M/c/K [R1: Sub-critical Underload, c=2, K=5, 1/mu=1.0s, rho=0.80]
- **Tham số:** $\lambda = 1.6$, $\mu = 1.00$, $c = 2$, $K = 5$, $\lambda_{\text{eff, theory}} = 1.4356$

| Chỉ số (Metric) | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số (Rel% / Abs) | Nằm trong 95% CI / Đạt chuẩn |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `U` ($U$ — Utilization; với $M/M/\infty$ là $E[n_s]$) | `0.7178` | `0.7156` | $\pm 0.0055$ | `[0.7101, 0.7212]` | `0.30%` | **PASS (In CI)** |
| `p_B` ($p_B$ — Blocking Probability) | `0.1027` | `0.1011` | $\pm 0.0039$ | `[0.0972, 0.1051]` | `1.55%` | **PASS (In CI)** |
| `E_n` ($E[n]$ — Mean Number in Station) | `2.1612` | `2.1470` | $\pm 0.0326$ | `[2.1144, 2.1797]` | `0.66%` | **PASS (In CI)** |
| `E_nq` ($E[n_q]$ — Mean Number in Queue) | `0.7256` | `0.7158` | $\pm 0.0221$ | `[0.6937, 0.7379]` | `1.36%` | **PASS (In CI)** |
| `E_r` ($E[r]$ — Mean Response Time) | `1.5055` | `1.4969` | $\pm 0.0235$ | `[1.4734, 1.5204]` | `0.57%` | **PASS (In CI)** |
| `E_w` ($E[w]$ — Mean Waiting Time) | `0.5055` | `0.4990` | $\pm 0.0155$ | `[0.4835, 0.5146]` | `1.27%` | **PASS (In CI)** |

### 2.17. M/M/c/K [R2: Critical Singularity 0/0, c=2, K=5, 1/mu=1.0s, rho=1.00]
- **Tham số:** $\lambda = 2.0$, $\mu = 1.00$, $c = 2$, $K = 5$, $\lambda_{\text{eff, theory}} = 1.6364$

| Chỉ số (Metric) | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số (Rel% / Abs) | Nằm trong 95% CI / Đạt chuẩn |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `U` ($U$ — Utilization; với $M/M/\infty$ là $E[n_s]$) | `0.8182` | `0.8188` | $\pm 0.0060$ | `[0.8128, 0.8249]` | `0.08%` | **PASS (In CI)** |
| `p_B` ($p_B$ — Blocking Probability) | `0.1818` | `0.1783` | $\pm 0.0043$ | `[0.1740, 0.1826]` | `1.93%` | **PASS (In CI)** |
| `E_n` ($E[n]$ — Mean Number in Station) | `2.7273` | `2.7234` | $\pm 0.0287$ | `[2.6946, 2.7521]` | `0.14%` | **PASS (In CI)** |
| `E_nq` ($E[n_q]$ — Mean Number in Queue) | `1.0909` | `1.0857` | $\pm 0.0202$ | `[1.0655, 1.1059]` | `0.48%` | **PASS (In CI)** |
| `E_r` ($E[r]$ — Mean Response Time) | `1.6667` | `1.6615` | $\pm 0.0200$ | `[1.6415, 1.6815]` | `0.31%` | **PASS (In CI)** |
| `E_w` ($E[w]$ — Mean Waiting Time) | `0.6667` | `0.6625` | $\pm 0.0139$ | `[0.6486, 0.6764]` | `0.63%` | **PASS (In CI)** |

### 2.18. M/M/c/K [R3: Super-critical Overload, c=2, K=5, 1/mu=1.0s, rho=1.50]
- **Tham số:** $\lambda = 3.0$, $\mu = 1.00$, $c = 2$, $K = 5$, $\lambda_{\text{eff, theory}} = 1.8767$

| Chỉ số (Metric) | Lý thuyết ($X_{\text{theory}}$) | Trung bình mô phỏng ($\bar{X}$) | 95% CI ($\pm \Delta$) | Khoảng tin cậy $[\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ | Sai số (Rel% / Abs) | Nằm trong 95% CI / Đạt chuẩn |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `U` ($U$ — Utilization; với $M/M/\infty$ là $E[n_s]$) | `0.9384` | `0.9348` | $\pm 0.0041$ | `[0.9308, 0.9389]` | `0.38%` | **PASS (In CI)** |
| `p_B` ($p_B$ — Blocking Probability) | `0.3744` | `0.3747` | $\pm 0.0050$ | `[0.3697, 0.3797]` | `0.08%` | **PASS (In CI)** |
| `E_n` ($E[n]$ — Mean Number in Station) | `3.6656` | `3.6507` | $\pm 0.0254$ | `[3.6253, 3.6761]` | `0.41%` | **PASS (In CI)** |
| `E_nq` ($E[n_q]$ — Mean Number in Queue) | `1.7889` | `1.7810` | $\pm 0.0189$ | `[1.7621, 1.7999]` | `0.44%` | **PASS (In CI)** |
| `E_r` ($E[r]$ — Mean Response Time) | `1.9532` | `1.9513` | $\pm 0.0165$ | `[1.9348, 1.9678]` | `0.10%` | **PASS (In CI)** |
| `E_w` ($E[w]$ — Mean Waiting Time) | `0.9532` | `0.9520` | $\pm 0.0111$ | `[0.9408, 0.9631]` | `0.13%` | **PASS (In CI)** |

---

## 3. Kết Quả Kỹ Thuật #1 (*Modular Design*), #4 (*Deterministic Models*), #5 (*Trace*), #6 (*Run Simplified Cases*) & #9 (*Degeneracy Tests*) — Slide `pe7` Trang 6–13

| Mã Kỹ Thuật (`pe7`) | Tên Kịch Bản Kiểm Thử Theo Slide `pe7` | Kết Quả Thực Tế | Đánh Giá |
| :---: | :--- | :--- | :---: |
| **T1 (Modular)** | Technique #1 (Top-Down Modular Design): Reject invalid K < c interface | `MMcKStation(servers=3, capacity=2) raised ValueError=True` | **PASS** |
| **T4 (Determ.)** | Technique #4 (Deterministic Model, Slide 11): Constant S=2.0s, arrivals at t=1,2 | `E_w=0.5000 (0.5), E_r=2.5000 (2.5), E_nq=0.1000 (0.1), E_n=0.5000 (0.5), U=0.4000 (0.4)` | **PASS** |
| **T5 (Trace)** | Technique #5 (Trace Analysis, Slide 13): Strict FIFO departure ordering | `verified 69 departures in strict monotonic FIFO order (job_id[i] < job_id[i+1])` | **PASS** |
| **T6 (1-Packet)** | Technique #6 (Run Simplified Cases, Slide 12): 'Only one packet' (t=2.0, S=3.0) | `arrivals=1, completed=1, E_w=0.0000, E_r=3.0000, E_n=0.3000, U=0.3000` | **PASS** |
| **T9-D1 (Deg.)** | Technique #9 (Degeneracy Test): Zero Arrivals (lambda -> 0) | `arrivals=0, E_n=0.0000, U=0.0000, p_B=0.0000` | **PASS** |
| **T9-D2 (Deg.)** | Technique #9 (Degeneracy Test): M/M/3/3 == M/M/n/n(3) and M/M/c(1) == M/M/1 | `M/M/3/3 vs M/M/n/n E_n=1.5868/1.5868; M/M/c(1) vs M/M/1 E_n=1.1692/1.1692` | **PASS** |
| **T9-D3 (Deg.)** | Technique #9 (Degeneracy Test): Error Probability Boundary (error_prob = 1.0) | `completed=92, failed=92 (100% failure flag as expected)` | **PASS** |
| **T9-D3b (MTBE)** | Technique #9 & Validation: LLM Error Rate (1%) & MTBE (Mean Time Between Errors) | `completed=10001, failed=108, error_rate=1.08% (th=1.00%), MTBE=91.67s (th=100.00s, rel_err=8.3%)` | **PASS** |
| **T9-D4 (Deg.)** | Technique #9 (Degeneracy Test): Job Cancellation Conservation (JOB_CANCEL) | `arrivals=2, cancelled=2, completed=0, in_system_end=0` | **PASS** |
| **T1-B (Routing)** | Code Branch Coverage: Tandem forward_to & reject_to routing conservation | `Stage1 completed=139 == Stage2 arrivals=139; rejected=24 -> sink` | **PASS** |
| **T10-P (p95)** | Statistical Percentile: Tally.percentile(95) vs M/M/1 exact exponential quantile (Slide pe4 p.57) | `10-seed p95_sim=6.0240s vs p95_theory=5.9915s (rel_err=0.54% < 5%)` | **PASS** |

---

## 4. Kết Quả Kỹ Thuật #8 (*Continuity Test* — Slide `pe7` Trang 6 & 14: Quét Độc Lập Cả 4 Tham Số Kendall $\lambda, 1/\mu, c, K$, Trung Bình $m = 10$ Seeds)

### 4.1. `T8-A` — Quét tăng dần tốc độ đến $\lambda \in \{0.30, 0.50, 0.70, 0.85\}$ trên mô hình $M/M/1$ (Cố định $1/\mu = 1.0, c = 1, K = \infty$)

| Tham số $\lambda$ | $U_{\text{sim}}$ (vs $U_{\text{theory}}$) | $E[n]_{\text{sim}}$ (vs $E[n]_{\text{theory}}$) | $E[r]_{\text{sim}}$ (vs $E[r]_{\text{theory}}$) | Tính đơn điệu tăng ($\uparrow$) |
| :---: | :---: | :---: | :---: | :---: |
| `lambda=0.30` | `0.2986` (`0.3000`) | `0.4259` (`0.4286`) | `1.4231` (`1.4286`) | **PASS ($U \uparrow, E[n] \uparrow, E[r] \uparrow$)** |
| `lambda=0.50` | `0.4976` (`0.5000`) | `0.9984` (`1.0000`) | `2.0017` (`2.0000`) | **PASS ($U \uparrow, E[n] \uparrow, E[r] \uparrow$)** |
| `lambda=0.70` | `0.6965` (`0.7000`) | `2.3171` (`2.3333`) | `3.3192` (`3.3333`) | **PASS ($U \uparrow, E[n] \uparrow, E[r] \uparrow$)** |
| `lambda=0.85` | `0.8459` (`0.8500`) | `5.4640` (`5.6667`) | `6.4407` (`6.6667`) | **PASS ($U \uparrow, E[n] \uparrow, E[r] \uparrow$)** |

### 4.2. `T8-B` — Quét tăng dần thời gian phục vụ $1/\mu \in \{0.50, 1.00, 1.50, 2.00\}$ trên mô hình $M/M/1$ (Cố định $\lambda = 0.40, c = 1, K = \infty$)

| Tham số $1/\mu$ | $U_{\text{sim}}$ (vs $U_{\text{theory}}$) | $E[n]_{\text{sim}}$ (vs $E[n]_{\text{theory}}$) | $E[r]_{\text{sim}}$ (vs $E[r]_{\text{theory}}$) | Tính đơn điệu tăng ($\uparrow$) |
| :---: | :---: | :---: | :---: | :---: |
| `1/mu=0.50s (mu=2.00)` | `0.1990` (`0.2000`) | `0.2480` (`0.2500`) | `0.6216` (`0.6250`) | **PASS ($U \uparrow, E[n] \uparrow, E[r] \uparrow$)** |
| `1/mu=1.00s (mu=1.00)` | `0.3981` (`0.4000`) | `0.6644` (`0.6667`) | `1.6651` (`1.6667`) | **PASS ($U \uparrow, E[n] \uparrow, E[r] \uparrow$)** |
| `1/mu=1.50s (mu=0.67)` | `0.5971` (`0.6000`) | `1.4906` (`1.5000`) | `3.7361` (`3.7500`) | **PASS ($U \uparrow, E[n] \uparrow, E[r] \uparrow$)** |
| `1/mu=2.00s (mu=0.50)` | `0.7961` (`0.8000`) | `3.9199` (`4.0000`) | `9.8241` (`10.0000`) | **PASS ($U \uparrow, E[n] \uparrow, E[r] \uparrow$)** |

### 4.3. `T8-C` — Quét tăng dần số kênh phục vụ $c \in \{2, 3, 4, 5\}$ trên mô hình $M/M/c$ (Cố định $\lambda = 1.60, 1/\mu = 1.0, K = \infty$)

| Tham số $c$ | $U_{\text{sim}}$ (vs $U_{\text{theory}}$) | $E[n_q]_{\text{sim}}$ (vs $E[n_q]_{\text{theory}}$) | $E[r]_{\text{sim}}$ (vs $E[r]_{\text{theory}}$) | Quy luật vật lý ($U \downarrow, E[n_q] \downarrow, E[r] \downarrow$) |
| :---: | :---: | :---: | :---: | :---: |
| `c=2` | `0.7960` (`0.8000`) | `2.7579` (`2.8444`) | `2.7256` (`2.7778`) | **PASS ($U \downarrow, E[n_q] \downarrow, E[r] \downarrow$)** |
| `c=3` | `0.5307` (`0.5333`) | `0.3139` (`0.3129`) | `1.1944` (`1.1956`) | **PASS ($U \downarrow, E[n_q] \downarrow, E[r] \downarrow$)** |
| `c=4` | `0.3981` (`0.4000`) | `0.0623` (`0.0605`) | `1.0367` (`1.0378`) | **PASS ($U \downarrow, E[n_q] \downarrow, E[r] \downarrow$)** |
| `c=5` | `0.3184` (`0.3200`) | `0.0135` (`0.0122`) | `1.0061` (`1.0076`) | **PASS ($U \downarrow, E[n_q] \downarrow, E[r] \downarrow$)** |

### 4.4. `T8-D` — Quét tăng dần sức chứa $K \in \{2, 4, 6, 8\}$ trên mô hình $M/M/c/K$ (Cố định $c = 2, \lambda = 1.80, 1/\mu = 1.0$)

| Tham số $K$ | $p_{B, \text{sim}}$ (vs $p_{B, \text{theory}}$) | $E[n_q]_{\text{sim}}$ (vs $E[n_q]_{\text{theory}}$) | $E[w]_{\text{sim}}$ (vs $E[w]_{\text{theory}}$) | Quy luật vật lý ($p_B \downarrow, E[n_q] \uparrow$) |
| :---: | :---: | :---: | :---: | :---: |
| `K=2` | `0.3649` (`0.3665`) | `0.0000` (`0.0000`) | `0.0000` (`0.0000`) | **PASS ($p_B \downarrow, E[n_q] \uparrow$)** |
| `K=4` | `0.1796` (`0.1825`) | `0.5662` (`0.5678`) | `0.3845` (`0.3858`) | **PASS ($p_B \downarrow, E[n_q] \uparrow$)** |
| `K=6` | `0.1121` (`0.1127`) | `1.2494` (`1.2589`) | `0.7840` (`0.7882`) | **PASS ($p_B \downarrow, E[n_q] \uparrow$)** |
| `K=8` | `0.0748` (`0.0765`) | `1.9112` (`1.9398`) | `1.1507` (`1.1669`) | **PASS ($p_B \downarrow, E[n_q] \uparrow$)** |

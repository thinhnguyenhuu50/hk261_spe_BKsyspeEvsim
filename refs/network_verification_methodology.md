# Tài Liệu Phương Pháp Luận & Ràng Buộc Kiểm Chứng Mạng Hàng Đợi Bất Kỳ (Queueing Network Verification Methodology)

> **Môn học:** Đánh giá Hiệu năng Hệ thống Máy tính (System Performance Evaluation — CO3007)  
> **Học kỳ:** 261 — Trường Đại học Bách Khoa, ĐHQG-HCM  
> **Tài liệu tham chiếu gốc:**
> - Đặc tả đề bài: `hk261_BKsyspeEvsim.pdf`
> - Slide bài giảng của PGS.TS. Trần Văn Hoài: `pe4-single-queue.pdf`, `pe5-queueing-network.pdf`, `pe6-simulation-introduction.pdf`, `pe7-simulation-analysis.pdf`
> - Tài liệu kiểm chứng 6 trạm đơn: [`refs/verification_methodology.md`](./verification_methodology.md)
> - Mã nguồn thực tế: [`bkitevsim/models/queueing.py`](../bkitevsim/models/queueing.py), [`bkitevsim/models/network.py`](../bkitevsim/models/network.py), [`tests/queue_networks/`](../tests/queue_networks/).

---

## 1. Phân Loại & Ràng Buộc (Constraints) Của Mạng Hàng Đợi Trong `bkitevsim`

Khi áp dụng bộ mô phỏng `bkitevsim` cho một mạng hàng đợi gồm $M$ trạm $S_1, \dots, S_M$ liên kết qua ma trận xác suất chuyển tiếp $P = [p_{ij}]_{M \times M}$ (với xác suất rời mạng từ trạm $i$ là $p_{i0} = 1 - \sum_{j=1}^{M} p_{ij}$), cần phân biệt rõ **3 họ mạng** và **2 nhóm ràng buộc** (toán học & kỹ thuật simulator).

### 1.1. Bảng Phân Loại 3 Họ Mạng & Điều Kiện Áp Dụng

| Tiêu chí | 1. Mạng Mở Chuẩn Jackson (*Open Jackson Network*) | 2. Mạng Mở Hữu Hạn (*Non-Jackson / Finite-Capacity*) | 3. Mạng Đóng (*Closed Gordon–Newell / MVA*) |
| :--- | :--- | :--- | :--- |
| **Dòng đến ngoài $\gamma_i$** | Poisson độc lập, $\sum_i \gamma_i > 0$ | Poisson độc lập, $\sum_i \gamma_i > 0$ | $\gamma_i = 0 \;\forall i$ (quần thể cố định $N$ job) |
| **Ma trận định tuyến $P$** | Substochastic: $p_{ij} \ge 0$, $\sum_j p_{ij} \le 1$, **bán kính phổ $\rho(P) < 1$** (mọi job có đường rời mạng) | Substochastic: $p_{ij} \ge 0$, $\sum_j p_{ij} \le 1$, $\rho(P) < 1$ | Stochastic bất khả quy: $\sum_{j=1}^M p_{ij} = 1 \;\forall i$ (không rời mạng) |
| **Loại trạm cho phép** | $M/M/1, M/M/c, M/M/\infty$ ($K_i = \infty$) | Chứa ít nhất 1 trạm $K_i < \infty$ ($M/M/1/K, M/M/c/K, M/M/n/n$) | $M/M/1, M/M/\infty$ (chuẩn MVA); mọi trạm phải có $K_i \ge N$ |
| **Hỗ trợ Feedback / Split / Merge** | Có đầy đủ ($p_{ii} > 0$, chu trình nhiều nút, rẽ nhánh, hội tụ) | Có đầy đủ | Có đầy đủ (mạng luôn có chu trình) |
| **Điều kiện ổn định** | $\rho_i = \frac{\lambda_i}{c_i \mu_i} < 1 \;\forall i$ (với $c_i < \infty$) | Trạm $K_i < \infty$ luôn ổn định; trạm $K_i = \infty$ cần $\lambda_{i,\text{eff}} < c_i \mu_i$ | Luôn ổn định với mọi $N < \infty$ |
| **Nghiệm giải tích chính xác** | **Định lý Jackson** (Product-form) + Traffic Equations | **CTMC chính xác** ($\vec{\pi} Q = 0$) cho mạng nhỏ; **Operational Laws** cho mạng tổng quát | **Mean Value Analysis (MVA)** / Convolution |

### 1.2. Ràng Buộc Toán Học & Ngữ Nghĩa Mô Hình (Model Constraints)

1. **Ràng buộc hợp lệ của ma trận định tuyến $P$:**
   * $0 \le p_{ij} \le 1$ với mọi $i, j$.
   * Mạng mở: $\sum_{j=1}^M p_{ij} \le 1$, phần dư $p_{i0} = 1 - \sum_j p_{ij}$ là xác suất rời mạng (`None` trong `QueueStationLP.routing`). Đồng thời hệ $(I - P^T)\vec{\lambda} = \vec{\gamma}$ phải có nghiệm duy nhất không âm ($\rho(P) < 1$) — tức không tồn tại "bẫy kín" (absorbing closed loop) khiến job mắc kẹt vô hạn trong mạng mở.
   * Mạng đóng: $\sum_{j=1}^M p_{ij} = 1$ với mọi $i$ và đồ thị chuyển tiếp liên thông mạnh (irreducible).
2. **Ràng buộc định tuyến Markov không nhớ (State-Independent Markovian Routing):**
   * Xác suất chọn trạm kế tiếp $p_{ij}$ chỉ phụ thuộc vào trạm hiện tại $i$, độc lập với lịch sử đường đi, số lần lặp (`hops`), hay trạng thái độ dài hàng đợi của các trạm khác.
3. **Ngữ nghĩa tràn bộ đệm là *Loss-on-Full* (KHÔNG phải *Blocking-After-Service*):**
   * Trong [`QueueStationLP._on_arrival`](../bkitevsim/models/queueing.py#L157-L178), khi một job từ trạm $i$ chuyển sang trạm $j$ đang đầy ($n_j = K_j$), trạm $j$ lập tức **từ chối và loại bỏ job (`JOB_REJECTED`)**, đồng thời server ở trạm $i$ được giải phóng ngay (không bị khóa ngược / backpressure).
   * Do đó, mạng đóng **không được** chứa trạm hữu hạn có $K_i < N$, nếu không tổng số job $N$ sẽ bị rò rỉ giảm dần theo thời gian.
4. **Kỷ luật phục vụ & Phân phối thời gian:**
   * FIFO tại mọi trạm; thời gian phục vụ phân phối Mũ độc lập với tốc độ $\mu_i = 1/\text{mean\_service}_i$; thời gian truyền giữa các trạm mặc định bằng $0$ (`delay = 0.0`).

### 1.3. Ràng Buộc Kỹ Thuật Của Simulator `bkitevsim` (Engine Constraints)

Các ràng buộc dưới đây được kiểm tra tự động trong [`validate_network_constraints()`](../bkitevsim/models/network.py):

1. **Giới hạn vòng đệm 1024 bucket của `LadderQueue`:**
   * [`LadderQueue._get_bucket_index`](../bkitevsim/queues/ladder_queue.py#L63-L72) tính chỉ số bucket bằng `int(timestamp / bucket_width) % 1024`.
   * Nếu `end_time / bucket_width >= 1024`, sự kiện ở cuối mô phỏng sẽ bị quấn vòng (wrap-around) về đầu hàng đợi gây sai lệch thứ tự thời gian!
   * **Ràng buộc bắt buộc:** Luôn đặt `bucket_width >= end_time / 1000.0` (tối thiểu `1e-3`).
2. **An toàn cho Self-Feedback tức thời (`delay = 0.0`):**
   * Khi trạm $i$ có $p_{ii} > 0$, job rời trạm $i$ và quay lại chính trạm $i$ tại cùng mốc thời gian ảo $t$.
   * Trong `QueueStationLP._on_service_done()`, hàm `_leave(job_id)` luôn `pop(job_id)` khỏi `self._entered` **trước khi** `emit(self.lp_id, JOB_ARRIVAL, job)`, đảm bảo timestamp vào trạm của lượt mới không ghi đè lượt cũ.
3. **Cửa sổ Warm-up và Đuôi Xả Tải (`drain`) cho Mạng Có Feedback & Mạng Đóng:**
   * Trong mạng mở có feedback (với tổng số lần ghé thăm kỳ vọng $\sum V_i > 1$), một job vào mạng gần thời điểm `stop` có thể lặp nhiều vòng trước khi thoát. Cần chọn `drain` đủ lớn (ví dụ $\ge 150 \times \max_i (1/\mu_i)$) để mọi job trong cửa sổ `[start, stop)` hoàn tất thoát về `NetworkSinkLP`, tránh thiên lệch âm cho $E[R_{\text{net}}]$.
   * Trong mạng đóng (job không bao giờ rời mạng), cần chạy `end_time = horizon + drain_tail` (với `window = (warmup, horizon)`) để các job đã vào một trạm trước `horizon` kịp rời trạm đó và được ghi nhận vào `sojourn` của trạm, trong khi `TimeAverage` vẫn đóng băng tích phân đúng tại `horizon`.

---

## 2. Năm "Bẫy Ngữ Cảnh" Cấp Mạng Hàng Đợi

1. **Bẫy 1 — Cho rằng dòng đến nút có Feedback phải là Poisson thì mới dùng được Định lý Jackson:**
   * Thực tế, khi $p_{11} > 0$ (self-feedback) hoặc có chu trình $1 \to 2 \to 1$, dòng đến tổng hợp tại trạm **không còn là quá trình Poisson** (có tự tương quan giữa các khoảng thời gian đến). Tuy nhiên, **Định lý Jackson** chứng minh phân phối trạng thái dừng đồng thời vẫn có dạng tích chính xác:
     $$P(n_1, n_2, \dots, n_M) = \prod_{i=1}^{M} P_i(n_i)$$
     trong đó $P_i(n_i)$ trùng khớp với trạm $M/M/c_i$ độc lập có tốc độ đến $\lambda_i$ giải từ Traffic Equations!
2. **Bẫy 2 — Tính sai thời gian lưu trú toàn mạng bằng tổng trực tiếp $\sum_i E[r_i]$:**
   * Công thức $\sum_i E[r_i]$ chỉ đúng cho mạng nối tiếp thuần (Tandem, nơi mọi $V_i = 1$).
   * Với mạng tổng quát (có rẽ nhánh $V_i < 1$ hoặc có feedback $V_i > 1$), công thức đúng bắt buộc phải nhân trọng số *Visit Ratio* $V_i = \lambda_i / \sum_k \gamma_k$:
     $$E[R_{\text{net}}] = \sum_{i=1}^{M} V_i \, E[r_i] = \frac{E[N_{\text{net}}]}{X_{\text{net}}}$$
3. **Bẫy 3 — Áp dụng công thức Jackson cho mạng có trạm hữu hạn ($K_i < \infty$):**
   * Khi trạm 1 có $K_1 < \infty$, dòng ra khỏi trạm 1 bị cắt xén (không còn Poisson theo Định lý Burke), nên trạm 2 phía sau **không** có phân phối trạng thái giống một trạm $M/M/c_2/K_2$ độc lập.
   * Để kiểm chứng **chính xác** mạng hữu hạn mà không dùng xấp xỉ, phải giải trực tiếp chuỗi Markov thời gian liên tục (CTMC) trên không gian trạng thái tích $(n_1, n_2)$ (như `solve_finite_tandem_ctmc` cho $M/M/1/3 \to M/M/1/3$ gồm 16 trạng thái), kết hợp với Tầng 1 (Operational Laws).
4. **Bẫy 4 — Áp dụng Định luật Little toàn mạng $E[N_{\text{net}}] = X_{\text{net}} E[R_{\text{completed}}]$ cho mạng có mất gói nhiều chặng:**
   * Nếu job có thể đi qua trạm 1 rồi bị reject ở trạm 2, job đó **đóng góp vào $E[n_1]$** (và do đó đóng góp vào $E[N_{\text{net}}]$), nhưng **không** đi tới `JOB_DONE` tại sink. Do vậy $E[N_{\text{net}}] > X_{\text{net}} \cdot E[R_{\text{completed}}]$.
   * Trong trường hợp này, Định luật Little **cục bộ từng trạm** $E[n_i] = \lambda_{i,\text{eff}} E[r_i]$ vẫn luôn đúng tuyệt đối, còn toàn mạng cần kiểm chứng bằng bảo toàn job, cân bằng lưu lượng từng nút và nghiệm CTMC.
5. **Bẫy 5 — Thiếu đồng bộ giữa cửa sổ đo của Nguồn, Trạm và Sink:**
   * Thời gian lưu trú toàn mạng $E[R_{\text{net}}]$ phải được lọc theo mốc **vào mạng** (`start <= job.network_entered < stop`) kết hợp với giai đoạn `drain`, đồng bộ với cách `QueueStationLP` lọc theo `entered` tại từng trạm.

---

## 3. Cơ Sở Lý Thuyết Kiểm Chứng (Theo Slide `pe5`)

### 3.1. Phương Trình Lưu Lượng & Định Lý Jackson (Mạng Mở)
Với mạng mở $M$ trạm, véc-tơ dòng đến ngoài $\vec{\gamma} = (\gamma_1, \dots, \gamma_M)^T$ và ma trận chuyển tiếp $P = [p_{ij}]$:
$$\lambda_i = \gamma_i + \sum_{j=1}^{M} \lambda_j p_{ji} \quad \Longleftrightarrow \quad (I - P^T)\vec{\lambda} = \vec{\gamma}$$
* **Visit Ratio:** $V_i = \dfrac{\lambda_i}{\gamma_{\text{total}}}$, với $\gamma_{\text{total}} = \sum_{k=1}^{M} \gamma_k$.
* **Số chặng trung bình mỗi job:** $E[\text{hops}] = \sum_{i=1}^{M} V_i$.
* **Chỉ số toàn mạng:** $X_{\text{net}} = \gamma_{\text{total}}$, $E[N_{\text{net}}] = \sum_{i=1}^{M} E[n_i]$, $E[R_{\text{net}}] = \sum_{i=1}^{M} V_i E[r_i]$.

### 3.2. Các Định Luật Vận Hành (Operational Laws — Đúng Cho Mọi Mạng Bất Kỳ)
1. **Bảo toàn job toàn mạng:**
   $$N_{\text{generated}} = N_{\text{exited}} + \sum_{i=1}^{M} N_{\text{rejected}, i} + \sum_{i=1}^{M} N_{\text{cancelled}, i} + \sum_{i=1}^{M} N_{\text{in\_end}, i}$$
   (Với mạng đóng: $\sum_{i=1}^{M} N_{\text{in\_end}, i} = N$ và $\sum_{i=1}^{M} E[n_i] = N$ chính xác tuyệt đối).
2. **Cân bằng lưu lượng tại mỗi nút (Flow Balance):**
   $$\hat{\lambda}_i \approx \hat{\gamma}_i + \sum_{j=1}^{M} \hat{\lambda}_{j,\text{eff}} \, p_{ji}$$
3. **Forced Flow Law & Utilization Law:**
   $$X_i = V_i \, X_{\text{ref}}, \qquad U_i = \frac{X_i}{c_i \mu_i}$$
4. **Định luật Little cục bộ & toàn mạng:**
   $$E[n_i] = \lambda_{i,\text{eff}} \, E[r_i], \qquad E[N_{\text{net}}] = X_{\text{net}} \, E[R_{\text{net}}] \text{ (với mạng không mất gói)}$$

### 3.3. Thuật Toán Mean Value Analysis (MVA — Mạng Đóng)
Với quần thể $N$ job và Visit Ratios $V_i$ giải từ $\vec{V} = \vec{V} P$ ($V_{\text{ref}} = 1$), khởi tạo $E[n_i](0) = 0$ và lặp $k = 1 \dots N$:
$$E[r_i](k) = \begin{cases} 1/\mu_i & \text{nếu } c_i = \infty \text{ (Delay / Think)} \\ \dfrac{1}{\mu_i}\big(1 + E[n_i](k-1)\big) & \text{nếu } c_i = 1 \text{ (FIFO)} \end{cases}$$
$$X_{\text{ref}}(k) = \frac{k}{\sum_{i=1}^{M} V_i \, E[r_i](k)}, \qquad E[n_i](k) = X_{\text{ref}}(k) \, V_i \, E[r_i](k)$$

### 3.4. Giải Chính Xác CTMC Cho Mạng Hữu Hạn Nhỏ (Non-Jackson)
Với mạng 2 trạm $M/M/1/K_1 \to M/M/1/K_2$ (tổng $(K_1+1)(K_2+1)$ trạng thái $(n_1, n_2)$), lập ma trận sinh vô cùng bé $Q$ theo đúng ngữ nghĩa *Loss-on-Full* và giải hệ phương trình cân bằng toàn cục:
$$\vec{\pi} Q = \vec{0}, \qquad \sum_{n_1=0}^{K_1} \sum_{n_2=0}^{K_2} \pi(n_1, n_2) = 1$$
Từ $\vec{\pi}$, trích xuất chính xác $U_1, U_2, p_{B,1}, p_{B,2}, E[n_1], E[n_2], E[r_1], E[r_2], X_{\text{net}}$ và $p_{\text{loss,net}}$.

---

## 4. Quy Trình Kiểm Chứng 4 Tầng Cho Bất Kỳ Mạng Hàng Đợi Nào

Khi người dùng đưa vào **một mạng hàng đợi bất kỳ**, quy trình kiểm chứng đi qua 4 tầng chuẩn hóa:

```mermaid
flowchart TD
    A["Mạng hàng đợi bất kỳ (Stations, P, gamma / N)"] --> B["Kiểm tra Ràng buộc: validate_network_constraints()"]
    B --> C["Tầng 1: Operational Laws & Anti-bugging (MỌI mạng)"]
    C --> D{"Phân loại mạng để chọn Analytical Oracle (Tầng 2)"}
    D -->|"Mạng mở, K_i = inf"| E["Open Jackson Solver (Traffic Eq + Product-form)"]
    D -->|"Mạng đóng, K_i >= N"| F["Closed MVA Solver (Slide pe5)"]
    D -->|"Mạng hữu hạn nhỏ"| G["Exact CTMC Solver (pi * Q = 0)"]
    D -->|"Mạng Non-Jackson lớn tùy ý"| H["Kiểm chứng Operational Laws + Suy biến về Jackson (K -> inf) + Continuity Sweep"]
    E --> I["Tầng 3 & 4: Deterministic / Trace / Degeneracy / Continuity Sweep (Slide pe7)"]
    F --> I
    G --> I
    H --> I
```

1. **Tầng 1 — Định luật Vận hành & Anti-bugging (bắt buộc cho mọi mạng):** Kiểm tra bảo toàn job toàn mạng (`100%` tuyệt đối), ràng buộc sức chứa $N_i(t) \le K_i$, sai số Flow Balance từng nút, và Định luật Little cục bộ/toàn mạng.
2. **Tầng 2 — Đối chiếu Nghiệm Giải Tích ($m = 10$ Independent Replications, 95% Student-$t$ CI):**
   * Áp dụng tiêu chuẩn kết hợp (*Hybrid Criterion* đồng bộ với [`verify_all_queues.py`](../tests/queue_models/verify_all_queues.py)): Đạt nếu $X_{\text{theory}} \in [\text{CI}_{\text{low}}, \text{CI}_{\text{high}}]$ hoặc sai số tương đối $\le 5\%$ (với $X_{\text{theory}} = 0$: sai số tuyệt đối $\le 0.005$).
   * 6 kịch bản đại diện:
     * `NET1_tandem_3stage`: $M/M/1 \to M/M/2 \to M/M/\infty$ (Định lý Burke).
     * `NET2_dag_split_merge`: Mạng DAG phân nhánh 0.6/0.4 và hội tụ.
     * `NET3_self_feedback`: Trạm đơn $M/M/1$ có self-feedback $p_{11} = 0.4$.
     * `NET4_cycle_feedback`: Mạng 3 trạm có chu trình phản hồi $1 \to 2 \to 3 \to 1$ ($p_{31} = 0.3$) và 2 nguồn đến ngoài.
     * `NET5_finite_loss_ctmc`: Mạng hữu hạn Non-Jackson $M/M/1/3 \to M/M/1/3$ đối chiếu nghiệm CTMC 16 trạng thái.
     * `NET6_closed_mva`: Mạng đóng Central Server (CPU + Disk1 + Disk2 + Think, $N=6$) đối chiếu MVA chính xác.
3. **Tầng 3 — Kiểm thử Tất định, Trace, Biên & Suy biến (Slide `pe7` #1, #4, #5, #6, #9):**
   * `N-T1`: Chặn 5 lỗi vi phạm constraint (`sum(P) > 1`, $\rho(P)=1$, $\rho_i \ge 1$, mạng đóng $K < N$, wrap-around `LadderQueue`).
   * `N-T4/T6`: Mạng 2 trạm tất định 1 job qua 1 vòng feedback cố định — khớp tay 100%.
   * `N-T5`: Trace số chặng `E_hops` và bảo toàn nhân quả.
   * `N-T9-D1/D2/D3`: Suy biến tắt feedback ($p_{\text{fb}} = 0 \equiv$ Tandem), suy biến về trạm đơn ($p_{11} = 0 \Rightarrow E[R_{\text{net}}] = E[r_1]$), và mạng chia nhánh đối xứng 50/50.
4. **Tầng 4 — Quét Tính Liên Tục Cấp Mạng (Slide `pe7` #8):**
   * `N-T8-A`: Quét xác suất feedback $p_{\text{fb}} \in \{0.0, 0.2, 0.4, 0.6\}$.
   * `N-T8-B`: Quét tốc độ đến ngoài $\gamma \in \{0.20, 0.40, 0.60, 0.75\}$ trên mạng chu trình phản hồi 2 trạm.

---

## 5. Hướng Dẫn Chạy & Xem Kết Quả

```bash
# 1. Unit test nhanh cho 7 kịch bản mạng hàng đợi
python3 -m unittest discover tests/queue_networks

# 2. Chạy toàn bộ hệ thống kiểm chứng 4 tầng (xuất báo cáo Markdown & CSV)
python3 -m tests.queue_networks.verify_queue_networks
```

* Báo cáo định lượng chi tiết: [`tests/results/network_verification_results.md`](../tests/results/network_verification_results.md)
* Dữ liệu thô CSV: [`tests/results/network_verification_results.csv`](../tests/results/network_verification_results.csv)

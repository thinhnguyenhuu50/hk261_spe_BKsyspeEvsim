# Zalo bot bất đồng bộ trên Raspberry Pi 4 – Trả lời câu hỏi thiết kế

> Simulator: package [`zalobot_sim/`](../zalobot_sim/README.md). Số liệu trong file lấy từ `results/*.csv`:
> 5 lần lặp, mỗi lần 900 s thời gian ảo, kèm khoảng tin cậy 95%.
> Giá trị tham số dưới đây là **giả định ban đầu**. Cần thay bằng số đo trên Pi thật (xem phần Project verification).

## 0. Hệ thống và ánh xạ sang hàng đợi

**Use case.** Bot viết bằng Python (asyncio), chạy trên Raspberry Pi 4, là thành viên của khoảng 30 nhóm chat Zalo (lớp học, CLB). Bot nhận **mọi** tin nhắn qua webhook:

| Lớp tin | Tỉ lệ | Bot làm gì |
|---|---|---|
| chat thường | 50% | chỉ ghi log vào SQLite (dữ liệu cho `/tomtat`) |
| `/help` | 5% | trả lời văn bản cố định |
| `/tra <từ khoá>` | 25% | 1 truy vấn SQLite cục bộ (lịch, thông báo, FAQ) |
| `/ask <câu hỏi>` | 15% | gọi Cloud LLM API |
| `/tomtat` | 5% | 2 truy vấn DB **song song** (`asyncio.gather`: lịch sử chat + hồ sơ nhóm), sau đó gọi LLM |

Những phần **bổ sung** so với ý tưởng ban đầu để phủ đủ 6 mô hình: lệnh `/tomtat` (gather, chuỗi DB → LLM), ghi log mọi tin (một writer), giới hạn slot LLM không cho chờ, hàng đợi gửi reply có giới hạn.

**Ánh xạ 6 mô hình (baseline)**

| Trạm | Thành phần thật | Mô hình | Tham số baseline | Lý do chọn mô hình |
|---|---|---|---|---|
| zalo-platform | Server Zalo đẩy webhook tới Pi | M/M/∞ | trễ TB 0.3 s | Cloud co giãn: mỗi tin trễ độc lập, không tranh chấp |
| ingress-dispatcher | `asyncio.Queue(maxsize=K)` + 1 coroutine phân loại lệnh | M/M/1/K | K = 20, 20 ms | Hàng đầy thì bỏ tin |
| sqlite-writer | 1 kết nối ghi SQLite (WAL) trên thẻ SD | M/M/1 | 25 ms | SQLite chỉ cho 1 writer, hàng chờ không giới hạn |
| db-read-pool | Pool c kết nối đọc SQLite | M/M/c | c = 2, 150 ms | Chờ FIFO để lấy kết nối |
| llm-api | Semaphore n slot, kiểm tra không chặn | M/M/n/n | n = 4, 2.5 s, timeout 15 s, lỗi 1% | Hết slot thì trả "bot đang bận" ngay, không chờ |
| reply-sender | c worker gọi API gửi tin của Zalo + outbox K | M/M/c/K | c = 4, K = 50, 200 ms | Giới hạn tốc độ gửi và RAM |

**Sơ đồ (vẽ lại bằng draw.io).** 8 khối: Nhóm Zalo, zalo-platform, ingress-dispatcher, bot-core và 4 trạm còn lại. Các mũi tên:

1. Nhóm Zalo → zalo-platform → ingress-dispatcher → bot-core.
2. bot-core → sqlite-writer (nét đứt: gửi rồi không chờ, áp dụng cho mọi tin).
3. bot-core ⇄ db-read-pool (request/reply); bot-core ⇄ llm-api (request/reply hoặc "bận").
4. bot-core → reply-sender → Nhóm Zalo.
5. Mũi tên "drop" từ ingress-dispatcher và reply-sender về Nhóm Zalo (tin bị mất).

**Cơ chế bất đồng bộ (mục 5.1 của đề)**

| Yêu cầu | Bot thật | Simulator |
|---|---|---|
| Event queue | Event loop của asyncio | LadderQueue của `BkSysCoEventLoop` |
| Lập lịch task không chặn | Mỗi lệnh một `create_task`; dispatcher lấy tin kế tiếp ngay | `ZaloBotCoreLP.handle_event` gọi `create_task` |
| Báo hoàn tất | `await` HTTP/DB | `asyncio.Future`, resolve khi sự kiện `JOB_DONE`/`JOB_REJECTED` về |
| Đồng bộ, nhân quả | – | Đồng hồ ảo chỉ tiến khi không còn coroutine sẵn sàng; trace phải có 0 vi phạm thứ tự |
| Vòng đời task | Timeout, huỷ request, lỗi API | Sự kiện `LLM_TIMEOUT` → exception + `JOB_CANCEL` giải phóng slot; lỗi 1% → exception; `gather` cho `/tomtat` |

**Vì sao cần bất đồng bộ** (ước lượng giải tích, không mô phỏng): nếu bot xử lý tuần tự từng tin và gọi LLM kiểu chặn, mỗi tin tốn trung bình ≈ 0.7 s. Như vậy bot chỉ chịu được ≈ 1.4 msg/s; ở 5 msg/s thì ρ ≈ 3.5 và khoảng 70% tin bị bỏ ở hàng vào. Bản bất đồng bộ ở cùng tải chỉ làm dispatcher bận 10%.

---

## Section 1 - Performance Metrics

### What is the 1st metric?

**Thời gian phản hồi đầu-cuối (end-to-end response time)** của lệnh: từ lúc thành viên gửi lệnh trong nhóm đến lúc reply về tới nhóm. Đo theo từng lớp lệnh, chỉ số chính là **p95** (kèm giá trị trung bình).

### With the 1st metric, how you measure it? Give it short 1 sentence answer

Mỗi tin mang dấu thời gian gửi `t_sent`, khi reply tới nhóm thì ghi `t_reply`; RT = `t_reply − t_sent` (thời gian ảo), lấy p95 trên các lệnh được trả lời thành công trong cửa sổ đo [warm-up, horizon].

### What is the "good" value of the 1st metric?

| Lớp lệnh | Giá trị tốt | Lý do |
|---|---|---|
| `/help`, `/tra` (không dùng LLM) | p95 ≤ 2 s | Người chat cảm nhận là "tức thì" |
| `/ask`, `/tomtat` (dùng LLM) | p95 ≤ 10 s | Chấp nhận được khi bot hiện trạng thái "đang soạn" |

### Propose a scenarios or example mesurement of your system. You need to demonstrate the impactness or significant of that metric?

Kịch bản **giờ cao điểm**: tải tăng từ 5 lên 35 msg/s (sweep λ, n = 4).

| λ (msg/s) | 5 | 20 | 25 | 30 | 35 |
|---|---|---|---|---|---|
| p95 `/tra` (s) | 1.45 | 1.56 | 1.72 | **2.24** | **4.31** |
| ρ của DB pool | 0.13 | 0.53 | 0.66 | 0.79 | 0.92 |
| p95 `/ask` (s) | 8.0 | 8.0 | 8.3 | 8.0 | 8.4 |

- p95 `/tra` gần như phẳng tới λ = 25, rồi **tăng gấp đôi** khi tải chỉ tăng thêm 17% (30 → 35). Metric này cho thấy điểm gãy của DB pool (c = 2) và vượt ngưỡng 2 s từ λ ≈ 30.
- p95 `/ask` đứng yên ≈ 8 s vì trạm LLM là hệ mất (không có hàng chờ): quá tải thì request **bị từ chối** chứ không chậm đi. Chỉ nhìn RT sẽ bỏ sót vấn đề, nên cần thêm metric 2.

### What is the 2nd metric?

**Tỉ lệ lệnh không được phục vụ (loss ratio)**: phần lệnh không nhận được câu trả lời thật. Lệnh bị tính là mất khi bị bỏ ở hàng vào (M/M/1/K đầy), LLM hết slot (chặn Erlang-B), LLM timeout hoặc lỗi, hay outbox đầy (M/M/c/K).

### With the 2nd metric, how you measure it? Give it short 1 sentence answer

Gán kết quả cuối cho từng lệnh và tính `loss = 1 − số lệnh "answered" / tổng số lệnh` trong cửa sổ đo; xác suất chặn LLM được đo riêng bằng số request bị từ chối chia cho số request tới trạm LLM.

### What is the "good" value of the 2ndmetric?

- Loss tổng ≤ 1% ở tải baseline, ≤ 5% ở giờ cao điểm.
- Chặn LLM ≤ 1%. Có một sàn ≈ 0.4% không tránh được: lỗi API 1% nhân với 40% số lệnh dùng LLM.

### Propose a scenarios or example mesurement of your system. You need to demonstrate the impactness or significant of that metric?

Kịch bản **cấu hình hiện tại n = 4 slot LLM**, λ = 5 msg/s (sweep n):

| Số slot LLM n | 2 | **4 (hiện tại)** | 6 | **8** | 10 |
|---|---|---|---|---|---|
| Chặn LLM (mô phỏng) | 47.7% | **15.3%** | 3.5% | 0.42% | 0% |
| Chặn LLM (Erlang-B, a = 2.5) | 47.2% | 15.0% | 2.8% | 0.31% | 0.02% |
| Loss tổng | 19.5% | **6.6%** | 1.8% | **0.60%** | 0.40% |

- Với cấu hình hiện tại, cứ khoảng 6 câu `/ask` thì 1 câu nhận "bot đang bận". RT vẫn "đẹp" (8 s) nhưng người dùng không được phục vụ.
- Tăng n lên 8 giảm loss 11 lần (6.6% → 0.6%) mà không đổi phần cứng. Khi tải gấp đôi (λ = 10), n = 8 chỉ đạt 3.6%; cần n = 12 để về 0.59%.

### What is the 3rd metric?

**Hệ số sử dụng ρ (utilization) của từng trạm**, tập trung vào trạm cổ chai trong các trạm có hàng chờ (writer, DB pool, sender).

### What is the "good" value of the 3rd metric?

- Trạm có hàng chờ (M/M/1, M/M/c, M/M/1/K, M/M/c/K): **ρ ≤ 0.7**, để dư 30% cho đột biến. Từ ρ > 0.8 trở lên là vùng nguy hiểm vì thời gian chờ tăng theo 1/(1 − ρ).
- Trạm mất (LLM, M/M/n/n): ρ chỉ để tham khảo chi phí; mục tiêu thật là chặn ≤ 1% (metric 2).

### With the 3rd metric, how you measure it? Give it short 1 sentence answer

ρ = tích phân theo thời gian của số server đang bận / (c × độ dài cửa sổ đo); riêng M/M/∞ báo cáo số server bận trung bình (bằng L).

### Propose a scenarios or example mesurement of your system. You need to demonstrate the impactness or significant of that metric?

Kịch bản **tìm cổ chai khi số nhóm tăng** (λ tăng):

| λ (msg/s) | 5 | 25 | 30 | 35 | ρ = 1 tại |
|---|---|---|---|---|---|
| ρ DB pool (c = 2) | 0.13 | 0.66 | 0.79 | **0.92** | λ ≈ 38 |
| ρ SQLite writer | 0.12 | 0.63 | 0.75 | 0.88 | λ = 40 |
| ρ reply-sender (c = 4) | 0.12 | 0.62 | 0.75 | 0.87 | λ = 40 |
| ρ ingress (K = 20) | 0.10 | 0.50 | 0.60 | 0.70 | λ = 50 |
| W tại DB pool (s) | 0.16 | 0.29 | 0.44 | **1.10** | |

- ρ chỉ ra DB pool là cổ chai đầu tiên. Khi ρ_DB tăng từ 0.66 lên 0.92, thời gian ở DB tăng gần 4 lần (0.29 → 1.10 s) và kéo p95 `/tra` vượt 2 s (metric 1).
- Theo quy tắc ρ ≤ 0.7, cấu hình hiện tại chịu an toàn khoảng 25 msg/s. Muốn hơn thì tăng c của DB pool trước, sau đó ghi log theo lô để giảm tải writer.

---

## System parameters

### 1st constant:

**Thời gian phản hồi trung bình của Cloud LLM API, 1/μ_LLM = 2.5 s** (cùng tỉ lệ lỗi 1%). Giá trị do nhà cung cấp quyết định (mạng + suy luận), bot không đổi được. Nó quyết định p95 `/ask` ≈ 8 s và tải LLM a = λ_LLM × 2.5 Erlang.

### 2nd constant:

**SQLite chỉ có 1 writer, mỗi lần ghi trung bình 25 ms trên thẻ SD của Pi 4.** Đây là giới hạn của phần cứng và kiến trúc DB. Trạm này là M/M/1 với μ = 40 ghi/s, và vì mọi tin đều được ghi log nên 40 msg/s là trần cứng của cả hệ thống.

### 1st parameter/argument:

**Tốc độ đến λ** (msg/s, tính trên tất cả các nhóm). Đây là tham số workload chính, baseline 5 msg/s (`--lam`).

### 2nd parmeter/arguments:

**Số slot LLM đồng thời n**: kích thước semaphore, bị giới hạn bởi gói API và RAM. Baseline 4 (`--llm-slots`).
Các tham số khác giữ cố định: DB pool c = 2, ingress K = 20, sender c = 4 / K = 50, timeout LLM 15 s, tỉ lệ các lớp lệnh.

### 1st variable:

**Số job trong mỗi trạm, N_i(t)** (đang chờ và đang phục vụ), ví dụ độ dài hàng chờ của DB pool hay hàng ghi log. Giá trị đổi theo từng sự kiện; lấy trung bình theo thời gian sẽ ra L và Lq.

### 2nd variable:

**Số slot LLM đang bận, B(t).** Khi B(t) = n thì request mới bị từ chối; tỉ lệ thời gian có B = n chính là xác suất chặn (Erlang-B, theo tính chất PASTA).

---

## Study factor

### What is the 1st system factor which need to stuy?

**Tốc độ đến λ** (msg/s): tải từ các nhóm chat.

### What are the primary performance metrics (responses)?

p95 RT của `/tra` và `/ask` (metric 1), loss ratio và xác suất chặn LLM (metric 2), ρ của từng trạm (metric 3).

### What is the factor's operational range?

1 – 35 msg/s, gồm 9 mức: 1, 2, 5, 10, 15, 20, 25, 30, 35, chạy với n = 4 và n = 8, mỗi điểm 5 lần lặp. Trên khoảng 38 msg/s, DB pool (c = 2) có ρ ≥ 1 nên hệ không còn trạng thái dừng.

### What is the current production baseline?

λ = 5 msg/s vào giờ cao điểm (khoảng 30 nhóm hoạt động); trung bình cả ngày ≈ 1 msg/s.

### What is the 2nd system factor which need to stuy?

**Số slot LLM đồng thời n.**

### What are the primary performance metrics (responses) ?

Xác suất chặn LLM và loss ratio (metric 2); ρ_LLM, đại diện cho chi phí API và RAM (metric 3); p95 `/ask` (metric 1).

### What is the factor's operational range?

2 – 16 slot, gồm 7 mức: 2, 4, 6, 8, 10, 12, 16, xét ở λ = 5 và λ = 10.

### What is the current production baseline?

n = 4 (đặt theo số lõi của Pi 4).

### Nhân tố 3 (tuỳ chọn): tỉ lệ lệnh dùng LLM p_LLM

Khoảng 0.05 – 0.40, baseline 0.20. Kết quả: loss lần lượt 0.17% → 0.9% → **6.6%** → 17.8% → 33.4%. Nhân tố này có tác động ngang λ vì tải LLM a = λ · p_LLM · 2.5. Khi người dùng chuyển sang dùng `/ask` nhiều hơn, cần tăng n tương ứng.

**Nhận xét sơ bộ:** n là nhân tố mạnh nhất với loss; λ là nhân tố mạnh nhất với RT và ρ. Hai nhân tố tương tác với nhau: để giữ chặn ≤ 1%, n phải tăng theo λ · p_LLM.

---

## Project verification

### How to verify your project correctness?

Kiểm tra ở ba tầng:

1. **Từng trạm so với lý thuyết** (component test): cho mỗi mô hình chạy riêng với nguồn Poisson, so ρ, L, W, P_block với công thức đóng.
2. **Bất biến của toàn mạng** (logical consistency, trace analysis): bảo toàn số job, cân bằng luồng giữa các LP, định luật Little, thứ tự thời gian của trace, vòng đời task/future, kết quả lặp lại theo seed.
3. **Validation với bot thật**: đo trên Pi rồi so với simulator ở cùng tham số (xem các câu dưới).

### What is the behaviors of your real system?

- Zalo đẩy từng tin tới webhook trên Pi. Trễ mạng ngẫu nhiên nên tin có thể đến lệch thứ tự.
- Handler webhook `put_nowait` tin vào hàng đợi K = 20, đầy thì bỏ. Một coroutine dispatcher phân loại lệnh, đẩy log vào hàng ghi SQLite, `create_task` cho lệnh, rồi lấy tin tiếp theo ngay.
- Các task chạy xen kẽ trên một event loop:
  - `/tra` chờ kết nối đọc (pool 2);
  - `/ask` thử lấy slot LLM: hết slot thì trả "bot đang bận", quá 15 s thì huỷ request, lỗi 429/5xx thì trả thông báo lỗi;
  - `/tomtat` chạy 2 truy vấn bằng `gather`.
- Reply được `put_nowait` vào outbox (K = 50); 4 worker gửi qua API của Zalo.

### What is the behaviours of your simulated system?

| Bot thật | Simulator |
|---|---|
| Tin nhắn | `Job` mang `ChatMessage` (thời điểm gửi, lớp lệnh) |
| Server Zalo, hàng đợi, pool, semaphore, outbox | 6 LP trạm (`stations.py`); mỗi trạm là M/M/c/K với c, K tương ứng |
| Thời gian mạng, DB, LLM | Thời gian phục vụ phân phối mũ, trôi theo đồng hồ ảo (không phụ thuộc giờ thật) |
| `create_task`, `await`, `gather` | Dùng thật trong `ZaloBotCoreLP`; future được resolve khi sự kiện `JOB_DONE`/`JOB_REJECTED` tới |
| `asyncio.timeout(15)` | Tự gửi sự kiện `LLM_TIMEOUT` sau 15 s ảo → exception + `JOB_CANCEL` giải phóng slot |
| Người dùng nhận reply | `ZaloGroupsLP` ghi `t_reply` |

Simulator **không** mô hình nội dung tin nhắn, tranh chấp CPU giữa các coroutine, hay mất mạng kéo dài.

### Which indicators that involved in prove your simulation run correctly?

| Chỉ số | Ngưỡng đạt |
|---|---|
| Sai số tương đối của ρ, L, W ở 6 trạm so với công thức | ≤ 5% (hoặc giá trị lý thuyết nằm trong CI 95%) |
| P_block (M/M/1/K, M/M/n/n, M/M/c/K) so với công thức | Sai số tuyệt đối ≤ 0.005 |
| Bảo toàn: số đến = từ chối + hoàn tất + huỷ + còn lại | Bằng nhau tuyệt đối |
| Cân bằng luồng: request DB = `/tra` + 2 × `/tomtat`; request LLM = `/ask` + `/tomtat` | Bằng nhau tuyệt đối |
| Định luật Little L = λ_eff · W ở mỗi trạm | Sai ≤ 3% |
| Số vi phạm thứ tự thời gian trong trace | 0 |
| Task tạo ra = task kết thúc; future còn treo sau drain; số timeout = số lệnh huỷ | Bằng / 0 / bằng |
| Cùng seed thì cùng kết quả | Giống hệt |
| RT trung bình `/help`, `/tra` so với tổng W lý thuyết của các trạm trên đường đi | Sai ≤ 5% |

### What is the work you perform to measure the correctness of the simulated system?

1. `python -m zalobot_sim validate`: 6 trạm × 3 lần lặp × 20 000 lượt đến (các trạm có hàng chờ chạy ở ρ = 0.75 – 0.9), cộng 2 lần chạy toàn mạng baseline 1 800 s. Tổng 54 kiểm tra, kết quả lưu ở `results/validation.csv`.
2. `python -m unittest discover -s tests`: 16 test (công thức, thống kê, timeout huỷ đúng slot, gather, seed).
3. Kiểm tra chính framework: có test chứng minh `BkSysCoEventLoop` gốc làm task phản ứng trễ (t = 50 thay vì t = 1), và LadderQueue gốc trả sự kiện t = 1025.5 trước t = 5.5 khi bucket quấn vòng. Vì vậy simulator dùng `SimEventLoop` đã tránh hai lỗi này.
4. Validation với bot thật (Phase 2–3):
   - ghi log dấu thời gian ở mỗi chặng trên Pi (nhận webhook, vào/ra hàng đợi, gọi DB/LLM, gửi reply) trong 1 giờ cao điểm;
   - ước lượng λ và thời gian phục vụ trung bình của từng trạm, đưa vào `--config`;
   - so RT (p95, mean), loss và ρ đo được với kết quả mô phỏng.

### What is the expected outcome of the correctnes measurement?

- **Verification:** 54/54 kiểm tra PASS. Kết quả hiện tại:
  - sai số tương đối lớn nhất 2.7% (P_block của M/M/1/K);
  - Erlang-B: 0.150 mô phỏng so với 0.150 lý thuyết;
  - 0 vi phạm nhân quả.
- **Sai lệch có giải thích:** trong mạng, Wq của DB (4.8 ms) cao hơn công thức M/M/c (2.6 ms). Lý do là `/tomtat` gửi 2 truy vấn cùng lúc, nên DB nhận yêu cầu theo lô thay vì Poisson. Đây là hành vi thật, không phải lỗi.
- **Validation với Pi:** kỳ vọng RT trung bình sai ≤ 15%, loss sai ≤ 2 điểm phần trăm, và cùng xu hướng, cùng điểm gãy. Nếu lệch nhiều hơn, xem lại giả định phân phối mũ; thời gian LLM thường lệch phải nên nên thử phân phối lognormal.

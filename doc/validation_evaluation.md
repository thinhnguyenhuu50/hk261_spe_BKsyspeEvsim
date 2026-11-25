# Verification, validation và đánh giá

Tài liệu gồm ba phần:

1. Verification: bộ mô phỏng có hiện thực đúng mô hình trong `design.pdf` không ("are we building the system right?").
2. Validation: mô hình và kết quả có phản ánh đúng hệ thống cần đánh giá không ("are we building the right system?").
3. Đánh giá: trả lời hai goal G1, G2 bằng các thí nghiệm ở `experiments.md`.

Số liệu lấy từ `results/*.csv` (`python -m shopbot_sim experiments`, `python -m shopbot_sim validate`). Ký hiệu "± h" là nửa độ rộng CI 95%; "gt" là giá trị giải tích.

## 1. Verification

### 1.1. Sáu mô hình hàng đợi đơn

Lớp `QueueStationLP` và 6 lớp con trong `bkitevsim/models/queueing.py` được kiểm bằng hai bộ test có sẵn của nhóm:

- `tests/queue_models/test_*.py`: 8 unit test, đều đạt.
- `tests/queue_models/verify_all_queues.py`: 18 kịch bản × 10 seed, kèm các test suy biến và test liên tục. Chi tiết ở `tests/results/verification_results.md`.

Mạng của chatbot chỉ dùng ba mô hình mà thiết kế yêu cầu: `MM1Station` cho Classifier và Write Database, `MMcStation` cho LLM và Read Database, `MMInfStation` cho Reply. Bộ mô phỏng gọi thẳng các lớp này, không sao chép hay sửa chúng.

### 1.2. Bộ mô phỏng mạng (`tests/test_shopbot_sim.py`, 16 test, đều đạt)

| Kỹ thuật (Jain ch. 25, slide pe7) | Hiện thực | Kết quả |
| --- | --- | --- |
| Mô hình tất định và trường hợp đơn giản | Mọi service time bằng giá trị trung bình; phát lại một trace tin cố định | Một câu hỏi S2 hiện đúng tại t₀ + 0,02 + 2 + 0,3 = t₀ + 2,32 s. Câu hỏi S3 đọc 2 lần hiện tại t₀ + 7,72 s. Lỗi LLM cho thông báo lỗi tại t₀ + 2,32 s. Hai câu hỏi cùng lúc với c_LLM = 1 chờ đúng FCFS. Tất cả khớp tính tay tới 10⁻⁷ s. |
| Hành vi non-blocking | Trace cố định | Tin thường gửi lúc 1,5 s được lưu lúc 1,57 s, trong khi câu hỏi gửi lúc 1,0 s vẫn đang ở LLM: bot không chờ. Với c_LLM = 1, khi Q1 rời LLM để đọc database thì Q2 được phục vụ ngay: server LLM được trả lại đúng như mục 1.2.2 của thiết kế. |
| Vòng đời task (đề bài mục 5.1) | Timeout tùy chọn, hủy cuối lần chạy | Timeout ảo 1 s: job LLM bị rút (`JOB_CANCEL`) và server được giải phóng. Câu hỏi còn dở tại `end_time` bị `task.cancel()`, rồi job của nó được rút khỏi trạm. Bảo toàn vẫn đúng trong cả hai trường hợp. |
| Trace và nhân quả | `python -m shopbot_sim demo` in luồng sự kiện; `TraceChecker` kiểm mọi Event được giao | Không có Event nào được giao với timestamp nhỏ hơn Event trước đó |
| Anti-bugging (mọi lần chạy) | `metrics.verification_checks` | Từng trạm: đến = xong + hủy + còn lại, không có job bị từ chối. Từng tin: được phân loại một lần, ghi một lần. Từng câu hỏi: đúng một lần hiện câu trả lời hoặc lỗi. Số lời gọi LLM và số lần đọc ghi trên tin bằng số job các trạm đã xong. Số job bot còn chờ bằng số job còn trong trạm. |
| Suy biến | q = 0; p = 0 | q = 0: LLM, Read, Reply không nhận job nào. p = 0: không có lần đọc nào, không có câu hỏi S3. |
| Độc lập seed và tái lập | Cùng seed, khác seed | Cùng seed cho kết quả giống hệt; khác seed cho kết quả khác |
| So với giải tích (nhanh) | 1 lần chạy, cửa sổ 4 000 s | E[R_S2], E[R_S3] và U của 4 node hữu hạn server lệch dưới 5% |

### 1.3. Lỗi của bkitevsim đã sửa trong framework

Các lỗi dưới đây được sửa trực tiếp trong `bkitevsim/queues/ladder_queue.py` và `bkitevsim/core/logical_coProcess.py`. Mỗi lỗi có test hồi quy trong `tests/test_bkitevsim_fixes.py` (13 test). Trên mã gốc, 11 test thất bại: 9 test báo sai, 2 test treo và bị watchdog dừng sau 20 s. Với bản đã sửa, cả 13 đều đạt.

| Lỗi trong mã gốc | Hậu quả | Cách sửa |
| --- | --- | --- |
| `LadderQueue` lấy bucket `int(t/width) % 1024` | Sau 1 024·width giây, Event ra khỏi hàng đợi sai thứ tự. Ví dụ 3 000 Event trong 20 000 s với width 1,0: 833 lần đảo thứ tự. | Chỉ số bucket tuyệt đối `int(t // width)`, không còn vòng; thứ tự đúng với mọi width |
| `BkSysCoEventLoop` chỉ nhường asyncio 3 vòng rồi tăng đồng hồ ảo | Coroutine cần nhiều vòng hơn gửi Event với timestamp muộn. Ví dụ phản ứng tại t = 1 cần 8 vòng bị ghi t = 5,0. | Đồng hồ ảo chỉ tăng khi asyncio không còn coroutine nào chạy được (`_coroutines_runnable`) |
| Mỗi LP chỉ có một trạng thái chờ | Một coroutine kết thúc trong khi coroutine khác của cùng LP còn chờ, hoặc một coroutine chờ một future thường: LP bị coi là "ready" mãi và đồng hồ không bao giờ tăng (treo) | Quyết định tăng đồng hồ dựa trên hàng đợi của asyncio, không dựa vào cờ trạng thái của LP |
| `wait_for(timeout)` và `wait_for_multiple(timeout)` tính bằng giây thực; nhánh timeout của `wait_for` còn gọi tên không tồn tại (`EVENT_TIMEOUT_ERROR`) | Vi phạm yêu cầu tách thời gian mô phỏng khỏi thời gian thực (mục 5.1 của đề); timeout làm chương trình lỗi `NameError` | Timeout là bộ hẹn giờ theo thời gian ảo của bộ lập lịch, ném `TIMEOUT_ERROR`. Bộ hẹn giờ bị hủy không kéo đồng hồ tới hạn chót. |
| `wait_for_multiple` trả về cùng một Event hai lần; `wait_for` bỏ qua Event đã được đệm trước khi gọi | Coroutine xử lý trùng hoặc chờ mãi | Event đã giao cho coroutine đang chờ thì bị xóa khỏi bộ đệm; `wait_for` lấy Event trong bộ đệm trước |
| Thông báo cuối lần chạy bị đảo ("All LPs terminated" khi vẫn còn LP chờ) | Log gây hiểu nhầm | Phân biệt ba trường hợp: mọi LP đã kết thúc, đã tới `end_time`, LP bị kẹt |

Sửa framework không làm đổi kết quả của nhóm:

- 4 cấu hình của `shopbot_sim` cho kết quả giống hệt từng chữ số trước và sau khi sửa: mặc định, λ = 6,5, c_LLM = 7 với seed khác, và có timeout.
- Kết quả của 8 test 6 mô hình đơn, test T9-D3b (chạy tới 12 000 s) và các ví dụ `scenarios`, `apps` cũng không đổi.
- Lý do: các lần chạy trước đó đã né những lỗi này bằng cách làm vòng trong `shopbot_sim`. Lớp con `ShopEventLoop` tự giữ đồng hồ và chọn bucket width theo `end_time`; các phiên chat cùng kết thúc tại horizon. Nay các cách làm vòng đó đã được bỏ: `ShopEventLoop` chỉ còn bộ kiểm tra nhân quả và `asyncio.Runner`.
- Timeout của lời gọi LLM vẫn là Event tự gửi (`CALL_TIMEOUT`), vì bot chờ future của trạm chứ không dùng `wait_for`.

### 1.4. Kiểm tra trên toàn bộ dữ liệu thí nghiệm

200 lần chạy của E1 – E5 xử lý tổng cộng 110,4 triệu Event:

- 0 lần vi phạm nhân quả;
- mọi phép kiểm tra bảo toàn đều đạt;
- không tin nào bị bỏ dở hay bị hủy khi lần chạy kết thúc;
- mỗi lần chạy ở λ = 5 có khoảng 50 000 tin.

## 2. Validation

Hệ thống chưa được triển khai, nên không có số đo thực. Hai nguồn so sánh (slide pe7) là:

- kết quả lý thuyết: mạng Jackson, giải bằng traffic equations cộng công thức M/M/1, M/M/c (Erlang C) và M/M/∞ trong `shopbot_sim/analytic.py`;
- trực giác chuyên gia về chiều biến đổi của các metric.

### 2.1. Giả định và đầu vào

| Giả định (mục 1.2.3 của thiết kế) | Kiểm tra | Kết quả |
| --- | --- | --- |
| Dòng tin Poisson với rate λ | Khoảng cách giữa các tin; số tin trong một khoảng | Hệ số biến thiên ≈ 1,0. Số tin trong 20 s có trung bình 20,2 và phương sai 21,4 (Poisson: 20 và 20). |
| Service time exponential | Ở mỗi node, E[r] − E[w] so với 1/µ (cấu hình mặc định) | Khớp 1/µ ở cả 5 node, sai lệch ≤ 0,2% (LLM đo 2,003 s, Read 0,2004 s) |
| FCFS, hàng đợi không giới hạn | Số job bị từ chối | 0 trong mọi lần chạy |
| Định tuyến q, p, f không đổi | Tỉ lệ đo được so với tỉ lệ chính xác | Ở V1: tỉ lệ câu hỏi lỗi đo 0,0201 ± 0,0008, chính xác 0,0198 (gấp khoảng 2f, không phải f như Bảng 1.1). Số lần đọc của câu hỏi S3 đo 1,986 ± 0,011, chính xác 1,980. |
| Câu hỏi nhường server LLM khi đi đọc database | Test tất định ở mục 1.2 | Đúng |

### 2.2. So với lời giải giải tích

Lệnh `python -m shopbot_sim validate` chạy 5 trường hợp, mỗi trường hợp 10 lần lặp, cửa sổ đo 10 000 s. Một metric đạt khi giá trị giải tích nằm trong CI 95%, hoặc khi sai số tương đối ≤ 5% (cùng tiêu chí với bộ kiểm chứng 6 mô hình đơn). Bảng dưới trích các metric chính; đủ 12 metric có trong `results/validation.csv`.

| Trường hợp | E[R_S2] (s) | E[R_S3] (s) | E[T_err] (s) | U_LLM |
| --- | --- | --- | --- | --- |
| V1 mặc định (λ = 5, c_LLM = 8) | 2,644 ± 0,048 (gt 2,656) | 7,63 ± 0,11 (gt 7,68) | 33,3 ± 1,4 (gt 33,7) | 0,742 ± 0,008 (gt 0,743) |
| V2 tải nhẹ (λ = 2) | 2,345 ± 0,017 (gt 2,322; +1,0%) | 6,68 ± 0,06 (gt 6,68) | 86,7 ± 5,8 (gt 84,2) | 0,296 ± 0,003 (gt 0,297) |
| V3 tải nặng (λ = 6) | 3,78 ± 0,12 (gt 3,88) | 11,0 ± 0,4 (gt 11,3) | 28,2 ± 1,5 (gt 28,1) | 0,888 ± 0,007 (gt 0,891) |
| V4 c_LLM = 7 | 3,36 ± 0,10 (gt 3,44) | 9,78 ± 0,28 (gt 10,03) | 33,9 ± 1,5 (gt 33,7) | 0,847 ± 0,008 (gt 0,849) |
| V5 p = 0,6 | 4,60 ± 0,25 (gt 4,83) | 15,6 ± 0,9 (gt 16,5) | 27,2 ± 1,5 (gt 27,1) | 0,922 ± 0,010 (gt 0,924) |

Kết quả:

- **Đạt cả 11 metric thiết kế ở cả 5 trường hợp.** Duy nhất E[R_S2] của V2 có giá trị giải tích nằm ngoài CI, nhưng chỉ lệch 1,0%.
- **Định luật Little** (E[n] = λ·E[r] tại từng node) lệch dưới 0,03% ở mọi node.
- **Thời gian chờ ở LLM E[w_LLM]** chỉ được in để chẩn đoán, không tính vào kết luận: nó là hiệu của hai đại lượng nhiễu, nên CI rộng khoảng ±10%. Với seed 2026 – 2035, giá trị đo thấp hơn giải tích ở mọi trường hợp tải cao (−6,7% đến −9,8%). Riêng V4 nằm ngoài CI (1,030 ± 0,088 so với 1,121).
  - Các lần chạy dùng chung seed (common random numbers), nên sai lệch của các trường hợp tương quan với nhau.
  - Chạy lại với bộ seed độc lập 7000 – 7009 (`--seed 7000`) cho sai lệch +1,5% (V1), +4,6% (V4) và −2,9% (V5), đổi dấu và đều nằm trong CI.
  - Vậy đây là biến động thống kê, không phải sai lệch hệ thống (kỹ thuật seed independence).

Trên cả 20 cấu hình của E1 – E5, giá trị giải tích nằm trong CI 95% ở 18/20 cấu hình với E[R_S2] và 19/20 với E[R_S3]. Ba lần nằm ngoài CI là E[R_S2] ở λ = 2 và q = 0,1, E[R_S3] ở c_read = 4; cả ba chỉ lệch 1,0 – 1,6%. Với 20 CI 95%, khoảng một lần nằm ngoài là điều bình thường. Sai lệch lớn nhất là −9% tại λ = 6,5 (U_LLM = 0,96), nơi CI rộng ±13% và vẫn chứa giá trị giải tích. Các U_i, E[T_err], tỉ lệ lỗi và số lần đọc nằm trong CI ở 20/20 cấu hình, trừ U_LLM ở 19/20 (q = 0,1, lệch −1,6%).

![Mô phỏng so với giải tích](figures/fig_validation_parity.png)

### 2.3. Trực giác chuyên gia

Mọi xu hướng đều đúng chiều mong đợi:

- Thời gian phản hồi tăng khi λ, q hoặc p tăng, và giảm khi c_LLM tăng. Giảm dần khi c_LLM đã đủ lớn: từ 10 lên 12 server chỉ bớt 0,08 s.
- Thời gian phản hồi tăng vọt khi U_LLM → 1.
- c_read gần như không ảnh hưởng, vì Read Database chỉ dùng 15% công suất.
- E[T_err] tỉ lệ nghịch với số lời gọi LLM mỗi giây.

## 3. Đánh giá

### 3.1. Warm-up

![Warm-up](figures/fig_warmup.png)

Bắt đầu từ hệ rỗng:

- Ở λ = 5, số câu hỏi ở LLM đạt mức ổn định (giải tích 6,9) sau khoảng 300 s.
- Ở λ = 6,5 (U_LLM = 0,97), mất khoảng 600 – 1 000 s rồi dao động mạnh quanh 25 – 37 (giải tích 32,5); dao động lớn là đặc trưng của tải gần bão hòa.

Warm-up 1 000 s đủ cho mọi mức của thí nghiệm.

### 3.2. G1 – số server LLM cần thiết (E1, λ = 5)

![E1](figures/fig_e1_c_llm.png)

| c_LLM | U_LLM | E[w_LLM] (s) | E[R_S2] (s) | E[R_S3] (s) | Đạt cả hai ngưỡng |
| --- | --- | --- | --- | --- | --- |
| 7 | 0,846 | 1,030 | 3,36 ± 0,10 (gt 3,44) | 9,78 ± 0,28 (gt 10,03) | không |
| **8** | 0,742 | 0,311 | **2,64 ± 0,05** (gt 2,66) | **7,63 ± 0,11** (gt 7,68) | **có** |
| 10 | 0,591 | 0,042 | 2,37 ± 0,01 (gt 2,37) | 6,79 ± 0,04 (gt 6,83) | có |
| 12 | 0,493 | 0,007 | 2,32 ± 0,01 (gt 2,33) | 6,71 ± 0,04 (gt 6,71) | có |

**Kết luận G1:**

- **c_LLM = 8 là mức nhỏ nhất đạt cả hai ngưỡng** với độ tin cậy 95%. Cận trên CI là 2,69 s < 3 s và 7,74 s < 9 s.
- Với c_LLM = 7, cả hai ngưỡng đều bị vượt: 3,36 s và 9,78 s.
- Tăng lên 10 server rút E[R_S3] thêm 0,84 s (11%). Từ 10 lên 12 gần như không còn lợi: thời gian chờ ở LLM chỉ còn 0,04 s, phần còn lại là service time không tránh được (2,32 s cho S2 và 6,68 s cho S3).

### 3.3. G2 – nút thắt cổ chai và số đoạn chat tối đa (E2)

![E2: thời gian phản hồi và E(T_err)](figures/fig_e2_response.png)

![E2: mức sử dụng](figures/fig_e2_utilization.png)

| λ (tin/s) | N_chat | U_LLM | U_Write | U_Read | U_Classifier | E[R_S2] (s) | E[R_S3] (s) | E[T_err] (s) | Đạt |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 10 | 0,148 | 0,050 | 0,029 | 0,020 | 2,32 ± 0,04 | 6,61 ± 0,07 | 168 ± 15 | có |
| 2 | 20 | 0,296 | 0,100 | 0,059 | 0,040 | 2,35 ± 0,02 | 6,68 ± 0,06 | 86,7 ± 5,8 | có |
| 3 | 30 | 0,442 | 0,150 | 0,088 | 0,060 | 2,33 ± 0,02 | 6,72 ± 0,05 | 57,8 ± 2,4 | có |
| 4 | 40 | 0,592 | 0,200 | 0,117 | 0,080 | 2,39 ± 0,02 | 6,94 ± 0,04 | 43,4 ± 2,2 | có |
| 5 | 50 | 0,742 | 0,250 | 0,147 | 0,100 | 2,64 ± 0,05 | 7,63 ± 0,11 | 33,3 ± 1,4 | có |
| 5,2 | 52 | 0,769 | 0,260 | 0,153 | 0,104 | 2,74 ± 0,04 | 7,93 ± 0,14 | 32,6 ± 1,2 | có |
| **5,4** | **54** | 0,800 | 0,270 | 0,159 | 0,108 | **2,90 ± 0,05** | **8,40 ± 0,19** | 31,0 ± 1,6 | **có** |
| 5,6 | 56 | 0,829 | 0,280 | 0,165 | 0,112 | 3,06 ± 0,06 | 8,88 ± 0,21 | 30,1 ± 1,4 | không |
| 5,8 | 58 | 0,858 | 0,290 | 0,171 | 0,116 | 3,36 ± 0,10 | 9,74 ± 0,32 | 28,4 ± 0,8 | không |
| 6 | 60 | 0,888 | 0,300 | 0,177 | 0,120 | 3,78 ± 0,12 | 11,0 ± 0,4 | 28,2 ± 1,5 | không |
| 6,5 | 65 | 0,964 | 0,325 | 0,192 | 0,130 | 7,96 ± 1,01 | 23,6 ± 3,0 | 25,9 ± 1,3 | không |

**Kết luận G2:**

- **LLM là thành phần quá tải đầu tiên.** U_LLM tăng 0,149 cho mỗi tin/s và đạt 1 khi λ = 6,73 tin/s (67 đoạn chat). Khi đó Write Database mới dùng 34% công suất, Read Database 20% và Classifier 13%. Các node này chỉ bão hòa ở λ = 20, 34 và 50 tin/s.
- **Số đoạn chat tối đa là 54** (λ_max = 5,4 tin/s trên các mức của thiết kế). Ở mức này, cận trên CI của E[R_S2] là 2,95 s và của E[R_S3] là 8,59 s. Từ 56 đoạn chat trở lên, E[R_S2] vượt 3 s.
- λ_max giải tích là 5,50 tin/s (55 đoạn chat). Ngưỡng S2 bị vượt trước ngưỡng S3 (S3 vượt ở λ ≈ 5,59).
- Cấu hình hiện tại (50 đoạn chat) có khoảng 10% dư địa.
- Quá λ_max, thời gian phản hồi tăng rất nhanh: ở 65 đoạn chat, E[R_S3] = 23,6 s, gấp 3 lần mức ở 50 đoạn chat.
- **E[T_err]** = 1/(f·λ_LLM) giảm từ 168 s (10 đoạn chat) xuống 33 s ở tải mặc định và 26 s ở 65 đoạn chat. Ở tải mặc định, cứ khoảng 33 s lại có một thông báo lỗi, và 2% số câu hỏi kết thúc bằng thông báo lỗi.

### 3.4. Độ nhạy theo q, p, c_read (E3 – E5)

![Độ nhạy](figures/fig_sensitivity.png)

| Mức | U_LLM | U_Read | E[R_S2] (s) | E[R_S3] (s) | E[T_err] (s) | Đạt |
| --- | --- | --- | --- | --- | --- | --- |
| q = 0,1 | 0,244 | 0,049 | 2,29 ± 0,02 | 6,62 ± 0,09 | 104,8 ± 5,0 | có |
| q = 0,2 | 0,494 | 0,098 | 2,34 ± 0,02 | 6,77 ± 0,05 | 51,6 ± 2,1 | có |
| q = 0,3 | 0,742 | 0,147 | 2,64 ± 0,05 | 7,63 ± 0,11 | 33,3 ± 1,4 | có |
| p = 0,2 | 0,465 | 0,037 | 2,34 ± 0,01 | 5,10 ± 0,03 | 54,9 ± 2,9 | có |
| p = 0,5 | 0,742 | 0,147 | 2,64 ± 0,05 | 7,63 ± 0,11 | 33,3 ± 1,4 | có |
| **p = 0,6** | 0,922 | 0,220 | **4,60 ± 0,25** | **15,6 ± 0,9** | 27,2 ± 1,5 | **không** |
| c_read = 1 | 0,740 | 0,294 | 2,63 ± 0,03 | 7,76 ± 0,08 | 33,4 ± 1,2 | có |
| c_read = 2 | 0,742 | 0,147 | 2,64 ± 0,05 | 7,63 ± 0,11 | 33,3 ± 1,4 | có |
| c_read = 4 | 0,739 | 0,074 | 2,62 ± 0,04 | 7,55 ± 0,11 | 33,6 ± 1,3 | có |

- **p là factor nguy hiểm nhất.** Mỗi câu hỏi gọi LLM trung bình 1/(1 − (1 − f)p) lần, nên p vừa kéo dài đường đi của S3 vừa tăng tải LLM. Khi p tăng từ 0,5 lên 0,6, U_LLM tăng lên 0,92 và cả hai ngưỡng đều bị vượt (E[R_S3] = 15,6 s).
- **q tăng tải LLM tuyến tính.** Với q ≤ 0,3 hệ thống vẫn đạt; với q = 0,2, λ_max giải tích tăng lên 8,25 tin/s.
- **c_read không đáng kể.** Giảm xuống 1 lượt đọc chỉ làm E[R_S3] tăng 0,13 s; Read Database không phải nút thắt.

### 3.5. Tầm quan trọng của các factor (E6, 2⁵⁻¹ × 5 lần lặp)

![E6](figures/fig_factorial.png)

| Response | Khoảng biến thiên trên 16 cấu hình | Hiệu ứng lớn nhất (% biến thiên) | Sai số lặp lại |
| --- | --- | --- | --- |
| E[R_S3] | 5,02 – 7,77 s | p 93,2% (q_p = +0,91 s); mọi hiệu ứng khác < 1% | 0,4% |
| U_LLM | — | p 34,2%; c_LLM 26,3%; q 26,1%; λ 8,2%; tương tác ≤ 1,4% | 0,1% |
| E[R_S2] | 2,31 – 2,64 s | c_LLM 11,2%; q×p 9,2%; q 9,1%; c_LLM×q 9,0%; c_LLM×p 8,6%; p 8,4% | 7,9% |

Mọi hiệu ứng trong bảng đều có ý nghĩa: CI 95% của hiệu ứng không chứa 0.

- **E[R_S3] do p quyết định.** p đổi số vòng LLM ↔ Read Database của mọi câu hỏi S3 (1,25 lần đọc khi p = 0,2, 1,98 lần khi p = 0,5), nên ảnh hưởng ngay cả khi không ai phải chờ.
- **U_LLM gần như cộng tính theo các hiệu ứng chính**, vì U_LLM = λq·2/(c_LLM·(1 − (1 − f)p)).
- **E[R_S2] dàn đều cho nhiều hiệu ứng và tương tác.** Trong vùng khảo sát, thời gian chờ chỉ xuất hiện khi nhiều factor cùng bất lợi (c_LLM = 8 và q = 0,3 và p = 0,5). Đây là tính phi tuyến điển hình của hàng đợi.
- **Lưu ý về alias:** trong thiết kế 2⁵⁻¹, mỗi tương tác hai factor trùng với một tương tác ba factor. Ví dụ phần 7,9% ghi cho c_read×λ thực chất là c_LLM×q×p, vì c_read không ảnh hưởng câu hỏi S2.

### 3.6. Kết luận và khuyến nghị

1. **G1:** cần **ít nhất 8 lời gọi LLM đồng thời**, đúng cấu hình hiện tại. Với c_LLM = 7, cả hai ngưỡng thời gian đều bị vượt.
2. **G2:** **LLM là nút thắt cổ chai**. Hệ thống phục vụ kịp tối đa khoảng **54 – 55 đoạn chat** (λ_max ≈ 5,4 – 5,5 tin/s), dư 10% so với tải mặc định. Mất ổn định ở 67 đoạn chat.
3. **Muốn phục vụ nhiều đoạn chat hơn, tăng c_LLM.** Theo lời giải giải tích (đã được mô phỏng xác nhận), mỗi server LLM thêm nâng λ_max khoảng 0,8 tin/s (8 đoạn chat): c_LLM = 9 → 63 đoạn chat, c_LLM = 10 → 71 đoạn chat. Tăng database hay Classifier không có tác dụng.
4. **Theo dõi p và q khi vận hành.** Nếu tỉ lệ câu hỏi cần tra dữ liệu tăng lên 0,6 thì 8 server không còn đủ. Giảm số vòng đọc (ví dụ đọc đủ dữ liệu trong một lần) có tác dụng như thêm server.
5. **c_read = 1 là đủ** cho workload mặc định.

**Giới hạn của đánh giá:**

- Tham số là giả định của nhóm (mục 2.2 của thiết kế), không phải số đo.
- Service time của LLM thực thường có đuôi dài hơn phân phối exponential, nên thời gian chờ thực có thể lớn hơn. Bộ mô phỏng có thể thử phân phối khác bằng cách đổi cách sinh service time của trạm.
- Workload giả định arrival rate không đổi, không có burst.

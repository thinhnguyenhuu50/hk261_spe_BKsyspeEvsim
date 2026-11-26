# Mô tả workload

Workload là dòng tin nhắn mà khách hàng và nhân viên gửi vào nền tảng chatbot của cửa hàng. Giá trị mặc định lấy từ Bảng 2.3 của báo cáo thiết kế (`design.pdf`). Tài liệu này mô tả workload ở ba mức: tham số, loại tin và cách bộ mô phỏng sinh ra workload.

## 1. Tham số workload

| Ký hiệu | Ý nghĩa | Mặc định | Mức khảo sát (Bảng 2.4) |
| --- | --- | --- | --- |
| N_chat | Số đoạn chat hoạt động cùng lúc | 50 | 10 … 65 (theo λ) |
| λ_chat | Arrival rate của tin trong một đoạn chat (Poisson) | 0,1 tin/s | cố định |
| λ = N_chat·λ_chat | Tổng arrival rate | 5 tin/s | 1; 2; 3; 4; 5; 5,2; 5,4; 5,6; 5,8; 6; 6,5 |
| q | Tỉ lệ tin là câu hỏi `/ask` | 0,3 | 0,1; 0,2; 0,3 |
| p | Xác suất LLM cần đọc database (lặp lại sau mỗi lần đọc) | 0,5 | 0,2; 0,5; 0,6 |

Mỗi đoạn chat là một dòng Poisson độc lập. Gộp N_chat dòng Poisson cho ra một dòng Poisson có rate λ = N_chat·λ_chat. Vì vậy factor λ được thay đổi qua số đoạn chat: λ = 5,4 tin/s tương ứng 54 đoạn chat.

Tỉ lệ lỗi LLM f = 0,01 là tham số hệ thống, nhưng nó quyết định tỉ lệ câu hỏi nhận thông báo lỗi nên cũng được nêu ở đây.

## 2. Các loại tin và nhu cầu phục vụ

Một tin là câu hỏi với xác suất q. Mỗi lời gọi LLM có ba kết quả: lỗi (f), cần đọc dữ liệu ((1 − f)p) hoặc có câu trả lời ((1 − f)(1 − p)). Bảng dưới tính chính xác từ các xác suất định tuyến này, với workload mặc định.

| Loại tin (service) | Đường đi | Tỉ lệ trên mọi tin | Số lần gọi LLM | Thời gian tối thiểu (không chờ) |
| --- | --- | --- | --- | --- |
| Tin thường (S1) | Classifier → Write | 1 − q = 0,700 | 0 | 0,07 s |
| Câu hỏi không cần dữ liệu (S2) | Classifier → LLM → Reply → Write | q(1 − f)(1 − p) = 0,1485 | 1 | 2,32 s (tới khi câu trả lời hiện) |
| Câu hỏi có đọc dữ liệu (S3) | Classifier → (LLM → Read)ⁿ → LLM → Reply → Write | 0,1456 | n + 1, với E[n] = 1/(1 − (1 − f)p) = 1,98 | 6,68 s |
| Câu hỏi bị lỗi LLM (cannot do) | … → LLM (lỗi) → Reply → Write | q·f/(1 − (1 − f)p) = 0,0059 | 1 hoặc nhiều hơn | — |

Bảng 1.1 của thiết kế ghi các tỉ lệ xấp xỉ q(1 − p) = 0,15, qp = 0,15 và qf = 0,003. Các tỉ lệ chính xác ở bảng trên khác ở chỗ một câu hỏi có thể gặp lỗi ở bất kỳ lần gọi LLM nào, kể cả sau khi đã đọc dữ liệu. Vì vậy tỉ lệ câu hỏi lỗi là 1,98% số câu hỏi, gấp đôi f. Bộ mô phỏng cho ra đúng các tỉ lệ chính xác này (xem `validation_evaluation.md`).

**Nhu cầu phục vụ (service demand) trên mỗi tin**: V_i là số lần một tin ghé node i (visit ratio), S_i là service time trung bình, D_i = V_i·S_i. Utilization là U_i = λ·D_i / c_i.

| Node | Model | V_i | S_i (s) | D_i (s) | D_i / c_i | U_i khi λ = 5 | U_i = 1 khi λ = |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Classifier | M/M/1 | 1 | 0,02 | 0,020 | 0,020 | 0,10 | 50 |
| LLM | M/M/c, c = 8 | 0,594 | 2 | 1,188 | **0,149** | **0,74** | **6,73** |
| Read Database | M/M/c, c = 2 | 0,294 | 0,2 | 0,059 | 0,029 | 0,15 | 34 |
| Reply | M/M/∞ | 0,3 | 0,3 | 0,090 | — | E[n] = 0,45 | không bão hòa |
| Write Database | M/M/1 | 1 | 0,05 | 0,050 | 0,050 | 0,25 | 20 |

D_i/c_i lớn nhất ở LLM, nên LLM là nút thắt cổ chai. Nó bão hòa khi λ = 1/0,149 = 6,73 tin/s (khoảng 67 đoạn chat). Mọi mức λ ở Bảng 2.4 đều nhỏ hơn giới hạn này.

## 3. Cách bộ mô phỏng sinh workload

| Thành phần | Hiện thực (`shopbot_sim/model.py`) |
| --- | --- |
| Dòng tin | `ChatSessionsLP` chạy N_chat coroutine bằng `asyncio.gather`. Mỗi coroutine `await advance_time(Exp(λ_chat))` rồi gửi `CHAT_MESSAGE` cho bot. Chờ diễn ra trong thời gian ảo, không có đồng hồ thực. |
| Loại tin | Khi sinh tin: câu hỏi nếu u < q (u đều trên [0, 1)). |
| Nhánh đọc dữ liệu | `ShopBotLP` quyết định ngay khi LLM trả kết quả: đọc database nếu u < p. |
| Lỗi LLM | Trạm LLM (`MMcStation`, `error_prob = f`) trả `JOB_DONE` với `ok = False`. |
| Service time | Exponential với trung bình của Bảng 2.2. Mỗi trạm dùng dòng số ngẫu nhiên riêng. |
| Seed | Mỗi dòng ngẫu nhiên (từng đoạn chat, từng trạm, bot) có seed riêng, suy ra từ seed của lần chạy bằng SHA-256. Lần lặp i dùng seed 2026 + i ở mọi cấu hình (common random numbers). |
| Workload kiểm chứng | `create_shopbot_sim(cfg, script=[(t, là_câu_hỏi), …])` phát lại một trace cố định. Các test dùng trace này cùng service time cố định để so với kết quả tính tay. |

Workload sinh ra được kiểm tra trên các lần chạy:

- Khoảng cách giữa hai tin liên tiếp có trung bình 1/λ và hệ số biến thiên khoảng 1 (đặc trưng của phân phối exponential).
- Trong 20 s đầu với λ = 1, số tin qua 300 seed có trung bình 20,2 và phương sai 21,4, khớp Poisson(20).
- Tỉ lệ câu hỏi đo được bằng q.
- Arrival rate đo tại từng node khớp traffic equations (cột `*_lam` trong `results/summary.csv`).

## 4. Giới hạn của workload

- Arrival rate được coi là không đổi trong cửa sổ đo (giờ cao điểm). Workload không mô hình biến động theo giờ trong ngày hay burst.
- Mọi tin độc lập: không có tương quan giữa các tin trong cùng đoạn chat, ví dụ một câu hỏi kéo theo câu hỏi tiếp.
- q, p và f không đổi theo tải (giả định 5 của thiết kế).

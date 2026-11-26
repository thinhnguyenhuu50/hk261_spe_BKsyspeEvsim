# Mô tả các thí nghiệm

Các thí nghiệm trả lời hai goal của thiết kế bằng discrete-event simulation trên bkitevsim (gói `shopbot_sim`):

- **G1**: cần bao nhiêu server LLM để câu hỏi được trả lời đủ nhanh với workload mặc định?
- **G2**: khi số tin tăng, thành phần nào quá tải trước và hệ thống phục vụ được tối đa bao nhiêu đoạn chat?

## 1. Metric đo trong mọi lần chạy

| Metric | Cách đo trong bộ mô phỏng | Ngưỡng / mục tiêu |
| --- | --- | --- |
| E[R_S2], E[R_S3] | Trung bình (lúc câu trả lời hiện − lúc gửi) của các câu hỏi được gửi trong cửa sổ đo và trả lời đúng, chia theo số lần đọc database (0 lần là S2, ≥ 1 lần là S3) | ≤ 3 s và ≤ 9 s |
| U_i | Trung bình theo thời gian của số server bận / c_i (`TimeAverage` của trạm). Riêng Reply (M/M/∞) báo E[n] | < 1 |
| λ_max | Mức λ lớn nhất mà mọi U_i < 1 và cận trên CI 95% của E[R_S2], E[R_S3] vẫn dưới ngưỡng | càng lớn càng tốt |
| E[T_err] | Khoảng cách trung bình giữa hai thông báo lỗi liên tiếp hiện trong cửa sổ đo | càng lớn càng tốt |

Mỗi lần chạy còn ghi E[r], E[w], E[n] của từng node, p95 của thời gian phản hồi, tỉ lệ S2/S3/lỗi và kết quả các phép kiểm tra bảo toàn. Danh sách đủ có trong `results/runs.csv`.

## 2. Điều khiển một lần chạy

| Tham số | Giá trị | Lý do |
| --- | --- | --- |
| Warm-up | 1 000 s, bỏ khỏi thống kê | Hệ bắt đầu rỗng. Nghiên cứu warm-up (mục 4) cho thấy số câu hỏi ở LLM ổn định sau khoảng 100 s khi λ = 5 và khoảng 500 s khi λ = 6,5. |
| Cửa sổ đo | 10 000 s | Khoảng 50 000 tin và 7 000 câu hỏi S3 mỗi lần chạy khi λ = 5 |
| Drain | 500 s, không có tin mới | Tin gửi gần cuối cửa sổ vẫn được trả lời, nên thời gian phản hồi không bị cắt ngắn |
| Số lần lặp m | 10 (E1 – E5), 5 (E6) | CI 95% theo Student-t trên m giá trị trung bình độc lập (t₀.₉₇₅,₉ = 2,262) |
| Seed | Lần lặp i dùng seed 2026 + i ở mọi cấu hình | Common random numbers: khác biệt giữa các mức chủ yếu do factor, không do nhiễu |

CI không tính trên từng tin trong cùng một lần chạy: các tin liên tiếp tự tương quan nên CI sẽ hẹp giả tạo. Mỗi lần lặp chỉ góp một giá trị trung bình.

## 3. Thiết kế thí nghiệm

| TN | Factor thay đổi | Các mức (Bảng 2.4) | Goal | Cấu hình × lần lặp |
| --- | --- | --- | --- | --- |
| E1 | c_LLM | 7; 8; 10; 12 | G1 | 4 × 10 |
| E2 | λ (N_chat = 10λ) | 1; 2; 3; 4; 5; 5,2; 5,4; 5,6; 5,8; 6; 6,5 | G2 | 11 × 10 |
| E3 | q | 0,1; 0,2; 0,3 | độ nhạy | 3 × 10 |
| E4 | p | 0,2; 0,5; 0,6 | độ nhạy | 3 × 10 |
| E5 | c_read | 1; 2; 4 | độ nhạy | 3 × 10 |
| E6 | c_LLM {8; 12}, c_read {1; 4}, λ {4; 5}, q {0,2; 0,3}, p {0,2; 0,5} | 2⁵⁻¹ fractional factorial | factor nào quan trọng nhất | 16 × 5 |
| Warm-up | λ ∈ {5; 6,5}, bắt đầu từ hệ rỗng, 5 000 s | — | chọn warm-up | 2 × 10 |

E1 – E5 là thiết kế một factor mỗi lần: factor khác giữ giá trị mặc định (λ = 5, c_LLM = 8, c_read = 2, q = 0,3, p = 0,5). Mọi mức đều thỏa λ_i < c_i·µ_i ở từng node như mục 2.3 của thiết kế. Cấu hình mặc định có mặt trong cả năm thí nghiệm nhưng chỉ chạy một lần. Tổng cộng có 20 cấu hình khác nhau.

E6 bổ sung điều mà thiết kế một-factor-mỗi-lần không cho biết: tương tác giữa các factor. Thiết kế 2⁵⁻¹ với quan hệ sinh E = ABCD (I = ABCDE, resolution V) cần 16 cấu hình thay vì 32. Hiệu ứng chính và tương tác hai factor không bị trộn (alias) với nhau. Mức thấp và cao lấy trong tập mức của Bảng 2.4, và cả 16 tổ hợp đều ổn định; tổ hợp nặng nhất chính là cấu hình mặc định với c_read = 1. Response của E6 là E[R_S2], E[R_S3] và U_LLM.

Các cách lấy nhiều thông tin với ít công sức:

- Mỗi lần chạy đo mọi metric của mọi node, nên cùng dữ liệu phục vụ G1, G2, độ nhạy và validation.
- Cấu hình mặc định dùng chung cho E1 – E5.
- E6 dùng nửa thiết kế factorial đầy đủ.
- Lời giải giải tích (mạng Jackson, `shopbot_sim/analytic.py`) tính trước để kiểm tra điều kiện ổn định và định vị vùng cần mức λ dày (5,2 – 5,8).
- Common random numbers giảm phương sai khi so sánh các mức.
- Các lần lặp chạy song song bằng `ProcessPoolExecutor`.

## 4. Phân tích dữ liệu

| Câu hỏi | Cách trả lời từ dữ liệu |
| --- | --- |
| G1: c_LLM tối thiểu | Mức c_LLM nhỏ nhất của E1 có cận trên CI 95% của E[R_S2] ≤ 3 s và của E[R_S3] ≤ 9 s |
| G2: nút thắt cổ chai | Node có U_i lớn nhất và tiến về 1 nhanh nhất khi λ tăng (E2) |
| G2: λ_max | Mức lớn nhất của E2 mà mọi mức nhỏ hơn hoặc bằng nó thỏa cả hai ngưỡng và mọi U_i < 1; so với λ_max giải tích (tìm bằng chia đôi) |
| Độ nhạy | Thay đổi E[R_S2], E[R_S3], U_LLM theo q, p, c_read (E3 – E5) |
| Tầm quan trọng của factor | E6: hiệu ứng q_j = (1/16)·Σ dấu·ȳ, tỉ lệ biến thiên được giải thích SS_j/SST với SS_j = 16·r·q_j², CI của hiệu ứng từ sai số giữa các lần lặp (Jain, chương 18 – 19) |
| Warm-up | Đường trung bình qua 10 lần lặp của số câu hỏi ở LLM theo thời gian, bắt đầu từ hệ rỗng (initial data deletion) |

## 5. Chạy lại thí nghiệm

```powershell
python -m shopbot_sim experiments            # E1 – E6 và warm-up: 300 lần chạy, khoảng 36 phút trên laptop 8 nhân
python -m shopbot_sim experiments --quick    # chạy thử: cửa sổ 2 000 s, 3 lần lặp, ghi vào results/quick
python -m shopbot_sim plots                  # vẽ lại doc/figures/*.png (cần matplotlib)
```

Kết quả tái lập được: cùng seed thì cho cùng số liệu.

| File (`results/`) | Nội dung |
| --- | --- |
| `summary.csv` | Mỗi dòng là một (thí nghiệm, mức): trung bình, nửa độ rộng CI 95% và giá trị giải tích của từng metric |
| `runs.csv` | Kết quả từng lần lặp của E1 – E5, gồm cả kết quả kiểm tra bảo toàn |
| `factorial_runs.csv`, `factorial_effects.csv` | Trung bình 16 cấu hình của E6; hiệu ứng, CI và % biến thiên |
| `warmup.csv` | Quỹ đạo trung bình theo thời gian của nghiên cứu warm-up |
| `validation.csv` | Kết quả lệnh `python -m shopbot_sim validate`: metric thiết kế (`design`), chẩn đoán (`diagnostic`) và định luật Little (`consistency`) |

# Hướng dẫn sử dụng

Bộ mô phỏng mạng hàng đợi của chatbot cửa hàng (nhóm SPE-TN-001), xây trên bkitevsim.

## 1. Chuẩn bị

- Windows 10/11 và Python 3.11 trở lên (đã thử với 3.12). Kiểm tra bằng `python --version`.
- Mô phỏng và kiểm thử chỉ dùng thư viện chuẩn, không cần cài thêm gì.
- Riêng lệnh vẽ hình cần matplotlib: `python -m pip install matplotlib`.
- Mọi lệnh chạy trong PowerShell (hoặc cmd), tại thư mục gốc của dự án, nơi có `bkitevsim\` và `shopbot_sim\`.

## 2. Kiểm thử 6 mô hình hàng đợi đơn (`bkitevsim\models`)

| Mô hình | Lớp | Lệnh |
| --- | --- | --- |
| M/M/1 | `MM1Station` | `python -m unittest tests.queue_models.test_mm1 -v` |
| M/M/1/K | `MM1KStation` | `python -m unittest tests.queue_models.test_mm1k -v` |
| M/M/c | `MMcStation` | `python -m unittest tests.queue_models.test_mmc -v` |
| M/M/c/K | `MMcKStation` | `python -m unittest tests.queue_models.test_mmck -v` |
| M/M/∞ | `MMInfStation` | `python -m unittest tests.queue_models.test_mminf -v` |
| M/M/n/n | `MMnnStation` | `python -m unittest tests.queue_models.test_mmnn -v` |

- Chạy cả 6 mô hình (8 test, khoảng 10 s): `python -m unittest discover -s tests\queue_models -t . -v`
- Kiểm chứng 3 tầng, 10 seed, so với công thức giải tích (khoảng 15 phút): `python -m tests.queue_models.verify_all_queues`. Kết quả ghi vào `tests\results\verification_results.md` và `.csv`.

Một test đạt khi số job được bảo toàn, không vượt sức chứa K, và p_B, U khớp nghiệm giải tích của mô hình.

## 3. Mô phỏng mạng hàng đợi của chatbot (`shopbot_sim`)

| Việc cần làm | Lệnh | Thời gian |
| --- | --- | --- |
| Xem luồng bất đồng bộ qua log (10 đoạn chat, 20 s ảo) | `python -m shopbot_sim demo` | < 1 s |
| Mô phỏng cấu hình mặc định, 10 lần lặp, so với giải tích | `python -m shopbot_sim run` | khoảng 2 phút |
| Chỉ tính giá trị giải tích | `python -m shopbot_sim analytic` | < 1 s |
| Kiểm thử verification của mạng (16 test) | `python -m unittest tests.test_shopbot_sim -v` | khoảng 40 s |
| Kiểm thử các lỗi đã sửa trong bkitevsim (13 test) | `python -m unittest tests.test_bkitevsim_fixes -v` | < 1 s |
| Validation: 5 cấu hình V1 – V5, mô phỏng so với giải tích | `python -m shopbot_sim validate` | khoảng 8 phút |
| Kiểm tra độc lập seed: lặp lại validation với bộ seed khác | `python -m shopbot_sim validate --seed 7000` | khoảng 8 phút |
| Toàn bộ thí nghiệm E1 – E6 → `results\*.csv` | `python -m shopbot_sim experiments` | khoảng 35 – 40 phút |
| Chạy thử nhanh các thí nghiệm (ghi vào `results\quick\`, không ghi đè kết quả thật) | `python -m shopbot_sim experiments --quick` | khoảng 4 phút |
| Vẽ hình → `doc\figures\*.png` (cần matplotlib) | `python -m shopbot_sim plots` | vài giây |
| Chạy mọi test của dự án (37 test) | `python -m unittest discover -s tests -t . -v` | khoảng 1 phút |

Thời gian đo trên laptop 8 nhân (Ryzen 7 4750U). Các lệnh `run`, `validate` và `experiments` chạy song song trên (số CPU − 1) tiến trình; dùng `--workers N` để đổi. Lệnh `validate` in PASSED khi mọi metric thiết kế đạt; dòng `llm_E_w (info)` chỉ để chẩn đoán.

Đổi tham số bằng tùy chọn; giá trị mặc định là giá trị của báo cáo thiết kế. Ví dụ:

```powershell
python -m shopbot_sim run --lam 5.4 --c-llm 10 --reps 5
python -m shopbot_sim run --q 0.2 --p 0.6 --c-read 1 --window 20000 --all
python -m shopbot_sim analytic --c-llm 9
```

| Tùy chọn | Ý nghĩa | Mặc định |
| --- | --- | --- |
| `--lam` / `--n-chat` | Tổng arrival rate λ (tin/s) / số đoạn chat (λ = 0,1·N_chat) | 5 / 50 |
| `--c-llm`, `--c-read` | Số server LLM, số lượt đọc database đồng thời | 8, 2 |
| `--q`, `--p`, `--f` | Tỉ lệ câu hỏi, xác suất cần đọc dữ liệu, xác suất lỗi LLM | 0,3; 0,5; 0,01 |
| `--warmup`, `--window`, `--drain` | Warm-up, cửa sổ đo, thời gian xả (s ảo) | 1000, 10000, 500 |
| `--reps`, `--seed` | Số lần lặp, seed của lần lặp đầu | 10, 2026 |
| `--llm-timeout` | Timeout lời gọi LLM theo thời gian ảo; không thuộc mô hình thiết kế | tắt |
| `--all` (lệnh `run`) | In mọi metric thay vì chỉ metric của thiết kế | — |

Đọc kết quả của `run`: mỗi dòng là một metric, gồm trung bình qua các lần lặp, nửa độ rộng CI 95%, giá trị giải tích (mạng Jackson), sai số tương đối và cột cho biết giá trị giải tích có nằm trong CI hay không. Dòng cuối cho biết cấu hình có đạt ngưỡng E[R_S2] ≤ 3 s, E[R_S3] ≤ 9 s hay không, nút thắt cổ chai, và kết quả các phép kiểm tra bảo toàn.

## 4. Tài liệu và kết quả

| Thư mục / file | Nội dung |
| --- | --- |
| `design.pdf` | Báo cáo thiết kế (Phase 1) |
| `diagrams\architecture.drawio` | Sơ đồ kiến trúc (trang 1) và luồng bất đồng bộ của câu hỏi /ask (trang 2) |
| `diagrams\class_diagram.drawio` | Sơ đồ lớp. Mở bằng draw.io desktop hoặc app.diagrams.net |
| `doc\workload.md` | Mô tả workload |
| `doc\experiments.md` | Mô tả các thí nghiệm |
| `doc\validation_evaluation.md` | Verification, validation và đánh giá kết quả |
| `results\` | Dữ liệu CSV của thí nghiệm và validation |
| `bkitevsim\` | Framework của môn học, đã sửa các lỗi về thứ tự Event, đồng hồ ảo và timeout (xem `doc\validation_evaluation.md`, mục 1.3) |
| `shopbot_sim\` | Mã nguồn: `config` (tham số), `engine` (event loop), `model` (các LP), `network` (lắp mạng), `metrics`, `analytic`, `experiments`, `validation`, `plots` |

# Bộ Kiểm Thử Mô Hình Hàng Đợi (`tests/`)

Thư mục chứa toàn bộ mã nguồn kiểm thử đơn vị (*Unit Tests*) và hệ thống kiểm chứng 5 tầng (*Verification Suite*) cho 6 mô hình hàng đợi đơn của thư viện `bkitevsim` theo chuẩn Slide bài giảng `pe1`–`pe10` (PGS.TS. Trần Văn Hoài) và Raj Jain (1991).

---

## 1. Cấu Trúc Thư Mục

```
tests/
├── queue_models/                  # Mã nguồn các bài kiểm thử
│   ├── queue_test_support.py      # Module hỗ trợ tính nghiệm giải tích & assert kiểm thử
│   ├── test_mm1.py                # Unit test M/M/1
│   ├── test_mm1k.py               # Unit test M/M/1/K (có buffer K > c)
│   ├── test_mmc.py                # Unit test M/M/c
│   ├── test_mmck.py               # Unit test M/M/c/K (có buffer K > c)
│   ├── test_mminf.py              # Unit test M/M/inf (pure delay, U = E[n_s])
│   ├── test_mmnn.py               # Unit test M/M/n/n (Erlang loss system)
│   └── verify_all_queues.py       # Hệ thống kiểm chứng 5 tầng tự động toàn diện
├── results/                       # Báo cáo và dữ liệu nghiệm thu thực nghiệm
│   ├── verification_results.md    # Báo cáo kiểm chứng chi tiết
│   └── verification_results.csv   # Dữ liệu định lượng thô (108 dòng x 19 cột)
└── README.md                      # Hướng dẫn này
```

---

## 2. Hướng Dẫn Thực Thi Kiểm Thử

### Cách 1: Chạy Unit Test nhanh (8 bài test)
Dùng để kiểm tra hồi quy nhanh mã nguồn:
```bash
python -m unittest discover tests/queue_models
```

### Cách 2: Chạy Toàn Bộ Hệ Thống Kiểm Chứng 5 Tầng
Chạy toàn diện 18 kịch bản $\times$ 10 seeds ($180$ lượt chạy), 11 bài test biên/suy biến/MTBE lỗi LLM 1%, và 4 chiến dịch quét liên tục ($160$ lượt chạy). Kết quả tự động ghi đè vào thư mục `tests/results/`:
```bash
python -m tests.queue_models.verify_all_queues
```

---

## 3. Quy Ước Ký Hiệu Chuẩn

Toàn bộ kết quả kiểm thử và mã nguồn tuân thủ nghiêm ngặt tập 6 chỉ số theo chuẩn Slide của Thầy:
$$\{U, p_B, E[n], E[n_q], E[r], E[w]\}$$

* Chi tiết phương pháp luận, 11 kỹ thuật verification và bảng đối chiếu lý thuyết xem tại:  
  👉 [`refs/verification_methodology.md`](../refs/verification_methodology.md)

# Bộ Kiểm Thử Mô Hình Hàng Đợi (`tests/`)

Thư mục chứa toàn bộ mã nguồn kiểm thử đơn vị (*Unit Tests*) và hệ thống kiểm chứng 5 tầng (*Verification Suite*) cho 6 mô hình hàng đợi đơn của thư viện `bkitevsim` theo chuẩn Slide bài giảng `pe1`–`pe10` (PGS.TS. Trần Văn Hoài) và Raj Jain (1991).

---

## 1. Cấu Trúc Thư Mục

```
tests/
├── queue_models/                  # Mã nguồn kiểm thử 6 mô hình hàng đợi đơn
│   ├── queue_test_support.py      # Module hỗ trợ tính nghiệm giải tích & assert kiểm thử
│   ├── test_mm1.py                # Unit test M/M/1
│   ├── test_mm1k.py               # Unit test M/M/1/K (có buffer K > c)
│   ├── test_mmc.py                # Unit test M/M/c
│   ├── test_mmck.py               # Unit test M/M/c/K (có buffer K > c)
│   ├── test_mminf.py              # Unit test M/M/inf (pure delay, U = E[n_s])
│   ├── test_mmnn.py               # Unit test M/M/n/n (Erlang loss system)
│   └── verify_all_queues.py       # Hệ thống kiểm chứng 5 tầng cho 6 trạm đơn
├── queue_networks/                # Mã nguồn kiểm thử mạng hàng đợi bất kỳ
│   ├── network_solvers.py         # Bộ giải tích thuần Python (Jackson, CTMC, MVA)
│   ├── test_queue_networks.py     # Unit test 7 kịch bản mạng (Tandem, DAG, Feedback, CTMC, MVA, Constraints)
│   └── verify_queue_networks.py   # Hệ thống kiểm chứng 4 tầng cho mạng hàng đợi
├── results/                       # Báo cáo và dữ liệu nghiệm thu thực nghiệm
│   ├── verification_results.md    # Báo cáo kiểm chứng 6 trạm đơn
│   ├── verification_results.csv   # Dữ liệu định lượng thô 6 trạm đơn
│   ├── network_verification_results.md  # Báo cáo kiểm chứng mạng hàng đợi
│   └── network_verification_results.csv # Dữ liệu định lượng thô mạng hàng đợi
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

### Cách 3: Chạy Kiểm Thử & Kiểm Chứng Mạng Hàng Đợi Bất Kỳ (`tests/queue_networks/`)
```bash
# Unit test nhanh (7 kịch bản: Tandem, DAG, Feedback, Finite CTMC, Closed MVA, Constraints)
python3 -m unittest discover tests/queue_networks

# Toàn bộ hệ thống kiểm chứng 4 tầng (xuất tests/results/network_verification_results.md & .csv)
python3 -m tests.queue_networks.verify_queue_networks
```

---

## 3. Quy Ước Ký Hiệu Chuẩn

Toàn bộ kết quả kiểm thử và mã nguồn tuân thủ nghiêm ngặt tập 6 chỉ số theo chuẩn Slide của Thầy:
$$\{U, p_B, E[n], E[n_q], E[r], E[w]\}$$

* Phương pháp luận kiểm chứng 6 trạm đơn: [`refs/verification_methodology.md`](../refs/verification_methodology.md)
* Phương pháp luận & ràng buộc kiểm chứng mạng hàng đợi: [`refs/network_verification_methodology.md`](../refs/network_verification_methodology.md)

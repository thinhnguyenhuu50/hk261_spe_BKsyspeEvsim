# zalobot_sim – Simulator Zalo bot bất đồng bộ (Raspberry Pi 4)

Mô phỏng sự kiện rời rạc trên `bkitevsim` (coroutine LP). Không cần thư viện ngoài, đã chạy với Python 3.12 trên Windows.
Mọi lệnh chạy từ **thư mục gốc repo**.

## Lệnh

| Lệnh | Việc làm | Thời gian (16 lõi) |
|---|---|---|
| `python -m zalobot_sim demo` | Chạy 15 s ảo, in trace bất đồng bộ (task, future, gather) | < 1 s |
| `python -m zalobot_sim run` | 1 lần chạy baseline (λ = 5 msg/s, n = 4 slot LLM) | ~5 s |
| `python -m zalobot_sim run --lam 10 --llm-slots 8 --seed 2 --json out.json` | Đổi tham số, lưu kết quả JSON | ~8 s |
| `python -m zalobot_sim run --config my.json` | Đọc cấu hình từ file JSON (tên trường giống `BotConfig`) | |
| `python -m zalobot_sim validate` | 54 kiểm tra verification → `results/validation.csv` | ~20 s |
| `python -m zalobot_sim sweep lambda` | Nhân tố λ = 1..35, n ∈ {4, 8} → `results/sweep_lambda.csv` | ~2 phút |
| `python -m zalobot_sim sweep llm` | Nhân tố n = 2..16, λ ∈ {5, 10} → `results/sweep_llm.csv` | ~1 phút |
| `python -m zalobot_sim sweep mix` | Nhân tố phụ: tỉ lệ lệnh LLM 0.05..0.40 | ~20 s |
| `python -m unittest discover -s tests -v` | 16 unit test | ~7 s |

Tuỳ chọn chung của `run`/`demo`: `--lam`, `--llm-slots`, `--db-pool`, `--ingress-k`, `--horizon`, `--seed`, `--log-level INFO`.
`sweep` có `--reps` (mặc định 3) và `--workers` (số tiến trình song song).

Ví dụ `my.json`:

```json
{"arrival_rate": 8, "llm_slots": 8, "db_pool": 3, "horizon": 1200, "seed": 4}
```

## Cấu trúc code

| File | Nội dung |
|---|---|
| `config.py` | `BotConfig`: workload, tham số 6 trạm, điều khiển lần chạy (giá trị mặc định = baseline) |
| `engine.py` | `SimEventLoop` (sửa 2 lỗi framework, xem dưới), `SimLP.emit`, `TraceChecker` |
| `bkitevsim/models/queueing.py` | `QueueStationLP` tổng quát và 6 mô hình M/M dùng lại được |
| `stations.py` | Các tên tương thích cho event/payload của bot; queue models được import từ `bkitevsim.models.queueing` |
| `bot.py` | `ZaloGroupsLP` (nguồn Poisson + đích nhận reply), `ZaloBotCoreLP` (asyncio: task, future, gather, timeout) |
| `model.py` | Nối 8 LP thành mạng hàng đợi, `run(cfg)` trả về dict kết quả |
| `analytic.py` | Công thức đóng: Erlang-B/C, M/M/1, M/M/c, M/M/∞, M/M/c/K |
| `validate.py` | Verification: từng trạm so với lý thuyết + bất biến của mạng |
| `experiments.py` | Sweep nhân tố có lặp, ghi CSV (mean và CI 95%) |

## Hai lỗi của bkitevsim đã xử lý (không sửa code framework)

1. `BkSysCoEventLoop` chỉ nhường asyncio 3 vòng rồi đẩy đồng hồ ảo. Task cần nhiều vòng hơn (vd. qua `gather`) sẽ phản ứng **trễ** ở thời điểm ảo sau. `SimEventLoop` giữ đồng hồ đứng yên tới khi không còn coroutine nào sẵn sàng (test `test_base_loop_answers_late_but_sim_loop_on_time`: loop gốc trả lời ở t = 50 thay vì t = 1).
2. `LadderQueue` dùng chỉ số bucket `int(t / width) % 1024`, quá `1024·width` thì bị quấn vòng và sự kiện ra sai thứ tự. `SimEventLoop` chọn `width = end_time / 1000` và `emit` bỏ các sự kiện sau `end_time`.

Ngoài ra, timeout của `wait_for` trong framework tính theo giờ thật (wall-clock), nên timeout LLM được mô hình bằng sự kiện `LLM_TIMEOUT` trong thời gian ảo.

# Kết quả đo realtime trên Pi 4 — 18/12/2026

Nguồn: WAV tổng hợp 8 giây `out/input.wav`; 48 kHz, ALSA default, PREEMPT_RT, governor ondemand. Ma trận chạy 10 giây/cấu hình.

| Preset ban đầu | Block | Thời gian (s) | Mean (ms) | P99 (ms) | Max toàn phiên (ms) | Xrun | Miss deadline | CPU process (% một lõi) | Báo cáo |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| clean | 64 | 10.11 | 0.217 | 0.335 | 0.595 | 0 | 0 | 24.468 | [live_20261218_200611_033123.md](live_20261218_200611_033123.md) |
| crunch | 64 | 10.02 | 0.315 | 0.481 | 0.778 | 0 | 0 | 32.722 | [live_20261218_200624_657379.md](live_20261218_200624_657379.md) |
| lead | 64 | 10.318 | 0.335 | 0.578 | 0.902 | 0 | 0 | 32.145 | [live_20261218_200638_531970.md](live_20261218_200638_531970.md) |
| ambient | 64 | 10.292 | 0.725 | 0.846 | 1.363 | 0 | 1 | 61.227 | [live_20261218_200652_409304.md](live_20261218_200652_409304.md) |
| clean | 128 | 10.11 | 0.297 | 0.427 | 0.626 | 0 | 0 | 19.078 | [live_20261218_200706_069276.md](live_20261218_200706_069276.md) |
| crunch | 128 | 10.209 | 0.357 | 0.603 | 0.851 | 0 | 0 | 20.375 | [live_20261218_200719_857911.md](live_20261218_200719_857911.md) |
| lead | 128 | 10.312 | 0.447 | 0.744 | 0.879 | 0 | 0 | 23.39 | [live_20261218_200733_772297.md](live_20261218_200733_772297.md) |
| ambient | 128 | 10.123 | 0.817 | 1.303 | 1.682 | 0 | 0 | 37.125 | [live_20261218_200747_476766.md](live_20261218_200747_476766.md) |
| clean | 256 | 10.311 | 0.385 | 0.682 | 0.861 | 0 | 0 | 12.711 | [live_20261218_200801_360077.md](live_20261218_200801_360077.md) |
| crunch | 256 | 10.207 | 0.430 | 0.767 | 0.954 | 0 | 0 | 12.496 | [live_20261218_200815_126404.md](live_20261218_200815_126404.md) |
| lead | 256 | 10.308 | 0.539 | 0.915 | 1.044 | 0 | 0 | 14.343 | [live_20261218_200828_998657.md](live_20261218_200828_998657.md) |
| ambient | 256 | 10.239 | 1.147 | 1.919 | 2.274 | 0 | 0 | 25.773 | [live_20261218_200842_837072.md](live_20261218_200842_837072.md) |
| ambient (đổi preset/điều khiển) | 128 | 900.236 | 0.559 | 1.048 | 2.930 | 2 | 1 | 29.61 | [live_20261218_202346_672590.md](live_20261218_202346_672590.md) |

Max toàn phiên so sánh với deadline 1,333 / 2,667 / 5,333 ms tương ứng block 64 / 128 / 256.
Xrun bằng 0 không đồng nghĩa mọi callback đều dưới deadline. CPU process là phần trăm theo một lõi; khác với load_pct của callback.
Reported output latency không phải phép đo guitar input → DSP → output. Chưa có đo loopback vật lý.
Các cấu hình ngắn chỉ là kiểm tra ban đầu. Percentile của soak là cửa sổ tối đa 200.000 callback gần nhất, lifetime max/misses bao phủ cả lượt.

## Thử bổ sung sau khi phát hiện underflow ở block 128

- Block 256, 120,204 giây, có đổi preset/bypass/encoder: 22.502 callback, **0 xrun, 0 deadline miss**, mean 0,794 ms, max 2,553 ms (budget 5,333 ms). [Báo cáo](../block256_followup/live_20261218_202719_163683.md).
- Kiểm tra upload/đổi WAV và lưu preset với audio thật ở block 256: PASS, 0 xrun, 0 deadline miss trong 15,616 giây; xem `../web_integration/`.
- Chọn block 256 làm mặc định demo. Chưa đo lại 15 phút ở block 256; chưa thể kết luận ổn định mọi điều kiện hoặc đạt latency guitar thật <10 ms.

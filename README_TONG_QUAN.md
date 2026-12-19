# GuitarFX — Tổng quan đề tài, thông số và tiến độ

## Cập nhật 19/12/2026 — đo và chứng minh độ trễ < 10 ms

- Logic DSP, điều khiển và preset giữ nguyên. **Block mặc định đổi 256 → 128** (`realtime.py`, `--soak-block` của `benchmark_pi.py`, `tests/live_web_smoke.py`). Chỉ **thêm** phần đo: mỗi callback lấy mốc thời gian ALSA (`outputBufferDacTime`, `inputBufferAdcTime`) và ghi mục *End-to-end latency* với PASS/FAIL vào `reports/live_*.md`, web UI và `SUMMARY.md` của `benchmark_pi.py`.
- Block 256 không thể đạt < 10 ms (1 block vào + 1 block ra = 10,67 ms). Vì vậy đổi mặc định sang 128; tuỳ chọn `--rt-prio 80` (mặc định 0 = tắt) để luồng audio dùng `SCHED_FIFO`. Xem README.md, mục “Chứng minh độ trễ < 10 ms”.
- `tests/test_latency.py`: DSP trễ 0 mẫu cho mọi hiệu ứng/preset; kiểm tra công thức đo; ngân sách CPU ở block 128.
- Dọn thư mục 19/12: đã xoá `.venv` (bản Linux của Pi), `backups/`, `__pycache__`, `Input/*.mp3`, báo cáo `offline_20261215/17_*`, `live_20261217_*` và `web_integration/latest.log`. Các tham chiếu tới chúng ở phần lịch sử bên dưới chỉ còn giá trị ghi chép.

## Hoàn tất tiếp tục ngày 19/12/2026 — test file guitar của người dùng

- Đã SSH lại `pisyga@192.168.1.176` và đồng bộ phần cấu hình block 256/tài liệu còn dang dở. Backup lần này: `~/guitarfx/backups/update-20261219/`.
- Thư mục đúng là **`Input`**, chữ I hoa. Giữ nguyên 3 MP3 và tạo thêm `guitar1.wav`, `guitar2.wav`, `guitar3.wav` (PCM 16-bit, mono, 48 kHz), đã chép cả MP3/WAV sang `~/guitarfx/Input/`.
- Thời lượng WAV tương ứng: 13,296 / 13,296 / 8,046 giây. Chuyển đổi bằng FFmpeg, không thay đổi file MP3 gốc.
- Bộ unit/integration test: **12/12 đạt trên Pi**. Chạy lại `tests/live_web_smoke.py` cũng PASS với luồng audio thật: upload/đổi WAV, GPIO mock, lưu đồng bộ và từ chối file hỏng.
- Mỗi WAV chạy realtime 30 giây ở 48 kHz/block 256, bắt đầu ambient và có đổi preset/bypass/encoder qua mock GPIO. **Cả ba đều 0 xrun, 0 deadline miss**; max callback lần lượt 1,600 / 1,565 / 1,551 ms, dưới budget 5,333 ms.
- Báo cáo gốc: [guitar1](reports/guitar_input_20261219/live_20261219_013341_873490.md), [guitar2](reports/guitar_input_20261219/live_20261219_013415_594954.md), [guitar3](reports/guitar_input_20261219/live_20261219_013449_396380.md).
- Đây là thử chức năng ngắn với file guitar thực tế, không thay thế đo dài 15 phút hoặc phép đo latency đầu vào guitar vật lý. Chưa đánh giá nghe chủ quan từ loa/tai nghe của người dùng.

Chạy ngay trên Pi:

```bash
ssh pisyga@192.168.1.176
cd ~/guitarfx
source .venv/bin/activate
python realtime.py --wav Input/guitar1.wav --gpio mock --preset lead
```

Mở **http://192.168.1.176:8000**, thử preset/encoder/BYPASS. Mặc định block 128 (từ 19/12). Muốn đổi file từ giao diện, chọn bản `.wav` trong thư mục `Input` trên máy tính rồi bấm **Nạp và phát lặp**. Trình duyệt chưa nhận MP3 trực tiếp. Âm thanh phát tại Pi; `r` rồi Enter ghi báo cáo, `q` rồi Enter dừng. Sau kiểm thử không để tiến trình demo chạy nền; cần chạy lệnh trên để mở giao diện.


## Cập nhật triển khai 18/12/2026 — bản sửa theo các bước 1–4

**Đọc phần cập nhật này trước.** Các mục đánh giá bên dưới là lịch sử kiểm tra trước khi sửa; những dòng “chưa có/chưa sửa” trong phần lịch sử được thay thế bằng trạng thái mới ở đây.

### Những thay đổi đã triển khai

| Bước | Kết quả mới | Kiểm chứng |
|---|---|---|
| 1. Preset | Lưu/Lưu thành yêu cầu snapshot qua queue sau các thao tác trước đó; audio thread xác nhận rồi control thread mới ghi đĩa. Timeout thì báo lỗi, không ghi chuỗi cũ. Lưu thành không ghi đè tên có sẵn. | Regression test chọn preset → chỉnh tham số → lưu trước callback; kiểm tra đúng dữ liệu trên đĩa |
| 1. Thống kê | Lấy đúng thứ tự ring buffer, thêm window_callbacks, lifetime mean/max, deadline misses toàn phiên, phân loại status và CPU process | Test ring vượt dung lượng; so sánh mẫu và số lần vượt deadline |
| 2. Nạp WAV | Nút chọn file trên web, upload trực tiếp từ laptop/điện thoại tới Pi, xử lý mono/resample ngoài callback, thay nguồn khi stream chạy | Test HTTP upload thành công/lỗi và chuyển nguồn; không cần chép file trước vào thư mục dự án |
| 2. File hợp lệ | WAV PCM/float mono/stereo; kiểm tra rỗng/hỏng, NaN/Inf, rate 8–192 kHz; sửa unsigned 8-bit; giới hạn 32 MiB và 180 giây | Test loader, resample stereo 44,1 → mono 48 kHz, mức âm không chuẩn hóa |
| 2. Làm mượt | Fade 5 ms ở hai đầu vòng lặp; crossfade 30 ms khi thay file | Test hai nguồn khác dấu, dữ liệu liên tục và wrap nhiều vòng |
| 3. GPIO mock | Footswitch/encoder trên web và console đi qua cạnh chân MockFactory khi chạy `--gpio mock`; thêm lọc debounce cho MockPin (bản gpiozero gốc chỉ lưu cấu hình bounce) | Test 3 nút, 2 encoder, hai chiều quay, nút nhấn và cạnh dội |
| 4. Đo trên Pi | Thêm `--preset`, `--seconds`, `--stress-controls`, `--label`, `--report-dir`; script `benchmark_pi.py` chạy ma trận và soak | Đã chạy 12/12 test đạt trên Pi, đủ 12 lượt ma trận và 15 phút soak; xem số liệu và giới hạn bên dưới |

Mặc định `realtime.py` dùng block 256 sau khi phát hiện underflow ở lượt dài block 128; block thấp hơn vẫn chọn được qua CLI. *(19/12: đã đổi mặc định lại thành 128 — xem cập nhật đầu file.)* Giới hạn xử lý queue tối đa 64 sự kiện/block. Callback vẫn có cấp phát NumPy/Python; đây là ứng dụng realtime được kiểm nghiệm, chưa phải bảo đảm hard realtime. Các tính năng mới không thay thế ADC hoặc đo loopback vật lý.

### Máy đích và bản sao

- SSH: `pisyga@192.168.1.176`; thư mục dự án: `~/guitarfx`.
- Bo mạch đã xác minh: **Raspberry Pi 4 Model B Rev 1.2**.
- Kernel lúc kiểm tra: `6.18.65+rpt-rpi-v8-rt`, PREEMPT_RT; Python 3.13.5; governor `ondemand`.
- Thư viện trong venv trên Pi: NumPy 2.5.5, SciPy 1.18.1, sounddevice 0.5.6, gpiozero 2.0.1.post3.
- PortAudio nhận host API ALSA; đầu ra thử là thiết bị `default`. Danh sách có HDMI và `bcm2835 Headphones`.
- Đã chép mã nguồn mới; bản cũ của file bị thay được giữ trong `~/guitarfx/backups/update-20261218/`.
- Bài kiểm tra tích hợp thật (chạy khi không có phiên audio khác): `python tests/live_web_smoke.py`; dùng preset tạm và cổng 18000.
- Giữ nguyên `presets.json`, `out/` và các báo cáo cũ trên Pi. Không đổi kernel hay governor trong lần triển khai này.

### Hướng dẫn nạp các file guitar của bạn

Trên máy tính, mở terminal và đăng nhập Pi:

```bash
ssh pisyga@192.168.1.176
cd ~/guitarfx
source .venv/bin/activate
python realtime.py --file-mode --gpio mock --block 256 --preset lead
```

1. Mở **http://192.168.1.176:8000** trên máy tính/điện thoại cùng mạng. Nếu thấy giao diện cũ, tải lại trang bỏ cache.
2. Trong “Nguồn âm thanh WAV”, chọn file đang nằm trên máy tính rồi bấm **Nạp và phát lặp**. Không cần chuyển file vào dự án trước.
3. Tên file đang phát và thời lượng xuất hiện trên giao diện; thử `clean`/`lead`/`ambient`, BYPASS và hai encoder để nghe khác biệt.
4. Âm thanh phát tại đầu ra của **Pi**, không phát qua tab trình duyệt. Dùng tai nghe/loa hoặc màn hình HDMI có loa sẵn có. Nếu sai đầu ra, dừng, chạy `python realtime.py --list`, rồi thêm `--device N` đúng chỉ số.
5. Chọn file khác và bấm nạp để đổi nguồn ngay khi stream chạy. File upload nằm trong RAM, **không được lưu thành thư viện trên đĩa**; khởi động lại cần nạp lại.
6. Gõ `r` rồi Enter trong terminal để lưu báo cáo; `q` hoặc Ctrl+C để thoát và ghi báo cáo cuối phiên.

Chỉ nhận **WAV PCM/float mono/stereo, tối đa 32 MiB và 180 giây**. File MP3/FLAC cần chuyển định dạng thật sang WAV; đổi đuôi tên file không đủ. Mặc định chuẩn hóa peak về 0,5 trước DSP; thêm `--no-normalize` để giữ mức âm gốc. Resample và chuẩn hóa không làm thay đổi file gốc trên máy tính.

Nếu muốn dùng WAV đã có trên Pi:

```bash
python realtime.py --wav out/input.wav --gpio mock --block 256 --preset ambient
```

Nếu muốn chép WAV vĩnh viễn từ máy tính, chạy các lệnh sau trên **máy tính**, thay đường dẫn ví dụ bằng file thật:

```bash
ssh pisyga@192.168.1.176 'mkdir -p ~/guitarfx/audio'
scp "/duong/dan/guitar.wav" pisyga@192.168.1.176:~/guitarfx/audio/
```

Sau đó trên Pi chạy `python realtime.py --wav audio/guitar.wav --gpio mock --block 256`.

### Chạy lại phép đo với file của bạn

Dừng phiên realtime đang mở trước khi chạy benchmark để tránh tranh chấp thiết bị âm thanh. Trên Pi:

```bash
# Một preset, 60 giây; tự kết thúc và ghi báo cáo.
python realtime.py --wav audio/guitar.wav --preset ambient --block 256 --gpio mock --web 0 --seconds 60 --label guitar-ambient

# 4 preset × 3 mức block, mỗi cấu hình 60 giây; thêm 15 phút thử điều khiển.
python benchmark_pi.py --wav audio/guitar.wav --seconds 60 --soak-seconds 900 --soak-block 256
```

Script tạo thư mục `reports/matrix_<timestamp>/`, chứa `SUMMARY.md`, log và báo cáo từng lượt. Lượt soak bắt đầu từ ambient rồi đổi preset/bypass/encoder mỗi 2 giây; đây là thử tải điều khiển hỗn hợp, không phải ambient cố định suốt 15 phút. Muốn đo ambient cố định thêm: chạy `realtime.py --preset ambient --seconds 900` cùng các tùy chọn nguồn/đầu ra ở trên.

Đọc `xruns`, `status_counts`, `deadline_misses_total`, `lifetime_max_ms` và `budget_ms`. Percentile chỉ bao phủ tối đa 200.000 callback gần nhất; lifetime mean/max và misses bao phủ toàn lượt. `load_pct` là phần trăm ngân sách callback; `process_cpu_pct_one_core` là CPU process theo một lõi, không phải CPU toàn máy. Callback timing đã bao gồm lấy nguồn, DSP và ghi output, không đo thời gian scheduler trì hoãn trước khi gọi callback.

**Không diễn giải reported latency 5,33 ms thành độ trễ guitar thật <10 ms.** Đường ADC/guitar và loopback vật lý vẫn chưa có.

### Nhật ký phép đo mới

- Local: 12/12 unit/integration test đạt, gồm HTTP trên localhost.
- Pi: 12/12 test đạt. Smoke ambient, 48 kHz/block 128 trong khoảng 5 giây: 1.893 callback, mean 0,802 ms, max 1,440 ms, 0 xrun, 0 deadline miss. File `reports/live_20261218_200548_794393.md`.
- Ma trận 12 cấu hình hoàn tất (4 preset × block 64/128/256, 10 giây/cấu hình). Tất cả 0 xrun; riêng ambient/block 64 có 1 deadline miss. Các cấu hình block 128/256 trong lượt ngắn đều 0 miss.
- Soak block 128, đổi preset/điều khiển: **900,236 giây, 337.504 callback, 443 sự kiện điều khiển, 2 output underflow, 1 deadline miss**. Lifetime mean 0,557 ms; max 2,930 ms > budget 2,667 ms. CPU process 29,61% một lõi. Không kết luận block 128 hoàn toàn ổn định.
- Bảng và báo cáo gốc: [Kết quả ma trận và soak](reports/matrix_20261218_200557/KET_QUA.md), [nhật ký từng lượt](reports/matrix_20261218_200557/SUMMARY.md).
- *(19/12: mặc định đã đổi lại 128.)* **Mặc định realtime và block soak mới là 256** (budget 5,333 ms) để có thêm dư địa xử lý; có thể chọn `--block 128` để tiếp tục tối ưu. Đã thử thêm **120,204 giây có điều khiển: 22.502 callback, 0 xrun, 0 deadline miss**, mean 0,794 ms, max 2,553 ms, CPU process 21,284% một lõi. [Báo cáo block 256](reports/block256_followup/live_20261218_202719_163683.md). Chưa chạy lại đủ 15 phút ở block 256; số đo 2 phút chưa bảo đảm ổn định mọi điều kiện.
- Kiểm tra web + audio thật ở block 256: upload/đổi WAV, mock GPIO, lưu ngay sau đổi preset và từ chối WAV hỏng đều PASS; 15,616 giây, 0 xrun, 0 deadline miss, max 2,516 ms. Báo cáo trong `reports/web_integration/`.
- Bản cuối đã được chép sang Pi; preset và âm thanh gốc giữ nguyên. Bản sao trước lần đồng bộ bổ sung nằm trong `backups/final-20261218/`.
- Ma trận ngắn là kiểm tra ban đầu, không thay thế benchmark 5 phút/cấu hình. Chưa đổi kernel/governor, chưa đo loopback vật lý, chưa đánh giá nghe chủ quan hoặc chạy với các file guitar riêng của bạn.

---

## Lịch sử đánh giá trước bản sửa


Cập nhật kiểm tra: **18/12/2026**. Đối chiếu mã nguồn, 6 báo cáo có sẵn trong `reports/` và yêu cầu đề tài số 11 trong ảnh. Đây là bản đánh giá hiện trạng; các hạng mục đề xuất bên dưới chưa được triển khai trong lần kiểm tra này.

## 1. Mục tiêu và phạm vi phù hợp kinh phí

**Đề gốc:** Real-Time Guitar Multi-Effects Pedal — bộ xử lý hiệu ứng âm thanh nhạc cụ độ trễ thấp. Yêu cầu có Pi, audio HAT độ trễ thấp, JACK/ALSA, kernel PREEMPT_RT, footswitch GPIO và rotary encoder. Sản phẩm tối thiểu gồm vỏ pedal có điều khiển, DSP engine, quản lý preset và báo cáo latency/CPU; mục tiêu độ trễ <10 ms.

**Nguồn lực hiện tại:** người thực hiện có Raspberry Pi 4, không có kinh phí mua thêm phần cứng. Hướng hoàn thành khả thi là **bộ xử lý hiệu ứng realtime trên Pi 4, dùng file WAV làm nguồn âm thanh và giao diện web mô phỏng mặt pedal**. DSP vẫn chạy thật trên Pi, xử lý từng block trong callback âm thanh.

Có thể tận dụng đầu ra 3,5 mm hoặc HDMI của Pi 4 với thiết bị nghe sẵn có. Jack 3,5 mm là đầu ra âm thanh, không phải đầu vào guitar/micro; phần mềm không thay thế được ADC và mạch đầu vào nhạc cụ còn thiếu. Xem [tài liệu âm thanh Raspberry Pi](https://www.raspberrypi.com/documentation/computers/getting-started.html) và [datasheet Pi 4](https://pip-assets.raspberrypi.com/categories/545-raspberry-pi-4-model-b/documents/RP-008341-DS-1-raspberry-pi-4-datasheet.pdf).

Phạm vi này đáp ứng được phần lớn phần mềm và thực nghiệm xử lý theo deadline. **Chưa đáp ứng nguyên trạng yêu cầu phần cứng của đề gốc**; cần thống nhất với giảng viên việc dùng nguồn WAV và mặt pedal ảo thay cho audio HAT, nút/encoder và vỏ thật. Không ghi nhận “đạt <10 ms đầu vào–đầu ra” nếu chưa có phép đo tương ứng.

## 2. Đã làm được gì?

| Hạng mục | Bằng chứng | Hiện trạng |
|---|---|---|
| Distortion, delay, chorus, reverb | `guitarfx/effects.py` | Có thuật toán và trạng thái liên tục giữa các block |
| Chuỗi DSP | `guitarfx/chain.py` | Thêm/xóa/đổi thứ tự, bật/tắt từng hiệu ứng, bypass, volume |
| Chuyển preset | `chain.py`, `controller.py` | Crossfade 30 ms; điều khiển qua queue, áp dụng đầu block |
| Quản lý preset | `guitarfx/store.py`, `presets.json` | Lưu, lưu thành, đổi tên, xóa; ghi file bằng thay thế atomic |
| Mặt pedal ảo | `static/index.html`, `web_ui.py` | 3 footswitch, 2 encoder, phím tắt, quản lý chuỗi/preset, hiển thị số đo |
| GPIO | `gpio_inputs.py` | Có chế độ thật và `MockFactory`; chưa xác minh chân thật |
| File âm thanh realtime | `realtime.py --wav` | Có: đọc WAV, chuyển mono/resample, phát lặp và xử lý DSP trong callback |
| Âm thanh đầu vào trực tiếp | `realtime.py` không có `--wav` | Có mã full-duplex; chưa có bằng chứng chạy với guitar/interface thật |
| Benchmark offline | `offline_test.py` | Có nguồn giả lập tiếng gảy, xuất WAV và đo thời gian DSP |
| Kernel RT và chỉnh block | 6 file `reports/live_*.md` | Có báo cáo kernel thường/RT với block 64, 128, 256 |
| Đo latency và tải xử lý | `guitarfx/report.py` | Có mean, percentiles, max, load, xrun, trễ queue điều khiển |
| Loopback vật lý | `measure_latency.py` | Có công cụ, chưa thấy báo cáo loopback; cần đường thu/phát và cáp |
| Audio HAT, vỏ pedal, nút/encoder thật | Không có minh chứng trong dự án | Chưa hoàn thành phần cứng theo đề gốc |
| Chọn/upload WAV trên web | Không có endpoint hoặc bộ chọn file | Chưa có; hiện chọn file lúc chạy dòng lệnh |
| JACK/ALSA | `sounddevice` qua PortAudio | Chưa ghi host API/thiết bị cụ thể trong báo cáo để xác nhận backend thực tế |

Không quy đổi thành phần trăm hoàn thành vì chưa có trọng số chấm điểm và chưa thống nhất phạm vi thay thế phần cứng.

## 3. Kiến trúc và giới hạn giả lập

```text
WAV trên Pi → đọc/chuyển mono/resample trước khi phát → nguồn block lặp
                                                        ↓
Web / bàn phím → Controller → queue → Chain → clip → PortAudio → đầu ra Pi
GPIO thật/mock ──────┘                  ↓
                                thời gian DSP → báo cáo
```

- File WAV thay thế **nguồn mẫu đầu vào**. Dự án chưa mô phỏng đặc tính điện, nhiễu, clock, ADC/DAC hoặc driver của một audio HAT cụ thể.
- Web gửi sự kiện thẳng vào Controller. Bấm nút web **không tạo cạnh tín hiệu trên chân MockFactory**. Vì vậy web kiểm tra logic điều khiển; test GPIO mock phải chủ động kích mức chân/quadrature riêng.
- `--gpio mock` chỉ khởi tạo các đối tượng chân giả, không tự sinh thao tác nhấn/xoay.
- Âm thanh phát ở thiết bị đầu ra của máy chạy Python. Mở web từ laptop/điện thoại không chuyển âm thanh sang trình duyệt đó.
- Offline chạy nhanh nhất có thể và xuất file; realtime nhận callback theo nhịp thiết bị đầu ra. Đọc toàn bộ file vào RAM trước khi phát không làm chế độ `--wav` trở thành xử lý offline: hiệu ứng vẫn được tính trong lúc phát và phản hồi điều khiển.

## 4. Thông số hiện tại

| Thông số | Giá trị / ý nghĩa |
|---|---|
| Ngôn ngữ/thư viện | Python, NumPy, SciPy, sounddevice/PortAudio, gpiozero |
| Sample rate mặc định | 48.000 Hz |
| Block mặc định | 128 mẫu, deadline danh nghĩa 2,667 ms |
| Các block đã có báo cáo | 64 → 1,333 ms; 128 → 2,667 ms; 256 → 5,333 ms |
| Ràng buộc chorus | `block < 0,006 × sample_rate`; các mức 64/128/256 dùng được ở 48 kHz |
| Định dạng bên trong | Mono float64; stream float32, 2 kênh đầu ra cùng một tín hiệu mono |
| WAV nhập | Các định dạng WAV mà SciPy đọc được; stereo lấy trung bình kênh, resample về `--sr` |
| Chuẩn hóa WAV hiện tại | Đưa peak về 0,5; thay đổi mức âm gốc trước DSP |
| Chuyển preset | Crossfade 30 ms; đuôi preset cũ kết thúc sau khoảng chuyển tiếp |
| Volume / đầu ra | 0–1,5, bước 0,05; clip đầu ra về [-1, 1] |
| Web | Cổng mặc định 8000, bind `0.0.0.0`; UI lấy trạng thái mỗi 300 ms |
| GPIO BCM | PREV 5, NEXT 6, BYPASS 13; ENC1 A/B/SW 17/27/22; ENC2 23/24/25 |
| Debounce nút | 30 ms; không phải thời gian xử lý audio |
| Preset mặc định | `clean`, `crunch`, `lead`, `ambient` |

| Hiệu ứng | Thuật toán / dải tham số |
|---|---|
| Distortion | tanh + low-pass; drive 1–30, tone 500–8.000 Hz, level 0–1 |
| Delay | Ring buffer feedback; time 20–1.000 ms, feedback 0–0,95, mix 0–1 |
| Chorus | Delay điều chế sine; nền 12 ms, rate 0,1–5 Hz, depth 0–6 ms, mix 0–1 |
| Reverb | 4 comb song song, 2 all-pass nối tiếp, low-pass; room 0,3–0,95, damp 1.000–8.000 Hz, mix 0–1 |

Thời gian echo/reverb là hiệu ứng có chủ đích, không dùng làm số đo độ trễ truyền xuyên hệ thống.

## 5. Kết quả đã có trong dự án

Các báo cáo ngày 17/12/2026 ghi môi trường `aarch64`, Python 3.13.5, kernel `6.18.65+rpt-rpi-v8` hoặc bản `-rt`. Đây là bằng chứng từ file lưu sẵn; lần kiểm tra này không kết nối trực tiếp Pi và báo cáo chưa ghi model bo mạch.

| Báo cáo trong `reports/` | RT | Block | Callback | Mean ms | P99 ms | Max ms | Load % | Xrun |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `live_20261217_005650.md` | Không | 64 | 61894 | 0,162 | 0,242 | 0,429 | 12,179 | 0 |
| `live_20261217_005709.md` | Không | 128 | 5678 | 0,169 | 0,263 | 0,459 | 6,356 | 0 |
| `live_20261217_005812.md` | Không | 256 | 11023 | 0,195 | 0,315 | 1,148 | 3,664 | 0 |
| `live_20261217_012120.md` | Có | 64 | 15764 | 0,159 | 0,194 | 0,436 | 11,911 | 0 |
| `live_20261217_012154.md` | Có | 128 | 11069 | 0,171 | 0,208 | 0,429 | 6,405 | 0 |
| `live_20261217_012220.md` | Có | 256 | 4231 | 0,197 | 0,270 | 0,463 | 3,688 | 0 |

Tất cả dùng 48 kHz, `--wav out/input.wav`, GPIO mock, device `default`, output latency do driver báo 5,33 ms. Max thời gian đo được đều nhỏ hơn ngân sách block tương ứng. P99 bản RT thấp hơn ở cả ba block trong các mẫu này, nhưng thời lượng/số callback khác nhau và không ghi preset, nên chưa đủ kết luận RT luôn tốt hơn hoặc mọi hiệu ứng đã được benchmark trên Pi. Code khởi động ở `clean` (chuỗi rỗng); không có lịch sử điều khiển thì không biết báo cáo đã bao phủ preset nặng hay chưa.

**Phân biệt số đo:**

- `load_pct = mean_ms / budget_ms × 100` là tỷ lệ ngân sách block dùng cho đoạn được đo; không phải % CPU toàn máy hoặc CPU của cả process.
- Bộ đếm thời gian hiện bắt đầu trong `process_block`, bao gồm Chain và ghi output, bỏ qua phần lấy/nối WAV hoặc chuyển kiểu input nằm trước đó. Không gọi đây là thời gian toàn bộ callback.
- `xruns` tăng khi callback có status khác rỗng; cần lưu từng loại cờ để phân biệt underflow/overflow và trạng thái khác. Không có cờ trong một lần chạy không bảo đảm mọi lần chạy đều ổn định.
- 5,33 ms là **reported output latency**, không phải phép đo loopback ADC → DSP → DAC. Không cộng tùy ý các con số này rồi tuyên bố đạt <10 ms.
- `measure_latency.py` đo đường thu/phát bằng `playrec`, không chạy qua Chain; ngay cả khi có kết quả cũng cần tách khỏi phép đo toàn bộ pedal có DSP.
- Queue latency bắt đầu khi `chain.post()` được gọi, không bao gồm mạng, web hay debounce trước đó. Sáu báo cáo hiện chưa có mục thống kê sự kiện điều khiển.

## 6. Kiểm tra thực hiện ngày 18/12/2026

- `.venv/bin/python -m unittest discover -s tests -v`: **5/5 test đạt**. Bao phủ cơ bản đầu ra hữu hạn, delay đổi tham số, giới hạn chorus, thao tác chain và preset; chưa chứng minh chất lượng âm thanh hay realtime dài hạn.
- Smoke test WAV stereo 44,1 kHz dài 0,1 giây → 4.800 mẫu mono float64 ở 48 kHz; chạy qua bốn preset đều cho đầu ra hữu hạn.
- Benchmark offline 48 kHz/block 128 chạy trong thư mục tạm để giữ các WAV hiện có. Mean clean/crunch/lead/ambient lần lượt khoảng **0,008 / 0,016 / 0,021 / 0,055 ms**. Đây là số đo môi trường kiểm tra hiện tại, **không phải benchmark mới trên Pi 4**.
- GPIO mock khởi tạo được 7 đối tượng; kích thử chân NEXT và nút ENC1 tạo đúng sự kiện `preset_next` và `encoder_press(id=1)`. Chưa kiểm thử đầy đủ chuỗi quadrature hai encoder.
- Thử liệt kê thiết bị audio không trả kết quả trong phiên kiểm tra và đã được dừng. Chưa xác minh phát ra loa, UI trên trình duyệt hoặc streaming realtime trực tiếp ở môi trường này.

## 7. Các phần còn thiếu và vấn đề cần sửa

### Ưu tiên 1 — tính đúng và bằng chứng realtime

1. **Lưu preset có thể lấy trạng thái cũ:** đã tái hiện chọn `lead` từ `clean`, gọi lưu trước callback kế tiếp thì `lead` nhận chuỗi rỗng. Nguyên nhân Controller đổi `current` ngay, trong khi Chain chưa xử lý queue. Cần cơ chế xác nhận phiên bản trạng thái đã áp dụng trước khi lưu/chụp snapshot.
2. **Thống kê vòng lấy sai mẫu gần nhất:** đã tái hiện `Stats(cap=4)` nhận các giá trị 0…5, `values(last=2)` trả [2,3] thay vì [4,5]. Cần lấy mẫu theo vị trí con trỏ vòng. Với cap mặc định 200.000, lỗi này xuất hiện sau khoảng 4,44 / 8,89 / 17,78 phút ứng với block 64 / 128 / 256 ở 48 kHz. Sau khi đầy, báo cáo cũng chỉ giữ tối đa cap mẫu, còn `callbacks` vẫn là tổng toàn phiên.
3. **Bổ sung metadata:** model Pi, tên thiết bị/host API, preset/chuỗi đang chạy, thời lượng, nguồn WAV, governor và điều kiện tải. Ghi riêng tải DSP, CPU process, xrun và số block vượt deadline.
4. **Đo mỗi preset và thao tác điều khiển:** nhất là `ambient`, chuyển preset liên tục và chỉnh tham số khi đang phát. Không lấy kết quả của `clean` đại diện cho toàn hệ thống.

### Ưu tiên 2 — trải nghiệm nhập âm thanh và giả lập

5. Hiện chỉ nhập WAV bằng `--wav`; MP3/FLAC, upload web và đổi nguồn không dừng stream chưa có. Nếu bổ sung upload: giải mã/resample ngoài callback, đưa nguồn đã sẵn sàng qua queue, giới hạn dung lượng và crossfade khi đổi nguồn.
6. Cần xử lý WAV rỗng/hỏng, dữ liệu NaN/Inf, WAV unsigned 8-bit (loader hiện chưa trừ mức giữa), sample rate/block không hợp lệ. Chuẩn hóa peak tự động cũng cần nêu rõ hoặc cho phép tắt để bảo toàn độ lớn tín hiệu nhập.
7. Phát lặp nối đuôi file với đầu file có thể gây tiếng tách nếu không liên tục; cân nhắc crossfade vòng lặp. File được đọc toàn bộ vào RAM, chưa có nguồn streaming từ đĩa cho file dài.
8. Nối các thao tác mặt pedal với test chân mock nếu muốn chứng minh đường GPIO; thêm kiểm thử cạnh nút, debounce và hai chiều quay encoder.

### Ưu tiên 3 — hoàn thiện bài nộp

9. Chốt phạm vi mô phỏng với giảng viên; kèm sơ đồ phần thật/phần giả, video demo, test matrix và báo cáo số liệu có thể chạy lại.
10. Chưa có benchmark tải nền dài hạn, kiểm thử HTTP tự động, kiểm thử giải phóng tài nguyên khi lỗi/Ctrl+C hoặc xác minh tín hiệu đo loopback bằng tiêu chí tương quan.
11. Callback vẫn cấp phát mảng NumPy và xử lý queue không giới hạn mỗi block. PREEMPT_RT không tự biến chương trình Python thành hệ hard realtime. Khi cần tối ưu, giảm cấp phát và giới hạn việc điều khiển trong callback theo [hướng dẫn sounddevice](https://python-sounddevice.readthedocs.io/en/latest/api/streams.html).

## 8. Chạy ngay với file tự chọn, không cần audio HAT

Chạy các lệnh từ thư mục dự án trên Pi đã cài các dependency theo README chính. Đưa file WAV vào Pi trước; đường dẫn là đường dẫn trên Pi, không phải trên thiết bị mở trình duyệt.

```bash
source .venv/bin/activate
python realtime.py --list
python realtime.py --wav "/duong/dan/ban-thu.wav" --sr 48000 --block 128 --gpio mock
```

Nếu đầu ra mặc định không đúng, thêm `--device N`, thay N bằng chỉ số thiết bị có output lấy từ `--list`. Có thể dùng `--gpio off` để chỉ điều khiển qua web/bàn phím.

Mở `http://<IP-cua-Pi>:8000`. Chọn `crunch`, `lead`, `ambient`, thử BYPASS và chỉnh tham số khi âm thanh đang chạy; `clean` ban đầu chưa có hiệu ứng. Trong terminal: `n`/`p` đổi preset, `b` bypass, `r` ghi báo cáo, `q` dừng và ghi báo cáo. File hiện phát lặp đến khi dừng; muốn đổi file thì chạy lại với đường dẫn khác. Dùng `r`/`q` để có báo cáo vì Ctrl+C hiện chưa được xử lý để luôn ghi báo cáo.

Không có thiết bị nghe phù hợp thì vẫn kiểm tra thuật toán bằng offline:

```bash
python offline_test.py --wav "/duong/dan/ban-thu.wav" --report
```

Lệnh offline ghi lại `out/input.wav` và các file `out/<preset>.wav`; sao lưu nếu cần giữ kết quả cũ. Offline giữ sample rate của WAV nhập, còn chế độ realtime resample về `--sr`.

## 9. Kịch bản nghiệm thu đề xuất với phần cứng sẵn có

1. Dùng cùng một WAV, cùng đầu ra và mức âm lượng; ghi tên file, sample rate, thiết bị và cấu hình Pi.
2. Chạy từng preset ở block 64/128/256 trên kernel thường và RT nếu còn hai môi trường; mỗi cấu hình ít nhất 5 phút và ghi rõ thời lượng. Sửa thống kê vòng trước khi dựa vào số đo cửa sổ gần nhất.
3. Có thêm lượt thử 15–30 phút với `ambient`, đổi preset/bypass/encoder và tải nền có ghi nhận điều kiện. Theo dõi tiếng đứt, xrun, p99/max và số block vượt deadline.
4. Lưu báo cáo sau từng lượt, có preset và điều kiện chạy; quay video nghe trước/sau hiệu ứng và thao tác web cùng lúc.
5. Kết luận đúng phạm vi: “Xử lý WAV realtime trên Pi 4, điều khiển pedal ảo, tải DSP và độ ổn định theo số đo”. Để mục ADC/HAT, pedal vật lý và latency guitar thật <10 ms ở trạng thái chưa kiểm chứng/ngoài phạm vi đã được giảng viên chấp thuận.

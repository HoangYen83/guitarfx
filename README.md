# GuitarFX - pedal guitar đa hiệu ứng (đề tài 11)

Xem [tổng quan đề tài, thông số và tiến độ kiểm tra](README_TONG_QUAN.md) để biết phần đã làm, giới hạn giả lập khi chỉ có Pi 4 và cách chạy realtime với WAV tự chọn.

## Cài đặt (Ubuntu / Raspberry Pi OS)
    sudo apt install python3-venv python3-pip libportaudio2 jackd2
    python3 -m venv .venv && source .venv/bin/activate
    pip install numpy scipy sounddevice gpiozero

## Cấu trúc
- guitarfx/effects.py   : Distortion, Delay, Chorus, Reverb. Mỗi hiệu ứng khai báo PARAMS (min, max, step)
- guitarfx/chain.py     : chuỗi hiệu ứng chạy trong luồng audio, crossfade khi đổi preset, bypass/volume mượt
- guitarfx/controller.py: **một cửa duy nhất** cho mọi nguồn điều khiển (web, bàn phím, GPIO)
- guitarfx/store.py     : đọc/ghi presets.json (lưu, lưu thành, đổi tên, xóa)
- guitarfx/report.py    : thu số liệu callback và ghi báo cáo latency & CPU (Markdown)
- web_ui.py + static/index.html : mặt pedal giả lập (3 footswitch, 2 encoder, sửa chuỗi & quản lý preset, số đo)
- gpio_inputs.py        : nối GPIO thật (hoặc pin giả) vào controller. CHƯA test trên chân thật
- offline_test.py       : chạy mọi preset trên file wav, đo tải CPU (không cần thiết bị audio)
- realtime.py           : chạy live (ngõ vào thật hoặc lặp file `--wav` / upload `--file-mode`) + web UI
- guitarfx/audio_source.py: kiểm tra WAV, resample, fade vòng lặp và chuyển nguồn
- benchmark_pi.py       : ma trận preset/block và thử dài có điều khiển
- measure_latency.py    : đo độ trễ vòng bằng cáp loopback
- tests/test_guitarfx.py: unit test cho DSP, Chain, Controller, PresetStore
- tests/test_latency.py : chứng minh DSP trễ 0 mẫu, kiểm tra công thức đo độ trễ và ngân sách CPU block 128

## Sự kiện điều khiển (controller)
preset_next / preset_prev / preset_select / bypass_toggle / encoder_rotate(id, delta) /
encoder_press(id) / select(slot, param) / slot_add(kind) / slot_remove(slot) / slot_move(slot, delta) /
preset_save / preset_save_as / preset_rename / preset_delete

- Encoder 1: xoay = chỉnh tham số đang chọn, nhấn = chuyển sang tham số/hiệu ứng kế
- Encoder 2: xoay = âm lượng, nhấn = bật/tắt hiệu ứng đang chọn
- Footswitch: PREV, NEXT, BYPASS

## Chạy
    python -m unittest discover -s tests -v  # chạy unit test
    python offline_test.py --report          # test + báo cáo CPU theo preset
    python realtime.py --file-mode --gpio mock --preset lead  # mở web để nạp WAV từ máy tính
    python benchmark_pi.py --wav out/input.wav --seconds 60 --soak-seconds 900
    python realtime.py --list                # liệt kê thiết bị audio
    python realtime.py --device 3            # chạy live, mở http://localhost:8000
    python realtime.py --wav out/input.wav --gpio mock  # chạy realtime lặp file wav (không cần audio input)
    python realtime.py --gpio mock           # nối GPIO giả (test code GPIO không cần Pi)
    python realtime.py --gpio real           # trên Pi, với nút và encoder thật
    python measure_latency.py                # cần cáp loopback ra->vào

Trên Pi mở UI từ máy khác: http://<ip-của-pi>:8000. Lệnh `r` trong console (hoặc thoát bằng `q`)
ghi báo cáo vào reports/.

## Tối ưu Real-Time trên Raspberry Pi
- Kiểm tra kernel `PREEMPT_RT`: `uname -a` (báo cáo trong `reports/` tự ghi nhận `preempt_rt`).
- Chuyển CPU governor sang `performance` trước khi đo:
  `echo performance | sudo tee /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor`
- So sánh `--block 64`, `128`, `256` để chọn mức cân bằng giữa độ trễ (`budget_ms`) và `xruns`.
- Tuỳ chọn `--rt-prio 80`: luồng audio xin `SCHED_FIFO` (mặc định `0` = tắt, hành vi như cũ). Báo cáo ghi `audio_thread`; nếu thấy `default scheduling (...)` thì cấp quyền rtprio (bên dưới).

## Chứng minh độ trễ < 10 ms (chỉ cần Pi)
Mặc định là **block 128 @ 48 kHz (2,67 ms/block)**. Block 256 không thể < 10 ms vì 1 block vào + 1 block ra = 10,67 ms. Mỗi callback lấy mốc thời gian ALSA/PortAudio và ghi:

    độ trễ vào→ra = 1 block thu (ADC ảo, 2,67 ms) + 0 mẫu DSP + hàng đợi ra (DAC time − now, đo thật)

- `0 mẫu DSP` được chứng minh bằng `tests/test_latency.py`: xung ở mẫu 0 ra ngay mẫu 0 với mọi hiệu ứng/preset.
- Khi chạy với ngõ vào thật (`realtime.py` không có `--wav`), công thức đổi sang `DAC time − ADC time` đo trực tiếp.
- Báo cáo `live_*.md` có mục **End-to-end latency** với kết luận **PASS** chỉ khi: max cả phiên < 10 ms, 0 deadline miss, 0 xrun. Web UI hiện số này trực tiếp.

Các bước trên Pi:

    # 1 lần: cho phép ưu tiên realtime (đăng xuất/đăng nhập lại sau đó)
    echo '@audio - rtprio 95' | sudo tee /etc/security/limits.d/audio-rt.conf
    sudo usermod -aG audio $USER
    echo performance | sudo tee /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor
    python -m unittest discover -s tests -v
    python realtime.py --list                     # tìm thiết bị ra, ví dụ "bcm2835 Headphones ... (hw:2,0)"
    # 5 phút preset nặng nhất; nếu "default" (PipeWire) có hàng đợi lớn thì dùng --device hw:X,Y
    python realtime.py --wav Input/guitar1.wav --preset ambient --rt-prio 80 --seconds 300 --web 0 --label latency_proof
    # ma trận + soak 15 phút có đổi preset/điều khiển, SUMMARY.md có cột PASS/FAIL
    python benchmark_pi.py --wav Input/guitar1.wav --seconds 60 --blocks 64 128 --soak-seconds 900 --rt-prio 80

Nếu hàng đợi ra lớn (max > ~7 ms) thử `--latency 0.003` hoặc `--block 64`. Giới hạn trung thực khi ghi báo cáo:
ADC là ảo (WAV); codec thật cộng thêm group delay bộ chuyển đổi (thường < 1 ms) — khi có audio HAT, `measure_latency.py` đo lại bằng cáp.

## Giải thích các file báo cáo (`reports/`)
- **`offline_*.md`** *(từ `offline_test.py --report`)*: Test tải CPU riêng của thuật toán DSP trên từng preset (`clean`, `crunch`, `lead`, `ambient`), kiểm tra `load %` (< 30% tốt), `max ms` (< `budget_ms`), và `peak` (< 1.0 để không vỡ tiếng).
- **`live_*.md`** *(từ `realtime.py` khi bấm `r` hoặc thoát bằng `q`)*: Test độ ổn định thời gian thực khi vừa phát audio vừa điều khiển qua Web UI/GPIO:
  - `kernel` & `preempt_rt`: xác nhận Pi chạy kernel thường (`False`) hay kernel thời gian thực `PREEMPT_RT` (`True`).
  - `mean_ms` / `p99_ms` / `max_ms`: thời gian xử lý 1 block trung bình và mức trễ đỉnh (jitter) khi OS chạy nền.
  - `xruns`: số lần trễ deadline gây vấp/rớt âm thanh (lý tưởng = `0`).
  - `Control event -> applied in audio thread`: độ trễ từ lúc bấm điều khiển tới lúc áp dụng trong luồng audio (`ms`).
- **`loopback_*.md`** *(từ `measure_latency.py`)*: Đo tổng độ trễ vòng phần cứng ADC + DAC qua cáp loopback Output → Input (mục tiêu `< 10 ms`).

## Đồng bộ Ubuntu <-> Raspberry Pi (`rsync`)
**Lưu ý:** Mọi lệnh `rsync` dưới đây đều chạy trên **terminal máy Ubuntu** (`phananh233828`), **không** chạy bên trong cửa sổ SSH của Pi (`pisyga`).

- Đẩy code từ Ubuntu sang Pi:
  ```bash
  rsync -avz --exclude '.venv' --exclude '__pycache__' --exclude 'out' --exclude 'reports' \
    ~/Documents/guitarfx/ pisyga@192.168.1.176:~/guitarfx/
  ```
- Kéo báo cáo (`reports/`) từ Pi về Ubuntu:
  ```bash
  rsync -avz pisyga@192.168.1.176:~/guitarfx/reports/ ~/Documents/guitarfx/reports/
  ```

## Lưu ý
- Block phải <= 256 ở 48 kHz (giới hạn của chorus).
- Đổi preset: crossfade 30 ms, nên đuôi delay/reverb của preset cũ bị cắt sau 30 ms.
- Đổi `time_ms` của Delay được làm mượt theo block để tránh tiếng tách khi đang phát.
- Độ trễ mục tiêu <10 ms phải đo trên cấu hình phần cứng triển khai thực tế; số đo trên laptop không đại diện cho Pi.

# Dữ liệu USDC và USDT tháng 3 năm 2023

Đã tải hai chuỗi **USDC/USD và USDT/USD độc lập từ API spot công khai của Bitstamp**, ở độ phân giải gốc một phút. Dữ liệu thô được giữ nguyên; hai giá USD được ghép theo thời gian để tính q = USDC/USD ÷ USDT/USD.

Đây là giá của một sàn, không phải chỉ số tổng hợp toàn thị trường hay dữ liệu swap của Curve. Bộ này chuẩn bị đầu vào cho ca lịch sử; **chưa chạy evaluation ABM lịch sử**.

## Phạm vi và chất lượng

| Hạng mục | Kết quả |
|---|---|
| Tháng dữ liệu chính | 01/03/2023 đến hết 31/03/2023, UTC |
| Độ phân giải | 60 giây, OHLCV nguồn gốc |
| Mỗi cặp trong tháng | 44.640 nến; 0 mốc thiếu, 0 trùng, 0 hàng OHLC không hợp lệ |
| Phần lấy thêm | 28/02/2023 để có dữ liệu trước thời điểm bắt đầu và kiểm tuổi giá |
| Dữ liệu thô | 94 response JSON nguyên gốc, tổng 92.160 hàng cho hai cặp và 32 ngày |
| Cửa sổ sự kiện được chuẩn bị | 09/03/2023 00:00 UTC đến trước 16/03/2023 00:00 UTC; 10.080 hàng |
| Warm-up của cửa sổ sự kiện | 5 hàng giá lịch sử thật trước thời điểm bắt đầu |
| Nội suy hoặc tự điền giá | Không có |
| Dấu vết nguồn | URL từng request, thời điểm tải UTC, HTTP metadata và SHA-256 |

## Tệp nên dùng

| Tệp | Nội dung |
|---|---|
| `clean/USDC_USD_1m_2023_03.csv` | OHLCV USDC/USD, cờ volume dương và tuổi giá xấp xỉ |
| `clean/USDT_USD_1m_2023_03.csv` | OHLCV USDT/USD, cùng cấu trúc |
| `clean/paired_USDC_USDT_USD_1m_2023_03.csv` | Hai close USD ghép theo timestamp nến gốc, q và giá dạng WAD |
| `clean/model_input_2023_03.csv` | Toàn tháng theo thời điểm giá close đã khả dụng |
| `clean/model_input_event_2023_03_09_to_16.csv` | Cửa sổ 7 ngày để chuẩn bị thí nghiệm sự kiện |
| `clean/warmup_event_5m.csv` | 5 phút ngay trước cửa sổ, scenario_timestamp = -300..-60 giây |
| `reports/quality_report.json` | Độ phủ, extrema, volume bằng 0, tuổi giá và giới hạn |
| `reports/verification.json` | Kết quả kiểm dữ liệu đã làm sạch so với raw |
| `reports/event_prices_2023_03.png` | Biểu đồ hai giá USD và q |
| `reports/cross_venue_spot_checks.json` | Hai đối chiếu tại các phút cực đoan với giao dịch Kraken |
| `raw/download_manifest.json` | Hồ sơ 94 request nguồn chính |
| `provenance_manifest.json` | Hash mọi tệp trong gói và định nghĩa xử lý |

## Quy ước thời gian để tránh dùng giá tương lai

Timestamp nến nguồn được xử lý như thời điểm mở nến; close của nến t được dùng từ **t + 60 giây**. Hai trường `bar_open_time_utc` và `available_time_utc` được giữ riêng.

Ví dụ, nến mở lúc 07:17 ngày 11/03 có close 0,81029 USD; bảng đầu vào đưa giá này vào thời điểm 07:18 UTC. `timestamp_utc` trong các tệp model_input là thời điểm khả dụng, còn `scenario_timestamp` là số giây kể từ đầu cửa sổ. Controller/agent tiếp tục áp dụng độ trễ quan sát của mô hình bên trên dữ liệu này.

Bảng paired chính chọn nến có thời điểm mở trong tháng 3. Bảng model_input tháng chọn thời điểm khả dụng trong tháng 3; vì vậy hàng 00:00 ngày 01/03 dùng nến cuối ngày 28/02. Đây là căn chỉnh thời gian từ dữ liệu đã lấy thêm, không phải tự điền giá.

## Volume bằng 0 và các điểm giá cực đoan

API trả nến cho đủ mọi phút, nhưng **83,02% nến USDC và 72,01% nến USDT trong tháng có volume bằng 0**. Trong cửa sổ 09–15/03, số phút volume bằng 0 lần lượt là 6.607 và 6.104. Dữ liệu đầy đủ mốc phút không có nghĩa mỗi phút đều có một giao dịch mới.

Các nến này được giữ đúng response API. Cột `minutes_since_positive_volume` đo số phút từ nến volume dương gần nhất, chỉ là chỉ báo độ cũ xấp xỉ từ OHLCV; không phải timestamp giao dịch cuối chính xác. Trong cửa sổ sự kiện, giá này có thể cũ tới 105 phút với USDC và 67 phút với USDT. `locally_filled=False` nghĩa nhóm không tự tạo các nến đó.

Các mức cực đoan sau cũng được giữ nguyên:

- USDC: close thấp nhất **0,81029 USD** (khả dụng 11/03/2023 07:18 UTC); low trong nến thấp nhất **0,80526 USD**.
- USDT: close cao nhất **1,04755 USD** (khả dụng 13/03/2023 17:08 UTC).
- Ở hai phút tương ứng, close dựng từ giao dịch Kraken là **0,88000000** và **1,00380000** USD. Đối chiếu này chỉ kiểm hai điểm đã chọn, không phải nguồn Kraken đủ tháng và không phải đánh giá đại diện toàn thị trường.

Vì có khác biệt theo sàn và nhiều nến volume bằng 0, nên đặt tên ca nghiên cứu là **stress-test trên đường giá Bitstamp tháng 3/2023**. Khi muốn khái quát sang thị trường ngoài, cần xét thêm nguồn giá khác hoặc độ nhạy với chất lượng giá. Mọi quy tắc xử lý điểm cực đoan/giá cũ phải được định trước, tách khỏi kết quả LP; bộ này chưa lọc hoặc thay thế bất kỳ giá nào.

## Chạy lại

Các bước tải, làm sạch và xác minh chỉ dùng thư viện chuẩn Python, chạy được trên Python 3.12/3.13; không cần API key. Chạy từ thư mục gói:

```bash
python scripts/download_bitstamp.py
python scripts/clean_prices.py
python scripts/verify_data.py
```

Script tải sử dụng lại raw nếu URL và SHA khớp. Muốn tải mới hoàn toàn, chạy trong một bản sao gói không có thư mục raw; giữ bản đã nộp để so sánh phiên bản dữ liệu. API có thể điều chỉnh lịch sử sau này, nên raw và hash của lượt tải này là bản chụp dùng nghiên cứu.

Hai bước tùy chọn:

```bash
python scripts/crosscheck_spot.py
python scripts/plot_event.py
```

Chỉ bước vẽ hình cần matplotlib. Tệp `scripts/build_package.py` tạo manifest và ZIP sau khi làm sạch/xác minh.

## Đưa vào dự án ABM

Đọc `INTEGRATION.md`. Cần thêm loader CSV lịch sử; bộ loader hiện tại của demo v0.2 sinh giá từ anchor tổng hợp. Giữ tham số chính sách đã khóa, tạo run/evaluation ID riêng cho ca lịch sử và dùng warm-up thật. Chỉ hoàn thành tải dữ liệu chưa đồng nghĩa đã hoàn thành ca lịch sử trong báo cáo.

## Nguồn

- Bitstamp Public API, mục OHLC: https://www.bitstamp.net/api/
- Hai endpoint: `https://www.bitstamp.net/api/v2/ohlc/usdcusd/` và `https://www.bitstamp.net/api/v2/ohlc/usdtusd/`.
- Kraken public Trades để đối chiếu hai phút: https://docs.kraken.com/api-reference/market-data/get-recent-trades

URL đầy đủ và thời điểm tải của từng response được giữ trong metadata. Raw là dữ liệu từ sàn; script và báo cáo làm sạch không biến nó thành dữ liệu giao dịch của Curve.

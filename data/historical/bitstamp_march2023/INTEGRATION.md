# Đưa dữ liệu lịch sử vào mô hình đã khóa

## 1. Giữ nguyên evaluation tổng hợp

`eval_v1` đã khóa và có kết quả tổng hợp. Tạo ID mới, ví dụ `historical_bitstamp_march2023_v1`, ghi `source_type=observed_exchange_OHLC`, exchange, file path và SHA-256. Không sửa các anchor tổng hợp để nhét thêm giá lịch sử vào cùng run ID.

## 2. Đọc giá lịch sử theo hàng, không nội suy

Tệp event có 10.080 hàng giá khả dụng, cách nhau đúng 60 giây. Đọc `price_usdc_wad`, `price_usdt_wad` và `q_wad` thành integer, rồi tạo list tuple `(pc, pt, q)` theo thứ tự. Kiểm lại `q == pc * 10**18 // pt`.

```python
import csv

with open('clean/model_input_event_2023_03_09_to_16.csv', encoding='utf-8') as f:
    rows = list(csv.DictReader(f))

prices = [
    (int(r['price_usdc_wad']), int(r['price_usdt_wad']), int(r['q_wad']))
    for r in rows
]
assert len(prices) == 10080
assert all(q == pc * 10**18 // pt for pc, pt, q in prices)
```

Đặt horizon_minutes = len(prices)-1 nếu runner ghi cả tick đầu và tick cuối như demo hiện tại. Đây là thời gian từ hàng đầu tới hàng cuối (10.079 phút); khoảng thu thập 7 ngày vẫn có 10.080 quan sát. Giữ `tick_seconds=60`.

## 3. Warm-up và thời điểm quan sát

Tệp warm-up có các quan sát khả dụng lúc 23:55–23:59 UTC ngày 08/03, tương ứng tick -5..-1. Thêm hỗ trợ dãy warm-up này vào `observed_price`; giữ nguyên phép đọc `tick-delay`. Thiếu quan sát yêu cầu thì dừng và báo lỗi, thay vì thay bằng giá hiện tại hoặc giả định 1 USD.

Nếu quét độ trễ dài hơn 5 phút, lấy thêm phần warm-up từ tệp model_input cả tháng. Không thay đổi bước thời gian để làm giảm thời gian chờ mà giữ nguyên K.

## 4. Tham số và hai nhánh

Giữ A0, Amin, lambda, delta_on/off, K, tốc độ, phí, vốn, quy tắc tác nhân và seed theo cấu hình đã khóa. Retail và arbitrage vẫn là hành vi mô phỏng; giá ngoài là đầu vào lịch sử. Trạng thái pool khởi tạo vẫn là giả định của thí nghiệm, trừ khi có dữ liệu pool thực khác được công bố.

Tính t* từ thông tin được phép quan sát. Giữ H=4 giờ hoặc giá trị đã cam kết; kiểm có đủ dữ liệu đến t*+H. Nếu không có điểm tách hoặc thiếu cửa sổ, ghi no_eligible_fork/insufficient_window. Không chọn lại điểm tách để tạo kết quả thuận lợi.

## 5. Chốt chất lượng giá trước khi evaluation

Giữ cờ volume và tuổi giá trong output. Cấu hình nguồn chính giữ nguyên toàn bộ close Bitstamp đã cung cấp. Nếu bổ sung quy tắc về giá cũ hoặc điểm cực đoan, đặt thành profile độ nhạy riêng, ghi trước khi xem kết quả LP và không ghi đè raw.

Hai mẫu Kraken chỉ minh họa khác biệt giữa sàn ở các điểm cực đoan. Chúng chưa đủ để tạo một dãy Kraken liên tục hoặc thay giá trong một số phút của dãy Bitstamp.

## 6. Giới hạn diễn giải

Kết quả sẽ là mô phỏng phản thực trên đường giá lịch sử của Bitstamp. Giá/khối lượng trong tệp này không phải swap/dự trữ của Curve. Dùng ca lịch sử như một phép thử giữ ngoài sau khi khóa mô hình; nó chưa tự hiệu chỉnh được nhu cầu retail, vốn arbitrage hoặc trạng thái pool.

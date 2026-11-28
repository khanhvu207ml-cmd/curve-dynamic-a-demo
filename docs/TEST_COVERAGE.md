# Đối chiếu 40 test T1 của báo cáo v4

Trạng thái theo mục 7.7 của hướng dẫn: PASS = đã chạy đạt với evidence trong phạm vi nêu tại dòng (không thay cho audit mọi cấu hình); FAIL = sai tiêu chí; BLOCKED = thiếu điều kiện kiểm tra; NOT_RUN = chưa chạy đủ phạm vi bắt buộc (có thể đã đạt một phần, ghi ở cột bằng chứng). Không cộng alias P04/S03.

| ID | Trạng thái | Bằng chứng/phạm vi |
|---|---|---|
| M01 | PASS | Chuyển đơn vị 6 decimals; quote 6/18 |
| M03 | PASS | Hai fixture V2 độc lập |
| M07 | PASS | D cân bằng A=5/100/200 và các mức bổ sung |
| M08 | PASS | 300 quote so Decimal chia đôi D + nghiệm bậc hai; residual D lệch |
| M10 | PASS | Python: getD/exp/Pool/Policy ngoài miền đều báo lỗi, policy không tiến tick; EVM: 6 vector getD/expNegWad revert (M10_evm_math_domain). NonConvergence ép vòng là M11 (T2) |
| M13 | PASS | Đổi A ở bể lệch trên EVM, balances giữ nguyên, quote đổi và khớp Python |
| M16 | PASS | Admin 0/0.5 cùng swap; conservation và admin ledger |
| M20 | PASS | Phí cân bằng/offpeg và fallback m<=1 trong hàm toán |
| M22 | PASS | 150 swap exact Python–EVM theo từng bước |
| P02 | PASS | Ngưỡng on strict theo 1 WAD-ulp |
| P05 | PASS | K1 và rate cap có fixture riêng + replay EVM |
| P07 | PASS | off bằng ngưỡng, chuỗi 31 mẫu |
| P08 | PASS | Mẫu ngắt reset count |
| P09 | PASS | Không tăng trong stress/chưa đủ K |
| P10 | PASS | Rate cap độc lập, Amin/A0, integer EVM parity |
| P11 | PASS | Duplicate update revert có receipt |
| P13 | PASS | Event đọc đúng round trễ |
| P14 | PASS | Sửa giá tương lai không đổi actions/economic prefix trước đó |
| P17 | PASS | 801 vector exp so Decimal, clamp Amin và parity integer EVM |
| B01 | PASS | Deploy/approve/init và init một lần |
| B02 | PASS | Signed swap, token balances, event và native gas |
| B03 | PASS | minOut revert, số dư giữ nguyên |
| B04 | PASS | deadline revert, số dư giữ nguyên |
| B05 | PASS | Thiếu allowance và thiếu token được thử riêng |
| B08 | PASS | setA/oracle/keeper/clock/init role checks |
| B09 | PASS | ReentrantToken gọi lại swapExactIn khi chuyển token vào và ra: bị chặn bằng ReentrancyGuardReentrantCall, sổ khớp; khi lỗi lan ra thì swap revert nguyên trạng; mutation bỏ nonReentrant làm check FAIL |
| B12 | PASS | TxJournal: status 0 ghi FAILED, không fill; không có receipt ghi PENDING, dừng ca, không gửi lại; đối soát cùng hash sau khi mine mới thành fill. Retry/backoff là B21 (T2) |
| B16 | PASS | Sepolia: 6 contract có code, 19 tx status=1, swap hai chiều và updatePolicy; địa chỉ/tx/explorer trong deployments/11155111/deployment.json |
| E03 | PASS | Python: vốn/hạn mức hữu hạn, bảo toàn từng token mỗi tick. Anvil (evm_two_wave): mọi chu trình arbitrage gồm swap, chân đối ứng và chuyển phí gas mô hình bằng token thật; ví agent/market/tài khoản chi phí khớp Python mỗi tick; tổng cung bảo toàn |
| E04 | PASS | Fixture tại peg (StableSwap/phí động/V2), lợi thế nhỏ hơn gas và không có tồn kho đều chọn không giao dịch; engine giữ nguyên vốn, không thu phí/gas |
| E05 | PASS | Fixture quyết định có lãi theo giá trễ nhưng thực thi lỗ; log hai giá |
| E07 | PASS | Hash trạng thái kinh tế chuẩn hóa theo vai trò tại t* bằng nhau giữa EVM restore, EVM hold (hai node Anvil độc lập) và Python; gồm pool/admin/surplus, A, stress/count, ví, market, chi phí, clock, round, giá đã phát hành |
| E08 | PASS | Mỗi nhánh khởi động node Anvil mới, deploy và cấp vốn lại từ đầu; trajectory đọc từ chain trước t* giống nhau giữa hai nhánh và trùng Python từng tick |
| E10 | PASS | Python và Anvil: beginHold chỉ keeper, một lần, độ dài khai báo lúc deploy; A on-chain không đổi mọi tick trong [t*, t*+H], state machine vẫn chạy, swap vẫn khớp trong cửa sổ |
| E12 | PASS | window_lock.json có hash; config đổi H hoặc lock bị sửa bị từ chối; endpoint riêng từng nhánh bị paired_window từ chối |
| S01 | PASS | Fixture G min/endpoint; HOLD và hai token cùng giảm USD |
| S04 | PASS | Fixture dấu 900-850=+50 |
| S05 | PASS | Fixture fill=6/10, không bỏ nhu cầu bị từ chối |
| S07 | PASS | Mean [1,2,3]=2, paired bootstrap 10000 và từ chối thiếu cặp |
| S09 | PASS | app/streamlit_app.py chạy headless (Streamlit AppTest): run backend=python chỉ có nhãn "Python (mô phỏng off-chain)", không có badge on-chain; run Anvil ghi chain 31337 và scenario_clock; tab Kiểm chứng lấy nguyên trạng thái T1 |

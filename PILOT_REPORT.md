# Kết quả bước đầu của demo Curve Dynamic A

Bản 0.1 — interface, swap Anvil và pilot theo báo cáo v4.

**Đã có code chạy và bằng chứng thực thi.** Các con số dưới đây đọc từ output được lưu; phạm vi hiện tại là pilot, chưa phải nghiệm thu đầy đủ hoặc kết quả evaluation.

## 1. Những phần đã thực hiện

- Interface Solidity có kiểu và đơn vị; ABI sinh từ compiler được dùng trực tiếp bởi Python.
- Decimal tham chiếu độc lập, Python integer, pool StableSwap/V2, phí động và sổ LP/admin/surplus.
- Controller có hysteresis, K, rate cap, round trễ và quyền keeper; guard đã có kiểm thử Python, chưa replay guard trên EVM.
- Swap ký bằng ví tác nhân trên Anvil; thị trường đối ứng chuyển token thật với nguồn vốn hữu hạn và tài khoản phí riêng.
- ABM có retail, arbitrage hữu hạn vốn, tape dùng chung, hai chuỗi giá USD, hai nhánh chạy lại, hash trạng thái trước can thiệp và thống kê ghép cặp.

## 2. Bằng chứng kiểm chứng

| Hạng mục | Kết quả đã chạy |
|---|---|
| Unit test | 66 test, tất cả đạt |
| Nhóm kiểm tra tích hợp Anvil | 18 nhóm, tất cả đạt |
| Quote/fee/state integer | 150 swap = 50 StableSwap + 50 phí động/admin + 50 V2, khớp Python–EVM ở từng bước |
| Giao dịch Anvil có receipt | 997: 947 thành công, 50 revert được chủ động kiểm tra |
| Ví ký và gas | Token theo đúng ví tác nhân; mức giảm native balance được đối chiếu gasUsed × effectiveGasPrice |
| Đối chiếu policy | K=1 và K=31, mỗi cấu hình 108 tick; A, target, mode, count và round quan sát khớp Python |
| Đổi A ở bể lệch | Số token không đổi; quote thay đổi và vẫn khớp Python |
| Decimals khác nhau | Đã đối chiếu quote 6/18; replay giao dịch hiện tại là 6/6 |
| Hai chân arbitrage | Một chu trình thực trên Anvil; token đầu vào quay về ví, lãi/lỗ và phí có đối ứng |
| Reentrancy (B09) | Token độc hại gọi lại swap khi chuyển vào và ra đều bị ReentrancyGuard chặn; lỗi lan ra thì swap revert nguyên trạng |
| Replay hai nhánh Anvil | Ca `evm_two_wave_short_v1`, seed 101: mỗi nhánh một node mới, 1396/1393 giao dịch, 371/371 lệnh khớp; t*=86, endpoint 176; hash trước can thiệp EVM–EVM–Python bằng nhau; Δy=16,337.71 USDT, ΔG_T=-0.9376 điểm % (đọc từ chain) |
| Receipt (B12) | Journal 997 giao dịch; FAILED và PENDING không thành fill; PENDING dừng ca, đối soát cùng hash, không gửi lại |

Số nhóm tích hợp và số unit test ở đây là cách tổ chức code bản đầu, không phải tổng test T1 đã nghiệm thu. Xem `docs/TEST_COVERAGE.md` để biết phần nào còn thiếu.

## 3. Thiết kế pilot và tiêu chí đạt

- Dataset `synthetic_pilot_two_wave_25m_v1`: giá tổng hợp riêng, dài 660 phút, hồi tạm 25 phút; hai giá USD được nội suy riêng trước khi tính q.
- Sáu cơ chế V2, CH, CL, CF, DA, DW; seed tác nhân 101, 102, 103. Thêm ba lượt DA-hold: tổng 21 lượt, ba cặp can thiệp.
- Dự trữ đầu 1 triệu token mỗi loại; A0=100, Amin=5; phí nền 4 bps; admin=0; vốn, nhu cầu và giới hạn theo config đính kèm.
- t*=250 phút; endpoint chính 490 phút, H=240 phút. Đánh giá hai nhánh trên cùng cửa sổ; đầu ra toàn lượt chạy được ghi riêng.
- DA tăng A lần đầu ở phút 250; DW tăng lần đầu ở phút 610.
- Tất cả lượt bảo toàn từng token; ba cặp có cùng hash kinh tế trước can thiệp; stress và hồi phục xuất hiện đúng quy tắc.
- Thời gian chạy ma trận trên môi trường thực hiện: 162.4 giây. Runtime phụ thuộc máy.

Các tiêu chí pilot được khai báo trong config trước lượt chạy và không yêu cầu Dynamic A phải thắng. Bộ giá cơ sở Bảng 4.2 và lịch sử tháng 3/2023 chưa được dùng trong ma trận pilot này.

## 4. Kết quả quan sát của pilot

| Cơ chế | G thấp nhất trung bình | G cuối toàn lượt trung bình | Tỷ lệ khớp retail trung bình |
|---|---:|---:|---:|
| V2 | -0.1181% | 0.0598% | 98.81% |
| CH | -3.7076% | 0.1080% | 100.00% |
| CL | -1.1957% | 0.0752% | 100.00% |
| CF | -3.6990% | 0.1642% | 100.00% |
| DA | -3.2190% | -2.3361% | 99.93% |
| DW | -2.8846% | -1.6354% | 99.93% |

G là V/HOLD−1, không phải lợi nhuận USD hay LVR. Cột cuối toàn lượt ở phút 660 khác endpoint can thiệp ở phút 490.

Ở ba cặp, USDT cuối cửa sổ của nhánh restore thấp hơn hold trung bình **88,349.53 USDT**. Chiều chênh là y_hold−y_restore, nên dấu dương nghĩa restore còn ít USDT hơn.

Chênh G tại endpoint chính, restore−hold, trung bình **-0.8117 điểm phần trăm**. Đây là tổng tác động của chính sách khôi phục trong cửa sổ, gồm các hệ quả của A và trạng thái dự trữ đã phân kỳ.

CI percentile 95% được bootstrap 10.000 lần trên ba cặp seed, seed bootstrap 20261126. Với chỉ ba seed và một đường giá, CI là thông tin chẩn đoán có điều kiện; không bao phủ bất định hình dạng cú sốc hoặc hành vi thị trường thực.

Kết quả hiện tại cho thấy code tạo được stress, hồi phục và khác biệt hai nhánh có thể kiểm tra. Trong đường giá pilot, Dynamic A có G cuối kỳ thấp hơn các đối chứng A cố định; kết quả này được giữ nguyên và chưa dùng để chọn lại tham số. Cần ma trận độ bền và dữ liệu thực trước khi kết luận về chính sách.

![Pilot seed 101](evidence/pilot/pilot_overview.png)

## 5. Những phần còn chờ

- Replay hai nhánh mới có một ca đại diện ngắn và một seed trên Anvil; ma trận evaluation vẫn chạy bằng Python.
- Cả 40 case T1 đều PASS.
- Evaluation 30 seed (12 kịch bản, 4.140 lượt chạy, thiết kế khóa trước) đã chạy: xem `evidence/evaluation/EVALUATION_REPORT.md`. Guard (DA_G/DW_G) chưa chạy trong evaluation.
- Ca lịch sử Bitstamp 09–15/03/2023 đã chạy (`evidence/historical/HISTORICAL_REPORT.md`, 420 lượt). Còn thiếu dữ liệu pool Curve thực để hiệu chỉnh tác nhân.
- Sepolia đã triển khai; xem `deployments/11155111/deployment.json`.
- Dashboard đã có (S09 PASS). Ramp theo giới hạn hợp đồng thực (T2) chưa chạy.

## 6. Cách tái lập và tệp cần đọc

Chạy các lệnh trong `README.md`. `docs/INTERFACE.md` là quyết định interface và làm tròn. `evidence/evm_smoke.json` có receipt và vector đối chiếu. `evidence/pilot/` có giá, tape, actions, policy, trajectory, summary, paired differences và CI.

Config hash: `036f255d72395a867f994cc1e1f376e3d0c3fd8e16988d134b02369a6f5bf22a`.

Các transaction hash là bằng chứng của blockchain Anvil cục bộ đã chạy; muốn kiểm tra lại cần chạy từ repo. Chúng không phải giao dịch trên Etherscan.

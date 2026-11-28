# Interface đã chốt của demo (bản 0.3)

Nguồn thiết kế: báo cáo v4 và hướng dẫn demo 2.2. Interface được chốt từ bản 0.1. Các bản sau bổ sung `beginHold()` cho thí nghiệm hai nhánh trên EVM nhưng không đổi chữ ký các hàm khác. Trạng thái nghiệm thu nằm trong `docs/TEST_COVERAGE.md`.

## Công cụ và nguồn dùng đối chiếu

- Python 3.13 (môi trường đã chốt, `requirements.lock`), Decimal độc lập để kiểm toán học; Python integer để khớp EVM; NumPy sinh tape và bootstrap ghép cặp, Matplotlib xuất hình.
- Solidity 0.8.30, optimizer 200, viaIR, EVM Cancun; OpenZeppelin Contracts 5.4.0 (`SafeERC20`, `ReentrancyGuard`, `Math.mulDiv`).
- Anvil 1.7.1 chạy cục bộ, chain ID 31337. web3.py 7.14.0 ký giao dịch từ từng ví tác nhân và kiểm receipt.
- Solidity ABI được compiler xuất vào `interfaces/*.json`; Python đọc chính ABI được sinh từ hợp đồng, tránh hai interface viết tay khác nhau.
- Dẫn xuất StableSwap: https://docs.curve.finance/developer/amm/stableswap-ng/utility-contracts/math/
- OpenZeppelin: https://docs.openzeppelin.com/contracts/5.x/api/token/erc20 và https://docs.openzeppelin.com/contracts/5.x/api/utils
- Anvil: https://www.getfoundry.sh/anvil

Các nguồn trên dùng để kiểm cơ chế và cách dùng thư viện. Code này là hợp đồng nghiên cứu hai tài sản với quy ước A riêng, không phải bản sao hợp đồng Curve hoặc Uniswap chính thức.

## Đơn vị và kiểu dữ liệu

| Field | Kiểu | Đơn vị |
|---|---|---|
| `tokenIn` | `uint8` | 0 = USDC, 1 = USDT; đầu ra là 1-tokenIn |
| `amountInRaw`, `amountOutRaw`, `minOutRaw` | `uint256` | Đơn vị nhỏ nhất của đúng token, không tự đồng nhất decimals |
| `aWad`, giá USD, `qWad` | `uint256` | Số thực nhân 10^18; Ann = 4 A mô hình |
| `feeRaw`, `adminShareRaw`, `offpegMultiplierRaw` | `uint256` | Mẫu số 10^10; phí 4 bps = 4,000,000; multiplier 5 = 50,000,000,000 |
| `tick` | `uint256` | Chỉ số thời gian kinh tế, mỗi tick 60 giây trong pilot |
| `deadline` | `uint256` | Unix seconds của blockchain, khác tick kinh tế |
| `upPerHourWad`, `downPerHourWad` | `uint256` | A/giờ nhân 10^18; cap = floor(rate * tickSeconds / 3600) |

**Quyết định khi chốt interface:** giữ tốc độ dạng A/giờ trong storage và chia một lần khi tính cap, thay vì floor A/giây trước rồi nhân 60; tránh sai lệch do làm tròn hai lần. Python và Solidity dùng đúng cùng pipeline. Hàm `initializeLiquidity` nhận hai lượng raw cụ thể thay vì chữ ký không tham số trong bảng giao diện khái niệm.

## Các hàm chính

| Chữ ký Solidity | Quyền | Kết quả |
|---|---|---|
| `quoteExactIn(uint8 tokenIn, uint256 amountInRaw) external view returns (Quote)` | Mọi tài khoản | Quote gồm output, fee output, admin output, effective fee; tất cả là integer |
| `swapExactIn(uint8 tokenIn, uint256 amountInRaw, uint256 minOutRaw, uint256 deadline, address recipient) external returns (uint256)` | Mọi tài khoản đủ vốn và allowance | Tính lại quote; chuyển token; cập nhật LP/admin; trả output thực |
| `getPoolState() external view returns (uint256[2],uint256[2],uint256[2],uint256)` | Mọi tài khoản | LP, admin, surplus, A; surplus trả về là số dư vật lý chưa phân bổ tại thời điểm đọc |
| `setController(address controller) external` | Deployer, trước initialize, một lần | Gắn controller; không có đường owner đổi A sau setup |
| `initializeLiquidity(uint256 amount0Raw,uint256 amount1Raw) external` | Deployer, một lần | Nhận vốn LP ban đầu; khóa cấu hình pool |
| `setAFromController(uint256 nextAWad) external` | Controller đã gắn | Cập nhật A; giữ nguyên token balance |
| `updatePolicy(uint256 expectedTick) external` | Keeper/runner được cấp quyền | Đọc giá trễ, cập nhật state machine, đếm K, tính target và rate cap |
| `beginHold() external` | Keeper, một lần; chỉ khi `holdTicks>0` lúc deploy | Nhánh hold: giữ A ở các tick [nextTick, nextTick+holdTicks]; state machine vẫn chạy; event `HoldStarted` |
| `publishRound(uint256 priceCWad,uint256 priceTWad) external` | Publisher | Ghi round hiện tại của clock, không ghi đè, không bỏ round |
| `advance() external` | Runner | Tăng clock đúng một tick |
| `exchangeExactOut(uint8 tokenOut,uint256 amountOutRaw,uint256 maxInRaw,address recipient) external returns(uint256)` | Tác nhân đủ allowance | Chân đối ứng tại giá hiện tại; nguồn token hữu hạn; phí vào tài khoản riêng |

`ExternalMarketMock` chỉ hỗ trợ cặp 6/6 decimals. Pool hỗ trợ 0..18 decimals; bằng chứng hiện tại có quote 6/18 và replay 6/6, chưa chứng minh mọi tổ hợp decimals.

## Thứ tự và hạch toán

1. Preload các round warm-up, sau đó tiến clock và publish giá hiện tại.
2. Controller đọc round `tick-delay`, kiểm đúng tick liên tiếp; gọi lại không tạo mẫu K mới.
3. Runner chọn tác nhân theo tape; quote bằng `eth_call`; swap ký bằng ví tác nhân và kiểm receipt thành công.
4. Với arbitrage, hoàn tất chân đối ứng và phí mô hình trước tác nhân tiếp theo. Giá thị trường mock giữ nguyên trong tick.
5. Kiểm từng token: physical pool = LP + admin + surplus. Trên Python kiểm cả ví tác nhân, market và tài khoản phí, không kiểm bảo toàn USD khi giá đổi.

Python có năm round warm-up ngoại sinh, giá 1 USD/token, được khai báo riêng trong config; thiếu round yêu cầu thì báo lỗi, không thay bằng giá hiện tại. Trên EVM, round bắt đầu từ 0 và được preload trước tick policy đầu; khi ánh xạ trajectory kinh tế cần trừ số tick warm-up.

Mock token chỉ mint lúc constructor; không có hàm mint bổ sung trong lượt chạy. Donation vào pool là surplus, không tham gia định giá. Phí V2 được giữ ở token đầu vào; `feeOutRaw=0` là đúng nghĩa của interface output-fee, còn thu nhập phí V2 được ghi từ phí đầu vào.

Phí gas kinh tế 0.5 USDT/chu trình được chuyển vào tài khoản chi phí; gas native trên Anvil được ghi riêng. Ví dùng mnemonic công khai của Anvil, chỉ có ý nghĩa local. Runner chặn chain ID khác 31337.

## Phép tính số

- D luôn tính theo thứ tự token 0 rồi token 1, độc lập chiều swap; Newton tối đa 255 vòng, chênh <=1 normalized unit thì dừng.
- Decimal dùng chia đôi D và nghiệm bậc hai để có kiểm chuẩn khác thuật toán integer.
- `expNegWad` dùng range reduction, Taylor 24 hạng, nghịch đảo và bình phương lặp; Python–Solidity cùng pipeline. Miền z=[0,80], z>=42 trả 0 WAD. Ngưỡng kiểm chuẩn Decimal: sai số tuyệt đối <=256 WAD-ulp trên lưới kiểm tra; đây là ngưỡng kiểm thử hữu hạn, không phải chứng minh toán toàn miền.
- Tìm lượng arbitrage dùng tối ưu integer một biến. Với phí động, thử thêm các khoảng ứng viên; kết quả CF là nghiệm số ứng viên đã kiểm lợi nhuận, chưa có bảo đảm tìm cực đại toàn cục.

## Phạm vi hiện tại

Đã có:
- backend Python, swap Anvil, phí cố định và phí động, controller, signed receipts;
- pilot và hai nhánh trên Python;
- replay hai nhánh trên Anvil cho một ca đại diện (`scripts/run_evm_two_wave.py`);
- evaluation tổng hợp 30 seed (`scripts/run_evaluation.py`);
- ca lịch sử Bitstamp tháng 3/2023 (`scripts/run_historical.py`, loader `curve_abm/historical.py`);
- dashboard (`app/streamlit_app.py`);
- script Sepolia (`scripts/deploy_sepolia.py`) và lần triển khai Sepolia (`deployments/11155111/deployment.json`, B16 PASS).

Chưa có:
- ramp theo ràng buộc của 3pool (T2, NOT_RUN).

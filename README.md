# Demo Curve Dynamic A bằng ABM và Solidity

Bản 0.3 (27/11/2026). Kết quả kỹ thuật và pilot nằm trong `PILOT_REPORT.md`. Evaluation tổng hợp nằm trong `evidence/evaluation/EVALUATION_REPORT.md`, ca lịch sử Bitstamp trong `evidence/historical/HISTORICAL_REPORT.md`. Trạng thái 40 case T1 nằm trong `docs/TEST_COVERAGE.md`.

## Chạy trên máy của nhóm

Môi trường đã chốt: **Python 3.13** và Node.js 22 trở lên, kết nối internet để cài thư viện. Không cần ví thật hoặc ETH testnet cho các lệnh dưới đây. Các lệnh giống nhau trên mọi hệ điều hành.

Phạm vi môi trường đã thử:

| Môi trường | Mức kiểm tra |
|---|---|
| Windows 11, CPython 3.13.14 | Cài `.venv` sạch từ `requirements.lock`; `pip check` không báo lỗi; 63/63 test đạt lúc kiểm (nay 66 test, gồm 3 test metadata B16 thêm sau, đạt trên cùng môi trường). Đây cũng là môi trường đã tạo mọi kết quả. |
| Linux x86_64 và aarch64; macOS Apple Silicon | Đã kiểm tra mọi gói trong `requirements.lock` có wheel cho CPython 3.13 (`pip install --dry-run --platform`). **Chưa** cài và chạy test thật trên máy Linux/macOS. |
| macOS Intel (x86_64) | `ckzg==2.1.8`, một phụ thuộc của web3, không có wheel; pip sẽ biên dịch từ mã nguồn. Cần cài Xcode Command Line Tools trước (`xcode-select --install`). Chưa chạy thử. |

`pywin32` trong lockfile có marker `sys_platform == "win32"`, nên chỉ được cài trên Windows.

Các lệnh:

```bash
node scripts/setup.cjs
npm run compile
npm run test
npm run smoke
npm run two-wave
npm run pilot
npm run report
```

**Clone từ GitHub:** thư mục `build/` (ABI và bytecode đã biên dịch) nằm trong `.gitignore` nên không có trên GitHub; bản zip phát hành thì có sẵn. Sau khi clone, chạy `node scripts/setup.cjs` rồi `npm run compile` **trước** `npm run test`, nếu không các test, dashboard và script deploy đọc `build/` sẽ báo lỗi. Compiler được ghim (solc-js 0.8.30 trong `package-lock.json`, optimizer 200, viaIR, Cancun), nên biên dịch lại cho ra đúng từng byte các tệp `build/` đã dùng để deploy và đối chiếu bytecode (đã kiểm ngày 28/11/2026).

`npm run check` chạy lần lượt test → compile/smoke → replay hai nhánh Anvil → pilot → report. Riêng `npm run two-wave` mất khoảng 2 phút.

**Không dùng `npm ci` trực tiếp trên Windows:** script postinstall của `@foundry-rs/anvil` viết theo cú pháp POSIX (`TARGET_TOOL=anvil node ...`) nên cmd.exe báo lỗi. `scripts/setup.cjs` chạy `npm ci --ignore-scripts`, gọi lại postinstall đó qua Node với biến môi trường đúng, kiểm tra `anvil --version`, rồi tạo `.venv` bằng Python 3.13 và cài `requirements.lock`, tức đúng các phiên bản đã tạo ra mọi kết quả trong `evidence/`, kể cả các gói dashboard. Nếu venv không phải Python 3.13, script cảnh báo rồi cài các pin cấp cao (`requirements.txt`, `requirements-dashboard.txt`); khi đó kết quả không được bảo đảm giống hệt.

Các lệnh Python đi qua `scripts/py.cjs`, tự chọn `.venv/Scripts/python.exe` (Windows) hoặc `.venv/bin/python`. Muốn dùng interpreter khác thì đặt biến `PYTHON`. Mọi file được đọc/ghi bằng UTF-8, nên chạy được cả ở đường dẫn có dấu tiếng Việt.

Anvil tự khởi động ở cổng loopback ngẫu nhiên và tự tắt sau smoke test. Không dùng cờ `--omit=optional`, vì binary Anvil nằm trong optional dependency theo hệ điều hành. Runner chỉ nhận chain 31337 và không nhận private key thật.

Với máy có `make`: `make setup` rồi `make check`; Makefile cũng đi qua các wrapper Node nên dùng được trên Windows. Số unit test không đồng nghĩa với 40 case T1; trạng thái từng case nằm ở `docs/TEST_COVERAGE.md`.

## Đọc code theo thứ tự

1. `docs/INTERFACE.md`: đơn vị, chữ ký hàm, quyền, pipeline làm tròn và các quyết định triển khai.
2. `contracts/interfaces/IResearchPool.sol` và `interfaces/*.json`: interface Solidity và ABI sinh tự động dùng cho Python.
3. `curve_abm/reference_decimal.py`, `curve_abm/math_int.py`, `contracts/ResearchMath.sol`: kiểm toán học và đối chiếu integer.
4. `contracts/ResearchPool.sol`: quote, swap, LP/admin/surplus, minOut, deadline, chuyển token và quyền controller.
5. `curve_abm/policy.py`, `contracts/DynamicAController.sol`: hysteresis, K, giới hạn tốc độ; `Scenario.sol` giữ giá/clock tách với thời gian block.
6. `curve_abm/scenario.py`, `curve_abm/engine.py`: tape dùng chung, vốn hữu hạn, thị trường đối ứng, sổ tài sản và hai nhánh chạy lại. `curve_abm/windows.py` khóa cửa sổ đánh giá (E12); `curve_abm/journal.py` phân loại receipt và chỉ cho giao dịch CONFIRMED thành fill (B12); `contracts/test/ReentrantToken.sol` là token tấn công chỉ dùng cho test B09.
7. `scripts/run_evm_smoke.py`, `scripts/run_evm_two_wave.py`, `scripts/run_pilot.py`: tái tạo bằng chứng thay vì điền kết quả bằng tay.

## Output và tiêu chí đọc

| Output | Dùng để kiểm điều gì |
|---|---|
| `evidence/unit_tests.json` | Test toán độc lập, ngưỡng/K, guard, no-lookahead, bảo toàn token và prefix hai nhánh |
| `evidence/evm_smoke.json` | Receipt có thật, quote/state integer bằng Python, chuyển token đúng ví, các lệnh lỗi revert, đối ứng có vốn, reentrancy (B09), journal PENDING/FAILED/CONFIRMED (B12) |
| `evidence/evm_two_wave/` | Ca hai nhịp đại diện trên Anvil (`config/evm_two_wave.json`): restore và hold, mỗi nhánh một node mới. Có manifest (địa chỉ, bytecode hash, gas, hash trước can thiệp), trajectory và policy event đọc từ chain, journal giao dịch, lệnh khớp và chênh lệch ghép cặp |
| `evidence/pilot/window_lock.json` | H và quy tắc endpoint đã khóa kèm hash (E12); mọi run và cặp được kiểm theo lock |
| `evidence/pilot/summary.csv` | Kết quả từng seed/cơ chế/backend; pilot giữ nhãn synthetic |
| `evidence/pilot/paired_differences.csv` | Chênh lệch restore–hold đúng cặp seed, t*, endpoint, prefix hash |
| `evidence/pilot/paired_ci.json` | CI chẩn đoán theo 3 seed trên một đường giá; chưa dùng làm kết luận chính thức |
| `evidence/pilot/*trajectory.csv` | Chuỗi A, hai giá USD, q, dự trữ, G, phí và fill |
| `evidence/pilot/*actions.jsonl` | Nhu cầu, từ chối, giao dịch, giá quan sát/thực thi và PnL arbitrage |
| `evidence/pilot/manifest.json` | Cấu hình, mã nguồn, seed, hash, runtime và kiểm tra pilot |

Tên seed và cấu hình pilot là cố định, độc lập việc cơ chế nào có kết quả tốt. Kịch bản pilot 25 phút hồi tạm được giữ riêng với Bảng 4.2 dùng cho evaluation; pilot không dùng và không được tinh chỉnh theo dữ liệu tháng 3/2023.

## Trạng thái hiện tại và việc còn lại

Đã có và có bằng chứng chạy:
- toán, hợp đồng và đối chiếu Python–EVM;
- 40/40 case T1 PASS (`docs/TEST_COVERAGE.md`);
- replay hai nhánh trên Anvil;
- triển khai Sepolia (B16): 6 hợp đồng, 19 giao dịch status=1, swap hai chiều và hai lần cập nhật A (`deployments/11155111/deployment.json`);
- pilot;
- evaluation tổng hợp 30 seed (`eval_v1`);
- ca lịch sử Bitstamp tháng 3/2023 (`historical_bitstamp_march2023_v1`);
- dashboard 7 tab.

Còn lại:
- **T2 chưa làm (NOT_RUN):** guard DA_G/DW_G trong evaluation, ramp theo ràng buộc 3pool, fuzz/stateful sâu.
- **Hiệu chỉnh tác nhân:** chưa có dữ liệu pool Curve thực (dòng lệnh, dự trữ), nên tham số retail/arbitrage vẫn là giả định.

Địa chỉ/transaction hash trong `evidence/` thuộc Anvil cục bộ, không tra được trên Etherscan; chỉ các giao dịch trong `deployments/11155111/deployment.json` nằm trên Sepolia. Native gas được ghi riêng với phí kinh tế mô hình, không cộng hai lần vào PnL.

## Replay hai nhánh trên Anvil

`scripts/run_evm_two_wave.py` chạy ca `evm_two_wave_short_v1`. Đây là cấu hình riêng: bể 200k mỗi token, 5 retail, 2 arbitrage, 210 phút, H = 90 phút. Nó không phải bản cắt ngắn của pilot. Mỗi nhánh khởi động một node Anvil mới, deploy và cấp vốn lại từ đầu; hai nhánh không dùng chung ví hay trạng thái nào.

- Mọi hành động kinh tế là giao dịch ký thật: phát round giá, tiến clock, cập nhật policy, swap, chân đối ứng ở `ExternalMarketMock` và chuyển phí gas mô hình sang tài khoản chi phí.
- Quyết định của tác nhân được tính off-chain trên bản integer Python. Sau **mỗi** giao dịch, trạng thái pool on-chain được assert bằng bản Python; cuối mỗi tick, mọi ví được assert. Vì vậy quyết định của tác nhân chính là quyết định trên trạng thái on-chain.
- Chỉ số G, y và cửa sổ được tính lại từ giá trị đọc trên chain, rồi đối chiếu với Python.
- Lệnh khớp chỉ được ghi khi mọi chân giao dịch có receipt CONFIRMED.
- Nhánh hold dùng `DynamicAController.beginHold()`: chỉ keeper gọi được, chỉ một lần, độ dài `holdTicks` khai báo lúc deploy. Hàm này giữ A trong [t*, t*+H] nhưng không đụng tới dự trữ hay swap, và state machine vẫn chạy. Đây là can thiệp nghiên cứu, không phải quyền của Curve production.

## Triển khai Sepolia (B16)

`scripts/deploy_sepolia.py` deploy 6 contract (2 token mock, pool, clock, oracle, controller), khởi tạo thanh khoản, phát round, cập nhật A hai lần (tick thứ hai vào stress và hạ A), swap hai chiều, rồi đọc receipt và state. Mỗi bước được đối chiếu với mô hình integer Python.

1. Tạo **một ví test riêng**, chỉ chứa Sepolia ETH. Script từ chối các key mặc định công khai của Anvil/Hardhat.
2. Nạp ETH testnet từ faucet hoặc từ nguồn nhà trường hỗ trợ. Trên Sepolia hiện tại (đã kích hoạt Glamsterdam, xem bên dưới) ca smoke tốn 31,4 triệu gas; preflight ước lượng khoảng 51,4 triệu gas (hệ số hiệu chỉnh theo lần chạy 27/11/2026, nhân thêm biên 1,25) và nhân với 2 × base fee + priority fee lúc kiểm, nên `READY` nghĩa là số dư đủ cho toàn bộ lần deploy. Mô hình cũ (220 gas/byte, khoảng 7,2 triệu gas) theo lịch gas trước Glamsterdam đã bị thay vì ước lượng thiếu khoảng 4,4 lần. Lần deploy của nhóm có `effective_gas_price` 16–18 wei theo receipt, tổng phí của 19 giao dịch là 527.279.539 wei (khoảng 5,3 × 10⁻¹⁰ ETH) vì giá gas Sepolia lúc đó rất thấp; preflight vẫn tính theo giá gas đọc được lúc kiểm, nên chi phí ở thời điểm khác có thể cao hơn nhiều.
3. `cp .env.example .env` rồi điền `SEPOLIA_RPC_URL` và `SEPOLIA_PRIVATE_KEY`. `.env` đã nằm trong `.gitignore`. Không dán key vào chat hay báo cáo.
4. Chạy theo thứ tự:

```bash
npm run sepolia:rehearsal   # cùng code, trên Anvil cục bộ; không cần key
npm run sepolia:check       # chỉ kiểm tra: RPC, chain 11155111, số dư; không gửi giao dịch
npm run sepolia:deploy      # deploy thật và chạy smoke
npm run report              # B16 tự chuyển trạng thái theo file kết quả
```

Kết quả nằm ở `deployments/11155111/`. `preflight.json` ghi READY hoặc BLOCKED kèm lý do. `deployment.json` có địa chỉ, link Etherscan, tx hash, gasUsed, keccak của runtime bytecode, compiler và config hash. Key và đường dẫn đầy đủ của RPC không được ghi vào file nào; chỉ ghi hostname.

Nếu một giao dịch không có receipt trong `SEPOLIA_RECEIPT_TIMEOUT` giây, script dừng và ghi `deployment_incomplete.json` với trạng thái PENDING, không tự gửi lại. Khi đó kiểm tra hash trên explorer rồi chạy lại để có một lần deploy mới hoàn chỉnh.

Trên Sepolia, một ví giữ mọi vai trò (admin, runner, publisher, keeper, trader). Việc tách quyền được kiểm trên Anvil (B08). Clock là `scenario_clock` mock, không chứng minh ramp theo thời gian thực. Trạng thái B16 trong `docs/TEST_COVERAGE.md` được suy ra từ các file trên: chưa có `deployment.json` thì là BLOCKED/NOT_RUN. Người chấm nên mở các link explorer để xác nhận giao dịch thật sự nằm trên Sepolia.

**Lần triển khai đã có (27/11/2026, block 12223079–12223102):** ResearchPool `0x0922A9e351F78ae332118068F71B4828E9f633F5`, DynamicAController `0xe320d9829F6cE67b2dB7bccAFEa47CBa7EF75f23`; các địa chỉ còn lại và mọi tx hash nằm trong `deployment.json`. Tick 2 vào stress và hạ A từ 100 xuống 98,333; hai swap 10.000 token nhận 9.995,494275 và 9.996,50552; trạng thái cuối bằng mô hình integer Python và bằng bản tổng duyệt trên Anvil. **`code_hash`.** Từ bản này, `code_hash` là sha256 của danh sách `[{path, sha256}]` các tệp `contracts/**/*.sol`, với path là đường dẫn POSIX tương đối và danh sách sắp theo chuỗi path đó, nên giống nhau trên mọi hệ điều hành (`curve_abm/deploy.py:source_code_hash`, mô tả ghi trong trường `code_hash_method` của manifest mới). Hai manifest cũ dùng quy ước khác: lần deploy Sepolia (`671179f7…`) băm đường dẫn POSIX theo thứ tự sắp của Windows (không phân biệt hoa thường, nên `contracts/interfaces/` đứng trước `contracts/MockStablecoin.sol`); bản tổng duyệt `deployments/31337/` (`9c7c26e4…`) băm đường dẫn Windows theo thứ tự Windows. `tests/test_deploy_metadata.py` tính lại cả hai giá trị từ nguồn hiện tại, tức mã nguồn của lần deploy trùng repo; theo cách tính mới, hash là `09c88911…`. Đây chỉ là vấn đề tái lập metadata: đối chiếu runtime bytecode trực tiếp trên chain đã xác nhận mã triển khai khớp nguồn. Runtime bytecode của hai token trùng tổng duyệt; bốn hợp đồng còn lại chỉ khác ở các ô immutable (địa chỉ gắn lúc deploy).

**Gas trên Sepolia cao hơn Anvil** (tổng 31,4 triệu so với 5,6 triệu). Chênh lệch tỷ lệ với lượng state mới tạo: khoảng 1,4–1,7 nghìn gas mỗi byte mã khi deploy và đúng 81.920 gas cho mỗi slot storage mới (approve), còn giao dịch không tạo state (advance:2, updatePolicy:1) gần như bằng nhau. Điều này phù hợp với nâng cấp Glamsterdam, kích hoạt trên Sepolia lúc 13:53:36 UTC ngày 06/10/2026, trước lần deploy ([thông báo của Ethereum Foundation](https://blog.ethereum.org/2026/09/17/glamsterdam-testnet-announcement)): [EIP-8037](https://eips.ethereum.org/EIPS/eip-8037) tăng code deposit từ 200 lên 1.530 gas mỗi byte và slot storage mới thành 97.920 state gas, [EIP-8038](https://eips.ethereum.org/EIPS/eip-8038) định giá lại truy cập state; Anvil 1.7.1 chạy lịch gas mặc định cũ hơn. Mức tăng code deposit (+1.330 gas/byte) khớp bậc độ lớn với mức quan sát; con số 81.920 mỗi slot là chênh lệch đo được, không trùng một tham số đơn lẻ, vì cùng nâng cấp còn đổi chi phí truy cập (EIP-8038) và gas nội tại của giao dịch (EIP-2780); báo cáo không phân rã con số này. Hai EIP đang ở trạng thái Last Call. Không phải do mã khác. Các số gas trong báo cáo vì vậy ghi rõ mạng đo.

## Dashboard (S09)

```bash
npm run dashboard        # mở http://localhost:8501
```

`app/streamlit_app.py` chỉ đọc artifact đã lưu trong `evidence/` và `deployments/`. Nó không chứa công thức swap hay policy nào, và không sửa được run đã kết thúc; muốn đổi tham số phải tạo config/run mới bằng script. Có bảy tab (sáu màn hình theo mục 6.1 của hướng dẫn cộng tab Evaluation):

- Run và cấu hình: t*, hết H, độ dài H, đường q có tô cửa sổ đánh giá, thẻ thông tin lượt chạy; hash và config khóa nằm trong mục mở rộng
- Blockchain: Anvil (chain ID, số giao dịch, địa chỉ, gas theo receipt) và thẻ Sepolia
- RQ1 · Cơ chế: G và dự trữ USDT của sáu cơ chế, bảng trung bình theo seed
- RQ2 · Hai nhánh: q, A, y, G trên bốn ô chung trục thời gian, đánh dấu t*, nhịp hai và hết H
- RQ3 · Xác nhận: DA so với DW
- Kiểm chứng: trạng thái T1 lấy nguyên từ `docs/TEST_COVERAGE.md`
- Evaluation: CI 95% ghép cặp của ma trận tổng hợp và ca lịch sử Bitstamp

Giao diện: theme sáng trong `.streamlit/config.toml`, CSS trong `app/dashboard.css`, font Inter (giấy phép SIL OFL, `app/static/inter-OFL.txt`) đóng gói sẵn trong `app/static/` nên không cần mạng; `server.enableStaticServing` phục vụ thư mục này.

Mọi bảng đều có nút tải CSV.

Nguồn kết quả chỉ được quyết định ở `app/data.py:provenance()`. Run Python có nhãn "Python (mô phỏng off-chain)" màu xanh dương, không bao giờ có badge on-chain. Run Anvil và Sepolia có nhãn kèm chain ID và clock mode. `tests/test_dashboard.py` chạy chính app này ở chế độ headless để kiểm điều đó.

Thư viện dashboard được ghim riêng ở `requirements-dashboard.txt` (streamlit 1.45.1, plotly 6.1.2, pandas 2.3.3); `node scripts/setup.cjs` cài luôn.

## Evaluation (ma trận kịch bản, 30 seed)

```bash
npm run evaluate:lock    # khóa thiết kế TRƯỚC khi chạy (đã khóa: evidence/evaluation/design_lock.json)
npm run evaluate         # khoảng 40 phút trên 14 tiến trình; sau đó sinh báo cáo
npm run evaluate:report  # chỉ phân tích lại và sinh báo cáo từ runs.csv
```

Thiết kế nằm ở `config/evaluation.json`:

- **12 kịch bản**:
  - 8 ca hai nhịp: nhịp hai nông hoặc bằng độ sâu theo q, hồi tạm 15/10/30/60 phút (15 phút là đúng Bảng 4.2).
  - Hồi phục bền vững, mất neo kéo dài, bình thường, và hai token cùng mất giá.
- **7 cơ chế**: V2, CH, CL, CF, DA, DW và nhánh DA_hold.
- **Độ nhạy**: vốn arbitrage, độ trễ controller, độ trễ arbitrage, up_rate, K và A0 = 500.
- **Seed**: agent seed 0–29, ghép cặp.
- **Tổng**: 4,140 lượt chạy.

`--lock` ghi hash của config, anchor từng kịch bản, seed, danh sách job và window lock. `--run` từ chối chạy nếu bất cứ thứ gì đã đổi; muốn đổi thiết kế phải tạo `evaluation_id` mới. Ca lịch sử tháng 3/2023 được ghi BLOCKED trong config.

Kết quả ở `evidence/evaluation/`:

| File | Nội dung |
|---|---|
| `runs.csv` | Chỉ số của mọi lượt chạy |
| `paired_differences.csv` | Chênh lệch ghép cặp theo seed, có ghi chiều dấu |
| `ci_summary.csv` | n_pairs, mean, median và CI 95% cho từng kịch bản và từng so sánh |
| `scenario_summary.csv` | Trung bình theo cơ chế |
| `rq2_notes.json` | t*, số cặp hợp lệ, A hội tụ |
| `EVALUATION_REPORT.md` | Bảng RQ1/RQ2/RQ3, độ nhạy, chiều kết quả giữa các kịch bản, giới hạn |
| `trajectories/` | Trajectory và actions đầy đủ của seed 0–2 |

Mọi lượt chạy tái lập được từ config, seed và tape hash. Dashboard có tab "Evaluation" (nguồn Tổng hợp hoặc Lịch sử Bitstamp).

**Về trạng thái BLOCKED trong `config/evaluation.json`:** khi `eval_v1` được khóa (26/11/2026), chưa có dữ liệu tháng 3/2023, nên config ghi `historical_march_2023` là BLOCKED. Dòng đó **giữ nguyên có chủ đích**: sửa config sẽ làm hash không còn khớp `design_lock.json`, và `--analyze` sẽ từ chối chạy. Dữ liệu lịch sử được bổ sung sau đó và chạy trong evaluation riêng `historical_bitstamp_march2023_v1` (`config/historical_bitstamp.json`, `evidence/historical/`), với tham số giống hệt `eval_v1`.

`scripts/decompose_lp.py` phân rã kết quả LP so với HOLD thành ba phần: trao đổi với retail, trao đổi với arbitrage, và định giá lại tồn kho. Script dùng trajectory/actions của seed 0–2 và ghi ra `evidence/evaluation/lp_decomposition.csv`. Đây là bằng chứng mô tả cơ chế cho Chương 7, không thuộc bộ chỉ số đã khóa trong evaluation.

## Ca lịch sử: Bitstamp tháng 3/2023

```bash
npm run historical:lock     # đã khóa: evidence/historical/design_lock.json
npm run historical:smoke    # seed 0, chỉ in các kiểm tra cấu trúc
npm run historical          # 420 lượt, khoảng 1 giờ; sau đó sinh HISTORICAL_REPORT.md
```

- **Dữ liệu:** `data/historical/bitstamp_march2023/`, gồm raw API, script làm sạch, `provenance_manifest.json` và báo cáo chất lượng. Đây là giá USDC/USD và USDT/USD của sàn Bitstamp (không phải giá BTC), từ 09/03/2023 00:00 đến 15/03/2023 23:59 UTC, 10.080 phút, không nội suy. Close của nến mở lúc t chỉ được dùng từ t + 60 giây; 5 phút warm-up là giá thật.
- **Loader:** `curve_abm/historical.py` kiểm SHA-256 của tệp trước khi dùng.
- **Config:** `config/historical_bitstamp.json`, evaluation `historical_bitstamp_march2023_v1`. Tham số chép nguyên từ `eval_v1`, có test kiểm tra hai bên giống hệt.
- **Hai hồ sơ giá, công bố trước khi chạy:**
  - `raw` là hồ sơ chính: giá gốc của Bitstamp.
  - `causal_median3` là hồ sơ độ nhạy: trung vị 3 giá đã khả dụng gần nhất của từng token, không dùng giá tương lai.
- **Vì sao có hồ sơ độ nhạy:** kiểm tra chỉ trên policy (chưa chạy LP) cho thấy t* = 13/03 14:02 được kích hoạt bởi một phút độ lệch 0,446%. Trong cửa sổ H còn có một phút USDT 1,04755 chỉ xuất hiện ở Bitstamp. Với trung vị 3 phút, t* lùi về 18:04.
- **Output:** `evidence/historical/`. Bộ 4.140 lượt tổng hợp (`eval_v1`) giữ nguyên.

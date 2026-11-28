"""Produce an honest pilot report from completed receipts, tests and run outputs."""
import csv
from datetime import datetime,timezone
import json
from pathlib import Path
import statistics
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.run_pilot import code_manifest

ROOT=Path(__file__).resolve().parents[1]


def s09_status(tests):
    """S09 is PASS only if the dashboard tests ran (not skipped) and passed in this evidence file."""
    names=['test_dashboard.DashboardAppTests.test_python_run_shows_python_and_no_onchain_badge',
           'test_dashboard.ProvenanceTests.test_python_run_is_not_onchain']
    got={c['test']:c['status'] for c in tests['cases']}
    if all(got.get(n)=='PASS' for n in names):
        return ('PASS','app/streamlit_app.py chạy headless (Streamlit AppTest): run backend=python chỉ có nhãn "Python (mô phỏng off-chain)", không có badge on-chain; run Anvil ghi chain 31337 và scenario_clock; tab Kiểm chứng lấy nguyên trạng thái T1')
    if any(got.get(n) in ('FAIL','ERROR') for n in names):
        return ('FAIL','Test dashboard S09 thất bại; xem evidence/unit_tests.json')
    return ('NOT_RUN','Test dashboard chưa chạy (thiếu streamlit? cài requirements-dashboard.txt)')


def sepolia_status():
    """B16 status derived from files only: PASS needs a real Sepolia manifest with confirmed txs."""
    base=ROOT/'deployments/11155111'
    dep=base/'deployment.json'
    if dep.exists():
        m=json.loads(dep.read_text(encoding='utf-8'))
        txs=m['deployment_transactions']+m['smoke_transactions']
        labels=[t['label'] for t in m['smoke_transactions']]
        ok=(m.get('chain_id')==11155111 and m.get('network')=='sepolia' and txs
            and all(t['status']=='CONFIRMED' for t in txs)
            and {'swap:0->1','swap:1->0'}<=set(labels) and any(l.startswith('updatePolicy') for l in labels))
        if ok:
            return ('PASS',f"Sepolia: {len(m['contracts'])} contract có code, {len(txs)} tx status=1, swap hai chiều và updatePolicy; địa chỉ/tx/explorer trong deployments/11155111/deployment.json")
        return ('FAIL','deployments/11155111/deployment.json thiếu tx CONFIRMED, swap hai chiều hoặc updatePolicy')
    rehearsal='; tổng duyệt cùng script trên Anvil đạt (deployments/31337/deployment.json)' if (ROOT/'deployments/31337/deployment.json').exists() else ''
    pre=base/'preflight.json'
    if pre.exists():
        r=json.loads(pre.read_text(encoding='utf-8'))
        if r['status']=='BLOCKED':
            return ('BLOCKED',f"Preflight {r['checked_at_utc'][:10]}: {r['reason']}{rehearsal}")
    return ('NOT_RUN','Chưa chạy deploy Sepolia'+rehearsal)


def main():
    tests=json.loads((ROOT/'evidence/unit_tests.json').read_text(encoding='utf-8'))
    evm=json.loads((ROOT/'evidence/evm_smoke.json').read_text(encoding='utf-8'))
    two=json.loads((ROOT/'evidence/evm_two_wave/manifest.json').read_text(encoding='utf-8'))
    b16=sepolia_status()
    s09=s09_status(tests)
    pending_t1=[f'{name} ({st[0]})' for name,st in (('B16 Sepolia',b16),('S09 dashboard',s09)) if st[0]!='PASS']
    tw=two['pair']; tb=two['branches']
    pilot=json.loads((ROOT/'evidence/pilot/manifest.json').read_text(encoding='utf-8'))
    ci=json.loads((ROOT/'evidence/pilot/paired_ci.json').read_text(encoding='utf-8'))
    rows=list(csv.DictReader((ROOT/'evidence/pilot/summary.csv').open(encoding='utf-8')))
    pairs=list(csv.DictReader((ROOT/'evidence/pilot/paired_differences.csv').open(encoding='utf-8')))
    if not tests['success'] or not all(c['status']=='PASS' for c in evm['checks']):
        raise RuntimeError('Do not generate a successful report from failed checks')
    positives=sum(r['status']==1 for r in evm['receipts'])
    negatives=len(evm['receipts'])-positives
    lines=['# Kết quả bước đầu của demo Curve Dynamic A',
        '', 'Bản 0.1 — interface, swap Anvil và pilot theo báo cáo v4.', '',
        '**Đã có code chạy và bằng chứng thực thi.** Các con số dưới đây đọc từ output được lưu; phạm vi hiện tại là pilot, chưa phải nghiệm thu đầy đủ hoặc kết quả evaluation.', '',
        '## 1. Những phần đã thực hiện', '',
        '- Interface Solidity có kiểu và đơn vị; ABI sinh từ compiler được dùng trực tiếp bởi Python.',
        '- Decimal tham chiếu độc lập, Python integer, pool StableSwap/V2, phí động và sổ LP/admin/surplus.',
        '- Controller có hysteresis, K, rate cap, round trễ và quyền keeper; guard đã có kiểm thử Python, chưa replay guard trên EVM.',
        '- Swap ký bằng ví tác nhân trên Anvil; thị trường đối ứng chuyển token thật với nguồn vốn hữu hạn và tài khoản phí riêng.',
        '- ABM có retail, arbitrage hữu hạn vốn, tape dùng chung, hai chuỗi giá USD, hai nhánh chạy lại, hash trạng thái trước can thiệp và thống kê ghép cặp.', '',
        '## 2. Bằng chứng kiểm chứng', '',
        '| Hạng mục | Kết quả đã chạy |', '|---|---|',
        f"| Unit test | {tests['tests_run']} test, tất cả đạt |",
        f"| Nhóm kiểm tra tích hợp Anvil | {len(evm['checks'])} nhóm, tất cả đạt |",
        f"| Quote/fee/state integer | {len(evm['quote_state_vectors'])} swap = 50 StableSwap + 50 phí động/admin + 50 V2, khớp Python–EVM ở từng bước |",
        f"| Giao dịch Anvil có receipt | {len(evm['receipts'])}: {positives} thành công, {negatives} revert được chủ động kiểm tra |",
        '| Ví ký và gas | Token theo đúng ví tác nhân; mức giảm native balance được đối chiếu gasUsed × effectiveGasPrice |',
        '| Đối chiếu policy | K=1 và K=31, mỗi cấu hình 108 tick; A, target, mode, count và round quan sát khớp Python |',
        '| Đổi A ở bể lệch | Số token không đổi; quote thay đổi và vẫn khớp Python |',
        '| Decimals khác nhau | Đã đối chiếu quote 6/18; replay giao dịch hiện tại là 6/6 |',
        '| Hai chân arbitrage | Một chu trình thực trên Anvil; token đầu vào quay về ví, lãi/lỗ và phí có đối ứng |',
        '| Reentrancy (B09) | Token độc hại gọi lại swap khi chuyển vào và ra đều bị ReentrancyGuard chặn; lỗi lan ra thì swap revert nguyên trạng |',
        f"| Replay hai nhánh Anvil | Ca `{two['scenario_id']}`, seed {two['agent_seed']}: mỗi nhánh một node mới, {tb['restore']['transactions_total']}/{tb['hold']['transactions_total']} giao dịch, {tb['restore']['executed_fills']}/{tb['hold']['executed_fills']} lệnh khớp; t*={tw['t_star']}, endpoint {tw['endpoint']}; hash trước can thiệp EVM–EVM–Python bằng nhau; Δy={tw['delta_y_usdt_hold_minus_restore']:,.2f} USDT, ΔG_T={100*tw['delta_GT_restore_minus_hold']:.4f} điểm % (đọc từ chain) |",
        f"| Receipt (B12) | Journal {len(evm.get('transaction_journal',[]))} giao dịch; FAILED và PENDING không thành fill; PENDING dừng ca, đối soát cùng hash, không gửi lại |", '',
        'Số nhóm tích hợp và số unit test ở đây là cách tổ chức code bản đầu, không phải tổng test T1 đã nghiệm thu. Xem `docs/TEST_COVERAGE.md` để biết phần nào còn thiếu.', '',
        '## 3. Thiết kế pilot và tiêu chí đạt', '',
        f"- Dataset `{pilot['dataset_id']}`: giá tổng hợp riêng, dài 660 phút, hồi tạm 25 phút; hai giá USD được nội suy riêng trước khi tính q.",
        '- Sáu cơ chế V2, CH, CL, CF, DA, DW; seed tác nhân 101, 102, 103. Thêm ba lượt DA-hold: tổng 21 lượt, ba cặp can thiệp.',
        '- Dự trữ đầu 1 triệu token mỗi loại; A0=100, Amin=5; phí nền 4 bps; admin=0; vốn, nhu cầu và giới hạn theo config đính kèm.',
        '- t*=250 phút; endpoint chính 490 phút, H=240 phút. Đánh giá hai nhánh trên cùng cửa sổ; đầu ra toàn lượt chạy được ghi riêng.',
        f"- DA tăng A lần đầu ở phút {pilot['DA_first_increase_tick']}; DW tăng lần đầu ở phút {pilot['DW_first_increase_tick']}.",
        '- Tất cả lượt bảo toàn từng token; ba cặp có cùng hash kinh tế trước can thiệp; stress và hồi phục xuất hiện đúng quy tắc.',
        f"- Thời gian chạy ma trận trên môi trường thực hiện: {pilot['elapsed_seconds']:.1f} giây. Runtime phụ thuộc máy.", '',
        'Các tiêu chí pilot được khai báo trong config trước lượt chạy và không yêu cầu Dynamic A phải thắng. Bộ giá cơ sở Bảng 4.2 và lịch sử tháng 3/2023 chưa được dùng trong ma trận pilot này.', '',
        '## 4. Kết quả quan sát của pilot', '',
        '| Cơ chế | G thấp nhất trung bình | G cuối toàn lượt trung bình | Tỷ lệ khớp retail trung bình |',
        '|---|---:|---:|---:|']
    for mech in ('V2','CH','CL','CF','DA','DW'):
        selected=[r for r in rows if r['mechanism']==mech and r['branch']=='restore']
        mean=lambda k:statistics.mean(float(r[k]) for r in selected)
        lines.append(f"| {mech} | {100*mean('g_min'):.4f}% | {100*mean('g_final'):.4f}% | {100*mean('retail_fill_rate'):.2f}% |")
    dy=ci['delta_y_usdt_hold_minus_restore']
    dg=ci['delta_GT_restore_minus_hold']
    lines+=['', 'G là V/HOLD−1, không phải lợi nhuận USD hay LVR. Cột cuối toàn lượt ở phút 660 khác endpoint can thiệp ở phút 490.', '',
        f"Ở ba cặp, USDT cuối cửa sổ của nhánh restore thấp hơn hold trung bình **{dy['mean']:,.2f} USDT**. Chiều chênh là y_hold−y_restore, nên dấu dương nghĩa restore còn ít USDT hơn.", '',
        f"Chênh G tại endpoint chính, restore−hold, trung bình **{100*dg['mean']:.4f} điểm phần trăm**. Đây là tổng tác động của chính sách khôi phục trong cửa sổ, gồm các hệ quả của A và trạng thái dự trữ đã phân kỳ.", '',
        'CI percentile 95% được bootstrap 10.000 lần trên ba cặp seed, seed bootstrap 20261126. Với chỉ ba seed và một đường giá, CI là thông tin chẩn đoán có điều kiện; không bao phủ bất định hình dạng cú sốc hoặc hành vi thị trường thực.', '',
        'Kết quả hiện tại cho thấy code tạo được stress, hồi phục và khác biệt hai nhánh có thể kiểm tra. Trong đường giá pilot, Dynamic A có G cuối kỳ thấp hơn các đối chứng A cố định; kết quả này được giữ nguyên và chưa dùng để chọn lại tham số. Cần ma trận độ bền và dữ liệu thực trước khi kết luận về chính sách.', '',
        '![Pilot seed 101](evidence/pilot/pilot_overview.png)', '',
        '## 5. Những phần còn chờ', '',
        '- Replay hai nhánh mới có một ca đại diện ngắn và một seed trên Anvil; ma trận evaluation vẫn chạy bằng Python.',
        ('- Các case T1 chưa PASS: ' + ', '.join(pending_t1) + '.' if pending_t1 else '- Cả 40 case T1 đều PASS.'),
        '- Evaluation 30 seed (12 kịch bản, 4.140 lượt chạy, thiết kế khóa trước) đã chạy: xem `evidence/evaluation/EVALUATION_REPORT.md`. Guard (DA_G/DW_G) chưa chạy trong evaluation.',
        '- Ca lịch sử Bitstamp 09–15/03/2023 đã chạy (`evidence/historical/HISTORICAL_REPORT.md`, 420 lượt). Còn thiếu dữ liệu pool Curve thực để hiệu chỉnh tác nhân.',
        ('- Sepolia đã triển khai; xem `deployments/11155111/deployment.json`.' if b16[0]=='PASS' else '- Sepolia chưa triển khai: ' + b16[1] + ' Không có transaction testnet hoặc địa chỉ công khai được tự điền.'),
        f"- Dashboard đã có (S09 {s09[0]}). Ramp theo giới hạn hợp đồng thực (T2) chưa chạy.", '',
        '## 6. Cách tái lập và tệp cần đọc', '',
        'Chạy các lệnh trong `README.md`. `docs/INTERFACE.md` là quyết định interface và làm tròn. `evidence/evm_smoke.json` có receipt và vector đối chiếu. `evidence/pilot/` có giá, tape, actions, policy, trajectory, summary, paired differences và CI.', '',
        f"Config hash: `{pilot['config_hash']}`.", '',
        'Các transaction hash là bằng chứng của blockchain Anvil cục bộ đã chạy; muốn kiểm tra lại cần chạy từ repo. Chúng không phải giao dịch trên Etherscan.']
    (ROOT/'PILOT_REPORT.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    # Case statuses are deliberately separated from automated test-file counts.
    coverage={
        'M01':('PASS','Chuyển đơn vị 6 decimals; quote 6/18'),
        'M03':('PASS','Hai fixture V2 độc lập'),
        'M07':('PASS','D cân bằng A=5/100/200 và các mức bổ sung'),
        'M08':('PASS','300 quote so Decimal chia đôi D + nghiệm bậc hai; residual D lệch'),
        'M10':('PASS','Python: getD/exp/Pool/Policy ngoài miền đều báo lỗi, policy không tiến tick; EVM: 6 vector getD/expNegWad revert (M10_evm_math_domain). NonConvergence ép vòng là M11 (T2)'),
        'M13':('PASS','Đổi A ở bể lệch trên EVM, balances giữ nguyên, quote đổi và khớp Python'),
        'M16':('PASS','Admin 0/0.5 cùng swap; conservation và admin ledger'),
        'M20':('PASS','Phí cân bằng/offpeg và fallback m<=1 trong hàm toán'),
        'M22':('PASS','150 swap exact Python–EVM theo từng bước'),
        'P02':('PASS','Ngưỡng on strict theo 1 WAD-ulp'),
        'P05':('PASS','K1 và rate cap có fixture riêng + replay EVM'),
        'P07':('PASS','off bằng ngưỡng, chuỗi 31 mẫu'),
        'P08':('PASS','Mẫu ngắt reset count'),
        'P09':('PASS','Không tăng trong stress/chưa đủ K'),
        'P10':('PASS','Rate cap độc lập, Amin/A0, integer EVM parity'),
        'P11':('PASS','Duplicate update revert có receipt'),
        'P13':('PASS','Event đọc đúng round trễ'),
        'P14':('PASS','Sửa giá tương lai không đổi actions/economic prefix trước đó'),
        'P17':('PASS','801 vector exp so Decimal, clamp Amin và parity integer EVM'),
        'B01':('PASS','Deploy/approve/init và init một lần'),
        'B02':('PASS','Signed swap, token balances, event và native gas'),
        'B03':('PASS','minOut revert, số dư giữ nguyên'),
        'B04':('PASS','deadline revert, số dư giữ nguyên'),
        'B05':('PASS','Thiếu allowance và thiếu token được thử riêng'),
        'B08':('PASS','setA/oracle/keeper/clock/init role checks'),
        'B09':('PASS','ReentrantToken gọi lại swapExactIn khi chuyển token vào và ra: bị chặn bằng ReentrancyGuardReentrantCall, sổ khớp; khi lỗi lan ra thì swap revert nguyên trạng; mutation bỏ nonReentrant làm check FAIL'),
        'B12':('PASS','TxJournal: status 0 ghi FAILED, không fill; không có receipt ghi PENDING, dừng ca, không gửi lại; đối soát cùng hash sau khi mine mới thành fill. Retry/backoff là B21 (T2)'),
        'B16':b16,
        'E03':('PASS','Python: vốn/hạn mức hữu hạn, bảo toàn từng token mỗi tick. Anvil (evm_two_wave): mọi chu trình arbitrage gồm swap, chân đối ứng và chuyển phí gas mô hình bằng token thật; ví agent/market/tài khoản chi phí khớp Python mỗi tick; tổng cung bảo toàn'),
        'E04':('PASS','Fixture tại peg (StableSwap/phí động/V2), lợi thế nhỏ hơn gas và không có tồn kho đều chọn không giao dịch; engine giữ nguyên vốn, không thu phí/gas'),
        'E05':('PASS','Fixture quyết định có lãi theo giá trễ nhưng thực thi lỗ; log hai giá'),
        'E07':('PASS','Hash trạng thái kinh tế chuẩn hóa theo vai trò tại t* bằng nhau giữa EVM restore, EVM hold (hai node Anvil độc lập) và Python; gồm pool/admin/surplus, A, stress/count, ví, market, chi phí, clock, round, giá đã phát hành'),
        'E08':('PASS','Mỗi nhánh khởi động node Anvil mới, deploy và cấp vốn lại từ đầu; trajectory đọc từ chain trước t* giống nhau giữa hai nhánh và trùng Python từng tick'),
        'E10':('PASS','Python và Anvil: beginHold chỉ keeper, một lần, độ dài khai báo lúc deploy; A on-chain không đổi mọi tick trong [t*, t*+H], state machine vẫn chạy, swap vẫn khớp trong cửa sổ'),
        'E12':('PASS','window_lock.json có hash; config đổi H hoặc lock bị sửa bị từ chối; endpoint riêng từng nhánh bị paired_window từ chối'),
        'S01':('PASS','Fixture G min/endpoint; HOLD và hai token cùng giảm USD'),
        'S04':('PASS','Fixture dấu 900-850=+50'),
        'S05':('PASS','Fixture fill=6/10, không bỏ nhu cầu bị từ chối'),
        'S07':('PASS','Mean [1,2,3]=2, paired bootstrap 10000 và từ chối thiếu cặp'),
        'S09':s09_status(tests)}
    cover=['# Đối chiếu 40 test T1 của báo cáo v4','','Trạng thái theo mục 7.7 của hướng dẫn: PASS = đã chạy đạt với evidence trong phạm vi nêu tại dòng (không thay cho audit mọi cấu hình); FAIL = sai tiêu chí; BLOCKED = thiếu điều kiện kiểm tra; NOT_RUN = chưa chạy đủ phạm vi bắt buộc (có thể đã đạt một phần, ghi ở cột bằng chứng). Không cộng alias P04/S03.','','| ID | Trạng thái | Bằng chứng/phạm vi |','|---|---|---|']
    for key,(status,note) in coverage.items():
        cover.append(f'| {key} | {status} | {note} |')
    assert len(coverage)==40
    (ROOT/'docs/TEST_COVERAGE.md').write_text('\n'.join(cover)+'\n',encoding='utf-8')
    release={**code_manifest(),'generated_at_utc':datetime.now(timezone.utc).isoformat(),
        'unit_test_count':tests['tests_run'],'evm_check_groups':len(evm['checks']),
        'anvil_receipts':len(evm['receipts']),'pilot_runs':len(rows),
        'T1_fixture_status_counts':{status:sum(x[0]==status for x in coverage.values()) for status in ('PASS','FAIL','BLOCKED','NOT_RUN')}}
    (ROOT/'evidence/release_manifest.json').write_text(json.dumps(release,indent=2),encoding='utf-8')
    print(json.dumps({k:release[k] for k in ('unit_test_count','evm_check_groups','anvil_receipts','pilot_runs','T1_fixture_status_counts')},indent=2))


if __name__=='__main__':
    main()

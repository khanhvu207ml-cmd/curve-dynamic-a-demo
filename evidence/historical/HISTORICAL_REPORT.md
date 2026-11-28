# Ca lịch sử: đường giá Bitstamp USDC/USD và USDT/USD, 09–15/03/2023

Evaluation `historical_bitstamp_march2023_v1`, backend Python. Thiết kế khóa lúc 2026-11-27T02:06:56 UTC trước mọi mô phỏng LP (config `aff76f98c7d8a288…`, 420 lượt). Tham số mô hình, tác nhân và policy **giống hệt** evaluation tổng hợp `eval_v1`; chỉ đường giá ngoài khác. Dữ liệu: Bitstamp, 10.080 phút, không nội suy; SHA-256 tệp sự kiện `7a4d967e40e3c1db…`.

Đây là **phép thử giữ ngoài (hold-out) trên đường giá của một sàn**. Pool và tác nhân là mô phỏng; dữ liệu không chứa swap hay dự trữ của Curve. CI 95% đo bất định do tác nhân, có điều kiện trên đúng một đường giá lịch sử.

## 1. Hồ sơ giá và điểm tách t* (công bố trước khi chạy)

| Hồ sơ | Vai trò | t* (UTC) | Cửa sổ H | Ghi chú |
|---|---|---|---|---|
| `raw` | primary | 2023-03-13T14:02:00Z | đến 2023-03-13T18:02:00Z | eligible |
| `causal_median3` | sensitivity | 2023-03-13T18:04:00Z | đến 2023-03-13T22:04:00Z | eligible |

- Ở hồ sơ gốc, t* = 13/03 14:02 sinh ra từ **một phút** (14:01) độ lệch q xuống 0,446%, dưới ngưỡng 0,5%; với K = 1, DA khôi phục ngay. Trong cửa sổ, điểm USDT 1,04755 lúc 17:08 (chỉ có ở Bitstamp; Kraken cùng phút 1,0038) đưa DA vào stress lần hai.
- Hồ sơ trung vị 3 phút (chỉ dùng giá đã khả dụng) loại cả hai phút đơn lẻ này, nên t* lùi về 18:04. Hai hồ sơ vì vậy có **cửa sổ RQ2 khác nhau** (gốc: 13/03 14:02–18:02 UTC; trung vị: 13/03 18:04–22:04 UTC). Khác biệt RQ2 giữa hai hồ sơ phản ánh đồng thời cách xử lý giá và thời điểm can thiệp: việc dấu của ΔG_T thay đổi cho thấy kết luận chưa bền với hai yếu tố đó, chứ không chứng minh riêng việc lọc giá làm cùng một tác động đổi dấu.

## 2. Kiểm tra cấu trúc

- Lượt chạy hoàn tất: 420/420; lỗi 0; bảo toàn token 420/420; 92.3 phút trên 14 tiến trình.
- `raw`: 30 cặp RQ2 hợp lệ, t* tick 6602–6602; A hai nhánh hội tụ trong H ở 0 seed.
- `causal_median3`: 30 cặp RQ2 hợp lệ, t* tick 6844–6844; A hai nhánh hội tụ trong H ở 0 seed.
- Nhu cầu retail bị từ chối (DA, hồ sơ gốc, trung bình 30 seed): thiếu số dư 1,073, chi phí bất lợi 37 trên 20,172 nhu cầu. Ví retail hữu hạn trong 7 ngày là giới hạn đã biết, tham số không đổi.

## 3. RQ1 — trung bình theo cơ chế (30 seed)

**Hồ sơ `raw`**

| Cơ chế | G_min (%) | G_T (%) | USDT thấp nhất | USDT cuối | Phí LP (USD) | Chi phí retail (bps) | Fill (%) | A cuối |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| V2 | -0.288 | 0.826 | 899,806 | 1,006,365 | 16,452 | 24.84 | 93.94 | 100.0 |
| CH | -8.502 | 0.868 | 100,366 | 673,205 | 17,851 | 5.92 | 94.52 | 100.0 |
| CL | -3.904 | 0.832 | 417,478 | 986,532 | 16,504 | 6.29 | 94.51 | 5.0 |
| CF | -8.461 | 1.172 | 100,423 | 674,268 | 23,689 | 7.33 | 94.52 | 100.0 |
| DA | -5.160 | -0.332 | 331,692 | 666,253 | 18,420 | 5.00 | 94.49 | 100.0 |
| DW | -5.160 | -0.457 | 331,692 | 665,517 | 17,321 | 5.28 | 94.50 | 100.0 |

**Hồ sơ `causal_median3`**

| Cơ chế | G_min (%) | G_T (%) | USDT thấp nhất | USDT cuối | Phí LP (USD) | Chi phí retail (bps) | Fill (%) | A cuối |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| V2 | -0.208 | 0.816 | 906,203 | 1,006,277 | 16,256 | 24.84 | 93.98 | 100.0 |
| CH | -7.766 | 0.784 | 103,779 | 673,454 | 16,150 | 5.91 | 94.55 | 100.0 |
| CL | -3.407 | 0.762 | 435,143 | 985,402 | 15,125 | 6.30 | 94.55 | 5.0 |
| CF | -7.735 | 1.059 | 103,788 | 675,031 | 21,446 | 7.34 | 94.55 | 100.0 |
| DA | -4.701 | -0.502 | 333,024 | 665,447 | 16,395 | 5.07 | 94.54 | 100.0 |
| DW | -4.701 | -0.563 | 333,024 | 664,606 | 15,738 | 5.32 | 94.54 | 100.0 |

### Chênh lệch ghép cặp RQ1: treatment − control, trung bình [CI 95%]

**g_min** (điểm %)

| Hồ sơ | DA−CH | DW−CH | CF−CH | DA−CL | DA−CF |
|---|---|---|---|---|---|
| `raw` | +3.342 [+3.341; +3.343] * | +3.342 [+3.341; +3.343] * | +0.041 [+0.040; +0.041] * | -1.256 [-1.257; -1.255] * | +3.301 [+3.300; +3.302] * |
| `causal_median3` | +3.065 [+3.064; +3.067] * | +3.065 [+3.064; +3.067] * | +0.032 [+0.031; +0.032] * | -1.294 [-1.295; -1.293] * | +3.034 [+3.032; +3.035] * |

**g_final** (điểm %)

| Hồ sơ | DA−CH | DW−CH | CF−CH | DA−CL | DA−CF |
|---|---|---|---|---|---|
| `raw` | -1.201 [-1.202; -1.199] * | -1.325 [-1.326; -1.324] * | +0.304 [+0.302; +0.306] * | -1.165 [-1.166; -1.163] * | -1.505 [-1.507; -1.502] * |
| `causal_median3` | -1.286 [-1.287; -1.284] * | -1.347 [-1.348; -1.346] * | +0.276 [+0.274; +0.278] * | -1.264 [-1.265; -1.262] * | -1.561 [-1.564; -1.559] * |

**retail_execution_cost** (bps)

| Hồ sơ | DA−CH | DW−CH | CF−CH | DA−CL | DA−CF |
|---|---|---|---|---|---|
| `raw` | -0.92 [-0.95; -0.89] * | -0.63 [-0.67; -0.60] * | +1.42 [+1.40; +1.43] * | -1.29 [-1.31; -1.26] * | -2.33 [-2.37; -2.29] * |
| `causal_median3` | -0.84 [-0.86; -0.81] * | -0.59 [-0.62; -0.57] * | +1.43 [+1.41; +1.44] * | -1.23 [-1.25; -1.21] * | -2.27 [-2.30; -2.23] * |

**retail_fill_rate** (điểm %)

| Hồ sơ | DA−CH | DW−CH | CF−CH | DA−CL | DA−CF |
|---|---|---|---|---|---|
| `raw` | -0.022 [-0.039; -0.005] * | -0.020 [-0.037; -0.002] * | -0.000 [-0.013; +0.013] | -0.020 [-0.035; -0.003] * | -0.022 [-0.043; -0.001] * |
| `causal_median3` | -0.013 [-0.027; +0.002] | -0.015 [-0.030; +0.001] | -0.002 [-0.015; +0.011] | -0.012 [-0.026; +0.002] | -0.011 [-0.025; +0.001] |

## 4. RQ2 — restore so với hold trong cửa sổ đã khóa

| Hồ sơ | t* | Δy = y_hold − y_restore (USDT) | ΔG_min cửa sổ (điểm %) | ΔG_T cửa sổ (điểm %) |
|---|---|---|---|---|
| `raw` | 03-13T14:02 | +348,604 [+347,587; +349,667] * | -0.885 [-0.886; -0.883] * | +0.064 [+0.064; +0.065] * |
| `causal_median3` | 03-13T18:04 | +435,407 [+434,280; +436,466] * | -0.087 [-0.088; -0.087] * | -0.035 [-0.035; -0.034] * |

## 5. RQ3 — DW (K = 31) − DA (K = 1)

| Hồ sơ | G_min | G_T | USDT thấp nhất | Chi phí retail (bps) | Fill | Phí LP (USD) |
|---|---|---|---|---|---|---|
| `raw` | +0.000 [+0.000; +0.000] | -0.124 [-0.125; -0.124] * | +0 [+0; +0] | +0.28 [+0.28; +0.29] * | +0.002 [-0.002; +0.006] | -1,099 [-1,115; -1,084] * |
| `causal_median3` | +0.000 [+0.000; +0.000] | -0.061 [-0.062; -0.061] * | +0 [+0; +0] | +0.24 [+0.24; +0.25] * | -0.002 [-0.005; +0.001] | -657 [-671; -643] * |

## 6. Đối chiếu với lưới tổng hợp (dấu theo CI 95%)

| So sánh | Lịch sử: gốc | Lịch sử: trung vị 3 | Số kịch bản tổng hợp cùng dấu với hồ sơ gốc (trên 10) |
|---|---|---|---|
| RQ1 g_min: DA − CH | >0 | >0 | 8 |
| RQ1 g_final: DA − CH | <0 | <0 | 10 |
| RQ1 g_final: DW − CH | <0 | <0 | 9 |
| RQ1 g_final: CF − CH | >0 | >0 | 10 |
| RQ1 retail_execution_cost: DA − CH | <0 | <0 | 10 |
| RQ2 delta_y_hold_minus_restore: y_hold − y_restore | >0 | >0 | 10 |
| RQ2 window_g_end: DA − DA_hold | >0 | <0 | 0 |
| RQ3 g_final: DW − DA | <0 | <0 | 1 |

## 7. Giới hạn

- Một sàn (Bitstamp), khoảng 65% số phút có volume bằng 0 trong cửa sổ; giá có thể cũ tới 105 phút. Không phải chỉ số toàn thị trường.
- Pool, retail và arbitrage là mô phỏng với tham số giả định của eval_v1; chưa hiệu chỉnh bằng dòng lệnh hay dự trữ Curve thực.
- Một đường giá: CI chỉ đo bất định tác nhân; không có bất định về đường giá trong CI.
- t* của hồ sơ gốc phụ thuộc một phút dưới ngưỡng 0,5%; hồ sơ trung vị dời t* sang 18:04, nên RQ2 của hai hồ sơ đo trên hai cửa sổ khác nhau.

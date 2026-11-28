"""Builds evidence/historical/HISTORICAL_REPORT.md and figures from the historical evaluation.

Tables and countable statements only (signs, CI excluding 0, agreement with the synthetic grid).
"""
import csv
import gzip
import json
from datetime import datetime
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence" / "historical"
SYN = ROOT / "evidence" / "evaluation"
VARS = {"raw": "main:bitstamp_mar2023:raw", "causal_median3": "quality:bitstamp_mar2023:causal_median3"}
DEPEG = ['two_wave_shallow_p15', 'two_wave_shallow_p10', 'two_wave_shallow_p30', 'two_wave_shallow_p60',
         'two_wave_equal_depth_p15', 'two_wave_equal_depth_p10', 'two_wave_equal_depth_p30', 'two_wave_equal_depth_p60',
         'durable_recovery', 'prolonged_depeg']


def rows(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return v


SCALE = {"g_min": (100, "điểm %", 3), "g_final": (100, "điểm %", 3), "window_g_min": (100, "điểm %", 3),
         "window_g_end": (100, "điểm %", 3), "min_usdt": (1, "USDT", 0), "usdt_end": (1, "USDT", 0),
         "window_usdt_end": (1, "USDT", 0), "delta_y_hold_minus_restore": (1, "USDT", 0),
         "lp_fee_revenue_usd": (1, "USD", 0), "retail_execution_cost": (1e4, "bps", 2),
         "retail_fill_rate": (100, "điểm %", 3), "retail_fill_notional_rate": (100, "điểm %", 3)}


def cell(r):
    if not r or r["mean"] in (None, ""):
        return "—"
    s, _, d = SCALE[r["metric"]]
    m, lo, hi = (num(r[k]) for k in ("mean", "ci95_low", "ci95_high"))
    star = " *" if r["ci_excludes_zero"] == "True" else ""
    return f"{s*m:+,.{d}f} [{s*lo:+,.{d}f}; {s*hi:+,.{d}f}]{star}"


def sign(r):
    if not r or r["mean"] in (None, ""):
        return None
    lo, hi = num(r["ci95_low"]), num(r["ci95_high"])
    return ">0" if lo > 0 else "<0" if hi < 0 else "0"


def main():
    cfg = json.loads((ROOT / "config/historical_bitstamp.json").read_text(encoding="utf-8"))
    lock = json.loads((OUT / "design_lock.json").read_text(encoding="utf-8"))
    man = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
    notes = json.loads((OUT / "rq2_notes.json").read_text(encoding="utf-8"))
    ci, summ, runs = rows(OUT / "ci_summary.csv"), rows(OUT / "scenario_summary.csv"), rows(OUT / "runs.csv")
    syn = rows(SYN / "ci_summary.csv")
    idx = {(r["comparison"], r["variant_id"], r["treatment"], r["control"], r["metric"]): r for r in ci}
    sidx = {(r["comparison"], r["variant_id"], r["treatment"], r["control"], r["metric"]): r for r in syn}
    get = lambda comp, prof, t, c, m: idx.get((comp, VARS[prof], t, c, m))
    L = []
    w = L.append
    w("# Ca lịch sử: đường giá Bitstamp USDC/USD và USDT/USD, 09–15/03/2023\n")
    w(f"Evaluation `{cfg['evaluation_id']}`, backend Python. Thiết kế khóa lúc {lock['locked_at_utc'][:19]} UTC trước mọi mô phỏng LP "
      f"(config `{lock['config_hash'][:16]}…`, {lock['job_count']} lượt). Tham số mô hình, tác nhân và policy **giống hệt** evaluation tổng hợp "
      f"`{cfg['base_from']['evaluation_id']}`; chỉ đường giá ngoài khác. Dữ liệu: {cfg['data']['exchange']}, 10.080 phút, không nội suy; "
      f"SHA-256 tệp sự kiện `{lock['data_file_sha256'][cfg['data']['event_file']][:16]}…`.\n")
    w("Đây là **phép thử giữ ngoài (hold-out) trên đường giá của một sàn**. Pool và tác nhân là mô phỏng; dữ liệu không chứa swap hay dự trữ của Curve. "
      "CI 95% đo bất định do tác nhân, có điều kiện trên đúng một đường giá lịch sử.\n")
    w("## 1. Hồ sơ giá và điểm tách t* (công bố trước khi chạy)\n")
    w("| Hồ sơ | Vai trò | t* (UTC) | Cửa sổ H | Ghi chú |\n|---|---|---|---|---|")
    for prof, v in VARS.items():
        lv = lock["variants"][v]
        w(f"| `{prof}` | {cfg['price_profiles'][prof]['role']} | {lv['t_star_utc']} | đến {lv['window_end_utc']} | {lv['fork_status']} |")
    w("")
    w("- Ở hồ sơ gốc, t* = 13/03 14:02 sinh ra từ **một phút** (14:01) độ lệch q xuống 0,446%, dưới ngưỡng 0,5%; với K = 1, DA khôi phục ngay. "
      "Trong cửa sổ, điểm USDT 1,04755 lúc 17:08 (chỉ có ở Bitstamp; Kraken cùng phút 1,0038) đưa DA vào stress lần hai.")
    w("- Hồ sơ trung vị 3 phút (chỉ dùng giá đã khả dụng) loại cả hai phút đơn lẻ này, nên t* lùi về 18:04. Hai hồ sơ vì vậy có **cửa sổ RQ2 khác nhau** "
      "(gốc: 13/03 14:02–18:02 UTC; trung vị: 13/03 18:04–22:04 UTC). Khác biệt RQ2 giữa hai hồ sơ phản ánh đồng thời cách xử lý giá và thời điểm "
      "can thiệp: việc dấu của ΔG_T thay đổi cho thấy kết luận chưa bền với hai yếu tố đó, chứ không chứng minh riêng việc lọc giá làm cùng một tác động đổi dấu.\n")
    rej = {}
    for r in runs:
        if r["variant_id"] == VARS["raw"]:
            for k, n in json.loads(r["rejections"] or "{}").items():
                rej.setdefault(r["mechanism"], {}).setdefault(k, []).append(n)
    w("## 2. Kiểm tra cấu trúc\n")
    cons = sum(r["token_conservation"] == "True" for r in runs)
    w(f"- Lượt chạy hoàn tất: {man['runs_completed']}/{lock['job_count']}; lỗi {len(man['failures'])}; bảo toàn token {cons}/{len(runs)}; "
      f"{man['elapsed_seconds']/60:.1f} phút trên {man['workers']} tiến trình.")
    for prof, v in VARS.items():
        n = notes.get(v, {})
        w(f"- `{prof}`: {n.get('rq2_eligible_pairs')} cặp RQ2 hợp lệ, t* tick {n.get('t_star_min')}–{n.get('t_star_max')}; A hai nhánh hội tụ trong H ở {n.get('a_converged_in_window_seeds')} seed.")
    da = rej.get("DA", {})
    req = [num(r["retail_requested"]) for r in runs if r["variant_id"] == VARS["raw"] and r["mechanism"] == "DA"]
    w(f"- Nhu cầu retail bị từ chối (DA, hồ sơ gốc, trung bình 30 seed): thiếu số dư {sum(da.get('insufficient_funds',[0]))/30:,.0f}, "
      f"chi phí bất lợi {sum(da.get('adverse_cost',[0]))/30:,.0f} trên {sum(req)/len(req):,.0f} nhu cầu. Ví retail hữu hạn trong 7 ngày là giới hạn đã biết, tham số không đổi.\n")
    w("## 3. RQ1 — trung bình theo cơ chế (30 seed)\n")
    for prof, v in VARS.items():
        w(f"**Hồ sơ `{prof}`**\n")
        w("| Cơ chế | G_min (%) | G_T (%) | USDT thấp nhất | USDT cuối | Phí LP (USD) | Chi phí retail (bps) | Fill (%) | A cuối |")
        w("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for mech in ("V2", "CH", "CL", "CF", "DA", "DW"):
            r = next(x for x in summ if x["variant_id"] == v and x["mechanism"] == mech)
            f = lambda k, s=1, d=2: f"{s*num(r[k]):,.{d}f}"
            w(f"| {mech} | {f('g_min_mean',100,3)} | {f('g_final_mean',100,3)} | {f('min_usdt_mean',1,0)} | {f('usdt_end_mean',1,0)} | "
              f"{f('lp_fee_revenue_usd_mean',1,0)} | {f('retail_execution_cost_mean',1e4,2)} | {f('retail_fill_rate_mean',100,2)} | {f('a_end_mean',1,1)} |")
        w("")
    w("### Chênh lệch ghép cặp RQ1: treatment − control, trung bình [CI 95%]\n")
    pairs = [("DA", "CH"), ("DW", "CH"), ("CF", "CH"), ("DA", "CL"), ("DA", "CF")]
    for metric in ("g_min", "g_final", "retail_execution_cost", "retail_fill_rate"):
        w(f"**{metric}** ({SCALE[metric][1]})\n")
        w("| Hồ sơ | " + " | ".join(f"{t}−{c}" for t, c in pairs) + " |\n|---|" + "---|" * len(pairs))
        for prof in VARS:
            w(f"| `{prof}` | " + " | ".join(cell(get("RQ1", prof, t, c, metric)) for t, c in pairs) + " |")
        w("")
    w("## 4. RQ2 — restore so với hold trong cửa sổ đã khóa\n")
    w("| Hồ sơ | t* | Δy = y_hold − y_restore (USDT) | ΔG_min cửa sổ (điểm %) | ΔG_T cửa sổ (điểm %) |\n|---|---|---|---|---|")
    for prof, v in VARS.items():
        w(f"| `{prof}` | {lock['variants'][v]['t_star_utc'][5:16]} | {cell(get('RQ2', prof, 'DA', 'DA_hold', 'delta_y_hold_minus_restore'))} | "
          f"{cell(get('RQ2', prof, 'DA', 'DA_hold', 'window_g_min'))} | {cell(get('RQ2', prof, 'DA', 'DA_hold', 'window_g_end'))} |")
    w("")
    w("## 5. RQ3 — DW (K = 31) − DA (K = 1)\n")
    w("| Hồ sơ | G_min | G_T | USDT thấp nhất | Chi phí retail (bps) | Fill | Phí LP (USD) |\n|---|---|---|---|---|---|---|")
    for prof in VARS:
        w(f"| `{prof}` | " + " | ".join(cell(get("RQ3", prof, "DW", "DA", m)) for m in
          ("g_min", "g_final", "min_usdt", "retail_execution_cost", "retail_fill_rate", "lp_fee_revenue_usd")) + " |")
    w("")
    w("## 6. Đối chiếu với lưới tổng hợp (dấu theo CI 95%)\n")
    w("| So sánh | Lịch sử: gốc | Lịch sử: trung vị 3 | Số kịch bản tổng hợp cùng dấu với hồ sơ gốc (trên 10) |\n|---|---|---|---|")
    keys = [("RQ1", "DA", "CH", "g_min"), ("RQ1", "DA", "CH", "g_final"), ("RQ1", "DW", "CH", "g_final"), ("RQ1", "CF", "CH", "g_final"),
            ("RQ1", "DA", "CH", "retail_execution_cost"), ("RQ2", "DA", "DA_hold", "delta_y_hold_minus_restore"),
            ("RQ2", "DA", "DA_hold", "window_g_end"), ("RQ3", "DW", "DA", "g_final")]
    for comp, t, c, m in keys:
        sr, sm = sign(get(comp, "raw", t, c, m)), sign(get(comp, "causal_median3", t, c, m))
        agree = sum(sign(sidx.get((comp, f"main:{s}:base", t, c, m))) == sr for s in DEPEG)
        label = "y_hold − y_restore" if m.startswith("delta_y") else f"{t} − {c}"
        w(f"| {comp} {m}: {label} | {sr} | {sm} | {agree} |")
    w("")
    w("## 7. Giới hạn\n")
    w("- Một sàn (Bitstamp), khoảng 65% số phút có volume bằng 0 trong cửa sổ; giá có thể cũ tới 105 phút. Không phải chỉ số toàn thị trường.")
    w("- Pool, retail và arbitrage là mô phỏng với tham số giả định của eval_v1; chưa hiệu chỉnh bằng dòng lệnh hay dự trữ Curve thực.")
    w("- Một đường giá: CI chỉ đo bất định tác nhân; không có bất định về đường giá trong CI.")
    w("- t* của hồ sơ gốc phụ thuộc một phút dưới ngưỡng 0,5%; hồ sơ trung vị dời t* sang 18:04, nên RQ2 của hai hồ sơ đo trên hai cửa sổ khác nhau.")
    (OUT / "HISTORICAL_REPORT.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    figure(cfg, lock)
    print("wrote evidence/historical/HISTORICAL_REPORT.md and historical_path.png")


def figure(cfg, lock):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    folder = OUT / "trajectories" / "main__bitstamp_mar2023__raw"
    tr = {}
    for b, m in (("restore", "DA"), ("hold", "DA_hold"), ("CH", "CH")):
        with gzip.open(folder / f"{m}_0_trajectory.csv.gz", "rt", encoding="utf-8") as f:
            tr[b] = list(csv.DictReader(f))
    t = [datetime.strptime(r["timestamp_utc"], "%Y-%m-%dT%H:%M:%SZ") for r in tr["restore"]]
    ts = datetime.strptime(lock["variants"][VARS["raw"]]["t_star_utc"], "%Y-%m-%dT%H:%M:%SZ")
    te = datetime.strptime(lock["variants"][VARS["raw"]]["window_end_utc"], "%Y-%m-%dT%H:%M:%SZ")
    fig, ax = plt.subplots(4, 1, figsize=(9, 8.5), sharex=True)
    ax[0].plot(t, [float(r["q"]) for r in tr["restore"]], color="black", lw=.8)
    ax[0].set_ylabel("q (USDT/USDC)")
    for b, c in (("restore", "#2563eb"), ("hold", "#d97706"), ("CH", "#059669")):
        rr = tr[b]
        lab = {"restore": "DA (restore)", "hold": "DA_hold", "CH": "CH"}[b]
        ax[1].plot(t, [float(r["a"]) for r in rr], color=c, lw=1, label=lab)
        ax[2].plot(t, [float(r["lp_usdt"]) / 1000 for r in rr], color=c, lw=1, label=lab)
        ax[3].plot(t, [100 * float(r["g"]) for r in rr], color=c, lw=1, label=lab)
    ax[1].set_ylabel("A"); ax[2].set_ylabel("USDT của LP (nghìn)"); ax[3].set_ylabel("G (%)")
    ax[1].legend(fontsize=8, loc="upper right")
    for a in ax:
        a.axvspan(ts, te, color="#93c5fd", alpha=.3, lw=0)
        a.grid(alpha=.2)
    ax[3].xaxis.set_major_formatter(mdates.DateFormatter("%d/%m"))
    ax[3].set_xlabel("UTC, tháng 3/2023 (vùng xanh: cửa sổ RQ2 [t*, t*+H] của hồ sơ gốc)")
    fig.suptitle("Bitstamp 09–15/03/2023, hồ sơ giá gốc, agent seed 0, backend Python", fontsize=9)
    fig.tight_layout()
    fig.savefig(OUT / "historical_path.png", dpi=200)
    plt.close(fig)


if __name__ == "__main__":
    main()

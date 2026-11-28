"""Builds evidence/evaluation/EVALUATION_REPORT.md and figures from the evaluation artifacts.

Only tables and countable statements (signs, whether a CI excludes 0, reversals across scenarios)
are generated; interpretation is left to the report author.
"""
import csv
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence" / "evaluation"


def rows(name):
    with (OUT / name).open(encoding="utf-8") as f:
        out = list(csv.DictReader(f))
    for r in out:
        for k, v in r.items():
            if v in ("True", "False"):
                r[k] = v == "True"
            elif v == "":
                r[k] = None
            else:
                try:
                    r[k] = float(v)
                except ValueError:
                    pass
    return out


SCALE = {"g_min": (100, "điểm %", 4), "g_final": (100, "điểm %", 4), "window_g_min": (100, "điểm %", 4),
         "window_g_end": (100, "điểm %", 4), "min_usdt": (1, "USDT", 0), "usdt_end": (1, "USDT", 0),
         "window_usdt_end": (1, "USDT", 0), "delta_y_hold_minus_restore": (1, "USDT", 0),
         "lp_fee_revenue_usd": (1, "USD", 0), "retail_execution_cost": (1e4, "bps", 2),
         "retail_fill_rate": (100, "điểm %", 2), "retail_fill_notional_rate": (100, "điểm %", 2)}


def cell(r):
    if r is None or r["mean"] is None:
        return "—"
    s, _, d = SCALE[r["metric"]]
    mark = " *" if r["ci_excludes_zero"] else ""
    return f"{s*r['mean']:+,.{d}f} [{s*r['ci95_low']:+,.{d}f}; {s*r['ci95_high']:+,.{d}f}]{mark}"


def sign_class(r):
    if r is None or r["mean"] is None:
        return "n/a"
    if r["ci95_low"] > 0:
        return ">0"
    if r["ci95_high"] < 0:
        return "<0"
    return "chứa 0"


def main():
    cfg = json.loads((ROOT / "config/evaluation.json").read_text(encoding="utf-8"))
    lock = json.loads((OUT / "design_lock.json").read_text(encoding="utf-8"))
    man = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
    notes = json.loads((OUT / "rq2_notes.json").read_text(encoding="utf-8"))
    ci = rows("ci_summary.csv")
    summ = rows("scenario_summary.csv")
    runs = rows("runs.csv")
    idx = {(r["comparison"], r["variant_id"], r["treatment"], r["control"], r["metric"]): r for r in ci}
    get = lambda comp, vid, t, c, m: idx.get((comp, vid, t, c, m))
    main_ids = [f"main:{s}:base" for s in cfg["scenarios"]]
    L = []
    w = L.append
    w("# Kết quả evaluation — backend Python\n")
    w(f"Evaluation `{cfg['evaluation_id']}`. Thiết kế khóa lúc {lock['locked_at_utc'][:19]} UTC, trước khi chạy: "
      f"config hash `{lock['config_hash'][:16]}…`, jobs hash `{lock['jobs_hash'][:16]}…`, {lock['job_count']} lượt chạy, "
      f"{len(cfg['agent_seeds'])} agent seed ghép cặp (0–29). Mọi số dưới đây sinh tự động từ `runs.csv`, "
      "`paired_differences.csv`, `ci_summary.csv`, `scenario_summary.csv`.\n")
    w("**Phạm vi bất định.** CI 95% là percentile bootstrap (10.000 lần) trên các cặp agent seed **trong cùng một kịch bản**; "
      "nó đo bất định do nhu cầu, lịch kích hoạt và ngẫu nhiên của tác nhân, có điều kiện trên đường giá và tham số. "
      "Không gộp kịch bản thành một CI; độ bền được đánh giá bằng cách so dấu giữa các kịch bản. Dấu * nghĩa CI không chứa 0. "
      "CI chứa 0 không chứng minh tương đương.\n")
    w("Kết quả là backend Python trên giá tổng hợp; chưa phải validation với dữ liệu pool thực. "
      f"Ca lịch sử tháng 3/2023, theo config tại thời điểm khóa: **{cfg['blocked_scenarios']['historical_march_2023']}**. "
      "Dữ liệu Bitstamp được bổ sung sau đó và chạy trong evaluation riêng `historical_bitstamp_march2023_v1` "
      "(`evidence/historical/HISTORICAL_REPORT.md`).\n")

    w("## 1. Kiểm tra cấu trúc\n")
    cons = sum(1 for r in runs if r["token_conservation"] is True)
    w(f"- Lượt chạy hoàn tất: {man['runs_completed']}/{lock['job_count']}; lỗi: {len(man['failures'])}; "
      f"bảo toàn token: {cons}/{len(runs)}. Thời gian: {man['elapsed_seconds']/60:.1f} phút trên {man['workers']} tiến trình.")
    w("- Mọi cặp so sánh có cùng tape hash và config hash (runner từ chối nếu khác). Cặp RQ2 còn phải cùng t* và cùng hash trạng thái trước can thiệp.\n")
    w("| Kịch bản | Mô tả |\n|---|---|")
    for sid, sc in cfg["scenarios"].items():
        w(f"| `{sid}` | {sc['note']} |")
    w("")

    # RQ1 ---------------------------------------------------------------------------------------
    w("## 2. RQ1 — Dynamic A so với A cố định và phí động\n")
    w("### 2.1 Trung bình theo cơ chế (mô tả, chưa kèm CI)\n")
    w("Cùng dataset, cùng tape, phí nền 4 bps cho mọi cơ chế (kể cả V2), admin = 0. G = V/HOLD − 1. Fill tính cả nhu cầu bị từ chối.\n")
    for vid in main_ids:
        sid = vid.split(":")[1]
        w(f"**`{sid}`**\n")
        w("| Cơ chế | G_min (%) | G_T (%) | USDT thấp nhất | USDT cuối | Phí LP (USD) | Chi phí retail (bps) | Fill số lượng (%) | Fill giá trị (%) | A cuối |")
        w("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
        for mech in ("V2", "CH", "CL", "CF", "DA", "DW"):
            r = next((x for x in summ if x["variant_id"] == vid and x["mechanism"] == mech), None)
            if not r:
                continue
            f = lambda k, s=1, d=2: "—" if r[k] is None else f"{s*r[k]:,.{d}f}"
            w(f"| {mech} | {f('g_min_mean',100,4)} | {f('g_final_mean',100,4)} | {f('min_usdt_mean',1,0)} | {f('usdt_end_mean',1,0)} | "
              f"{f('lp_fee_revenue_usd_mean',1,0)} | {f('retail_execution_cost_mean',1e4,2)} | {f('retail_fill_rate_mean',100,2)} | "
              f"{f('retail_fill_notional_rate_mean',100,2)} | {f('a_end_mean',1,1)} |")
        w("")
    w("### 2.2 Chênh lệch ghép cặp: treatment − control, trung bình [CI 95%]\n")
    for metric in ("g_min", "g_final", "retail_execution_cost", "retail_fill_rate"):
        s, unit, _ = SCALE[metric]
        w(f"**{metric}** ({unit})\n")
        pairs = [("DA", "CH"), ("DW", "CH"), ("CF", "CH"), ("DA", "CL"), ("DA", "CF"), ("DW", "CF")]
        w("| Kịch bản | " + " | ".join(f"{t}−{c}" for t, c in pairs) + " |")
        w("|---|" + "---|" * len(pairs))
        for vid in main_ids:
            w(f"| `{vid.split(':')[1]}` | " + " | ".join(cell(get("RQ1", vid, t, c, metric)) for t, c in pairs) + " |")
        w("")

    # RQ2 ---------------------------------------------------------------------------------------
    w("## 3. RQ2 — tiếp tục khôi phục A (restore) so với giữ A trong H (hold)\n")
    w("Δy = y_hold − y_restore tại t*+H (dương: restore còn ít USDT hơn). ΔG = restore − hold (dương: restore tốt hơn). "
      "Đây là tác động toàn phần của lựa chọn chính sách trong mô hình, gồm phản ứng về sau của danh mục và tác nhân.\n")
    w("| Kịch bản | Cặp hợp lệ | t* | Δy (USDT) | ΔG_min cửa sổ (điểm %) | ΔG_T cửa sổ (điểm %) | Số seed A hội tụ trong H |")
    w("|---|---:|---|---|---|---|---:|")
    rq2_vids = [v for v in main_ids if v in notes]
    for vid in rq2_vids:
        n = notes[vid]
        tr = "—" if n["t_star_min"] is None else (f"{n['t_star_min']}" if n["t_star_min"] == n["t_star_max"] else f"{n['t_star_min']}–{n['t_star_max']}")
        w(f"| `{vid.split(':')[1]}` | {n['rq2_eligible_pairs']} | {tr} | {cell(get('RQ2', vid, 'DA', 'DA_hold', 'delta_y_hold_minus_restore'))} | "
          f"{cell(get('RQ2', vid, 'DA', 'DA_hold', 'window_g_min'))} | {cell(get('RQ2', vid, 'DA', 'DA_hold', 'window_g_end'))} | "
          f"{n.get('a_converged_in_window_seeds', '—')} |")
    w("")
    w("Cặp không có t* hợp lệ (không có hồi phục đủ ngưỡng sau stress, hoặc t*+H vượt horizon) được ghi `no_eligible_fork` và loại khỏi RQ2; "
      "số lượng nằm ở cột Cặp hợp lệ.\n")
    w("![RQ2](rq2_forest.png)\n")

    # RQ3 ---------------------------------------------------------------------------------------
    w("## 4. RQ3 — chờ xác nhận: DW (K=31) − DA (K=1)\n")
    w("| Kịch bản | G_min (điểm %) | G_T (điểm %) | USDT thấp nhất | Chi phí retail (bps) | Fill số lượng (điểm %) | Phí LP (USD) |")
    w("|---|---|---|---|---|---|---|")
    for vid in main_ids:
        w(f"| `{vid.split(':')[1]}` | " + " | ".join(cell(get("RQ3", vid, "DW", "DA", m)) for m in
          ("g_min", "g_final", "min_usdt", "retail_execution_cost", "retail_fill_rate", "lp_fee_revenue_usd")) + " |")
    w("")

    # Sensitivity -------------------------------------------------------------------------------
    w("## 5. Độ nhạy\n")
    w("Mỗi nhóm chỉ đổi một tham số quanh cấu hình cơ sở; dòng `base` là biến thể chính của cùng kịch bản.\n")
    for g in cfg["sensitivity"]:
        sid = g["scenario"]
        vids = [f"main:{sid}:base"] + [f"{g['group']}:{sid}:{lvl}" for lvl in g["levels"]]
        mechs = set(g["mechanisms"])
        cols = []
        if {"DA", "DA_hold"} <= mechs:
            cols += [("RQ2", "DA", "DA_hold", "delta_y_hold_minus_restore", "Δy RQ2"), ("RQ2", "DA", "DA_hold", "window_g_end", "ΔG_T RQ2")]
        if {"DA", "DW"} <= mechs:
            cols += [("RQ3", "DW", "DA", "g_final", "G_T DW−DA"), ("RQ3", "DW", "DA", "retail_execution_cost", "Chi phí DW−DA (bps)")]
        if {"DA", "CH"} <= mechs:
            cols += [("RQ1", "DA", "CH", "g_final", "G_T DA−CH"), ("RQ1", "DA", "CH", "g_min", "G_min DA−CH")]
        w(f"**{g['group']} — `{sid}`**" + (f". {g['note']}" if g.get("note") else "") + "\n")
        w("| Mức | " + " | ".join(c[4] for c in cols) + " |")
        w("|---|" + "---|" * len(cols))
        for vid in vids:
            w(f"| {vid.split(':')[2]} | " + " | ".join(cell(get(c[0], vid, c[1], c[2], c[3])) for c in cols) + " |")
        w("")

    # Reversals ---------------------------------------------------------------------------------
    w("## 6. Chiều kết quả giữa các kịch bản\n")
    w("Đếm theo CI 95% của từng kịch bản chính. Nếu cùng một so sánh có cả CI > 0 và CI < 0 ở các kịch bản khác nhau, "
      "kết luận phụ thuộc hình dạng cú sốc.\n")
    w("| So sánh | CI > 0 | CI < 0 | CI chứa 0 |\n|---|---|---|---|")
    keys = [("RQ1", "DA", "CH", "g_min"), ("RQ1", "DA", "CH", "g_final"), ("RQ1", "DW", "CH", "g_final"),
            ("RQ1", "CF", "CH", "g_final"), ("RQ1", "DA", "CH", "retail_execution_cost"),
            ("RQ2", "DA", "DA_hold", "delta_y_hold_minus_restore"), ("RQ2", "DA", "DA_hold", "window_g_end"),
            ("RQ3", "DW", "DA", "g_final"), ("RQ3", "DW", "DA", "retail_execution_cost")]
    for comp, t, c, m in keys:
        groups = {">0": [], "<0": [], "chứa 0": []}
        for vid in main_ids:
            k = sign_class(get(comp, vid, t, c, m))
            if k in groups:
                groups[k].append(vid.split(":")[1])
        label = f"{comp} {m}: " + ("y_hold − y_restore" if m.startswith("delta_y") else f"{t} − {c}")
        w(f"| {label} | {', '.join(groups['>0']) or '—'} | {', '.join(groups['<0']) or '—'} | {', '.join(groups['chứa 0']) or '—'} |")
    w("")
    w("## 7. Giới hạn của kết quả này\n")
    w("- Backend Python, giá tổng hợp; chỉ một ca hai nhịp ngắn được replay trên Anvil (`evidence/evm_two_wave/`).")
    w("- Ca lịch sử tháng 3/2023 ghi BLOCKED trong config tại thời điểm khóa eval_v1 (chưa có dữ liệu). Dữ liệu Bitstamp được bổ sung sau đó và chạy trong evaluation riêng "
      "`historical_bitstamp_march2023_v1` (`evidence/historical/HISTORICAL_REPORT.md`); config eval_v1 giữ nguyên để không làm mất hiệu lực hash đã khóa.")
    w("- Tham số tác nhân là giả định (guide §3.3), chưa hiệu chỉnh bằng dòng lệnh pool thực; đây là verification + mô phỏng, chưa phải validation.")
    w("- CI chỉ đo bất định tác nhân có điều kiện trên kịch bản; độ bền theo hình dạng cú sốc xem mục 6.")
    w("- Ca plateau 30 phút là ca biên của K=31 và độ trễ; không khái quát chi phí của việc chờ từ ca này.")
    w("- Controller đổi A mỗi phút là phép thử cơ chế; ramp_A thực của Curve (≥ 1 ngày, ≤ 10 lần) chưa được mô phỏng.")
    (OUT / "EVALUATION_REPORT.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    forest(ci, rq2_vids)
    print("wrote evidence/evaluation/EVALUATION_REPORT.md and rq2_forest.png")


def forest(ci, vids):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(11, 0.45 * len(vids) + 1.6), sharey=True)
    labels = [v.split(":")[1] for v in vids]
    for ax, metric, scale, title in ((axes[0], "delta_y_hold_minus_restore", 1, "Δy = y_hold − y_restore (USDT)"),
                                     (axes[1], "window_g_end", 100, "ΔG_T = restore − hold (điểm %)")):
        for k, vid in enumerate(vids):
            r = next((x for x in ci if x["comparison"] == "RQ2" and x["variant_id"] == vid and x["metric"] == metric), None)
            if not r or r["mean"] is None:
                continue
            ax.plot([scale * r["ci95_low"], scale * r["ci95_high"]], [k, k], color="#2563eb", lw=2)
            ax.plot(scale * r["mean"], k, "o", color="#1e3a8a")
        ax.axvline(0, color="#6b7280", lw=1, ls="--")
        ax.set_title(title, fontsize=10)
        ax.grid(alpha=.2)
    axes[0].set_yticks(range(len(vids)), labels, fontsize=8)
    axes[0].invert_yaxis()
    fig.suptitle("RQ2: trung bình chênh lệch ghép cặp và CI 95% theo kịch bản (30 agent seed, backend Python)", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "rq2_forest.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    main()

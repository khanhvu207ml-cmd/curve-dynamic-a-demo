"""Giao diện đọc kết quả của Curve Dynamic A. Chạy bằng npm run dashboard."""

import sys
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from app import data


ACCENT = "#08705F"
INK = "#182B34"
MUTED = "#4C636D"
GRID = "#E1EAEC"
COLORS = {
    "restore": ACCENT, "hold": "#A96012", "V2": "#586A7E", "CH": "#2165AE",
    "CL": "#7954A8", "CF": "#AA3E6E", "DA": ACCENT, "DW": "#A96012",
}
METRIC_LABELS = {
    "g_min": "G thấp nhất",
    "g_final": "G cuối lượt",
    "min_usdt": "USDT thấp nhất",
    "usdt_end": "USDT cuối lượt",
    "lp_fee_revenue_usd": "Phí LP (USD)",
    "retail_execution_cost": "Chi phí thực hiện lệnh",
    "retail_fill_rate": "Tỷ lệ khớp theo số lệnh",
    "retail_fill_notional_rate": "Tỷ lệ khớp theo giá trị",
    "window_g_min": "G thấp nhất trong H",
    "window_g_end": "G tại hết H",
    "window_usdt_end": "USDT tại hết H",
    "delta_y_hold_minus_restore": "Chênh lệch USDT tại hết H",
}


def badge(run, *, sidebar=False):
    """Keep the source labels from the dashboard's provenance data."""
    p = data.provenance(run)
    context = f"`{p['clock_mode']}` · `{p['run_id']}`"
    if sidebar:
        (st.success if p["onchain"] else st.info)(f"**{p['label']}**  \n{context}")
        st.caption(p["detail"])
    else:
        color = "green" if p["onchain"] else "blue"
        st.caption(f":{color}-background[**{p['label']}**] · {context}", help=p["detail"])


def download(df, name, label="Tải CSV"):
    st.download_button(
        label, df.to_csv(index=False).encode("utf-8"), file_name=name, mime="text/csv",
        key=f"dl_{name}", icon=":material/download:", on_click="ignore",
    )


def chart(fig, key, height, *, left=58, legend=True, hovermode="x unified"):
    fig.update_layout(
        template="plotly_white",
        font=dict(family="Inter, Source Sans 3, Segoe UI, sans-serif", size=12, color=INK),
        height=height, margin=dict(t=54 if legend else 20, r=20, b=50, l=left),
        paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF",
        hovermode=hovermode, hoverlabel=dict(bgcolor="#FFFFFF", bordercolor=GRID, font_color=INK),
        legend=dict(orientation="h", x=0, xanchor="left", y=1.04, yanchor="bottom"),
    )
    axis_style = dict(gridcolor=GRID, zerolinecolor=GRID, tickfont=dict(color=MUTED), automargin=True)
    fig.update_xaxes(**axis_style)
    fig.update_yaxes(**axis_style)
    fig.for_each_annotation(lambda item: item.update(font_size=12, font_color=MUTED))
    st.plotly_chart(fig, use_container_width=True, theme=None, key=key, config={"displaylogo": False})


def mark_window(fig, branches, rows):
    for row in range(1, rows + 1):
        fig.add_vrect(
            x0=branches["t_star"], x1=branches["end"], fillcolor=ACCENT,
            opacity=0.075, line_width=0, layer="below", row=row, col=1,
        )
        marks = (
            (branches["t_star"], "t*", "dot", ACCENT),
            (branches["second_wave_start"], "Nhịp hai", "dash", COLORS["hold"]),
            (branches["end"], "Hết H", "dot", ACCENT),
        )
        for point, label, dash, color in marks:
            if point is None:
                continue
            annotation = {}
            if row == rows:
                annotation = dict(
                    annotation_text=f"{label} · {point}",
                    annotation_position="top left" if label == "t*" else "top right",
                    annotation_bgcolor="#FFFFFF",
                )
            fig.add_vline(x=point, line_dash=dash, line_color=color, line_width=1, row=row, col=1, **annotation)


def run_label(run):
    return {"pilot": "Pilot tổng hợp · Python", "two_wave_evm": "Hai nhánh · Anvil"}.get(
        run["kind"], run["run_id"]
    )


def run_overview(run, branches):
    st.header("Run và cấu hình")
    lock = run.get("window_lock") or {}
    with st.container(key="run_window"):
        c1, c2, c3 = st.columns(3)
        c1.metric("Bắt đầu can thiệp (t*)", f"{branches['t_star']} phút")
        c2.metric("Hết cửa sổ (t* + H)", f"{branches['end']} phút")
        minutes = lock.get("fork_window_minutes")
        c3.metric("Độ dài cửa sổ (H)", f"{minutes} phút" if minutes is not None else "—")

    graph, details = st.columns([1.65, 1], gap="medium")
    with graph, st.container(border=True, key="price_card"):
        st.subheader("Tỷ giá tham chiếu")
        st.caption("USDT cho mỗi USDC · Vùng tô là cửa sổ đánh giá hai nhánh.")
        rows = branches["trajectories"]["restore"]
        fig = make_subplots(rows=1, cols=1)
        fig.add_scatter(
            x=[r["tick"] for r in rows], y=[r["q"] for r in rows], mode="lines",
            line=dict(color=ACCENT, width=2.5), name="q (USDT/USDC)",
            hovertemplate="Phút %{x} · q %{y:.5f}<extra></extra>", showlegend=False,
        )
        mark_window(fig, branches, 1)
        fig.update_xaxes(title_text="Phút kịch bản")
        fig.update_yaxes(tickformat=".3f")
        chart(fig, "run_q", 260, left=46, legend=False)

    with details, st.container(border=True, key="run_card"):
        st.subheader("Lượt chạy đã chọn")
        facts = (
            ("Nguồn kết quả", data.provenance(run)["label"], False),
            ("Agent seed", ", ".join(map(str, run["seeds"])), False),
            ("Đồng hồ", run["clock_mode"], True),
            ("Tệp cấu hình", run["config_file"], True),
            ("Bộ dữ liệu", run["dataset_id"], True),
            ("Quy tắc hết H", lock.get("endpoint_rule") or "—", True),
        )
        items = []
        for label, value, mono in facts:
            value = f"<code>{escape(value)}</code>" if mono else escape(value)
            items.append(f"<div><dt>{escape(label)}</dt><dd>{value}</dd></div>")
        st.html(f'<dl class="curve-run-facts">{"".join(items)}</dl>')

    with st.expander("Thông tin truy xuất và cấu hình đã khóa"):
        meta = pd.DataFrame([
            ("run_id", run["run_id"]), ("backend", run["backend"]), ("clock_mode", run["clock_mode"]),
            ("dataset_id", run["dataset_id"]), ("config_file", run["config_file"]),
            ("config_hash", run["config_hash"]), ("agent_seeds", ", ".join(map(str, run["seeds"]))),
            ("H (phút)", lock.get("fork_window_minutes")), ("endpoint_rule", lock.get("endpoint_rule")),
            ("window_hash", lock.get("window_hash")),
        ], columns=["Trường", "Giá trị"])
        meta["Giá trị"] = meta["Giá trị"].astype(str)
        st.table(meta)
        st.json(data.read_json(data.ROOT / run["config_file"]), expanded=1)
        st.caption("Xem hash để đối chiếu bảng và biểu đồ với cấu hình của lượt chạy.")


def blockchain():
    st.header("Blockchain")
    b = data.blockchain_status()
    two = b["two_wave"]
    st.subheader("Anvil · Blockchain cục bộ")
    if two:
        badge({"backend": two["backend"], "clock_mode": two["clock_mode"], "run_id": two["run_id"]})
        restore, hold = two["branches"]["restore"], two["branches"]["hold"]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Chain ID", restore["evm"]["chain_id"])
        c2.metric("Giao dịch restore / hold", f"{restore['transactions_total']} / {hold['transactions_total']}")
        c3.metric("Lệnh khớp có receipt", f"{restore['executed_fills']} / {hold['executed_fills']}")
        c4.metric("Giao dịch thất bại", restore["transactions_failed"] + hold["transactions_failed"])
        with st.expander("Địa chỉ hợp đồng và mã bytecode · nhánh restore"):
            names = {
                "pool": "ResearchPool", "controller": "DynamicAController", "oracle": "ScenarioOracle",
                "clock": "ScenarioClock", "market": "ExternalMarketMock",
            }
            evm = restore["evm"]
            addresses = pd.DataFrame([
                {"Hợp đồng": k, "Địa chỉ": v,
                 "Runtime bytecode sha256": evm["runtime_bytecode_sha256"].get(names.get(k, ""), "—")}
                for k, v in evm["addresses"].items()
            ])
            st.dataframe(addresses, hide_index=True, use_container_width=True)
        with st.expander("Gas theo receipt"):
            gas = pd.DataFrame([
                {"Nhánh": br, "Loại giao dịch": kind, **(stats or {})}
                for br, v in two["branches"].items() for kind, stats in v["gas_used"].items()
            ])
            st.dataframe(gas, hide_index=True, use_container_width=True)
            download(gas, "gas_two_wave.csv")
            st.caption("Receipt ghi gas EVM trên Anvil. Chi phí kinh tế trong mô hình là 0,5 USDT mỗi chu trình.")
    else:
        st.warning("Chưa có ca hai nhánh trên Anvil (`npm run two-wave`).")
    if b["smoke"]:
        s = b["smoke"]
        st.caption(f"Smoke test Anvil · {len(s['checks'])} nhóm kiểm tra · {s['receipts']} receipt · "
                   f"{s['failed_as_expected']} giao dịch revert theo kịch bản kiểm thử.")

    with st.container(border=True, key="sepolia_card"):
        st.subheader("Sepolia · Testnet công khai")
        if b["sepolia"]:
            d = b["sepolia"]
            st.success(f"Đã triển khai trên chain {d['chain_id']}. Kiểm tra địa chỉ và giao dịch qua explorer.")
            links = {"explorer": st.column_config.LinkColumn("Explorer")}
            st.dataframe(pd.DataFrame([{"Hợp đồng": k, **v} for k, v in d["contracts"].items()]),
                         hide_index=True, use_container_width=True, column_config=links)
            st.dataframe(pd.DataFrame(d["smoke_transactions"]),
                         hide_index=True, use_container_width=True, column_config=links)
        elif b["sepolia_preflight"]:
            p = b["sepolia_preflight"]
            notice = st.warning if p["status"] == "BLOCKED" else st.info
            notice(f"**{p['status']}** · Preflight {p['checked_at_utc'][:10]}  \n{p.get('reason', '')}")
        else:
            st.info("Sepolia · NOT_RUN")
        if b["rehearsal"]:
            rehearsal = b["rehearsal"]
            st.caption(f"Tổng duyệt Sepolia chạy trên Anvil · {len(rehearsal['deployment_transactions'])} deploy · "
                       f"{len(rehearsal['smoke_transactions'])} giao dịch smoke · {rehearsal['total_gas_used']:,} gas.")


def mechanism_comparison(pilot_run):
    st.header("RQ1 · So sánh cơ chế")
    if not pilot_run:
        st.warning("Chưa có pilot.")
        return
    badge(pilot_run)
    st.caption("Pilot tổng hợp mô tả một đường giá với 3 agent seed. Bảng lấy trung bình theo seed.")
    with st.container(border=True, key="rq1_card"):
        left, right = st.columns([3, 1], vertical_alignment="bottom")
        left.subheader("Diễn biến G và dự trữ USDT")
        seed = right.selectbox("Agent seed", pilot_run["seeds"], key="rq1_seed")
        fig = make_subplots(
            rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.1,
            subplot_titles=("G so với HOLD (%)", "Dự trữ USDT của LP (token)"),
        )
        for mech in ("V2", "CH", "CL", "CF", "DA", "DW"):
            rows = data.read_csv(Path(pilot_run["path"]) / f"{mech}_{seed}_restore_trajectory.csv")
            x = [r["tick"] for r in rows]
            line = dict(color=COLORS[mech], width=2)
            fig.add_scatter(x=x, y=[100 * r["g"] for r in rows], name=mech, line=line,
                            legendgroup=mech, row=1, col=1)
            fig.add_scatter(x=x, y=[r["lp_usdt"] for r in rows], name=mech, line=line,
                            legendgroup=mech, showlegend=False, row=2, col=1)
        fig.update_xaxes(title_text="Phút kịch bản", row=2, col=1)
        fig.update_yaxes(tickformat=",.0f", row=2, col=1)
        chart(fig, "rq1_trajectories", 492)

    st.subheader("Kết quả trung bình theo cơ chế")
    table = pd.DataFrame(data.mechanism_table(data.pilot_summary()))
    st.dataframe(table.round(4), hide_index=True, use_container_width=True, column_config={
        "mechanism": "Cơ chế", "n_agent_seeds": "Số seed", "G_min_mean_pct": "G thấp nhất (%)",
        "G_T_mean_pct": "G cuối lượt (%)", "min_usdt_mean": "USDT thấp nhất",
        "lp_fee_usd_mean": "Phí LP (USD)", "retail_cost_bps_mean": "Chi phí retail (bps)",
        "retail_fill_count_mean_pct": "Lệnh khớp (%)", "arb_cycles_mean": "Chu trình arbitrage",
    })
    download(table, "rq1_pilot_mechanisms.csv")
    with st.expander("Cách đọc các chỉ số"):
        st.markdown(
            "- **G = V/HOLD − 1** đo chênh lệch giá trị danh mục LP so với giữ token ban đầu. "
            "G thấp nhất lấy đáy toàn lượt. G cuối lượt lấy tại phút cuối của kịch bản.\n"
            "- **Tỷ lệ lệnh khớp** tính trên mọi yêu cầu, kể cả lệnh bị từ chối.\n"
            "- **Chi phí retail** dùng tỷ lệ 1 − p_exec/q, biểu diễn bằng bps."
        )


def branch_comparison(run, branches):
    left, right = st.columns([3, 1], vertical_alignment="center")
    left.header("RQ2 · Khôi phục A và giữ A")
    if run["kind"] == "pilot":
        right.selectbox("Agent seed", run["seeds"], key="rq2_seed")
    else:
        right.caption(f"Agent seed {run['seeds'][0]}")
    badge(run)
    t_star, end = branches["t_star"], branches["end"]
    pair = branches["pair"]
    c1, c2, c3 = st.columns(3)
    dy = pair["delta_y_usdt_hold_minus_restore"]
    c1.metric("Δy · Dự trữ USDT", f"{dy:,.2f} USDT",
              help="Δy = y_hold − y_restore tại hết H. Dương nghĩa restore còn ít USDT hơn.")
    c2.metric("ΔG · Thấp nhất trong H", f"{100 * pair['delta_Gmin_restore_minus_hold']:.4f} điểm %",
              help="ΔG_min = G_min của restore trừ G_min của hold trong cửa sổ đã khóa.")
    c3.metric("ΔG · Tại hết H", f"{100 * pair['delta_GT_restore_minus_hold']:.4f} điểm %",
              help="ΔG_T = G của restore trừ G của hold tại cuối cửa sổ.")
    st.caption(f"Cửa sổ đã khóa từ phút {t_star} đến {end}. Hai nhánh có cùng hash trạng thái trước can thiệp.")
    download(pd.DataFrame([pair]), f"rq2_pair_{run['run_id']}.csv", "Tải chênh lệch ghép cặp")

    with st.container(border=True, key="rq2_card"):
        st.subheader("Diễn biến hai nhánh")
        fig = make_subplots(
            rows=4, cols=1, shared_xaxes=True, vertical_spacing=0.068,
            subplot_titles=("q ngoài (USDT/USDC)", "Hệ số khuếch đại A", "Dự trữ USDT (token)", "G so với HOLD (%)"),
        )
        for name, rows in branches["trajectories"].items():
            x = [r["tick"] for r in rows]
            blocks = [r.get("block_number", "—") for r in rows]
            for i, (key, scale, number_format) in enumerate(
                (("q", 1, ".5f"), ("a", 1, ".3f"), ("lp_usdt", 1, ",.2f"), ("g", 100, ".4f")), start=1
            ):
                if key == "q" and name == "hold":
                    continue
                label = "q ngoài" if key == "q" else ("restore · Khôi phục A" if name == "restore" else "hold · Giữ A")
                hover = f"Phút %{{x}}<br>Block %{{customdata}}<br>%{{y:{number_format}}}<extra>{label}</extra>"
                fig.add_scatter(
                    x=x, y=[scale * r[key] for r in rows], name=label,
                    line=dict(color=INK if key == "q" else COLORS[name],
                              dash="dash" if name == "hold" else "solid", width=2.2),
                    legendgroup="q" if key == "q" else name, customdata=blocks, hovertemplate=hover,
                    showlegend=i == 2 or key == "q", row=i, col=1,
                )
        mark_window(fig, branches, 4)
        fig.update_yaxes(tickformat=".3f", row=1, col=1)
        fig.update_yaxes(tickformat=",.0f", row=3, col=1)
        fig.update_xaxes(title_text="Phút kịch bản", row=4, col=1)
        chart(fig, "rq2_trajectories", 774)

    st.caption("Chênh lệch đo tác động toàn phần của chính sách trong cửa sổ, gồm phản ứng của tác nhân và dự trữ.")
    if run["kind"] == "pilot":
        with st.expander("Khoảng tin cậy của pilot"):
            ci_df = pd.DataFrame([
                {"metric": k, "n_pairs": v["n_pairs"], "mean": v["mean"],
                 "ci95_low": v["ci95_percentile"][0], "ci95_high": v["ci95_percentile"][1],
                 "uncertainty_scope": "agent_randomness_conditional_on_scenario"}
                for k, v in data.pilot_ci().items()
            ])
            st.dataframe(ci_df, hide_index=True, use_container_width=True)
            download(ci_df, "rq2_pilot_ci.csv")
            st.caption("Bootstrap theo cặp seed đo bất định từ tác nhân trên cùng một đường giá.")
    else:
        st.caption("Ca EVM có một seed và cung cấp bằng chứng thực thi. Evaluation trình bày CI của các lượt Python ghép cặp.")


def confirmation_comparison(pilot_run, evaluation_sources):
    st.header("RQ3 · Chờ xác nhận")
    if not pilot_run:
        st.warning("Chưa có pilot.")
        return
    badge(pilot_run)
    note = "Pilot minh họa lần hồi tạm 25 phút. DA dùng K = 1, còn DW cần 31 mẫu liên tiếp để bắt đầu khôi phục A."
    if "synthetic" in evaluation_sources:
        note += " Xem kịch bản hồi bền vững, hồi tạm và độ nhạy tại tab Evaluation."
    st.caption(note)

    with st.container(border=True, key="rq3_card"):
        left, right = st.columns([3, 1], vertical_alignment="bottom")
        left.subheader("Diễn biến A và G")
        seed = right.selectbox("Agent seed", pilot_run["seeds"], key="rq3_seed")
        fig = make_subplots(
            rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.1,
            subplot_titles=("Hệ số khuếch đại A", "G so với HOLD (%)"),
        )
        for mech in ("DA", "DW"):
            tr = data.read_csv(Path(pilot_run["path"]) / f"{mech}_{seed}_restore_trajectory.csv")
            x = [r["tick"] for r in tr]
            line = dict(color=COLORS[mech], dash="dash" if mech == "DW" else "solid", width=2)
            fig.add_scatter(x=x, y=[r["a"] for r in tr], name=mech, line=line, legendgroup=mech, row=1, col=1)
            fig.add_scatter(x=x, y=[100 * r["g"] for r in tr], name=mech, line=line,
                            legendgroup=mech, showlegend=False, row=2, col=1)
        fig.update_xaxes(title_text="Phút kịch bản", row=2, col=1)
        chart(fig, "rq3_trajectories", 470)
        st.caption("31 mẫu cách nhau một phút trải qua 30 phút. Trong pilot, DW khôi phục ở đoạn hồi cuối.")

    st.subheader("Kết quả theo từng seed")
    rows = [r for r in data.pilot_summary() if r["mechanism"] in ("DA", "DW") and r["branch"] == "restore"]
    df = pd.DataFrame([
        {"mechanism": r["mechanism"], "seed": r["seed"], "G_min_pct": 100 * r["g_min"],
         "G_T_pct": 100 * r["g_final"], "min_usdt": r["min_usdt"],
         "retail_fill_pct": 100 * r["retail_fill_rate"],
         "retail_cost_bps": 1e4 * r["retail_execution_cost"], "lp_fee_usd": r["lp_fee_revenue_usd"]}
        for r in rows
    ])
    st.dataframe(df.round(4), hide_index=True, use_container_width=True, column_config={
        "mechanism": "Cơ chế", "seed": "Agent seed", "G_min_pct": "G thấp nhất (%)",
        "G_T_pct": "G cuối lượt (%)", "min_usdt": "USDT thấp nhất", "retail_fill_pct": "Lệnh khớp (%)",
        "retail_cost_bps": "Chi phí retail (bps)", "lp_fee_usd": "Phí LP (USD)",
    })
    download(df, "rq3_pilot_da_dw.csv")


def verification():
    st.header("Kiểm chứng")
    cov = pd.DataFrame(data.t1_coverage())
    counts = cov["status"].value_counts()
    statuses = ["PASS", "FAIL", "BLOCKED", "NOT_RUN"]
    for col, status in zip(st.columns(4), statuses):
        col.metric(f"T1 {status}", int(counts.get(status, 0)))
    st.caption(f"{len(cov)} tiêu chí T1 theo docs/TEST_COVERAGE.md. P04 và S03 là bí danh.")
    ut = data.unit_tests()
    st.write(f"**Unit test** · {ut['tests_run']} test · {'Tất cả đạt' if ut['success'] else 'Có lỗi'}")

    with st.container(border=True, key="verification_card"):
        st.subheader("Tiêu chí nghiệm thu T1")
        status = st.multiselect("Lọc trạng thái", statuses, default=statuses, key="cov_filter")
        view = cov[cov["status"].isin(status)]
        st.dataframe(view, hide_index=True, use_container_width=True, column_config={
            "case_id": "Mã tiêu chí", "status": "Trạng thái", "evidence": "Bằng chứng và phạm vi",
        })
        download(view, "t1_coverage.csv")
    b = data.blockchain_status()
    if b["smoke"]:
        st.subheader("Smoke test trên Anvil")
        st.dataframe(pd.DataFrame([{"check": c["id"], "status": c["status"]} for c in b["smoke"]["checks"]]),
                     hide_index=True, use_container_width=True,
                     column_config={"check": "Kiểm tra", "status": "Trạng thái"})


def evaluation(sources):
    st.header("Evaluation · Tổng hợp và lịch sử")
    if not sources:
        st.warning("Chưa chạy evaluation (`npm run evaluate`, `npm run historical`).")
        return
    source = st.radio(
        "Nguồn kết quả", sources,
        format_func=lambda key: {"synthetic": "Tổng hợp", "historical": "Lịch sử Bitstamp"}[key],
        horizontal=True, key="ev_source",
    )
    ev = data.evaluation(source)
    badge(ev["run"])
    lk = ev["lock"]
    manifest = ev["manifest"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Lượt theo thiết kế", f"{lk['job_count']:,}")
    c2.metric("Lượt hoàn tất", f"{manifest['runs_completed']:,}")
    c3.metric("Lượt lỗi", len(manifest["failures"]))
    with st.expander("Thiết kế và nguồn giá", expanded=source == "historical"):
        st.caption(
            f"Khóa thiết kế {lk['locked_at_utc'][:19]} UTC · Config `{lk['config_hash'][:12]}…`"
            f" · {len(lk['agent_seeds'])} agent seed ghép cặp."
        )
        if source == "synthetic":
            st.write("Đường giá tổng hợp dựa trên Bảng 4.2 và các biến thể. Trạng thái BLOCKED trong thiết kế "
                     "eval_v1 ghi lại lúc khóa. Ca Bitstamp được bổ sung sau và có thiết kế riêng ở nguồn Lịch sử.")
        else:
            win = pd.DataFrame([
                {"Hồ sơ giá": data.PRICE_PROFILES[p], "t* (UTC)": v["t_star_utc"],
                 "Hết cửa sổ H (UTC)": v["window_end_utc"], "Trạng thái": v["fork_status"]}
                for p, v in ev["windows"].items()
            ])
            st.dataframe(win, hide_index=True, use_container_width=True)
            st.warning("Hai hồ sơ giá có cửa sổ RQ2 khác nhau. Chênh lệch giữa hồ sơ phản ánh cả cách xử lý giá "
                       "và thời điểm can thiệp. Pool và tác nhân là mô phỏng, giá ngoài đến từ Bitstamp.")

    ci = pd.DataFrame(ev["ci"])
    with st.container(border=True, key="evaluation_card"):
        st.subheader("Chênh lệch ghép cặp và CI 95%")
        c1, c2, c3 = st.columns([1, 1.15, 1.75])
        comp = c1.selectbox("Câu hỏi", sorted(ci["comparison"].unique()), key="ev_comp")
        sub = ci[ci["comparison"] == comp]
        pair = c2.selectbox(
            "So sánh", sorted({f"{t} − {c}" for t, c in zip(sub["treatment"], sub["control"])}), key="ev_pair"
        )
        t, c = pair.split(" − ")
        sub = sub[(sub["treatment"] == t) & (sub["control"] == c)]
        metric = c3.selectbox(
            "Chỉ số", sorted(sub["metric"].unique()), key="ev_metric",
            format_func=lambda key: METRIC_LABELS.get(key, key),
        )
        groups = sorted(sub["group"].unique())
        default = groups if source == "historical" else (["main"] if "main" in groups else groups[:1])
        chosen = st.multiselect(
            "Nhóm biến thể", groups, default=default, key=f"ev_groups_{source}",
            format_func=lambda key: {"main": "Kịch bản chính", "quality": "Độ nhạy dữ liệu"}.get(key, key),
        )
        view = sub[(sub["metric"] == metric) & (sub["group"].isin(chosen))].copy()
        if source == "historical":
            view["label"] = view["level"].map(lambda p: data.PRICE_PROFILES.get(p, p))
        else:
            view["label"] = view["scenario_id"] + " · " + view["level"]
        if view.empty:
            st.info("Chọn nhóm biến thể để xem kết quả.")
        else:
            fig = go.Figure()
            fig.add_scatter(
                x=view["mean"], y=view["label"], mode="markers", marker=dict(color=ACCENT, size=9),
                error_x=dict(type="data", symmetric=False, array=view["ci95_high"] - view["mean"],
                             arrayminus=view["mean"] - view["ci95_low"], color=ACCENT, thickness=1.5),
                name="Trung bình [CI 95%]", showlegend=False,
            )
            fig.add_vline(x=0, line_dash="dash", line_color=MUTED)
            sign = view["difference_sign"].iloc[0]
            direction = f"{c} − {t}" if sign == "control_minus_treatment" else f"{t} − {c}"
            fig.update_layout(yaxis_autorange="reversed")
            if source == "historical":
                fig.update_yaxes(tickmode="array", tickvals=view["label"], ticktext=view["level"])
            fig.update_xaxes(title_text=f"{METRIC_LABELS.get(metric, metric)} · {direction} (đơn vị gốc)")
            chart(fig, "evaluation_ci", max(218, 112 + 31 * len(view)), left=16, legend=False, hovermode="closest")
        st.dataframe(
            view[["label", "n_pairs", "mean", "median", "ci95_low", "ci95_high",
                  "ci_excludes_zero", "difference_sign", "uncertainty_scope"]],
            hide_index=True, use_container_width=True, column_config={
                "label": "Kịch bản / Hồ sơ giá", "n_pairs": "Số cặp", "mean": "Trung bình", "median": "Trung vị",
                "ci95_low": "CI 95% dưới", "ci95_high": "CI 95% trên", "ci_excludes_zero": "CI loại 0",
                "difference_sign": "Chiều chênh lệch", "uncertainty_scope": "Phạm vi bất định",
            },
        )
        download(view, f"ci_{source}_{comp}_{t}_{c}_{metric}.csv")
        st.caption("Đơn vị gốc · G 0,01 tương ứng 1 điểm %. Chi phí retail 0,0001 tương ứng 1 bp. "
                   "USDT tính theo token. CI đo bất định từ tác nhân trên từng đường giá.")
    if ev["figure"] is not None:
        with st.expander("Biểu đồ toàn kỳ lịch sử · hồ sơ raw"):
            st.image(str(ev["figure"]), caption="Seed 0 · q, A, USDT và G. Vùng xanh là cửa sổ RQ2.",
                     use_container_width=True)


def main():
    st.set_page_config(page_title="Curve Dynamic A", page_icon="📈", layout="wide")
    st.html(Path(__file__).with_name("dashboard.css"))
    runs = data.available_runs()
    if not runs:
        st.error("Không tìm thấy kết quả trong evidence/. Chạy `npm run pilot` hoặc `npm run two-wave` trước.")
        st.stop()
    by_id = {r["run_id"]: r for r in runs}
    pilot_run = next((r for r in runs if r["kind"] == "pilot"), None)
    with st.sidebar:
        st.html(
            '<div class="curve-brand"><span class="curve-brand-mark" aria-hidden="true">A</span>'
            '<div><strong class="curve-brand-name">Curve Dynamic A</strong>'
            '<span class="curve-brand-caption">StableSwap · USDC / USDT</span></div></div>'
        )
        run_id = st.selectbox("Lượt chạy cho Run và RQ2", list(by_id), format_func=lambda key: run_label(by_id[key]), key="run")
        run = by_id[run_id]
        badge(run, sidebar=True)
        st.caption("Dashboard đọc kết quả đã lưu. Chạy lại kịch bản bằng lệnh trong README để cập nhật kết quả.")

    st.html(
        '<header class="curve-hero"><h1>Curve Dynamic A</h1>'
        '<p>Chính sách khôi phục A trên pool StableSwap USDC / USDT.</p></header>'
    )
    # The overview and RQ2 use the same saved trajectories and selected pilot seed.
    seed = st.session_state.get("rq2_seed") if run["kind"] == "pilot" else None
    branches = data.branch_trajectories(run, seed if seed in run["seeds"] else None)
    sources = data.available_evaluations()
    tabs = st.tabs([
        "Run và cấu hình", "Blockchain", "RQ1 · Cơ chế", "RQ2 · Hai nhánh", "RQ3 · Xác nhận", "Kiểm chứng", "Evaluation",
    ])
    with tabs[0]:
        run_overview(run, branches)
    with tabs[1]:
        blockchain()
    with tabs[2]:
        mechanism_comparison(pilot_run)
    with tabs[3]:
        branch_comparison(run, branches)
    with tabs[4]:
        confirmation_comparison(pilot_run, sources)
    with tabs[5]:
        verification()
    with tabs[6]:
        evaluation(sources)


if __name__ == "__main__":
    main()

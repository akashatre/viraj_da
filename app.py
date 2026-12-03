"""
Viraj Enterprises — Offline Monthly Business Intelligence & MoM Comparison Dashboard
100% DISCONNECTED FROM FIREBASE:
- Reads ONLY from local offline snapshot files (snapshots/latest_snapshot.json or uploaded JSON).
- Zero live Firebase connection, zero network calls, impossible to edit or delete client data.
"""

import json
import os
from datetime import date
from typing import Any, Dict, Optional
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
import pandas as pd

from analytics_engine import (
    build_analytics,
    build_month_comparison,
    format_month_label,
    get_month_bounds,
)
from report_exporter import (
    fmt_inr,
    generate_excel_report,
    generate_html_report,
    generate_whatsapp_summary,
)

SNAPSHOT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "snapshots")
DEFAULT_SNAPSHOT_PATH = os.path.join(SNAPSHOT_DIR, "latest_snapshot.json")

st.set_page_config(
    page_title="Viraj Enterprises — Executive Monthly Analytics",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Custom Executive Styling
st.markdown(
    """
    <style>
      .block-container { padding-top: 1.4rem; padding-bottom: 2rem; }
      .offline-badge {
        display: inline-flex; align-items: center; gap: 6px;
        background: #ecfdf5; color: #065f46; border: 1px solid #a7f3d0;
        padding: 4px 12px; border-radius: 999px; font-size: 12px; font-weight: 700;
      }
      .kpi-card {
        background: #ffffff; border: 1px solid #e2e8f0; border-radius: 14px;
        padding: 15px 17px; box-shadow: 0 2px 10px rgba(15,23,42,0.04);
      }
      .kpi-card.green { background: linear-gradient(135deg, #ecfdf5 0%, #ffffff 100%); border-color: #a7f3d0; }
      .kpi-card.amber { background: linear-gradient(135deg, #fffbeb 0%, #ffffff 100%); border-color: #fde68a; }
      .kpi-card.rose  { background: linear-gradient(135deg, #fff1f2 0%, #ffffff 100%); border-color: #fecdd3; }
      .kpi-card.blue  { background: linear-gradient(135deg, #eff6ff 0%, #ffffff 100%); border-color: #bfdbfe; }
      .kpi-title { font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; color: #64748b; }
      .kpi-value { font-size: 23px; font-weight: 800; color: #0f172a; margin-top: 4px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
      .kpi-sub   { font-size: 12px; color: #475569; margin-top: 4px; }
      .delta-up   { display: inline-block; background: #dcfce7; color: #166534; font-weight: 700; font-size: 11px; padding: 2px 7px; border-radius: 999px; margin-left: 6px; }
      .delta-down { display: inline-block; background: #fee2e2; color: #991b1b; font-weight: 700; font-size: 11px; padding: 2px 7px; border-radius: 999px; margin-left: 6px; }
    </style>
    """,
    unsafe_allow_html=True,
)


def render_kpi_card(title: str, value: str, subtitle: str, tone: str = "", delta_pct: Optional[float] = None):
    delta_html = ""
    if delta_pct is not None:
        cls = "delta-up" if delta_pct >= 0 else "delta-down"
        arrow = "▲ +" if delta_pct >= 0 else "▼ "
        delta_html = f'<span class="{cls}">{arrow}{delta_pct}%</span>'
    st.markdown(
        f"""
        <div class="kpi-card {tone}">
          <div class="kpi-title">{title}</div>
          <div class="kpi-value">{value}{delta_html}</div>
          <div class="kpi-sub">{subtitle}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


@st.cache_data(show_spinner=False)
def load_snapshot_from_disk(filepath: str, mtime: float) -> Dict[str, Any]:
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


# ---------------- SIDEBAR: DATA SOURCE & MONTH FILTERS ----------------
with st.sidebar:
    st.markdown("## 📊 Monthly Analytics")
    st.caption("Business Intelligence & Monthly Performance Reports")
    st.divider()

    uploaded_file = st.file_uploader(
        "📂 Upload Snapshot JSON (Optional)",
        type=["json"],
        help="Upload any exported snapshot JSON file, or leave blank to use the saved local snapshot.",
    )

    raw_data: Optional[Dict[str, Any]] = None
    snapshot_label = "No snapshot loaded"

    if uploaded_file is not None:
        raw_data = json.load(uploaded_file)
        snapshot_label = f"Uploaded: {uploaded_file.name}"
    elif os.path.exists(DEFAULT_SNAPSHOT_PATH):
        mtime = os.path.getmtime(DEFAULT_SNAPSHOT_PATH)
        raw_data = load_snapshot_from_disk(DEFAULT_SNAPSHOT_PATH, mtime)
        meta = raw_data.get("_meta", {})
        snapshot_label = f"Updated: {meta.get('captured_at_ist', 'Latest Report Data')}"
    else:
        st.error("No report data file found. Please upload a JSON file above.")
        st.stop()

    st.info(f"📁 **Source:** {snapshot_label}")

    # Compute full metadata to discover available months, categories, villages
    base_all = build_analytics(raw_data)
    settings_docs = raw_data.get("settings", [])
    company_name = (
        settings_docs[0].get("companyName")
        if settings_docs and settings_docs[0].get("companyName")
        else "VIRAJ ENTERPRISES"
    )

    available_months = (
        sorted(base_all["monthly_df"]["Month"].tolist(), reverse=True)
        if not base_all["monthly_df"].empty
        else []
    )

    # Smart default: if latest month is current in-progress month with few bills, default to previous completed month
    default_primary_idx = 0
    if len(available_months) >= 2:
        current_ym = date.today().strftime("%Y-%m")
        if available_months[0] == current_ym and date.today().day <= 10:
            default_primary_idx = 1  # e.g., November 2026 (full completed month)

    st.subheader("📅 Month-Wise Selection")
    view_mode = st.radio(
        "Analysis Mode",
        ["Month-Wise + Comparison", "All-Time Overview"],
        index=0,
    )

    selected_month: Optional[str] = None
    compare_month: Optional[str] = None

    if view_mode == "Month-Wise + Comparison" and available_months:
        selected_month = st.selectbox(
            "Primary Month (Focus)",
            available_months,
            index=default_primary_idx,
            format_func=lambda ym: f"{format_month_label(ym)} ({ym})",
        )
        # Default compare month to the month immediately before selected_month
        sel_pos = available_months.index(selected_month)
        compare_options = [m for m in available_months if m != selected_month]
        if compare_options:
            # Next item in reverse-sorted list is the previous chronological month
            default_cmp_ym = available_months[sel_pos + 1] if (sel_pos + 1) < len(available_months) else compare_options[0]
            default_cmp_idx = compare_options.index(default_cmp_ym)
            compare_month = st.selectbox(
                "Compare Against Month",
                compare_options,
                index=default_cmp_idx,
                format_func=lambda ym: f"{format_month_label(ym)} ({ym})",
            )
        start_d, end_d = get_month_bounds(selected_month)
        period_label = format_month_label(selected_month)
    else:
        start_d, end_d = None, None
        period_label = f"All Time ({base_all['min_date'].strftime('%d %b %Y')} – {base_all['max_date'].strftime('%d %b %Y')})"

    st.divider()
    bill_type = st.radio(
        "🧾 Invoice Type",
        ["ALL", "GST", "NON_GST"],
        format_func=lambda x: {"ALL": "All Bills", "GST": "GST Only", "NON_GST": "Non-GST Only"}[x],
        horizontal=True,
    )
    selected_cat = st.selectbox("📦 Product Category", ["ALL"] + base_all["all_categories"])
    selected_village = st.selectbox("🗺️ Village / Route", ["ALL"] + base_all["all_villages"])

    st.divider()
    st.caption(
        f"Data Summary: {len(raw_data.get('items', []))} SKUs • "
        f"{len(raw_data.get('invoices', []))} Bills • "
        f"{len(raw_data.get('customers', []))} Shops • "
        f"{len(raw_data.get('expenses', []))} Expenses"
    )

# Compute Primary Period Analytics
analytics = build_analytics(
    raw_data=raw_data,
    start_date=start_d,
    end_date=end_d,
    bill_type_filter=bill_type,
    category_filter=selected_cat,
    village_filter=selected_village,
)

# Compute Comparison Month Analytics (if in Month-Wise mode)
comparison = None
prev_analytics = None
if selected_month and compare_month:
    p_start, p_end = get_month_bounds(compare_month)
    prev_analytics = build_analytics(
        raw_data=raw_data,
        start_date=p_start,
        end_date=p_end,
        bill_type_filter=bill_type,
        category_filter=selected_cat,
        village_filter=selected_village,
    )
    comparison = build_month_comparison(
        curr_analytics=analytics,
        prev_analytics=prev_analytics,
        curr_label=format_month_label(selected_month),
        prev_label=format_month_label(compare_month),
    )

# Also compute filtered All-Months trend (ignoring date bounds, respecting bill_type/cat/village)
all_months_analytics = build_analytics(
    raw_data=raw_data,
    start_date=None,
    end_date=None,
    bill_type_filter=bill_type,
    category_filter=selected_cat,
    village_filter=selected_village,
)

k = analytics["kpis"]
deltas = comparison["deltas"] if comparison else {}
products_df = analytics["products_df"]
dead_stock_df = analytics["dead_stock_df"]
low_stock_df = analytics["low_stock_df"]
category_df = analytics["category_df"]
daily_df = analytics["daily_df"]
monthly_all_df = all_months_analytics["monthly_df"]
weekday_df = analytics["weekday_df"]
village_df = analytics["village_df"]
customer_df = analytics["customer_df"]
khata_df = analytics["khata_df"]
inactive_df = analytics["inactive_df"]
salesman_df = analytics["salesman_df"]
expense_cat_df = analytics["expense_cat_df"]

# ---------------- HEADER ----------------
st.title(f"📊 {company_name} — Monthly Analytics")
cmp_subtitle = f" • Compared vs **{comparison['prev_label']}**" if comparison else ""
st.caption(f"Focused Period: **{period_label}**{cmp_subtitle}")

# ---------------- TABS ----------------
tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
    "💰 Month Overview & MoM",
    "🔄 Month-vs-Month Deep Dive",
    "📦 Products & Dead Stock",
    "📈 All-Months & Daily Trends",
    "🗺️ Villages, Shops & Expenses",
    "📤 Share Client Report",
])

# ==============================================================================
# TAB 1: MONTH OVERVIEW & KPI DELTAS
# ==============================================================================
with tab1:
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        render_kpi_card(
            f"Money Put In ({period_label})",
            fmt_inr(k["total_money_put_in_period"]),
            f"COGS: {fmt_inr(k['total_cogs'])} + Exp: {fmt_inr(k['total_expenses'])}",
            "blue",
            deltas.get("total_money_put_in_period", {}).get("pct"),
        )
    with c2:
        render_kpi_card(
            f"Sales Revenue ({period_label})",
            fmt_inr(k["total_revenue"]),
            f"Taxable: {fmt_inr(k['total_taxable'])} • {k['invoice_count']} Bills",
            "",
            deltas.get("total_revenue", {}).get("pct"),
        )
    with c3:
        render_kpi_card(
            f"Net Profit ({period_label})",
            fmt_inr(k["net_profit"]),
            f"Gross: {fmt_inr(k['gross_profit'])} ({k['gross_margin_pct']}%) • ROI: {k['roi_pct']}%",
            "green" if k["net_profit"] >= 0 else "rose",
            deltas.get("net_profit", {}).get("pct"),
        )
    with c4:
        render_kpi_card(
            "Warehouse Stock Value",
            fmt_inr(k["total_inventory_investment"]),
            f"Dead Stock: {fmt_inr(k['dead_stock_value'])} ({k['dead_stock_count']} SKUs)",
            "amber",
        )

    st.write("")
    c5, c6, c7, c8 = st.columns(4)
    with c5:
        render_kpi_card(
            "Cash / UPI Collected",
            fmt_inr(k["total_paid"]),
            f"Collection Rate: {k['collection_rate_pct']}% of period sales",
            "green",
            deltas.get("total_paid", {}).get("pct"),
        )
    with c6:
        render_kpi_card(
            "Total Market Khata Due",
            fmt_inr(k["total_khata_outstanding"]),
            f"Period Unpaid Credit: {fmt_inr(k['total_due'])}",
            "rose",
        )
    with c7:
        render_kpi_card(
            "Average Bill Value",
            fmt_inr(k["avg_bill_value"]),
            f"GST: {k['gst_bills']} bills | Non-GST: {k['non_gst_bills']} bills",
            "",
            deltas.get("avg_bill_value", {}).get("pct"),
        )
    with c8:
        render_kpi_card(
            "Active Shops & Delivery",
            f"{k['active_customers_in_period']} / {k['total_customers']}",
            f"Delivered: {k['delivered_bills']} | Pending: {k['pending_delivery_bills']}",
            "",
        )

    st.divider()
    ch1, ch2 = st.columns([3, 2])
    with ch1:
        if comparison is not None:
            st.subheader(f"📊 {comparison['curr_label']} vs {comparison['prev_label']} — Financial Comparison")
            cmp_plot_df = pd.DataFrame({
                "Metric": ["Sales Revenue", "Goods Cost (COGS)", "Expenses", "Gross Profit", "Net Profit"],
                comparison["curr_label"]: [
                    k["total_revenue"],
                    k["total_cogs"],
                    k["total_expenses"],
                    k["gross_profit"],
                    k["net_profit"],
                ],
                comparison["prev_label"]: [
                    prev_analytics["kpis"]["total_revenue"],
                    prev_analytics["kpis"]["total_cogs"],
                    prev_analytics["kpis"]["total_expenses"],
                    prev_analytics["kpis"]["gross_profit"],
                    prev_analytics["kpis"]["net_profit"],
                ],
            })
            fig_cmp = px.bar(
                cmp_plot_df,
                x="Metric",
                y=[comparison["curr_label"], comparison["prev_label"]],
                barmode="group",
                text_auto=".2s",
                color_discrete_sequence=["#2563eb", "#94a3b8"],
            )
            fig_cmp.update_layout(height=360, margin=dict(l=10, r=10, t=20, b=10), xaxis_title="", yaxis_title="₹")
            st.plotly_chart(fig_cmp, use_container_width=True)
        else:
            st.subheader("💵 Money Flow Breakdown (Invested vs Revenue vs Profit)")
            flow_df = pd.DataFrame({
                "Component": ["COGS", "Expenses", "Gross Profit", "Net Profit", "Revenue", "Stock Value"],
                "Amount (₹)": [
                    k["total_cogs"],
                    k["total_expenses"],
                    k["gross_profit"],
                    k["net_profit"],
                    k["total_revenue"],
                    k["total_inventory_investment"],
                ],
            })
            fig_flow = px.bar(flow_df, x="Component", y="Amount (₹)", text_auto=".2s")
            fig_flow.update_layout(height=360, margin=dict(l=10, r=10, t=20, b=10), xaxis_title="", yaxis_title="₹")
            st.plotly_chart(fig_flow, use_container_width=True)

    with ch2:
        st.subheader("🏷️ Profit Share by Category")
        if not category_df.empty and category_df["Gross Profit (₹)"].sum() > 0:
            fig_cat = px.pie(
                category_df[category_df["Gross Profit (₹)"] > 0],
                names="Category",
                values="Gross Profit (₹)",
                hole=0.45,
            )
            fig_cat.update_layout(height=360, margin=dict(l=10, r=10, t=20, b=10))
            st.plotly_chart(fig_cat, use_container_width=True)
        else:
            st.info("No positive category profit data for this period.")

    # Quick Insights
    st.subheader("💡 Key Takeaways for This Month")
    ins1, ins2, ins3 = st.columns(3)
    with ins1:
        if comparison and deltas.get("total_revenue", {}).get("pct") is not None:
            pct = deltas["total_revenue"]["pct"]
            diff = fmt_inr(abs(deltas["total_revenue"]["diff"]))
            if pct >= 0:
                st.success(f"**📈 Sales Grew +{pct}%** (+{diff}) compared to {comparison['prev_label']}.")
            else:
                st.error(f"**📉 Sales Dropped {pct}%** (-{diff}) compared to {comparison['prev_label']}.")
        else:
            top_p = products_df.iloc[0]["Product Name"] if not products_df.empty and products_df.iloc[0]["Qty Sold"] > 0 else "N/A"
            st.success(f"**🏆 #1 Seller:** {top_p}")
    with ins2:
        st.warning(f"**📦 Dead Stock in {period_label}:** **{k['dead_stock_count']} items** had 0 sales ({fmt_inr(k['dead_stock_value'])} locked).")
    with ins3:
        st.info(f"**💎 Profit Margin:** Gross **{k['gross_margin_pct']}%** • Net ROI **{k['roi_pct']}%** on money invested.")

# ==============================================================================
# TAB 2: MONTH-VS-MONTH DEEP DIVE
# ==============================================================================
with tab2:
    if comparison is None:
        st.info("Switch to **Month-Wise + Comparison** mode in the left sidebar to compare any two months side by side.")
    else:
        c_lbl = comparison["curr_label"]
        p_lbl = comparison["prev_label"]
        st.subheader(f"🔄 Side-by-Side Scorecard: {c_lbl} vs {p_lbl}")
        st.dataframe(
            comparison["summary_df"].drop(columns=["_is_money"], errors="ignore"),
            use_container_width=True,
            hide_index=True,
        )

        st.divider()
        prod_cmp = comparison["prod_cmp_df"]
        if not prod_cmp.empty:
            m1, m2 = st.columns(2)
            with m1:
                st.subheader(f"🚀 Top Growing Products ({c_lbl} vs {p_lbl})")
                gainers = prod_cmp[prod_cmp["Sales Change (₹)"] > 0].head(10)
                if not gainers.empty:
                    fig_g = px.bar(
                        gainers.sort_values("Sales Change (₹)"),
                        x="Sales Change (₹)",
                        y="Product Name",
                        orientation="h",
                        color="Sales Growth (%)",
                        color_continuous_scale="emrld",
                        text_auto=".2s",
                    )
                    fig_g.update_layout(height=360, margin=dict(l=10, r=10, t=10, b=10), yaxis_title="")
                    st.plotly_chart(fig_g, use_container_width=True)
                else:
                    st.info("No products grew vs comparison month.")
            with m2:
                st.subheader(f"📉 Biggest Dropping Products ({c_lbl} vs {p_lbl})")
                losers = prod_cmp[prod_cmp["Sales Change (₹)"] < 0].sort_values("Sales Change (₹)").head(10)
                if not losers.empty:
                    fig_l = px.bar(
                        losers.sort_values("Sales Change (₹)", ascending=False),
                        x="Sales Change (₹)",
                        y="Product Name",
                        orientation="h",
                        color="Sales Growth (%)",
                        color_continuous_scale="reds_r",
                        text_auto=".2s",
                    )
                    fig_l.update_layout(height=360, margin=dict(l=10, r=10, t=10, b=10), yaxis_title="")
                    st.plotly_chart(fig_l, use_container_width=True)
                else:
                    st.success("No products dropped vs comparison month!")

            st.subheader("📋 Full Product-Wise Month Comparison Table")
            st.dataframe(prod_cmp, use_container_width=True, hide_index=True)

        st.divider()
        vil_cmp = comparison["vil_cmp_df"]
        if not vil_cmp.empty:
            st.subheader(f"🗺️ Village / Route Month Comparison ({c_lbl} vs {p_lbl})")
            st.dataframe(vil_cmp, use_container_width=True, hide_index=True)

# ==============================================================================
# TAB 3: PRODUCTS & DEAD STOCK
# ==============================================================================
with tab3:
    if products_df.empty:
        st.info("No product data available.")
    else:
        sold_df = products_df[products_df["Qty Sold"] > 0]
        p_col1, p_col2 = st.columns(2)
        with p_col1:
            st.subheader(f"🏆 Top 10 Products by Sales ({period_label})")
            if not sold_df.empty:
                fig_top_rev = px.bar(
                    sold_df.head(10).sort_values("Revenue (₹)"),
                    x="Revenue (₹)",
                    y="Product Name",
                    orientation="h",
                    color="Margin (%)",
                    color_continuous_scale="tealgrn",
                    text_auto=".2s",
                )
                fig_top_rev.update_layout(height=380, margin=dict(l=10, r=10, t=10, b=10), yaxis_title="")
                st.plotly_chart(fig_top_rev, use_container_width=True)
        with p_col2:
            st.subheader(f"💎 Top 10 Products by Profit Earned ({period_label})")
            if not sold_df.empty:
                top_prof = sold_df.sort_values("Gross Profit (₹)", ascending=False).head(10)
                fig_top_prof = px.bar(
                    top_prof.sort_values("Gross Profit (₹)"),
                    x="Gross Profit (₹)",
                    y="Product Name",
                    orientation="h",
                    color="Qty Sold",
                    color_continuous_scale="ylorbr",
                    text_auto=".2s",
                )
                fig_top_prof.update_layout(height=380, margin=dict(l=10, r=10, t=10, b=10), yaxis_title="")
                st.plotly_chart(fig_top_prof, use_container_width=True)

        st.divider()
        d_col1, d_col2 = st.columns(2)
        with d_col1:
            st.subheader(f"⚠️ Dead Stock in {period_label} ({fmt_inr(k['dead_stock_value'])} Locked)")
            if dead_stock_df.empty:
                st.success("Great! Every in-stock product had sales in this period.")
            else:
                st.dataframe(
                    dead_stock_df[["Product Name", "Category", "Current Stock", "Unit", "Stock Value Locked (₹)"]],
                    use_container_width=True,
                    hide_index=True,
                )
        with d_col2:
            st.subheader(f"🔔 Low Stock / Reorder Alerts ({len(low_stock_df)} SKUs)")
            if low_stock_df.empty:
                st.success("All products are above minimum stock levels.")
            else:
                st.dataframe(
                    low_stock_df[["Product Name", "Current Stock", "Min Stock", "Qty Sold", "Gross Profit (₹)"]],
                    use_container_width=True,
                    hide_index=True,
                )

        st.divider()
        st.subheader(f"📋 Complete Product Register ({period_label})")
        prod_search = st.text_input("🔍 Search product by name, SKU, category, or status...", placeholder="e.g. Chikki, Chips, Star Seller, Dead Stock")
        display_prods = products_df
        if prod_search.strip():
            q = prod_search.strip().lower()
            display_prods = products_df[
                products_df["Product Name"].str.lower().str.contains(q, na=False)
                | products_df["Item ID"].str.lower().str.contains(q, na=False)
                | products_df["Category"].str.lower().str.contains(q, na=False)
                | products_df["Status"].str.lower().str.contains(q, na=False)
            ]
        st.dataframe(display_prods, use_container_width=True, hide_index=True)

# ==============================================================================
# TAB 4: ALL-MONTHS & DAILY TRENDS
# ==============================================================================
with tab4:
    st.subheader("🗓️ All Months Performance Trajectory (Month-by-Month Growth)")
    if not monthly_all_df.empty:
        m_disp = monthly_all_df.copy()
        m_disp["Month Label"] = m_disp["Month"].apply(format_month_label)
        m_disp["MoM Sales Growth (%)"] = (m_disp["Revenue (₹)"].pct_change() * 100).round(1).fillna(0.0)
        fig_mon_all = px.bar(
            m_disp,
            x="Month Label",
            y=["Revenue (₹)", "COGS (₹)", "Gross Profit (₹)", "Net Profit (₹)"],
            barmode="group",
            text_auto=".2s",
            color_discrete_sequence=["#3b82f6", "#ef4444", "#10b981", "#059669"],
        )
        fig_mon_all.update_layout(height=360, margin=dict(l=10, r=10, t=20, b=10), xaxis_title="", yaxis_title="₹")
        st.plotly_chart(fig_mon_all, use_container_width=True)
        st.dataframe(
            m_disp[["Month Label", "Invoices", "Revenue (₹)", "MoM Sales Growth (%)", "COGS (₹)", "Gross Profit (₹)", "Expenses (₹)", "Net Profit (₹)", "Margin (%)"]],
            use_container_width=True,
            hide_index=True,
        )

    st.divider()
    if not daily_df.empty:
        st.subheader(f"📈 Daily Sales vs Cost vs Profit ({period_label})")
        fig_daily = go.Figure()
        fig_daily.add_trace(go.Scatter(x=daily_df["Date"], y=daily_df["Revenue (₹)"], mode="lines+markers", name="Sales Revenue", line=dict(color="#3b82f6", width=2.5)))
        fig_daily.add_trace(go.Scatter(x=daily_df["Date"], y=daily_df["COGS (₹)"], mode="lines", name="Goods Cost (COGS)", line=dict(color="#ef4444", width=2, dash="dot")))
        fig_daily.add_trace(go.Scatter(x=daily_df["Date"], y=daily_df["Gross Profit (₹)"], mode="lines+markers", name="Gross Profit", line=dict(color="#10b981", width=2.5)))
        fig_daily.update_layout(height=340, hovermode="x unified", margin=dict(l=10, r=10, t=20, b=10), yaxis_title="₹")
        st.plotly_chart(fig_daily, use_container_width=True)

        if not weekday_df.empty:
            st.subheader(f"📆 Best Performing Days of the Week ({period_label})")
            fig_wk = px.bar(
                weekday_df,
                x="Weekday",
                y="Revenue (₹)",
                color="Gross Profit (₹)",
                color_continuous_scale="emrld",
                text_auto=".2s",
            )
            fig_wk.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10), yaxis_title="₹")
            st.plotly_chart(fig_wk, use_container_width=True)

# ==============================================================================
# TAB 5: VILLAGES, SHOPS & EXPENSES
# ==============================================================================
with tab5:
    v_col1, v_col2 = st.columns([3, 2])
    with v_col1:
        st.subheader(f"🗺️ Village / Route Sales & Profit ({period_label})")
        if not village_df.empty:
            fig_v = px.bar(
                village_df.head(12),
                x="Village / Route",
                y=["Revenue (₹)", "Gross Profit (₹)", "Pending Due (₹)"],
                barmode="group",
                color_discrete_sequence=["#3b82f6", "#10b981", "#f43f5e"],
            )
            fig_v.update_layout(height=340, margin=dict(l=10, r=10, t=10, b=10), yaxis_title="₹")
            st.plotly_chart(fig_v, use_container_width=True)
        else:
            st.info("No village data for this period.")
    with v_col2:
        st.subheader(f"💸 Operating Expenses ({fmt_inr(k['total_expenses'])})")
        if not expense_cat_df.empty:
            fig_exp = px.pie(expense_cat_df, names="Category", values="Amount (₹)", hole=0.4)
            fig_exp.update_layout(height=340, margin=dict(l=10, r=10, t=10, b=10))
            st.plotly_chart(fig_exp, use_container_width=True)
        else:
            st.info("No expenses recorded in this period.")

    st.divider()
    c_col1, c_col2 = st.columns(2)
    with c_col1:
        st.subheader(f"🏪 Top Customers ({period_label})")
        if not customer_df.empty:
            st.dataframe(customer_df, use_container_width=True, hide_index=True)
        else:
            st.info("No customer sales in this period.")
    with c_col2:
        st.subheader(f"😴 Inactive Shops in {period_label} ({len(inactive_df)} Shops)")
        if not inactive_df.empty:
            st.dataframe(inactive_df, use_container_width=True, hide_index=True)
        else:
            st.success("Every registered shop placed an order!")

# ==============================================================================
# TAB 6: SHARE CLIENT REPORT (1-CLICK EXPORTS WITH MoM)
# ==============================================================================
with tab6:
    st.subheader(f"📤 Share Monthly Executive Report — {period_label}")
    if comparison:
        st.success(f"Includes automatic Month-over-Month comparison: **{comparison['curr_label']} vs {comparison['prev_label']}**")

    exp_col1, exp_col2 = st.columns(2)
    with exp_col1:
        st.markdown("### 1️⃣ Multi-Sheet Excel Report (`.xlsx`)")
        st.caption("Includes Executive Summary, Month vs Month Scorecard, Product MoM Growth, Village MoM Growth, Dead Stock, Low Stock & Top Shops.")
        excel_bytes = generate_excel_report(analytics, period_label, comparison=comparison)
        safe_slug = (selected_month or date.today().isoformat()).replace(" ", "_")
        st.download_button(
            label="📥 Download Full Excel Report (.xlsx)",
            data=excel_bytes,
            file_name=f"Viraj_Monthly_Report_{safe_slug}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
            use_container_width=True,
        )

    with exp_col2:
        st.markdown("### 2️⃣ Printable Executive Report (`.html` → Save as PDF)")
        st.caption("Open in Chrome/Edge and press **Ctrl + P → Save as PDF** for a clean management presentation report with Month-vs-Month comparison.")
        html_report = generate_html_report(analytics, period_label, company_name, comparison=comparison)
        st.download_button(
            label="📄 Download Printable Executive Report (.html)",
            data=html_report.encode("utf-8"),
            file_name=f"Viraj_Executive_Report_{safe_slug}.html",
            mime="text/html",
            use_container_width=True,
        )

    st.divider()
    st.markdown("### 3️⃣ WhatsApp Ready Monthly Summary (Copy & Send)")
    wa_text = generate_whatsapp_summary(analytics, period_label, company_name, comparison=comparison)
    st.code(wa_text, language=None)
    st.caption("Click the copy icon in the top-right corner of the box above and paste directly into WhatsApp!")

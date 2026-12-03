"""
Shareable Client Report Exporter for Viraj Enterprises.
Generates:
1. Multi-sheet formatted Excel workbook (.xlsx)
2. Print-ready Executive HTML/PDF Report (.html)
3. Copy-paste WhatsApp Executive Summary text
"""

import io
from datetime import datetime, timezone, timedelta
from typing import Any, Dict
import pandas as pd
from openpyxl.styles import Font, PatternFill, Alignment

IST = timezone(timedelta(hours=5, minutes=30))


def fmt_inr(val: float) -> str:
    """Format number in Indian currency style (e.g. ₹1,25,430)."""
    try:
        num = float(val)
    except (ValueError, TypeError):
        return "₹0"
    neg = num < 0
    num = abs(num)
    whole = int(round(num))
    s = str(whole)
    if len(s) > 3:
        last3 = s[-3:]
        rest = s[:-3]
        parts = []
        while len(rest) > 2:
            parts.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.insert(0, rest)
        formatted = ",".join(parts) + "," + last3
    else:
        formatted = s
    return f"{'-' if neg else ''}₹{formatted}"


def generate_excel_report(analytics: Dict[str, Any], period_label: str, comparison: Dict[str, Any] = None) -> bytes:
    """Generate a formatted multi-sheet Excel executive report."""
    k = analytics["kpis"]
    output = io.BytesIO()

    summary_rows = [
        {"Metric": "Report Period", "Value": period_label},
        {"Metric": "Generated On (IST)", "Value": datetime.now(IST).strftime("%d %b %Y, %I:%M %p")},
        {"Metric": "Total Bills Generated", "Value": f"{k['invoice_count']} (GST: {k['gst_bills']} | Non-GST: {k['non_gst_bills']})"},
        {"Metric": "Total Sales Revenue (Incl. GST)", "Value": k["total_revenue"]},
        {"Metric": "Net Taxable Sales (Excl. GST)", "Value": k["total_taxable"]},
        {"Metric": "Total GST Collected", "Value": k["total_gst"]},
        {"Metric": "Total Discounts Given", "Value": k["total_discount"]},
        {"Metric": "Money Put In - Cost of Goods Sold (COGS)", "Value": k["total_cogs"]},
        {"Metric": "Money Put In - Operating Expenses", "Value": k["total_expenses"]},
        {"Metric": "Total Money Put In (Period COGS + Expenses)", "Value": k["total_money_put_in_period"]},
        {"Metric": "Gross Profit (Taxable - COGS)", "Value": k["gross_profit"]},
        {"Metric": "Gross Margin (%)", "Value": f"{k['gross_margin_pct']}%"},
        {"Metric": "Net Profit (Gross Profit - Expenses)", "Value": k["net_profit"]},
        {"Metric": "Net Margin (%)", "Value": f"{k['net_margin_pct']}%"},
        {"Metric": "Return on Investment (ROI %)", "Value": f"{k['roi_pct']}%"},
        {"Metric": "Cash / UPI Collected (Period)", "Value": k["total_paid"]},
        {"Metric": "Credit / Pending Due (Period)", "Value": k["total_due"]},
        {"Metric": "Collection Rate (%)", "Value": f"{k['collection_rate_pct']}%"},
        {"Metric": "Total Warehouse Stock Value (Capital Locked)", "Value": k["total_inventory_investment"]},
        {"Metric": "Dead Stock Value (0 Sales Items)", "Value": k["dead_stock_value"]},
        {"Metric": "Total Market Khata Outstanding (All Customers)", "Value": k["total_khata_outstanding"]},
    ]
    summary_df = pd.DataFrame(summary_rows)

    sheets = [
        ("Executive Summary", summary_df),
    ]
    if comparison is not None:
        cmp_sum = comparison["summary_df"].drop(columns=["_is_money"], errors="ignore")
        sheets.append(("Month vs Month", cmp_sum))
        if not comparison["prod_cmp_df"].empty:
            sheets.append(("Product MoM Growth", comparison["prod_cmp_df"]))
        if not comparison["vil_cmp_df"].empty:
            sheets.append(("Village MoM Growth", comparison["vil_cmp_df"]))

    sheets.extend([
        ("Product Performance", analytics["products_df"]),
        ("Dead Stock Alert", analytics["dead_stock_df"]),
        ("Low Stock Reorder", analytics["low_stock_df"]),
        ("Category Breakdown", analytics["category_df"]),
        ("Daily Trend", analytics["daily_df"]),
        ("Village & Route", analytics["village_df"]),
        ("Top Customers", analytics["customer_df"]),
        ("Pending Khata Dues", analytics["khata_df"]),
    ])

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=10)

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        for sheet_name, df in sheets:
            safe_df = df if df is not None and not df.empty else pd.DataFrame({"Notice": ["No records for selected filters"]})
            safe_df.to_excel(writer, sheet_name=sheet_name[:31], index=False)
            ws = writer.sheets[sheet_name[:31]]
            ws.freeze_panes = "A2"

            for cell in ws[1]:
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="center", vertical="center")

            for col in ws.columns:
                max_len = 0
                col_letter = col[0].column_letter
                for cell in col:
                    val_len = len(str(cell.value or ""))
                    if val_len > max_len:
                        max_len = val_len
                ws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 40)

    return output.getvalue()


def _fmt_delta(pct) -> str:
    if pct is None:
        return ""
    sign = "▲ +" if pct >= 0 else "▼ "
    return f" ({sign}{pct}%)"


def generate_whatsapp_summary(
    analytics: Dict[str, Any],
    period_label: str,
    company_name: str = "VIRAJ ENTERPRISES",
    comparison: Dict[str, Any] = None,
) -> str:
    """Generate a clean, copy-pasteable WhatsApp executive report."""
    k = analytics["kpis"]
    prods = analytics["products_df"]
    dead = analytics["dead_stock_df"]
    villages = analytics["village_df"]
    d = comparison["deltas"] if comparison else {}

    rev_tag = _fmt_delta(d["total_revenue"]["pct"]) if "total_revenue" in d else ""
    gp_tag = _fmt_delta(d["gross_profit"]["pct"]) if "gross_profit" in d else ""
    np_tag = _fmt_delta(d["net_profit"]["pct"]) if "net_profit" in d else ""

    lines = [
        f"📊 *{company_name} — MONTHLY ANALYTICS REPORT*",
        f"📅 *Period:* {period_label}",
    ]
    if comparison:
        lines.append(f"🔄 *Compared vs:* {comparison['prev_label']}")
    lines.extend([
        f"🕒 *Generated:* {datetime.now(IST).strftime('%d %b %Y, %I:%M %p')}",
        "",
        "💰 *MONEY PUT IN vs PROFIT EARNED*",
        f"• Total Sales (Revenue): *{fmt_inr(k['total_revenue'])}*{rev_tag} ({k['invoice_count']} bills)",
        f"• Money Put In (COGS): *{fmt_inr(k['total_cogs'])}*",
        f"• Operating Expenses: *{fmt_inr(k['total_expenses'])}*",
        f"• Gross Profit: *{fmt_inr(k['gross_profit'])}*{gp_tag} ({k['gross_margin_pct']}% margin)",
        f"• *Net Profit:* *{fmt_inr(k['net_profit'])}*{np_tag} (ROI: *{k['roi_pct']}%*)",
        "",
        "🏦 *CASH FLOW & CAPITAL LOCKED*",
        f"• Collected in Period: *{fmt_inr(k['total_paid'])}* ({k['collection_rate_pct']}%)",
        f"• Pending Credit (Period): *{fmt_inr(k['total_due'])}*",
        f"• Total Market Khata Due: *{fmt_inr(k['total_khata_outstanding'])}*",
        f"• Current Warehouse Stock Value: *{fmt_inr(k['total_inventory_investment'])}*",
    ])

    if prods is not None and not prods.empty:
        top5 = prods[prods["Qty Sold"] > 0].head(5)
        if not top5.empty:
            lines.append("")
            lines.append("🏆 *TOP 5 BEST-SELLING PRODUCTS*")
            for idx, r in enumerate(top5.itertuples(), start=1):
                lines.append(
                    f"{idx}. {r._2} — {int(r._5)} {r.Unit} | Sales: {fmt_inr(r._8)} | Profit: {fmt_inr(r._11)} ({r._12}%)"
                )

    if villages is not None and not villages.empty:
        top3_v = villages.head(3)
        lines.append("")
        lines.append("🗺️ *TOP 3 ROUTES / VILLAGES*")
        for idx, r in enumerate(top3_v.itertuples(), start=1):
            lines.append(f"{idx}. {r._1} — Sales: {fmt_inr(r._4)} | Profit: {fmt_inr(r._6)}")

    if dead is not None and not dead.empty:
        lines.append("")
        lines.append(f"⚠️ *DEAD STOCK ALERT:* {len(dead)} items with 0 sales locking *{fmt_inr(k['dead_stock_value'])}* in warehouse.")
        top3_d = dead.head(3)
        for r in top3_d.itertuples():
            lines.append(f"   • {r._2} ({int(r._13)} {r.Unit} — {fmt_inr(r._15)} locked)")

    lines.append("")
    lines.append("_Prepared via VyBill Business Analytics Service_")
    return "\n".join(lines)


def generate_html_report(
    analytics: Dict[str, Any],
    period_label: str,
    company_name: str = "VIRAJ ENTERPRISES",
    comparison: Dict[str, Any] = None,
) -> str:
    """Generate a clean, printable client-ready HTML Executive Report (can be saved as PDF)."""
    k = analytics["kpis"]
    prods = analytics["products_df"]
    dead = analytics["dead_stock_df"]
    villages = analytics["village_df"]
    khata = analytics["khata_df"]
    generated_at = datetime.now(IST).strftime("%d %b %Y, %I:%M %p IST")

    def _rows_html(df: pd.DataFrame, cols, limit: int = 10) -> str:
        if df is None or df.empty:
            return f"<tr><td colspan='{len(cols)}' style='text-align:center;color:#64748b;padding:14px;'>No data available for this period.</td></tr>"
        html = []
        for _, row in df.head(limit).iterrows():
            cells = []
            for c, is_money in cols:
                val = row.get(c, "")
                if is_money:
                    cells.append(f"<td style='text-align:right;font-family:monospace;font-weight:600;'>{fmt_inr(val)}</td>")
                elif isinstance(val, float):
                    cells.append(f"<td style='text-align:right;'>{val:,.1f}</td>")
                else:
                    cells.append(f"<td>{val}</td>")
            html.append("<tr>" + "".join(cells) + "</tr>")
        return "\n".join(html)

    top_prods_df = prods[prods["Qty Sold"] > 0].head(10) if prods is not None and not prods.empty else pd.DataFrame()

    # Actionable recommendations
    recs = []
    if k["dead_stock_value"] > 0:
        recs.append(f"Clear <strong>{k['dead_stock_count']} dead-stock items</strong> (currently locking <strong>{fmt_inr(k['dead_stock_value'])}</strong> in warehouse) using bundle offers or small discounts.")
    if k["total_khata_outstanding"] > 0:
        recs.append(f"Prioritize recovering <strong>{fmt_inr(k['total_khata_outstanding'])}</strong> in outstanding customer Khata balances to improve cash liquidity.")
    if k["low_stock_count"] > 0:
        recs.append(f"Restock <strong>{k['low_stock_count']} fast-moving / low-stock items</strong> immediately to avoid missing daily route demand.")
    if k["gross_margin_pct"] > 0:
        recs.append(f"Current Gross Margin is <strong>{k['gross_margin_pct']}%</strong> and Net ROI is <strong>{k['roi_pct']}%</strong>. Focus salesman push on Star Seller high-margin SKUs.")
    recs_html = "".join(f"<li>{r}</li>" for r in recs)

    mom_section_html = ""
    if comparison is not None and not comparison["summary_df"].empty:
        c_lbl = comparison["curr_label"]
        p_lbl = comparison["prev_label"]
        mom_rows = []
        for _, r in comparison["summary_df"].iterrows():
            is_m = bool(r.get("_is_money", False))
            cv = fmt_inr(r[c_lbl]) if is_m else f"{r[c_lbl]:,.1f}"
            pv = fmt_inr(r[p_lbl]) if is_m else f"{r[p_lbl]:,.1f}"
            dv = fmt_inr(r["Change"]) if is_m else f"{r['Change']:+,.1f}"
            pct = float(r["Change (%)"])
            color = "#059669" if pct >= 0 else "#dc2626"
            arrow = "▲ +" if pct >= 0 else "▼ "
            mom_rows.append(
                f"<tr><td><strong>{r['Metric']}</strong></td>"
                f"<td style='text-align:right;font-family:monospace;'>{cv}</td>"
                f"<td style='text-align:right;font-family:monospace;color:#64748b;'>{pv}</td>"
                f"<td style='text-align:right;font-family:monospace;color:{color};font-weight:700;'>{dv} ({arrow}{pct}%)</td></tr>"
            )
        mom_section_html = f"""
  <h2>🔄 Month-over-Month Comparison ({c_lbl} vs {p_lbl})</h2>
  <table>
    <thead><tr><th>Business Metric</th><th style='text-align:right;'>{c_lbl}</th><th style='text-align:right;'>{p_lbl}</th><th style='text-align:right;'>Change (MoM)</th></tr></thead>
    <tbody>{"".join(mom_rows)}</tbody>
  </table>"""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<title>{company_name} — Executive Business Report</title>
<style>
  body {{ font-family: 'Segoe UI', Arial, sans-serif; color: #0f172a; background: #f8fafc; margin: 0; padding: 24px; }}
  .container {{ max-width: 960px; margin: 0 auto; background: #ffffff; border-radius: 14px; padding: 32px; box-shadow: 0 4px 24px rgba(15,23,42,0.08); }}
  .header {{ display: flex; justify-content: space-between; align-items: flex-start; border-bottom: 3px solid #0f172a; padding-bottom: 16px; margin-bottom: 24px; }}
  .brand h1 {{ margin: 0; font-size: 24px; letter-spacing: -0.5px; color: #0f172a; }}
  .brand p {{ margin: 4px 0 0; color: #475569; font-size: 13px; }}
  .meta {{ text-align: right; font-size: 12px; color: #475569; }}
  .badge {{ display: inline-block; background: #fef3c7; color: #92400e; padding: 4px 10px; border-radius: 999px; font-weight: 700; font-size: 11px; margin-bottom: 6px; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-bottom: 24px; }}
  .kpi {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 14px; }}
  .kpi.profit {{ background: #ecfdf5; border-color: #a7f3d0; }}
  .kpi.warn {{ background: #fffbeb; border-color: #fde68a; }}
  .kpi.danger {{ background: #fff1f2; border-color: #fecdd3; }}
  .kpi-label {{ font-size: 11px; text-transform: uppercase; font-weight: 700; color: #64748b; }}
  .kpi-val {{ font-size: 20px; font-weight: 800; margin-top: 4px; color: #0f172a; font-family: monospace; }}
  .kpi-sub {{ font-size: 11px; color: #64748b; margin-top: 3px; }}
  h2 {{ font-size: 16px; margin: 26px 0 10px; padding-bottom: 6px; border-bottom: 1px solid #e2e8f0; color: #0f172a; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12px; margin-bottom: 16px; }}
  th {{ background: #0f172a; color: #ffffff; text-align: left; padding: 8px 10px; font-weight: 600; }}
  td {{ padding: 7px 10px; border-bottom: 1px solid #e2e8f0; }}
  tr:nth-child(even) {{ background: #f8fafc; }}
  .recs {{ background: #f0f9ff; border: 1px solid #bae6fd; border-radius: 10px; padding: 14px 20px; margin-top: 18px; }}
  .recs ul {{ margin: 8px 0 0; padding-left: 18px; line-height: 1.7; font-size: 13px; }}
  .footer {{ margin-top: 28px; padding-top: 12px; border-top: 1px solid #e2e8f0; text-align: center; font-size: 11px; color: #64748b; }}
  @media print {{ body {{ background: #fff; padding: 0; }} .container {{ box-shadow: none; padding: 12px; }} }}
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <div class="brand">
      <div class="badge">EXECUTIVE BUSINESS ANALYTICS REPORT</div>
      <h1>{company_name}</h1>
      <p>Investment, Profit, Product Performance &amp; Cash-Flow Audit</p>
    </div>
    <div class="meta">
      <div><strong>Period:</strong> {period_label}</div>
      <div><strong>Generated:</strong> {generated_at}</div>
      <div><strong>Bills Analyzed:</strong> {k['invoice_count']} (GST: {k['gst_bills']} | Non-GST: {k['non_gst_bills']})</div>
    </div>
  </div>

  <div class="kpi-grid">
    <div class="kpi">
      <div class="kpi-label">Money Put In (COGS + Exp)</div>
      <div class="kpi-val">{fmt_inr(k['total_money_put_in_period'])}</div>
      <div class="kpi-sub">COGS: {fmt_inr(k['total_cogs'])} | Exp: {fmt_inr(k['total_expenses'])}</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Total Sales Revenue</div>
      <div class="kpi-val">{fmt_inr(k['total_revenue'])}</div>
      <div class="kpi-sub">Taxable: {fmt_inr(k['total_taxable'])} | GST: {fmt_inr(k['total_gst'])}</div>
    </div>
    <div class="kpi profit">
      <div class="kpi-label">Net Profit &amp; ROI</div>
      <div class="kpi-val">{fmt_inr(k['net_profit'])}</div>
      <div class="kpi-sub">Gross: {fmt_inr(k['gross_profit'])} ({k['gross_margin_pct']}%) | ROI: {k['roi_pct']}%</div>
    </div>
    <div class="kpi warn">
      <div class="kpi-label">Capital Locked in Stock</div>
      <div class="kpi-val">{fmt_inr(k['total_inventory_investment'])}</div>
      <div class="kpi-sub">Dead Stock: {fmt_inr(k['dead_stock_value'])} ({k['dead_stock_count']} SKUs)</div>
    </div>
  </div>

  <div class="kpi-grid">
    <div class="kpi profit">
      <div class="kpi-label">Cash / UPI Collected</div>
      <div class="kpi-val">{fmt_inr(k['total_paid'])}</div>
      <div class="kpi-sub">Collection Rate: {k['collection_rate_pct']}%</div>
    </div>
    <div class="kpi danger">
      <div class="kpi-label">Market Khata Outstanding</div>
      <div class="kpi-val">{fmt_inr(k['total_khata_outstanding'])}</div>
      <div class="kpi-sub">Period Pending Due: {fmt_inr(k['total_due'])}</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Active / Total Shops</div>
      <div class="kpi-val">{k['active_customers_in_period']} / {k['total_customers']}</div>
      <div class="kpi-sub">Avg Bill Value: {fmt_inr(k['avg_bill_value'])}</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Delivery Fulfillment</div>
      <div class="kpi-val">{k['delivered_bills']} / {k['invoice_count']}</div>
      <div class="kpi-sub">Pending Dispatch: {k['pending_delivery_bills']} bills</div>
    </div>
  </div>

  {mom_section_html}

  <h2>🏆 Top 10 Best-Selling Products</h2>
  <table>
    <thead><tr><th>Product Name</th><th>Category</th><th>Qty Sold</th><th>Revenue</th><th>COGS</th><th>Gross Profit</th><th>Margin %</th></tr></thead>
    <tbody>
      {_rows_html(top_prods_df, [("Product Name", False), ("Category", False), ("Qty Sold", False), ("Revenue (₹)", True), ("COGS (₹)", True), ("Gross Profit (₹)", True), ("Margin (%)", False)], 10)}
    </tbody>
  </table>

  <h2>⚠️ Top Dead Stock (Money Locked With 0 Sales in Period)</h2>
  <table>
    <thead><tr><th>Product Name</th><th>Category</th><th>Current Stock</th><th>Unit</th><th>Capital Locked</th></tr></thead>
    <tbody>
      {_rows_html(dead, [("Product Name", False), ("Category", False), ("Current Stock", False), ("Unit", False), ("Stock Value Locked (₹)", True)], 10)}
    </tbody>
  </table>

  <h2>🗺️ Village / Route Performance</h2>
  <table>
    <thead><tr><th>Village / Route</th><th>Shops</th><th>Bills</th><th>Revenue</th><th>Gross Profit</th><th>Margin %</th><th>Pending Due</th></tr></thead>
    <tbody>
      {_rows_html(villages, [("Village / Route", False), ("Active Shops", False), ("Invoices", False), ("Revenue (₹)", True), ("Gross Profit (₹)", True), ("Margin (%)", False), ("Pending Due (₹)", True)], 12)}
    </tbody>
  </table>

  <h2>🚨 Top Pending Khata Balances (Recovery Priority)</h2>
  <table>
    <thead><tr><th>Customer Name</th><th>Village</th><th>Phone</th><th>Outstanding Khata</th><th>Lifetime Purchases</th></tr></thead>
    <tbody>
      {_rows_html(khata, [("Customer Name", False), ("Village", False), ("Phone", False), ("Outstanding Khata (₹)", True), ("Total Lifetime Purchases (₹)", True)], 10)}
    </tbody>
  </table>

  <div class="recs">
    <strong>💡 Key Actionable Recommendations for Management:</strong>
    <ul>{recs_html}</ul>
  </div>

  <div class="footer">
    Executive Business Intelligence Report • Prepared for {company_name} • Print (Ctrl+P) to save as PDF
  </div>
</div>
</body>
</html>
"""

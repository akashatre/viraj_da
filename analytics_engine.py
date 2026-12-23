"""
Analytics Engine for Viraj Enterprises Business Intelligence Dashboard.
Computes Investment vs Profit, Product Performance, Dead Stock, Trends,
Village/Customer Khata Risk, Expenses, and Staff KPIs in IST (Asia/Kolkata).
"""

from datetime import datetime, date, timezone, timedelta
from typing import Any, Dict, List, Optional, Tuple
import pandas as pd

IST = timezone(timedelta(hours=5, minutes=30))


def _to_float(val: Any, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


def parse_ist_date(raw_date: Any) -> Optional[date]:
    """Parse ISO date/timestamp string into an IST calendar date."""
    if not raw_date:
        return None
    s = str(raw_date).strip()
    if not s:
        return None
    try:
        if len(s) == 10 and s[4] == "-" and s[7] == "-":
            return datetime.strptime(s, "%Y-%m-%d").date()
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(IST).date()
    except Exception:
        try:
            return pd.to_datetime(s, utc=True).tz_convert("Asia/Kolkata").date()
        except Exception:
            return None


def resolve_stock(item: Dict[str, Any]) -> float:
    for key in ("currentStock", "stockQuantity", "Current Warehouse Stock"):
        if item.get(key) is not None and item.get(key) != "":
            return _to_float(item.get(key), 0.0)
    return 0.0


def resolve_min_stock(item: Dict[str, Any]) -> float:
    for key in ("minStock", "Safety Reorder Level"):
        if item.get(key) is not None and item.get(key) != "":
            return _to_float(item.get(key), 10.0)
    return 10.0


def build_analytics(
    raw_data: Dict[str, List[Dict[str, Any]]],
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    bill_type_filter: str = "ALL",
    category_filter: str = "ALL",
    village_filter: str = "ALL",
) -> Dict[str, Any]:
    """Compute complete business analytics from read-only Firestore data."""

    items = raw_data.get("items", []) or []
    invoices = raw_data.get("invoices", []) or []
    customers = raw_data.get("customers", []) or []
    expenses = raw_data.get("expenses", []) or []
    salesmen = raw_data.get("salesmen", []) or []

    # Build catalog lookup maps
    catalog_by_id: Dict[str, Dict[str, Any]] = {}
    catalog_by_name: Dict[str, Dict[str, Any]] = {}
    for it in items:
        cid = str(it.get("id") or it.get("_doc_id") or "").strip().lower()
        cname = str(it.get("name") or it.get("Product Name") or "").strip().lower()
        if cid:
            catalog_by_id[cid] = it
        if cname:
            catalog_by_name[cname] = it

    # Customer lookup map
    customer_by_id: Dict[str, Dict[str, Any]] = {}
    for c in customers:
        cid = str(c.get("id") or c.get("_doc_id") or "").strip().lower()
        if cid:
            customer_by_id[cid] = c

    # Filter invoices by date, bill type, village
    filtered_invoices: List[Dict[str, Any]] = []
    for inv in invoices:
        inv_date = parse_ist_date(inv.get("date"))
        if start_date and (inv_date is None or inv_date < start_date):
            continue
        if end_date and (inv_date is None or inv_date > end_date):
            continue

        is_non_gst = inv.get("invoiceType") == "NON_GST_BILL"
        if bill_type_filter == "GST" and is_non_gst:
            continue
        if bill_type_filter == "NON_GST" and not is_non_gst:
            continue

        cust_obj = customer_by_id.get(str(inv.get("customerId") or "").strip().lower(), {})
        inv_village = str(
            inv.get("village")
            or cust_obj.get("village")
            or (str(cust_obj.get("address") or "").split(",")[0].strip() if cust_obj.get("address") else "")
            or "Unspecified"
        ).strip() or "Unspecified"

        if village_filter != "ALL" and inv_village.lower() != village_filter.lower():
            continue

        inv_copy = dict(inv)
        inv_copy["_ist_date"] = inv_date
        inv_copy["_village"] = inv_village
        inv_copy["_is_non_gst"] = is_non_gst
        filtered_invoices.append(inv_copy)

    # Filter expenses by date
    filtered_expenses: List[Dict[str, Any]] = []
    for exp in expenses:
        exp_date = parse_ist_date(exp.get("date"))
        if start_date and (exp_date is None or exp_date < start_date):
            continue
        if end_date and (exp_date is None or exp_date > end_date):
            continue
        exp_copy = dict(exp)
        exp_copy["_ist_date"] = exp_date
        filtered_expenses.append(exp_copy)

    # Pre-populate product stats from catalog
    product_map: Dict[str, Dict[str, Any]] = {}
    for it in items:
        pid = str(it.get("id") or it.get("_doc_id") or "").strip()
        pname = str(it.get("name") or it.get("Product Name") or pid).strip()
        pcat = str(it.get("category") or it.get("Category") or "General").strip() or "General"
        punit = str(it.get("unit") or "Piece").strip()
        stock = resolve_stock(it)
        min_stock = resolve_min_stock(it)
        p_cost = _to_float(it.get("purchasePrice"), 0.0)
        p_sell = _to_float(it.get("sellingPrice"), 0.0)

        key = pid.lower() if pid else pname.lower()
        product_map[key] = {
            "Item ID": pid or "—",
            "Product Name": pname,
            "Category": pcat,
            "Unit": punit,
            "Catalog Cost (₹)": p_cost,
            "Catalog Selling (₹)": p_sell,
            "Current Stock": stock,
            "Min Stock": min_stock,
            "Stock Value Locked (₹)": round(stock * p_cost, 2),
            "Qty Sold": 0.0,
            "Orders Count": 0,
            "Revenue (₹)": 0.0,
            "Taxable Revenue (₹)": 0.0,
            "GST Collected (₹)": 0.0,
            "Discount Given (₹)": 0.0,
            "COGS (₹)": 0.0,
            "Gross Profit (₹)": 0.0,
            "_buyers": set(),
            "_in_catalog": True,
        }

    # Aggregate line items, daily trends, village metrics, customer metrics
    daily_rows: Dict[date, Dict[str, Any]] = {}
    village_rows: Dict[str, Dict[str, Any]] = {}
    customer_sales: Dict[str, Dict[str, Any]] = {}
    salesman_rows: Dict[str, Dict[str, Any]] = {}

    total_revenue = 0.0
    total_taxable = 0.0
    total_gst = 0.0
    total_discount = 0.0
    total_cogs = 0.0
    total_gross_profit = 0.0
    total_paid = 0.0
    total_due = 0.0
    gst_bills = 0
    non_gst_bills = 0
    delivered_bills = 0
    pending_delivery_bills = 0
    matched_invoice_count = 0

    for inv in filtered_invoices:
        inv_date = inv["_ist_date"]
        inv_village = inv["_village"]
        is_non_gst = inv["_is_non_gst"]
        cust_id = str(inv.get("customerId") or inv.get("customerName") or "Walk-in").strip()
        cust_name = str(inv.get("customerName") or "Walk-in Customer").strip()
        sm_name = str(inv.get("salesmanName") or "Direct / Admin").strip()

        inv_line_rev = 0.0
        inv_line_taxable = 0.0
        inv_line_gst = 0.0
        inv_line_disc = 0.0
        inv_line_cogs = 0.0
        inv_line_profit = 0.0
        inv_matched_any_line = False

        for row in inv.get("items") or []:
            rid = str(row.get("itemId") or row.get("id") or "").strip()
            rname = str(row.get("name") or rid or "Unknown Item").strip()
            cat_item = catalog_by_id.get(rid.lower()) or catalog_by_name.get(rname.lower())

            pcat = str(
                (cat_item.get("category") if cat_item else None)
                or row.get("category")
                or "General"
            ).strip() or "General"

            if category_filter != "ALL" and pcat.lower() != category_filter.lower():
                continue

            inv_matched_any_line = True
            qty = _to_float(row.get("qty"), 1.0)
            sell_price = _to_float(row.get("sellingPrice"), 0.0)
            disc_pct = _to_float(row.get("discountPercent"), 0.0)
            cost_price = _to_float(row.get("purchasePrice"), 0.0)
            if cost_price <= 0 and cat_item:
                cost_price = _to_float(cat_item.get("purchasePrice"), 0.0)

            gst_rate = 0.0 if is_non_gst else _to_float(
                row.get("gstRate"),
                _to_float(cat_item.get("gstRate"), 0.0) if cat_item else 0.0,
            )

            line_base = sell_price * qty
            line_disc = line_base * (disc_pct / 100.0)
            line_taxable = line_base - line_disc
            line_gst = line_taxable * (gst_rate / 100.0)
            line_rev = line_taxable + line_gst
            line_cogs = cost_price * qty
            line_profit = line_taxable - line_cogs

            inv_line_rev += line_rev
            inv_line_taxable += line_taxable
            inv_line_gst += line_gst
            inv_line_disc += line_disc
            inv_line_cogs += line_cogs
            inv_line_profit += line_profit

            pkey = rid.lower() if rid and rid.lower() in product_map else (
                str(cat_item.get("id") or "").strip().lower() if cat_item and str(cat_item.get("id") or "").strip().lower() in product_map else (rid.lower() or rname.lower())
            )
            if pkey not in product_map:
                product_map[pkey] = {
                    "Item ID": rid or "—",
                    "Product Name": rname,
                    "Category": pcat,
                    "Unit": str(row.get("unit") or "Piece"),
                    "Catalog Cost (₹)": cost_price,
                    "Catalog Selling (₹)": sell_price,
                    "Current Stock": 0.0,
                    "Min Stock": 10.0,
                    "Stock Value Locked (₹)": 0.0,
                    "Qty Sold": 0.0,
                    "Orders Count": 0,
                    "Revenue (₹)": 0.0,
                    "Taxable Revenue (₹)": 0.0,
                    "GST Collected (₹)": 0.0,
                    "Discount Given (₹)": 0.0,
                    "COGS (₹)": 0.0,
                    "Gross Profit (₹)": 0.0,
                    "_buyers": set(),
                    "_in_catalog": False,
                }

            pm = product_map[pkey]
            pm["Qty Sold"] += qty
            pm["Orders Count"] += 1
            pm["Revenue (₹)"] += line_rev
            pm["Taxable Revenue (₹)"] += line_taxable
            pm["GST Collected (₹)"] += line_gst
            pm["Discount Given (₹)"] += line_disc
            pm["COGS (₹)"] += line_cogs
            pm["Gross Profit (₹)"] += line_profit
            pm["_buyers"].add(cust_id)

        if not inv_matched_any_line:
            continue

        matched_invoice_count += 1
        if is_non_gst:
            non_gst_bills += 1
        else:
            gst_bills += 1

        if inv.get("deliveryStatus") == "Pending":
            pending_delivery_bills += 1
        else:
            delivered_bills += 1

        # Proportional paid/due when category filter is active; exact invoice paid/due when ALL
        inv_grand = _to_float(inv.get("grandTotal"), inv_line_rev)
        inv_paid = _to_float(inv.get("paidAmount"), inv_grand)
        inv_due = _to_float(inv.get("dueAmount"), max(0.0, inv_grand - inv_paid))
        if category_filter != "ALL" and inv_grand > 0:
            ratio = min(1.0, inv_line_rev / inv_grand)
            inv_paid *= ratio
            inv_due *= ratio

        total_revenue += inv_line_rev
        total_taxable += inv_line_taxable
        total_gst += inv_line_gst
        total_discount += inv_line_disc
        total_cogs += inv_line_cogs
        total_gross_profit += inv_line_profit
        total_paid += inv_paid
        total_due += inv_due

        # Daily aggregation
        if inv_date:
            if inv_date not in daily_rows:
                daily_rows[inv_date] = {
                    "Date": inv_date,
                    "Invoices": 0,
                    "Revenue (₹)": 0.0,
                    "Taxable (₹)": 0.0,
                    "COGS (₹)": 0.0,
                    "Gross Profit (₹)": 0.0,
                    "Expenses (₹)": 0.0,
                }
            dr = daily_rows[inv_date]
            dr["Invoices"] += 1
            dr["Revenue (₹)"] += inv_line_rev
            dr["Taxable (₹)"] += inv_line_taxable
            dr["COGS (₹)"] += inv_line_cogs
            dr["Gross Profit (₹)"] += inv_line_profit

        # Village aggregation
        if inv_village not in village_rows:
            village_rows[inv_village] = {
                "Village / Route": inv_village,
                "Invoices": 0,
                "Revenue (₹)": 0.0,
                "Taxable (₹)": 0.0,
                "COGS (₹)": 0.0,
                "Gross Profit (₹)": 0.0,
                "Paid (₹)": 0.0,
                "Pending Due (₹)": 0.0,
                "_shops": set(),
            }
        vr = village_rows[inv_village]
        vr["Invoices"] += 1
        vr["Revenue (₹)"] += inv_line_rev
        vr["Taxable (₹)"] += inv_line_taxable
        vr["COGS (₹)"] += inv_line_cogs
        vr["Gross Profit (₹)"] += inv_line_profit
        vr["Paid (₹)"] += inv_paid
        vr["Pending Due (₹)"] += inv_due
        vr["_shops"].add(cust_id)

        # Customer aggregation
        if cust_id not in customer_sales:
            c_obj = customer_by_id.get(cust_id.lower(), {})
            customer_sales[cust_id] = {
                "Customer ID": cust_id,
                "Customer Name": cust_name,
                "Village": inv_village,
                "Phone": str(inv.get("customerPhone") or c_obj.get("phone") or "—"),
                "Bills": 0,
                "Revenue (₹)": 0.0,
                "Gross Profit (₹)": 0.0,
                "Paid (₹)": 0.0,
                "Period Due (₹)": 0.0,
                "Current Khata Balance (₹)": _to_float(c_obj.get("balance"), 0.0),
                "Last Order Date": inv_date,
            }
        cs = customer_sales[cust_id]
        cs["Bills"] += 1
        cs["Revenue (₹)"] += inv_line_rev
        cs["Gross Profit (₹)"] += inv_line_profit
        cs["Paid (₹)"] += inv_paid
        cs["Period Due (₹)"] += inv_due
        if inv_date and (cs["Last Order Date"] is None or inv_date > cs["Last Order Date"]):
            cs["Last Order Date"] = inv_date

        # Salesman aggregation
        if sm_name not in salesman_rows:
            salesman_rows[sm_name] = {
                "Salesman": sm_name,
                "Bills": 0,
                "Revenue (₹)": 0.0,
                "Gross Profit (₹)": 0.0,
                "Collected (₹)": 0.0,
                "Credit Given (₹)": 0.0,
            }
        sr = salesman_rows[sm_name]
        sr["Bills"] += 1
        sr["Revenue (₹)"] += inv_line_rev
        sr["Gross Profit (₹)"] += inv_line_profit
        sr["Collected (₹)"] += inv_paid
        sr["Credit Given (₹)"] += inv_due

    # Add daily expenses
    total_expenses = 0.0
    expense_by_cat: Dict[str, float] = {}
    for exp in filtered_expenses:
        amt = _to_float(exp.get("amount"), 0.0)
        total_expenses += amt
        ecat = str(exp.get("category") or "Other").strip() or "Other"
        expense_by_cat[ecat] = expense_by_cat.get(ecat, 0.0) + amt
        edate = exp["_ist_date"]
        if edate:
            if edate not in daily_rows:
                daily_rows[edate] = {
                    "Date": edate,
                    "Invoices": 0,
                    "Revenue (₹)": 0.0,
                    "Taxable (₹)": 0.0,
                    "COGS (₹)": 0.0,
                    "Gross Profit (₹)": 0.0,
                    "Expenses (₹)": 0.0,
                }
            daily_rows[edate]["Expenses (₹)"] += amt

    # Build Product DataFrame
    prod_list = []
    for p in product_map.values():
        if category_filter != "ALL" and p["Category"].lower() != category_filter.lower():
            continue
        taxable = p["Taxable Revenue (₹)"]
        profit = p["Gross Profit (₹)"]
        margin_pct = (profit / taxable * 100.0) if taxable > 0 else 0.0
        qty = p["Qty Sold"]
        stock = p["Current Stock"]
        min_s = p["Min Stock"]

        if qty == 0 and stock > 0:
            status = "Dead Stock"
        elif qty == 0:
            status = "No Sales (Out of Stock)"
        elif margin_pct < 0:
            status = "Loss Maker"
        elif margin_pct >= 18 and qty >= 10:
            status = "Star Seller"
        elif stock <= min_s:
            status = "Fast / Low Stock"
        elif margin_pct < 8:
            status = "Low Margin"
        else:
            status = "Healthy"

        prod_list.append({
            "Item ID": p["Item ID"],
            "Product Name": p["Product Name"],
            "Category": p["Category"],
            "Unit": p["Unit"],
            "Qty Sold": round(qty, 2),
            "Orders": p["Orders Count"],
            "Unique Buyers": len(p["_buyers"]),
            "Revenue (₹)": round(p["Revenue (₹)"], 2),
            "Taxable Revenue (₹)": round(taxable, 2),
            "COGS (₹)": round(p["COGS (₹)"], 2),
            "Gross Profit (₹)": round(profit, 2),
            "Margin (%)": round(margin_pct, 1),
            "Current Stock": round(stock, 2),
            "Min Stock": round(min_s, 2),
            "Stock Value Locked (₹)": round(p["Stock Value Locked (₹)"], 2),
            "Status": status,
        })

    products_df = pd.DataFrame(prod_list)
    if not products_df.empty:
        products_df = products_df.sort_values(by="Revenue (₹)", ascending=False).reset_index(drop=True)

    # Dead stock & Low stock tables
    if not products_df.empty:
        dead_stock_df = products_df[
            (products_df["Qty Sold"] == 0) & (products_df["Current Stock"] > 0)
        ].sort_values(by="Stock Value Locked (₹)", ascending=False).reset_index(drop=True)

        low_stock_df = products_df[
            (products_df["Current Stock"] <= products_df["Min Stock"])
        ].sort_values(by=["Qty Sold", "Current Stock"], ascending=[False, True]).reset_index(drop=True)

        category_df = products_df.groupby("Category", as_index=False).agg({
            "Item ID": "count",
            "Qty Sold": "sum",
            "Revenue (₹)": "sum",
            "Taxable Revenue (₹)": "sum",
            "COGS (₹)": "sum",
            "Gross Profit (₹)": "sum",
            "Stock Value Locked (₹)": "sum",
        }).rename(columns={"Item ID": "SKUs"})
        category_df["Margin (%)"] = category_df.apply(
            lambda r: round((r["Gross Profit (₹)"] / r["Taxable Revenue (₹)"] * 100.0), 1)
            if r["Taxable Revenue (₹)"] > 0 else 0.0,
            axis=1,
        )
        category_df = category_df.sort_values(by="Revenue (₹)", ascending=False).reset_index(drop=True)
    else:
        dead_stock_df = pd.DataFrame()
        low_stock_df = pd.DataFrame()
        category_df = pd.DataFrame()

    # Daily & Monthly & Weekday DataFrames
    daily_df = pd.DataFrame(list(daily_rows.values()))
    if not daily_df.empty:
        daily_df = daily_df.sort_values(by="Date").reset_index(drop=True)
        daily_df["Net Profit (₹)"] = (daily_df["Gross Profit (₹)"] - daily_df["Expenses (₹)"]).round(2)
        daily_df["Margin (%)"] = daily_df.apply(
            lambda r: round((r["Gross Profit (₹)"] / r["Taxable (₹)"] * 100.0), 1) if r["Taxable (₹)"] > 0 else 0.0,
            axis=1,
        )
        daily_df["Month"] = pd.to_datetime(daily_df["Date"]).dt.strftime("%Y-%m")
        daily_df["Weekday"] = pd.to_datetime(daily_df["Date"]).dt.day_name()

        monthly_df = daily_df.groupby("Month", as_index=False).agg({
            "Invoices": "sum",
            "Revenue (₹)": "sum",
            "Taxable (₹)": "sum",
            "COGS (₹)": "sum",
            "Gross Profit (₹)": "sum",
            "Expenses (₹)": "sum",
            "Net Profit (₹)": "sum",
        })
        monthly_df["Margin (%)"] = monthly_df.apply(
            lambda r: round((r["Gross Profit (₹)"] / r["Taxable (₹)"] * 100.0), 1) if r["Taxable (₹)"] > 0 else 0.0,
            axis=1,
        )

        weekday_order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        weekday_df = daily_df.groupby("Weekday", as_index=False).agg({
            "Invoices": "sum",
            "Revenue (₹)": "sum",
            "Gross Profit (₹)": "sum",
        })
        weekday_df["Weekday"] = pd.Categorical(weekday_df["Weekday"], categories=weekday_order, ordered=True)
        weekday_df = weekday_df.sort_values("Weekday").reset_index(drop=True)
    else:
        monthly_df = pd.DataFrame()
        weekday_df = pd.DataFrame()

    # Village DataFrame
    v_list = []
    for v in village_rows.values():
        taxable = v["Taxable (₹)"]
        profit = v["Gross Profit (₹)"]
        v_list.append({
            "Village / Route": v["Village / Route"],
            "Active Shops": len(v["_shops"]),
            "Invoices": v["Invoices"],
            "Revenue (₹)": round(v["Revenue (₹)"], 2),
            "COGS (₹)": round(v["COGS (₹)"], 2),
            "Gross Profit (₹)": round(profit, 2),
            "Margin (%)": round((profit / taxable * 100.0), 1) if taxable > 0 else 0.0,
            "Paid (₹)": round(v["Paid (₹)"], 2),
            "Pending Due (₹)": round(v["Pending Due (₹)"], 2),
        })
    village_df = pd.DataFrame(v_list)
    if not village_df.empty:
        village_df = village_df.sort_values(by="Revenue (₹)", ascending=False).reset_index(drop=True)

    # Customer Sales DataFrame
    customer_df = pd.DataFrame(list(customer_sales.values()))
    if not customer_df.empty:
        customer_df = customer_df.sort_values(by="Revenue (₹)", ascending=False).reset_index(drop=True)

    # Khata Risk (all customers with balance > 0)
    khata_list = []
    for c in customers:
        bal = _to_float(c.get("balance"), 0.0)
        if bal > 0:
            limit = _to_float(c.get("creditLimit"), 0.0)
            khata_list.append({
                "Customer ID": str(c.get("id") or c.get("_doc_id") or ""),
                "Customer Name": str(c.get("name") or "Unknown"),
                "Village": str(c.get("village") or "—"),
                "Phone": str(c.get("phone") or "—"),
                "Outstanding Khata (₹)": round(bal, 2),
                "Credit Limit (₹)": round(limit, 2),
                "Total Lifetime Purchases (₹)": round(_to_float(c.get("totalPurchases"), 0.0), 2),
            })
    khata_df = pd.DataFrame(khata_list)
    if not khata_df.empty:
        khata_df = khata_df.sort_values(by="Outstanding Khata (₹)", ascending=False).reset_index(drop=True)

    # Inactive Customers (in master list but 0 bills in selected period)
    active_cust_ids = {k.lower() for k in customer_sales.keys()}
    inactive_list = []
    for c in customers:
        cid = str(c.get("id") or c.get("_doc_id") or "").strip()
        if cid.lower() not in active_cust_ids:
            inactive_list.append({
                "Customer ID": cid,
                "Customer Name": str(c.get("name") or "Unknown"),
                "Village": str(c.get("village") or "—"),
                "Phone": str(c.get("phone") or "—"),
                "Current Khata (₹)": round(_to_float(c.get("balance"), 0.0), 2),
                "Lifetime Purchases (₹)": round(_to_float(c.get("totalPurchases"), 0.0), 2),
            })
    inactive_df = pd.DataFrame(inactive_list)
    if not inactive_df.empty:
        inactive_df = inactive_df.sort_values(by="Lifetime Purchases (₹)", ascending=False).reset_index(drop=True)

    # Salesman DataFrame
    salesman_df = pd.DataFrame(list(salesman_rows.values()))
    if not salesman_df.empty:
        salesman_df = salesman_df.sort_values(by="Revenue (₹)", ascending=False).reset_index(drop=True)

    # Expenses by Category DataFrame
    expense_cat_df = pd.DataFrame(
        [{"Category": k, "Amount (₹)": round(v, 2)} for k, v in expense_by_cat.items()]
    )
    if not expense_cat_df.empty:
        expense_cat_df = expense_cat_df.sort_values(by="Amount (₹)", ascending=False).reset_index(drop=True)

    # Overall Capital & Profit Summary
    total_inventory_investment = sum(
        resolve_stock(it) * _to_float(it.get("purchasePrice"), 0.0) for it in items
    )
    total_khata_outstanding = sum(_to_float(c.get("balance"), 0.0) for c in customers)
    dead_stock_value = float(dead_stock_df["Stock Value Locked (₹)"].sum()) if not dead_stock_df.empty else 0.0

    net_profit = total_gross_profit - total_expenses
    total_money_put_in_period = total_cogs + total_expenses
    gross_margin_pct = (total_gross_profit / total_taxable * 100.0) if total_taxable > 0 else 0.0
    net_margin_pct = (net_profit / total_taxable * 100.0) if total_taxable > 0 else 0.0
    roi_pct = (net_profit / total_money_put_in_period * 100.0) if total_money_put_in_period > 0 else 0.0
    collection_rate_pct = (total_paid / total_revenue * 100.0) if total_revenue > 0 else 0.0

    # Available filter options
    all_categories = sorted({str(it.get("category") or it.get("Category") or "General").strip() or "General" for it in items})
    all_villages = sorted({
        str(
            inv.get("village")
            or customer_by_id.get(str(inv.get("customerId") or "").strip().lower(), {}).get("village")
            or "Unspecified"
        ).strip() or "Unspecified"
        for inv in invoices
    })
    all_dates = [d for d in (parse_ist_date(inv.get("date")) for inv in invoices) if d is not None]

    kpis = {
        "total_revenue": round(total_revenue, 2),
        "total_taxable": round(total_taxable, 2),
        "total_gst": round(total_gst, 2),
        "total_discount": round(total_discount, 2),
        "total_cogs": round(total_cogs, 2),
        "total_expenses": round(total_expenses, 2),
        "total_money_put_in_period": round(total_money_put_in_period, 2),
        "total_inventory_investment": round(total_inventory_investment, 2),
        "dead_stock_value": round(dead_stock_value, 2),
        "dead_stock_count": int(len(dead_stock_df)),
        "low_stock_count": int(len(low_stock_df)),
        "gross_profit": round(total_gross_profit, 2),
        "net_profit": round(net_profit, 2),
        "gross_margin_pct": round(gross_margin_pct, 1),
        "net_margin_pct": round(net_margin_pct, 1),
        "roi_pct": round(roi_pct, 1),
        "total_paid": round(total_paid, 2),
        "total_due": round(total_due, 2),
        "collection_rate_pct": round(collection_rate_pct, 1),
        "total_khata_outstanding": round(total_khata_outstanding, 2),
        "invoice_count": matched_invoice_count,
        "gst_bills": gst_bills,
        "non_gst_bills": non_gst_bills,
        "delivered_bills": delivered_bills,
        "pending_delivery_bills": pending_delivery_bills,
        "avg_bill_value": round(total_revenue / matched_invoice_count, 2) if matched_invoice_count > 0 else 0.0,
        "total_catalog_skus": len(items),
        "total_customers": len(customers),
        "active_customers_in_period": len(customer_sales),
    }

    return {
        "kpis": kpis,
        "products_df": products_df,
        "dead_stock_df": dead_stock_df,
        "low_stock_df": low_stock_df,
        "category_df": category_df,
        "daily_df": daily_df,
        "monthly_df": monthly_df,
        "weekday_df": weekday_df,
        "village_df": village_df,
        "customer_df": customer_df,
        "khata_df": khata_df,
        "inactive_df": inactive_df,
        "salesman_df": salesman_df,
        "expense_cat_df": expense_cat_df,
        "all_categories": all_categories,
        "all_villages": all_villages,
        "min_date": min(all_dates) if all_dates else date.today(),
        "max_date": max(all_dates) if all_dates else date.today(),
    }


def get_month_bounds(ym: str) -> Tuple[date, date]:
    """Return (first_day, last_day) for a 'YYYY-MM' string."""
    year, month = map(int, ym.split("-"))
    first_day = date(year, month, 1)
    if month == 12:
        last_day = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        last_day = date(year, month + 1, 1) - timedelta(days=1)
    return first_day, last_day


def format_month_label(ym: str) -> str:
    """Format '2026-11' as 'November 2026'."""
    try:
        return datetime.strptime(ym, "%Y-%m").strftime("%B %Y")
    except Exception:
        return ym


def _pct_change(curr: float, prev: float) -> Optional[float]:
    if prev == 0:
        return None if curr == 0 else 100.0
    return round(((curr - prev) / abs(prev)) * 100.0, 1)


def build_month_comparison(
    curr_analytics: Dict[str, Any],
    prev_analytics: Dict[str, Any],
    curr_label: str,
    prev_label: str,
) -> Dict[str, Any]:
    """Build side-by-side Month-over-Month comparison for KPIs, Products, and Villages."""
    ck = curr_analytics["kpis"]
    pk = prev_analytics["kpis"]

    metric_specs = [
        ("Total Sales Revenue", "total_revenue", True),
        ("Net Taxable Sales", "total_taxable", True),
        ("Money Put In (COGS + Exp)", "total_money_put_in_period", True),
        ("Goods Cost (COGS)", "total_cogs", True),
        ("Operating Expenses", "total_expenses", True),
        ("Gross Profit", "gross_profit", True),
        ("Net Profit", "net_profit", True),
        ("Gross Margin (%)", "gross_margin_pct", False),
        ("Net ROI (%)", "roi_pct", False),
        ("Total Bills", "invoice_count", False),
        ("Average Bill Value", "avg_bill_value", True),
        ("Cash / UPI Collected", "total_paid", True),
    ]

    summary_rows = []
    deltas = {}
    for label, key, is_money in metric_specs:
        c_val = float(ck.get(key, 0.0))
        p_val = float(pk.get(key, 0.0))
        diff = round(c_val - p_val, 2)
        pct = _pct_change(c_val, p_val)
        deltas[key] = {"curr": c_val, "prev": p_val, "diff": diff, "pct": pct}
        summary_rows.append({
            "Metric": label,
            curr_label: c_val,
            prev_label: p_val,
            "Change": diff,
            "Change (%)": pct if pct is not None else 0.0,
            "_is_money": is_money,
        })
    summary_df = pd.DataFrame(summary_rows)

    # Product-wise MoM comparison
    cp = curr_analytics["products_df"]
    pp = prev_analytics["products_df"]
    if cp is not None and not cp.empty and pp is not None and not pp.empty:
        c_sub = cp[["Item ID", "Product Name", "Category", "Qty Sold", "Revenue (₹)", "Gross Profit (₹)"]].rename(
            columns={
                "Qty Sold": f"Qty ({curr_label})",
                "Revenue (₹)": f"Sales ({curr_label})",
                "Gross Profit (₹)": f"Profit ({curr_label})",
            }
        )
        p_sub = pp[["Item ID", "Product Name", "Category", "Qty Sold", "Revenue (₹)", "Gross Profit (₹)"]].rename(
            columns={
                "Product Name": "_prev_name",
                "Category": "_prev_cat",
                "Qty Sold": f"Qty ({prev_label})",
                "Revenue (₹)": f"Sales ({prev_label})",
                "Gross Profit (₹)": f"Profit ({prev_label})",
            }
        )
        prod_cmp = pd.merge(c_sub, p_sub, on="Item ID", how="outer")
        prod_cmp["Product Name"] = prod_cmp["Product Name"].fillna(prod_cmp["_prev_name"]).fillna("Unknown").astype(str)
        prod_cmp["Category"] = prod_cmp["Category"].fillna(prod_cmp["_prev_cat"]).fillna("General").astype(str)
        prod_cmp = prod_cmp.drop(columns=["_prev_name", "_prev_cat"])
        num_cols = [c for c in prod_cmp.columns if c not in ("Item ID", "Product Name", "Category")]
        prod_cmp[num_cols] = prod_cmp[num_cols].fillna(0)
        # Keep only products that had sales in at least one of the two months
        prod_cmp = prod_cmp[(prod_cmp[f"Sales ({curr_label})"] > 0) | (prod_cmp[f"Sales ({prev_label})"] > 0)].copy()
        prod_cmp["Sales Change (₹)"] = (prod_cmp[f"Sales ({curr_label})"] - prod_cmp[f"Sales ({prev_label})"]).round(2)
        prod_cmp["Profit Change (₹)"] = (prod_cmp[f"Profit ({curr_label})"] - prod_cmp[f"Profit ({prev_label})"]).round(2)
        prod_cmp["Sales Growth (%)"] = prod_cmp.apply(
            lambda r: _pct_change(r[f"Sales ({curr_label})"], r[f"Sales ({prev_label})"]) or 0.0,
            axis=1,
        )
        prod_cmp = prod_cmp.sort_values("Sales Change (₹)", ascending=False).reset_index(drop=True)
    else:
        prod_cmp = pd.DataFrame()

    # Village-wise MoM comparison
    cv = curr_analytics["village_df"]
    pv = prev_analytics["village_df"]
    if cv is not None and not cv.empty and pv is not None and not pv.empty:
        cv_sub = cv[["Village / Route", "Invoices", "Revenue (₹)", "Gross Profit (₹)"]].rename(
            columns={
                "Invoices": f"Bills ({curr_label})",
                "Revenue (₹)": f"Sales ({curr_label})",
                "Gross Profit (₹)": f"Profit ({curr_label})",
            }
        )
        pv_sub = pv[["Village / Route", "Invoices", "Revenue (₹)", "Gross Profit (₹)"]].rename(
            columns={
                "Invoices": f"Bills ({prev_label})",
                "Revenue (₹)": f"Sales ({prev_label})",
                "Gross Profit (₹)": f"Profit ({prev_label})",
            }
        )
        vil_cmp = pd.merge(cv_sub, pv_sub, on="Village / Route", how="outer").fillna(0)
        vil_cmp["Sales Change (₹)"] = (vil_cmp[f"Sales ({curr_label})"] - vil_cmp[f"Sales ({prev_label})"]).round(2)
        vil_cmp["Profit Change (₹)"] = (vil_cmp[f"Profit ({curr_label})"] - vil_cmp[f"Profit ({prev_label})"]).round(2)
        vil_cmp["Sales Growth (%)"] = vil_cmp.apply(
            lambda r: _pct_change(r[f"Sales ({curr_label})"], r[f"Sales ({prev_label})"]) or 0.0,
            axis=1,
        )
        vil_cmp = vil_cmp.sort_values("Sales Change (₹)", ascending=False).reset_index(drop=True)
    else:
        vil_cmp = pd.DataFrame()

    return {
        "curr_label": curr_label,
        "prev_label": prev_label,
        "deltas": deltas,
        "summary_df": summary_df,
        "prod_cmp_df": prod_cmp,
        "vil_cmp_df": vil_cmp,
    }


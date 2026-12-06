"""Generate synthetic test datasets covering the required test scenarios.
These files are clearly synthetic and only used for testing the analyser."""
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).parent
rng = np.random.default_rng(42)


def electrical():
    t = pd.date_range("2026-09-01", "2026-11-30 23:00", freq="h")
    rows = []
    for pdu, base, row in [("PDU A", 212, "Row1"), ("PDU B", 200, "Row1"), ("PDU C", 207, "Row2"), ("PDU D", 202, "Row2")]:
        trend = np.linspace(0, 15, len(t))
        hrs = np.asarray(t.hour)
        daily = 12 * np.sin(2 * np.pi * (hrs - 8) / 24)
        power = base + trend + daily + rng.normal(0, 4, len(t))
        power[rng.choice(len(t), 3, replace=False)] *= 1.45
        volt = 230 + rng.normal(0, 1.2, len(t))
        pf = np.clip(0.96 + rng.normal(0, 0.012, len(t)), 0.9, 1.0)
        cur = power * 1000 / (volt * pf) / 2.5 + rng.normal(0, 6, len(t))
        temp = 24 + 0.8 * np.sin(2 * np.pi * (hrs - 14) / 24) + rng.normal(0, 0.3, len(t))
        hum = 49 + rng.normal(0, 1.5, len(t))
        cap = {"PDU A": 290, "PDU B": 285, "PDU C": 280, "PDU D": 278}[pdu]
        load = power / cap * 100 + rng.normal(0, 1.5, len(t))
        for i in range(len(t)):
            rows.append([t[i], pdu, row, round(power[i], 2), round(volt[i], 2), round(cur[i], 2), round(load[i], 2),
                         round(temp[i], 2), round(hum[i], 2), round(pf[i], 3)])
    df = pd.DataFrame(rows, columns=["Timestamp", "PDU", "Row", "Power (kW)", "Input Voltage (V)", "Input Current (A)",
                                     "Load %", "Temperature (°C)", "Humidity (%)", "Power Factor"])
    df.to_csv(OUT / "electrical_pdu.csv", index=False)


def financial():
    months = pd.date_range("2021-01-01", periods=60, freq="MS")
    rev = 1_000_000 * (1 + 0.012) ** np.arange(60) * (1 + 0.08 * np.sin(2 * np.pi * np.asarray(months.month) / 12)) + rng.normal(0, 30000, 60)
    cogs = rev * 0.55 + rng.normal(0, 15000, 60)
    opex = 220_000 + rng.normal(0, 10000, 60) + np.arange(60) * 1500
    df = pd.DataFrame({"Month": months.strftime("%Y-%m"), "Revenue": rev.round(2), "Cost of Goods Sold": cogs.round(2),
                       "Operating Expenses": opex.round(2)})
    df["Net Profit"] = (df["Revenue"] - df["Cost of Goods Sold"] - df["Operating Expenses"]).round(2)
    df["Business Unit"] = np.where(np.arange(60) % 2 == 0, "Retail", "Wholesale")
    with pd.ExcelWriter(OUT / "financial_statements.xlsx") as w:
        pd.DataFrame([["ACME Corp — Monthly P&L (synthetic)"], [""]]).to_excel(w, sheet_name="P&L", index=False, header=False)
        df.to_excel(w, sheet_name="P&L", index=False, startrow=2)
        df.groupby("Business Unit")[["Revenue", "Net Profit"]].sum().reset_index().to_excel(w, sheet_name="By Unit", index=False)


def hr():
    n = 1200
    dept = rng.choice(["Engineering", "Sales", "Support", "HR", "Finance", "Marketing"], n, p=[.3, .22, .2, .06, .1, .12])
    tenure = rng.gamma(2.2, 2.0, n).round(1)
    sal = (np.select([dept == "Engineering", dept == "Sales", dept == "Finance"], [95000, 70000, 80000], 60000)
           + tenure * 2500 + rng.normal(0, 9000, n)).round(0)
    sat = np.clip(rng.normal(3.6, 0.9, n), 1, 5).round(1)
    p = 1 / (1 + np.exp(-(-1.2 - 0.35 * tenure - 0.8 * (sat - 3.5) + (dept == "Sales") * 0.7)))
    attr = np.where(rng.random(n) < p, "Yes", "No")
    df = pd.DataFrame({"Employee ID": [f"E{10000 + i}" for i in range(n)], "Department": dept,
                       "Gender": rng.choice(["Female", "Male"], n), "Age": rng.integers(21, 62, n),
                       "Tenure (Years)": tenure, "Annual Salary": sal, "Satisfaction Score": sat,
                       "Overtime Hours": rng.poisson(6, n), "Attrition": attr})
    df.to_excel(OUT / "hr_employees.xlsx", index=False, sheet_name="Employees")


def sales():
    n = 8000
    d = pd.to_datetime("2025-01-01") + pd.to_timedelta(rng.integers(0, 700, n), unit="D")
    prod = rng.choice(["Laptop", "Monitor", "Keyboard", "Mouse", "Headset", "Dock"], n, p=[.15, .2, .2, .2, .15, .1])
    price = pd.Series(prod).map({"Laptop": 1100, "Monitor": 260, "Keyboard": 70, "Mouse": 35, "Headset": 120, "Dock": 180}).to_numpy()
    qty = rng.integers(1, 6, n)
    df = pd.DataFrame({"Order ID": np.arange(100000, 100000 + n), "Order Date": d.strftime("%d/%m/%Y"), "Region": rng.choice(["North", "South", "East", "West"], n),
                       "Product": prod, "Unit Price": price, "Quantity": qty,
                       "Sales Amount": (price * qty * rng.uniform(0.9, 1.0, n)).round(2), "Channel": rng.choice(["Online", "Retail"], n)})
    df["Sales Amount"] = df["Sales Amount"].map(lambda v: f"${v:,.2f}")
    df.sort_values("Order ID").to_csv(OUT / "sales_orders.csv", index=False)


def numeric_only():
    n = 600
    x = rng.normal(50, 10, n)
    df = pd.DataFrame({"Sensor 1": x, "Sensor 2": 0.8 * x + rng.normal(0, 4, n), "Sensor 3": rng.exponential(5, n),
                       "Sensor 4": rng.normal(100, 2, n)})
    df.loc[5, "Sensor 3"] = 120
    df.round(3).to_csv(OUT / "numeric_only.tsv", sep="\t", index=False)


def categorical_only():
    n = 900
    df = pd.DataFrame({"Country": rng.choice(["India", "USA", "UK", "Germany", "Japan"], n),
                       "Plan": rng.choice(["Free", "Pro", "Enterprise"], n, p=[.6, .3, .1]),
                       "Device": rng.choice(["Mobile", "Desktop", "Tablet"], n), "Churned": rng.choice(["Yes", "No"], n, p=[.2, .8])})
    df.to_json(OUT / "categorical_only.json", orient="records")


def single_column():
    pd.DataFrame({"Response Time (ms)": rng.lognormal(4, 0.4, 500).round(1)}).to_csv(OUT / "single_column.csv", index=False)


if __name__ == "__main__":
    electrical(); financial(); hr(); sales(); numeric_only(); categorical_only(); single_column()
    (OUT / "invalid.pdf").write_bytes(b"%PDF-1.4 not a dataset")
    print("done")

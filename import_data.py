import os
from pathlib import Path
import pandas as pd
import MySQLdb
from dotenv import load_dotenv

load_dotenv()
ROOT = Path(__file__).resolve().parent
DB = dict(
    host=os.getenv("MYSQL_HOST", "127.0.0.1"),
    port=int(os.getenv("MYSQL_PORT", "3306")),
    user=os.getenv("MYSQL_USER", "root"),
    passwd=os.getenv("MYSQL_PASSWORD", ""),
    db=os.getenv("MYSQL_DB", "cashflow_sentinel"),
    charset="utf8mb4",
)

FILES = [
    ("PSO_Official_Consolidated_Financial_Data_2021_2026.xlsx", "Pakistan State Oil", "PSO", "Oil & Gas Marketing", "Consolidated"),
    ("Pakistan_Cables_Official_Financial_Data_2020_2025.xlsx", "Pakistan Cables Limited", "PCAL", "Manufacturing", "Standalone"),
    ("Engro_Corporation_Official_Financial_Data_2019_2024.xlsx", "Engro Corporation Limited", "ENGRO", "Conglomerate", "Consolidated"),
    ("Lucky_Cement_Official_Consolidated_Financial_Data_2020_2025.xlsx", "Lucky Cement Limited", "LUCK", "Cement Manufacturing", "Consolidated"),
    ("Century_Paper_Official_Financial_Highlights_2020_2025.xlsx", "Century Paper & Board Mills Limited", "CEPB", "Paper & Board Manufacturing", "Standalone"),
]

def main():
    conn = MySQLdb.connect(**DB)
    cur = conn.cursor()
    total = 0
    try:
        for filename, company, ticker, industry, basis in FILES:
            path = ROOT / "data" / filename
            if not path.exists():
                raise FileNotFoundError(f"Missing dataset workbook: {path}")
            book = pd.ExcelFile(path)
            sheet = None
            for candidate in book.sheet_names:
                cols = {str(c).strip().lower() for c in pd.read_excel(path, sheet_name=candidate, nrows=0).columns}
                if {"financial_year", "metric_name", "metric_value", "metric_category", "unit"}.issubset(cols):
                    sheet = candidate
                    break
            if sheet is None:
                raise ValueError(f"No financial data sheet found in {filename}")
            df = pd.read_excel(path, sheet_name=sheet)
            df.columns = [str(c).strip().lower() for c in df.columns]
            if "source" not in df.columns:
                df["source"] = ""
            if "statement_type" not in df.columns:
                df["statement_type"] = "Annual"
            df["metric_value"] = pd.to_numeric(df["metric_value"], errors="coerce")
            df = df.dropna(subset=["financial_year", "metric_name", "metric_value"])
            cur.execute("""
                INSERT INTO companies (company_name,ticker_symbol,industry,country,currency)
                VALUES (%s,%s,%s,%s,'PKR')
                ON DUPLICATE KEY UPDATE ticker_symbol=VALUES(ticker_symbol),
                industry=VALUES(industry), country=VALUES(country), currency='PKR'
            """, (company,ticker,industry,"Pakistan"))
            cur.execute("SELECT company_id FROM companies WHERE company_name=%s", (company,))
            company_id = cur.fetchone()[0]
            company_count = 0
            for (year, stype), group in df.groupby(["financial_year", "statement_type"], dropna=False):
                year = int(float(year))
                period_end = f"{year}-06-30"
                stype = str(stype).strip() if pd.notna(stype) else "Annual"
                cur.execute("""
                    INSERT INTO financial_periods
                    (company_id,period_start,period_end,statement_type,statement_basis,source_file)
                    VALUES (%s,NULL,%s,%s,%s,%s)
                    ON DUPLICATE KEY UPDATE source_file=VALUES(source_file)
                """, (company_id,period_end,stype,basis,filename))
                cur.execute("""SELECT period_id FROM financial_periods
                    WHERE company_id=%s AND period_end=%s AND statement_type=%s AND statement_basis=%s""",
                    (company_id,period_end,stype,basis))
                period_id = cur.fetchone()[0]
                # Re-import is deterministic: replace metrics only for this source period.
                cur.execute("DELETE FROM financial_metrics WHERE period_id=%s", (period_id,))
                rows = []
                for _, row in group.iterrows():
                    src = "" if pd.isna(row.get("source")) else str(row.get("source")).strip()
                    rows.append((period_id,str(row["metric_name"]).strip(),float(row["metric_value"]),
                                 str(row["metric_category"]).strip(),str(row["unit"]).strip(),src or None))
                cur.executemany("""
                    INSERT INTO financial_metrics
                    (period_id,metric_name,metric_value,metric_category,unit,source_reference)
                    VALUES (%s,%s,%s,%s,%s,%s)
                """, rows)
                company_count += len(rows)
            total += company_count
            print(f"{company}: imported {company_count} metric records")
        conn.commit()
        cur.execute("""SELECT COUNT(*) FROM financial_metrics fm
            JOIN financial_periods fp ON fp.period_id=fm.period_id
            JOIN companies c ON c.company_id=fp.company_id
            WHERE c.company_name IN (%s,%s,%s,%s,%s)""",
            tuple(x[1] for x in FILES))
        actual = cur.fetchone()[0]
        print(f"\\nIMPORT COMPLETE — {actual} financial metric records in MySQL.")
        if actual != 522:
            print("WARNING: expected 522 records; check the workbook contents and import output above.")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()

if __name__ == "__main__":
    main()

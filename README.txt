# CashFlow Sentinel AI — Complete Project

## Included
- Your current Flask application and existing financial-analysis workflow.
- Financial Intelligence page with trend insights, Isolation Forest and indicator explanations.
- MySQL schema for companies, financial periods, financial metrics and supporting tables.
- Original five company Excel workbooks, containing the full 522-record dataset.
- One-command dataset importer (`import_data.py`).
- Dashboard chart, company management, upload and stress-screening pages.
- Company comparison, what-if simulator, local financial assistant and threshold alerts.

## Dataset
The included source workbooks are the original files for:
- Pakistan State Oil (PSO)
- Pakistan Cables Limited
- Engro Corporation Limited
- Lucky Cement Limited
- Century Paper & Board Mills Limited

The importer reads all five workbooks and reports the imported row count. It does not create fake financial figures.

## Windows setup
1. Install Python 3.11 or 3.12, MySQL Server and MySQL Workbench.
2. Extract this ZIP.
3. Open the extracted `CashFlow_Sentinel_AI_Complete` folder in VS Code.
4. Copy `.env.example` to `.env`, then enter your own local MySQL password in `MYSQL_PASSWORD`.
5. In MySQL Workbench, open and execute `database.sql`.
6. Open the VS Code terminal in the project folder and run:

   ```bat
   py -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   python import_data.py
   python app.py
   ```

7. Open http://127.0.0.1:5000/

If `mysqlclient` fails to install on Windows, install the Microsoft C++ Build Tools and retry, or use a compatible Python/MySQL setup.

## Important
- `import_data.py` is repeatable: for the same company/year it replaces that period's metric rows with the workbook's original rows.
- Do not run the importer against a database containing other custom records without first backing up the database.
- The model detects unusual patterns; it does not predict bankruptcy or guarantee future financial health.
- Explainable indicator comparisons are historical-range comparisons, not causal explanations or SHAP feature attribution.
- The Flask application reads DB settings from `.env`. Never share your `.env` file.

## Additional modules
- `/compare` compares each company's latest available ratios; N/A values remain visible when data is missing.
- `/what-if` applies illustrative percentage changes to selected indicators; it is not a forecast.
- `/assistant` provides local rule-based explanations and does not call an external AI API.
- `/alerts` lists latest-period rule-threshold alerts.

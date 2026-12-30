
import os
import re
import uuid
from datetime import date

import pandas as pd
from flask import Flask, render_template, request, redirect
from flask_mysqldb import MySQL
from werkzeug.utils import secure_filename

from ml_model import detect_financial_anomaly


from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv('FLASK_SECRET_KEY', 'change-this-local-secret-key')

# --------------------------------------------------
# MYSQL CONNECTION
# --------------------------------------------------

app.config['MYSQL_HOST'] = os.getenv('MYSQL_HOST', '127.0.0.1')
app.config['MYSQL_PORT'] = int(os.getenv('MYSQL_PORT', '3306'))
app.config['MYSQL_USER'] = os.getenv('MYSQL_USER', 'root')

app.config['MYSQL_PASSWORD'] = os.getenv('MYSQL_PASSWORD', '')

app.config['MYSQL_DB'] = os.getenv('MYSQL_DB', 'cashflow_sentinel')

mysql = MySQL(app)

ALLOWED_EXTENSIONS = {'csv', 'xlsx'}


# --------------------------------------------------
# GENERAL HELPERS
# --------------------------------------------------

def allowed_file(filename):
    return (
        '.' in filename
        and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def normalize(name):
    return ''.join(
        ch.lower() for ch in str(name) if ch.isalnum()
    )


def get_value(data, *names):
    for name in names:
        key = normalize(name)
        if key in data:
            return data[key]
    return None


def divide(a, b):
    if a is not None and b not in (None, 0):
        return a / b
    return None


def get_period_end(value):
    if pd.isna(value):
        raise ValueError("A financial year is missing.")

    value = str(value).strip()

    if re.fullmatch(r'\d{4}', value):
        return date(int(value), 6, 30)

    match = re.fullmatch(r'(\d{4})-(\d{2}|\d{4})', value)

    if match:
        ending = match.group(2)

        year = (
            int(ending)
            if len(ending) == 4
            else int(match.group(1)[:2] + ending)
        )

        return date(year, 6, 30)

    parsed = pd.to_datetime(value, errors='coerce')

    if pd.isna(parsed):
        raise ValueError(
            f"Invalid financial year/date: {value}. "
            "Use YYYY or YYYY-MM-DD."
        )

    return parsed.date()


def load_period_data(cursor, period_id):
    cursor.execute("""
        SELECT metric_name, metric_value
        FROM financial_metrics
        WHERE period_id = %s
    """, (period_id,))

    rows = cursor.fetchall()

    return {
        normalize(name): float(value)
        for name, value in rows
        if value is not None
    }


# --------------------------------------------------
# CALCULATE FINANCIAL INDICATORS
# --------------------------------------------------

def calculate_financial_indicators(cursor, period_id, period_end,
                                   company_id=None):

    data = load_period_data(cursor, period_id)

    current_assets = get_value(
        data,
        'Current assets',
        'Total Current Assets'
    )

    current_liabilities = get_value(
        data,
        'Current liabilities',
        'Total Current Liabilities'
    )

    equity = get_value(
        data,
        "Shareholders' equity",
        'Shareholders Funds Equity'
    )

    non_current_assets = get_value(
        data,
        'Non-current assets',
        'Total Non-current Assets'
    )

    non_current_liabilities = get_value(
        data,
        'Non-current liabilities',
        'Total Non-current Liabilities'
    )

    net_sales = get_value(
        data,
        'Net sales',
        'Sales',
        'Net Revenue',
        'Sales - Net'
    )

    profit = get_value(
        data,
        'Profit after tax',
        'Profit After Tax',
        'Profit / (Loss) After Tax',
        'Net Profit'
    )

    operating_profit = get_value(
        data,
        'Operating Profit',
        'Operating profit',
        'EBIT',
        'EBIT before Share of JV'
    )

    operating_cash = get_value(
        data,
        'Net cash from operating activities',
        'Net Cash Flow from Operating Activities'
    )

    # Current Ratio
    current_ratio = divide(
        current_assets,
        current_liabilities
    )

    # Working Capital
    working_capital = get_value(
        data,
        'Net Current Assets Working Capital',
        'Net Current Assets / Working Capital'
    )

    if working_capital is None:
        if (
            current_assets is not None
            and current_liabilities is not None
        ):
            working_capital = current_assets - current_liabilities

    # Net Profit Margin
    net_profit_margin = get_value(
        data,
        'Net profit to sales'
    )

    if net_profit_margin is None:
        ratio = divide(profit, net_sales)

        if ratio is not None:
            net_profit_margin = ratio * 100

    # Debt-to-Equity
    if (
        current_liabilities is not None
        and non_current_liabilities is not None
    ):
        total_liabilities = (
            current_liabilities + non_current_liabilities
        )

        debt_equity = divide(
            total_liabilities,
            equity
        )
    else:
        debt_equity = None

    # Return on Assets
    total_assets = get_value(
        data,
        'Total assets',
        'Total Assets'
    )

    if total_assets is None:
        if (
            current_assets is not None
            and non_current_assets is not None
        ):
            total_assets = current_assets + non_current_assets

    roa = divide(profit, total_assets)

    if roa is not None:
        roa = roa * 100

    # Operating Cash Flow Ratio
    operating_cash_ratio = divide(
        operating_cash,
        current_liabilities
    )

    # Operating Ratio
    operating_ratio = None

    if (
        net_sales is not None
        and operating_profit is not None
        and net_sales > 0
    ):
        operating_ratio = (
            (net_sales - operating_profit) / net_sales
        ) * 100

    result = {
        'year': period_end.year,
        'current_ratio': current_ratio,
        'working_capital': working_capital,
        'net_profit_margin': net_profit_margin,
        'debt_equity': debt_equity,
        'roa': roa,
        'operating_cash_ratio': operating_cash_ratio,
        'operating_ratio': operating_ratio
    }

    if company_id is not None:
        result['company_id'] = company_id

    result['period_id'] = period_id

    return result


# --------------------------------------------------
# AUTOMATIC FINANCIAL TREND ANALYSIS
# --------------------------------------------------

def build_trend_insights(results):

    metrics = [
        {
            'key': 'net_profit_margin',
            'title': 'Net Profit Margin',
            'higher_better': True
        },
        {
            'key': 'operating_ratio',
            'title': 'Operating Ratio',
            'higher_better': False
        },
        {
            'key': 'current_ratio',
            'title': 'Current Ratio',
            'higher_better': True
        },
        {
            'key': 'working_capital',
            'title': 'Working Capital',
            'higher_better': True
        },
        {
            'key': 'debt_equity',
            'title': 'Debt-to-Equity',
            'higher_better': False
        },
        {
            'key': 'roa',
            'title': 'Return on Assets',
            'higher_better': True
        },
        {
            'key': 'operating_cash_ratio',
            'title': 'Operating Cash Flow Ratio',
            'higher_better': True
        }
    ]

    insights = []

    results = sorted(results, key=lambda item: item['year'])

    for metric in metrics:

        available = [
            item for item in results
            if item[metric['key']] is not None
        ]

        if len(available) < 2:

            latest_value = (
                round(available[-1][metric['key']], 2)
                if available else 'N/A'
            )

            insights.append({
                'title': metric['title'],
                'message': (
                    'Not enough historical data to identify a trend. '
                    'At least two years of available data are required.'
                ),
                'status': 'neutral',
                'first_value': 'N/A',
                'latest_value': latest_value,
                'first_year': None,
                'latest_year': (
                    available[-1]['year'] if available else None
                )
            })

            continue

        first = available[0][metric['key']]
        latest = available[-1][metric['key']]

        first_year = available[0]['year']
        latest_year = available[-1]['year']

        if latest == first:
            status = 'neutral'
            message = (
                f"{metric['title']} remained stable between "
                f"{first_year} and {latest_year}."
            )

        elif metric['higher_better']:

            if latest > first:
                status = 'positive'
                message = (
                    f"{metric['title']} increased from "
                    f"{first:.2f} to {latest:.2f}. "
                    "This is generally a positive trend."
                )
            else:
                status = 'warning'
                message = (
                    f"{metric['title']} decreased from "
                    f"{first:.2f} to {latest:.2f}. "
                    "This may indicate financial pressure."
                )

        else:

            if latest < first:
                status = 'positive'
                message = (
                    f"{metric['title']} decreased from "
                    f"{first:.2f} to {latest:.2f}. "
                    "This is generally a positive trend."
                )
            else:
                status = 'warning'
                message = (
                    f"{metric['title']} increased from "
                    f"{first:.2f} to {latest:.2f}. "
                    "This may indicate increased financial pressure."
                )

        if metric['key'] == 'net_profit_margin' and latest < 0:
            status = 'warning'
            message += " The latest profit margin is negative."

        elif metric['key'] == 'current_ratio' and latest < 1:
            status = 'warning'
            message += " The current ratio is below 1."

        elif metric['key'] == 'working_capital' and latest < 0:
            status = 'warning'
            message += " Working capital is negative."

        elif metric['key'] == 'roa' and latest < 0:
            status = 'warning'
            message += " Return on assets is negative."

        elif (
            metric['key'] == 'operating_cash_ratio'
            and latest < 0
        ):
            status = 'warning'
            message += " The operating cash flow ratio is negative."

        insights.append({
            'title': metric['title'],
            'message': message,
            'status': status,
            'first_value': round(first, 2),
            'latest_value': round(latest, 2),
            'first_year': first_year,
            'latest_year': latest_year
        })

    return insights


# --------------------------------------------------
# OVERALL RULE-BASED FINANCIAL STRESS ASSESSMENT
# --------------------------------------------------

def build_overall_assessment(results):

    if not results:
        return {
            'status': 'Insufficient Data',
            'risk_count': 0,
            'available_count': 0,
            'summary': 'No financial data is available.',
            'reasons': []
        }

    latest = sorted(
        results,
        key=lambda item: item['year']
    )[-1]

    risk_count = 0
    available_count = 0
    reasons = []

    checks = [
        (
            'net_profit_margin',
            lambda value: value < 0,
            'The latest net profit margin is negative.'
        ),
        (
            'current_ratio',
            lambda value: value < 1,
            'The current ratio is below 1.'
        ),
        (
            'working_capital',
            lambda value: value < 0,
            'Working capital is negative.'
        ),
        (
            'debt_equity',
            lambda value: value > 2,
            'Debt-to-equity is above 2.'
        ),
        (
            'roa',
            lambda value: value < 0,
            'Return on Assets is negative.'
        ),
        (
            'operating_cash_ratio',
            lambda value: value < 1,
            'Operating cash flow ratio is below 1.'
        ),
        (
            'operating_ratio',
            lambda value: value > 95,
            'Operating ratio is above 95%.'
        )
    ]

    for key, condition, explanation in checks:
        value = latest.get(key)

        if value is not None:
            available_count += 1

            if condition(value):
                risk_count += 1
                reasons.append(explanation)

    if available_count < 2:
        status = 'Insufficient Data'
        summary = (
            'There are not enough available indicators for '
            'a meaningful assessment.'
        )

    elif risk_count >= 3:
        status = 'High Financial Stress'
        summary = (
            'Several available indicators show potential '
            'financial pressure and require further review.'
        )

    elif risk_count >= 1:
        status = 'Moderate Financial Stress'
        summary = (
    'Some available indicators show warning signs. '
    "The company's financial position should be monitored."
)

    else:
        status = 'Low Financial Stress'
        summary = (
            'No warning thresholds were crossed among the '
            'available indicators.'
        )

    if not reasons and available_count >= 2:
        reasons.append(
            'No warning thresholds were crossed among the '
            'available indicators in the latest period.'
        )

    return {
        'status': status,
        'risk_count': risk_count,
        'available_count': available_count,
        'summary': summary,
        'reasons': reasons
    }


# --------------------------------------------------
# DASHBOARD
# --------------------------------------------------

@app.route('/')
def home():

    cursor = mysql.connection.cursor()

    cursor.execute("""
        SELECT COUNT(fm.metric_id)
        FROM companies c
        JOIN financial_periods fp
            ON c.company_id = fp.company_id
        JOIN financial_metrics fm
            ON fp.period_id = fm.period_id
        WHERE c.company_name != 'Test Company'
    """)

    total_records = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*)
        FROM companies
        WHERE company_name != 'Test Company'
    """)

    total_companies = cursor.fetchone()[0]

    cursor.execute("""
        SELECT
            c.company_name,
            COUNT(fm.metric_id) AS total_records
        FROM companies c
        JOIN financial_periods fp
            ON c.company_id = fp.company_id
        JOIN financial_metrics fm
            ON fp.period_id = fm.period_id
        WHERE c.company_name != 'Test Company'
        GROUP BY c.company_id, c.company_name
        ORDER BY total_records DESC
    """)

    company_stats = cursor.fetchall()

    cursor.execute("""
        SELECT
            MIN(YEAR(fp.period_end)),
            MAX(YEAR(fp.period_end))
        FROM financial_periods fp
        JOIN companies c
            ON fp.company_id = c.company_id
        WHERE c.company_name != 'Test Company'
    """)

    year_range = cursor.fetchone()

    start_year = year_range[0]
    end_year = year_range[1]
    latest_year = end_year if end_year is not None else 'N/A'

    cursor.close()

    return render_template(
        'index.html',
        total_records=total_records,
        total_companies=total_companies,
        company_stats=company_stats,
        start_year=start_year,
        end_year=end_year,
        latest_year=latest_year
    )


# --------------------------------------------------
# COMPANY REGISTRATION
# --------------------------------------------------

@app.route('/companies', methods=['GET', 'POST'])
def companies():

    message = ""

    if request.method == 'POST':

        name = request.form['company_name'].strip()
        ticker = request.form['ticker_symbol'].strip()
        industry = request.form['industry'].strip()
        country = request.form['country'].strip()
        currency = request.form['currency'].strip()

        cursor = mysql.connection.cursor()

        cursor.execute("""
            INSERT INTO companies
            (company_name, ticker_symbol, industry, country, currency)
            VALUES (%s, %s, %s, %s, %s)
        """, (name, ticker, industry, country, currency))

        mysql.connection.commit()
        cursor.close()

        return redirect('/companies?success=1')

    cursor = mysql.connection.cursor()

    cursor.execute("""
        SELECT *
        FROM companies
        ORDER BY company_id DESC
    """)

    company_list = cursor.fetchall()
    cursor.close()

    if request.args.get('success'):
        message = "Company saved successfully!"

    return render_template(
        'companies.html',
        companies=company_list,
        message=message
    )


# --------------------------------------------------
# FINANCIAL DATA UPLOAD
# --------------------------------------------------

@app.route('/upload', methods=['GET', 'POST'])
def upload():

    cursor = mysql.connection.cursor()

    cursor.execute("""
        SELECT company_id, company_name
        FROM companies
        ORDER BY company_name
    """)

    company_list = cursor.fetchall()
    cursor.close()

    if request.method == 'POST':

        company_id = request.form.get('company_id')

        statement_basis = request.form.get(
            'statement_basis', 'Consolidated'
        )

        uploaded_file = request.files.get('financial_file')

        if not company_id:
            return "Please select a company."

        if not uploaded_file or not uploaded_file.filename:
            return "Please select an Excel or CSV file."

        if not allowed_file(uploaded_file.filename):
            return "Only CSV and XLSX files are supported."

        filename = secure_filename(uploaded_file.filename)
        saved_name = str(uuid.uuid4()) + "_" + filename

        os.makedirs('uploads', exist_ok=True)

        file_path = os.path.join('uploads', saved_name)
        uploaded_file.save(file_path)

        cursor = None

        try:
            if filename.lower().endswith('.csv'):
                df = pd.read_csv(file_path)
            else:
                df = pd.read_excel(file_path)

            df.columns = df.columns.str.strip().str.lower()

            required = [
                'financial_year',
                'metric_name',
                'metric_value',
                'metric_category',
                'unit'
            ]

            missing = [
                column for column in required
                if column not in df.columns
            ]

            if missing:
                raise ValueError(
                    "Missing Excel columns: " + ", ".join(missing)
                )

            if 'statement_type' not in df.columns:
                df['statement_type'] = request.form.get(
                    'statement_type', 'Annual'
                )

            if 'source' not in df.columns:
                df['source'] = ''

            df['statement_type'] = (
                df['statement_type']
                .fillna('Annual')
                .astype(str)
                .str.strip()
            )

            df['metric_value'] = pd.to_numeric(
                df['metric_value'],
                errors='coerce'
            )

            if df['metric_value'].isna().any():
                raise ValueError(
                    "Some metric values are empty or not numeric."
                )

            if df['metric_name'].isna().any():
                raise ValueError("Some metric names are missing.")

            df['period_end'] = df['financial_year'].apply(
                get_period_end
            )

            cursor = mysql.connection.cursor()

            for (period_end, statement_type), group in df.groupby(
                ['period_end', 'statement_type']
            ):

                statement_type = str(statement_type).strip()

                cursor.execute("""
                    SELECT period_id
                    FROM financial_periods
                    WHERE company_id = %s
                    AND period_end = %s
                    AND statement_type = %s
                    AND statement_basis = %s
                """, (
                    company_id,
                    period_end,
                    statement_type,
                    statement_basis
                ))

                existing = cursor.fetchone()

                if existing:
                    period_id = existing[0]

                    cursor.execute("""
                        DELETE FROM financial_metrics
                        WHERE period_id = %s
                    """, (period_id,))

                    cursor.execute("""
                        UPDATE financial_periods
                        SET source_file = %s
                        WHERE period_id = %s
                    """, (saved_name, period_id))

                else:
                    cursor.execute("""
                        INSERT INTO financial_periods
                        (
                            company_id,
                            period_start,
                            period_end,
                            statement_type,
                            statement_basis,
                            source_file
                        )
                        VALUES (%s, NULL, %s, %s, %s, %s)
                    """, (
                        company_id,
                        period_end,
                        statement_type,
                        statement_basis,
                        saved_name
                    ))

                    period_id = cursor.lastrowid

                for _, row in group.iterrows():

                    source = str(row['source']).strip()

                    if source.lower() == 'nan':
                        source = ''

                    cursor.execute("""
                        INSERT INTO financial_metrics
                        (
                            period_id,
                            metric_name,
                            metric_value,
                            metric_category,
                            unit,
                            source_reference
                        )
                        VALUES (%s, %s, %s, %s, %s, %s)
                    """, (
                        period_id,
                        str(row['metric_name']).strip(),
                        float(row['metric_value']),
                        str(row['metric_category']).strip(),
                        str(row['unit']).strip(),
                        source if source else None
                    ))

            mysql.connection.commit()
            cursor.close()

            return """
                <h2>Financial data imported successfully!</h2>
                <p>Your financial figures have been saved in MySQL.</p>
                <a href="/">Back to Dashboard</a>
            """

        except Exception as error:
            mysql.connection.rollback()

            if cursor:
                cursor.close()

            return (
                "<h2>Upload failed</h2><p>"
                + str(error)
                + "</p><a href='/upload'>Try again</a>"
            )

    return render_template(
        'upload.html',
        companies=company_list
    )


# --------------------------------------------------
# FINANCIAL ANALYSIS + MACHINE LEARNING
# --------------------------------------------------

@app.route('/analysis')
def analysis():

    cursor = mysql.connection.cursor()

    cursor.execute("""
        SELECT company_id, company_name
        FROM companies
        WHERE company_name != 'Test Company'
        ORDER BY company_name
    """)

    company_list = cursor.fetchall()

    if not company_list:
        cursor.close()
        return "Please register a real company first."

    selected_id = request.args.get(
        'company_id', str(company_list[0][0])
    )

    valid_ids = [str(company[0]) for company in company_list]

    if selected_id not in valid_ids:
        selected_id = str(company_list[0][0])

    # Get all historical periods for the selected company.
    cursor.execute("""
        SELECT period_id, period_end
        FROM financial_periods
        WHERE company_id = %s
        ORDER BY period_end, period_id
    """, (selected_id,))

    periods = cursor.fetchall()

    results = []

    for period_id, period_end in periods:
        results.append(
            calculate_financial_indicators(
                cursor,
                period_id,
                period_end,
                selected_id
            )
        )

    results.sort(key=lambda item: (item['year'], item['period_id']))

    # Build a training dataset using historical periods
    # from all registered companies.
    all_company_ids = [company[0] for company in company_list]
    ml_history = []

    for company_id in all_company_ids:

        cursor.execute("""
            SELECT period_id, period_end
            FROM financial_periods
            WHERE company_id = %s
            ORDER BY period_end, period_id
        """, (company_id,))

        company_periods = cursor.fetchall()

        for period_id, period_end in company_periods:

            row = calculate_financial_indicators(
                cursor,
                period_id,
                period_end,
                company_id
            )

            ml_history.append(row)

    # Latest period of the selected company.
    latest_result = results[-1] if results else None

    # Exclude the selected company's latest period from training.
    # This helps the model assess it as an unseen period.
    training_rows = [
        row for row in ml_history
        if not (
            latest_result
            and str(row['company_id']) == str(selected_id)
            and row['period_id'] == latest_result['period_id']
        )
    ]

    # Run anomaly detection.
    ml_result = detect_financial_anomaly(
        training_rows,
        latest_result
    )

    trend_insights = build_trend_insights(results)

    overall_assessment = build_overall_assessment(results)

    cursor.close()

    return render_template(
        'analysis.html',
        companies=company_list,
        results=results,
        selected_id=str(selected_id),
        trend_insights=trend_insights,
        overall_assessment=overall_assessment,
        ml_result=ml_result
    )


# --------------------------------------------------
# FINANCIAL STRESS ANALYSIS
# --------------------------------------------------

@app.route('/stress')
def stress():

    cursor = mysql.connection.cursor()

    cursor.execute("""
        SELECT company_id, company_name
        FROM companies
        WHERE company_name != 'Test Company'
        ORDER BY company_name
    """)

    companies = cursor.fetchall()

    if not companies:
        cursor.close()
        return "No companies registered."

    selected_id = request.args.get(
        'company_id', str(companies[0][0])
    )

    valid_ids = [str(company[0]) for company in companies]

    if selected_id not in valid_ids:
        selected_id = str(companies[0][0])

    cursor.execute("""
        SELECT period_id, period_end
        FROM financial_periods
        WHERE company_id = %s
        ORDER BY period_end, period_id
    """, (selected_id,))

    periods = cursor.fetchall()
    results = []

    for period_id, period_end in periods:

        data = load_period_data(cursor, period_id)

        current_assets = get_value(
            data,
            'Current assets',
            'Total Current Assets'
        )

        current_liabilities = get_value(
            data,
            'Current liabilities',
            'Total Current Liabilities'
        )

        working_capital = get_value(
            data,
            'Net Current Assets Working Capital',
            'Net Current Assets / Working Capital'
        )

        profit = get_value(
            data,
            'Profit after tax',
            'Profit After Tax',
            'Profit / (Loss) After Tax',
            'Net Profit'
        )

        sales = get_value(
            data,
            'Net sales',
            'Sales',
            'Net Revenue',
            'Sales - Net'
        )

        cash_flow = get_value(
            data,
            'Net cash from operating activities',
            'Net Cash Flow from Operating Activities'
        )

        if working_capital is None:
            if (
                current_assets is not None
                and current_liabilities is not None
            ):
                working_capital = current_assets - current_liabilities

        warnings = []
        unavailable = []

        if (
            current_assets is not None
            and current_liabilities is not None
        ):
            if current_liabilities > 0:
                ratio = current_assets / current_liabilities

                if ratio < 1:
                    warnings.append(
                        "Low liquidity: current ratio below 1."
                    )
            else:
                unavailable.append(
                    "Current ratio: invalid or zero liabilities."
                )
        else:
            unavailable.append(
                "Current ratio: insufficient data."
            )

        if working_capital is not None:
            if working_capital < 0:
                warnings.append("Negative working capital.")
        else:
            unavailable.append("Working capital: unavailable.")

        if profit is not None:
            if profit < 0:
                warnings.append("The company reported a net loss.")
        else:
            unavailable.append("Profitability: unavailable.")

        if (
            profit is not None
            and sales is not None
            and sales > 0
        ):
            margin = (profit / sales) * 100

            if margin < 0:
                warnings.append("Negative net profit margin.")
        else:
            unavailable.append(
                "Net profit margin: insufficient data."
            )

        if cash_flow is not None:
            if cash_flow < 0:
                warnings.append("Negative operating cash flow.")
        else:
            unavailable.append(
                "Operating cash flow: unavailable."
            )

        if warnings:
            status = "Financial warning"
        elif unavailable:
            status = "Insufficient data for complete assessment"
        else:
            status = "No rule-based warning detected"

        results.append({
            'year': period_end.year,
            'status': status,
            'warnings': warnings,
            'unavailable': unavailable
        })

    cursor.close()

    return render_template(
        'stress.html',
        companies=companies,
        results=results,
        selected_id=str(selected_id)
    )


# --------------------------------------------------
# RUN APPLICATION
# --------------------------------------------------



# --------------------------------------------------
# COMPANY COMPARISON
# --------------------------------------------------
@app.route('/compare')
def compare():
    cursor = mysql.connection.cursor()
    cursor.execute("""
        SELECT company_id, company_name FROM companies
        WHERE company_name != 'Test Company' ORDER BY company_name
    """)
    company_list = cursor.fetchall()
    comparison = []
    for company_id, company_name in company_list:
        cursor.execute("""
            SELECT period_id, period_end FROM financial_periods
            WHERE company_id=%s ORDER BY period_end DESC, period_id DESC LIMIT 1
        """, (company_id,))
        latest = cursor.fetchone()
        if latest:
            row = calculate_financial_indicators(cursor, latest[0], latest[1], company_id)
            row['company_name'] = company_name
            comparison.append(row)
    cursor.close()
    return render_template('compare.html', comparison=comparison)


# --------------------------------------------------
# WHAT-IF FINANCIAL SIMULATOR
# --------------------------------------------------
@app.route('/what-if', methods=['GET', 'POST'])
def what_if():
    cursor = mysql.connection.cursor()
    cursor.execute("""
        SELECT company_id, company_name FROM companies
        WHERE company_name != 'Test Company' ORDER BY company_name
    """)
    company_list = cursor.fetchall()
    selected_id = request.values.get('company_id', str(company_list[0][0]) if company_list else '')
    latest = None
    scenario = None
    if selected_id and str(selected_id) in [str(c[0]) for c in company_list]:
        cursor.execute("""
            SELECT period_id, period_end FROM financial_periods
            WHERE company_id=%s ORDER BY period_end DESC, period_id DESC LIMIT 1
        """, (selected_id,))
        period = cursor.fetchone()
        if period:
            latest = calculate_financial_indicators(cursor, period[0], period[1], selected_id)
            if request.method == 'POST':
                profit_change = float(request.form.get('profit_change', 0) or 0)
                sales_change = float(request.form.get('sales_change', 0) or 0)
                wc_change = float(request.form.get('wc_change', 0) or 0)
                margin = latest.get('net_profit_margin')
                operating_ratio = latest.get('operating_ratio')
                working_capital = latest.get('working_capital')
                scenario = {
                    'net_profit_margin': round(margin * (1 + profit_change/100), 2) if margin is not None else None,
                    'operating_ratio': round(operating_ratio * (1 + sales_change/100), 2) if operating_ratio is not None else None,
                    'working_capital': round(working_capital * (1 + wc_change/100), 2) if working_capital is not None else None,
                    'profit_change': profit_change,
                    'sales_change': sales_change,
                    'wc_change': wc_change
                }
    cursor.close()
    return render_template('what_if.html', companies=company_list, selected_id=str(selected_id),
                        latest=latest, scenario=scenario)



# --------------------------------------------------

# --------------------------------------------------
# FINANCIAL ASSISTANT
# --------------------------------------------------

@app.route('/assistant', methods=['GET', 'POST'])
def assistant():

    question = ''
    answer = ''

    if request.method == 'POST':

        question = request.form.get('question', '').strip()
        q = question.lower()

        if not question:
            answer = "Please enter a financial question."

        elif 'current ratio' in q:
            answer = (
                "Current Ratio measures a company's ability to pay "
                "its short-term liabilities using its current assets. "
                "Formula: Current Assets / Current Liabilities. "
                "A ratio above 1 generally indicates that current assets "
                "exceed current liabilities."
            )

        elif 'working capital' in q:
            answer = (
                "Working Capital measures the difference between "
                "Current Assets and Current Liabilities. "
                "Formula: Current Assets - Current Liabilities. "
                "Positive working capital generally indicates that "
                "a company has more current assets than current liabilities."
            )

        elif 'net profit margin' in q or 'profit margin' in q:
            answer = (
                "Net Profit Margin measures how much net profit a company "
                "earns from its sales. Formula: (Profit After Tax / Net Sales) "
                "* 100. A negative margin indicates a net loss."
            )

        elif 'debt' in q and ('equity' in q or 'ratio' in q):
            answer = (
                "Debt-to-Equity Ratio measures a company's financial "
                "leverage. Formula: Total Liabilities / Shareholders' Equity. "
                "A higher ratio can indicate greater financial risk."
            )

        elif 'isolation forest' in q:
            answer = (
                "Isolation Forest is an unsupervised machine learning "
                "algorithm used for anomaly detection. In CashFlow Sentinel AI, "
                "it helps identify unusual financial patterns compared with "
                "historical financial data."
            )

        elif 'roa' in q or 'return on assets' in q:
            answer = (
                "Return on Assets (ROA) measures how efficiently a company "
                "uses its assets to generate profit. Formula: "
                "(Profit After Tax / Total Assets) * 100."
            )

        elif 'why' in q and ('n/a' in q or 'na' in q):
            answer = (
                "N/A means the required financial information is unavailable "
                "or insufficient to calculate an indicator. The system does "
                "not replace missing financial values with zero or invented data."
            )

        elif 'show' in q and 'compan' in q:
            cursor = mysql.connection.cursor()

            cursor.execute("""
                SELECT company_name
                FROM companies
                WHERE company_name != 'Test Company'
                ORDER BY company_name
            """)

            companies = cursor.fetchall()
            cursor.close()

            if companies:
                answer = (
                    "Registered companies: "
                    + ", ".join(str(row[0]) for row in companies)
                )
            else:
                answer = "No companies are currently registered."

        elif 'stress' in q:
            answer = (
                "Financial stress assessment checks available indicators "
                "such as Net Profit Margin, Current Ratio, Working Capital, "
                "Debt-to-Equity, Return on Assets, Operating Cash Flow and "
                "Operating Ratio. Missing indicators result in an incomplete "
                "assessment rather than an assumed healthy result. "
                "Open the Stress Assessment page to review company-specific results."
            )

        elif 'company' in q:
            cursor = mysql.connection.cursor()

            cursor.execute("""
                SELECT company_id, company_name
                FROM companies
                WHERE company_name != 'Test Company'
            """)

            companies = cursor.fetchall()
            matched_company = None

            for company_id, company_name in companies:
                if company_name.lower() in q:
                    matched_company = (company_id, company_name)
                    break

            if matched_company:
                company_id, company_name = matched_company

                cursor.execute("""
                    SELECT period_id, period_end
                    FROM financial_periods
                    WHERE company_id = %s
                    ORDER BY period_end DESC, period_id DESC
                    LIMIT 1
                """, (company_id,))

                period = cursor.fetchone()

                if period:
                    indicators = calculate_financial_indicators(
                        cursor,
                        period[0],
                        period[1],
                        company_id
                    )

                    answer = (
                        f"Latest available financial information for "
                        f"{company_name} ({indicators['year']}): "
                        f"Current Ratio: {indicators['current_ratio'] if indicators['current_ratio'] is not None else 'N/A'}, "
                        f"Working Capital: {indicators['working_capital'] if indicators['working_capital'] is not None else 'N/A'}, "
                        f"Net Profit Margin: {indicators['net_profit_margin'] if indicators['net_profit_margin'] is not None else 'N/A'}%, "
                        f"Debt-to-Equity: {indicators['debt_equity'] if indicators['debt_equity'] is not None else 'N/A'}, "
                        f"ROA: {indicators['roa'] if indicators['roa'] is not None else 'N/A'}%."
                    )
                else:
                    answer = f"No financial periods are available for {company_name}."

            else:
                answer = (
                    "I could not identify that company. "
                    "Try asking 'Show my companies' to see registered companies."
                )

            cursor.close()

        else:
            answer = (
                "I can help explain financial indicators, financial stress, "
                "Isolation Forest, company records and missing values. "
                "Please try one of the suggested questions."
            )

    return render_template(
        'assistant.html',
        question=question,
        answer=answer
    )

# --------------------------------------------------
# AUTOMATIC FINANCIAL ALERTS
# --------------------------------------------------
@app.route('/alerts')
def alerts():
    cursor = mysql.connection.cursor()
    cursor.execute("""
        SELECT company_id, company_name FROM companies
        WHERE company_name != 'Test Company' ORDER BY company_name
    """)
    company_list = cursor.fetchall()
    alert_rows = []
    for company_id, company_name in company_list:
        cursor.execute("""
            SELECT period_id, period_end FROM financial_periods
            WHERE company_id=%s ORDER BY period_end DESC, period_id DESC LIMIT 1
        """, (company_id,))
        period = cursor.fetchone()
        if not period:
            continue
        row = calculate_financial_indicators(cursor, period[0], period[1], company_id)
        checks = [
            ('Net Profit Margin', row.get('net_profit_margin'), lambda v: v < 0, 'Negative net profit margin'),
            ('Current Ratio', row.get('current_ratio'), lambda v: v < 1, 'Current ratio is below 1'),
            ('Working Capital', row.get('working_capital'), lambda v: v < 0, 'Negative working capital'),
            ('Debt-to-Equity', row.get('debt_equity'), lambda v: v > 2, 'Debt-to-equity is above 2'),
            ('Operating Ratio', row.get('operating_ratio'), lambda v: v > 95, 'Operating ratio is above 95%')
        ]
        for label, value, condition, message in checks:
            if value is not None and condition(value):
                alert_rows.append({'company': company_name, 'year': row['year'],
                                'indicator': label, 'value': round(value, 2), 'message': message})
    cursor.close()
    return render_template('alerts.html', alerts=alert_rows)



if __name__ == '__main__':
    app.run(debug=True)

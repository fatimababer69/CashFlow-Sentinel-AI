import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import RobustScaler

FEATURES = [
    "net_profit_margin", "operating_ratio", "current_ratio",
    "working_capital", "debt_equity", "roa", "operating_cash_ratio"
]
LABELS = {
    "net_profit_margin": "Net Profit Margin",
    "operating_ratio": "Operating Ratio",
    "current_ratio": "Current Ratio",
    "working_capital": "Working Capital",
    "debt_equity": "Debt-to-Equity",
    "roa": "Return on Assets",
    "operating_cash_ratio": "Operating Cash Flow Ratio",
}
LOWER_RISK = {
    "net_profit_margin", "current_ratio", "working_capital",
    "roa", "operating_cash_ratio"
}
HIGHER_RISK = {"operating_ratio", "debt_equity"}

def _number(value):
    try:
        value = float(value)
        return value if np.isfinite(value) else np.nan
    except (TypeError, ValueError):
        return np.nan

def explain_indicators(history_rows, latest_row):
    explanations = []
    if not latest_row:
        return explanations
    history = pd.DataFrame(history_rows or [])
    for feature in FEATURES:
        latest = _number(latest_row.get(feature))
        if not np.isfinite(latest):
            continue
        historical = []
        if feature in history.columns:
            historical = [_number(v) for v in history[feature].tolist()]
            historical = [v for v in historical if np.isfinite(v)]
        if len(historical) < 5:
            explanations.append({
                "feature": feature, "label": LABELS[feature],
                "latest_value": round(latest, 4),
                "historical_median": round(float(np.median(historical)), 4) if historical else None,
                "movement": "Insufficient history",
                "is_unusual": False, "severity": "neutral",
                "explanation": "There are not enough historical observations to compare this indicator reliably."
            })
            continue
        q1, q3 = np.percentile(historical, [25, 75])
        iqr = q3 - q1
        lower = q1 - 1.5 * iqr
        upper = q3 + 1.5 * iqr
        if iqr == 0:
            mad = float(np.median(np.abs(np.array(historical) - np.median(historical))))
            spread = 3.0 * mad if mad else max(abs(float(np.median(historical))) * 0.05, 0.01)
            lower, upper = np.median(historical) - spread, np.median(historical) + spread
        unusual = latest < lower or latest > upper
        median = float(np.median(historical))
        movement = "Above historical range" if latest > upper else ("Below historical range" if latest < lower else "Within historical range")
        concerning = unusual and ((feature in LOWER_RISK and latest < lower) or (feature in HIGHER_RISK and latest > upper))
        severity = "warning" if concerning else ("unusual" if unusual else "normal")
        if not unusual:
            explanation = f"{LABELS[feature]} is within the observed historical range."
        elif concerning:
            explanation = f"{LABELS[feature]} is outside its historical range in a direction that may warrant review."
        else:
            explanation = f"{LABELS[feature]} is outside its historical range; the movement is not automatically negative."
        explanations.append({
            "feature": feature, "label": LABELS[feature],
            "latest_value": round(latest, 4),
            "historical_median": round(median, 4),
            "movement": movement, "is_unusual": bool(unusual),
            "severity": severity, "explanation": explanation
        })
    return explanations

def detect_financial_anomaly(history_rows, latest_row):
    empty = {
        "status": "insufficient_data", "is_anomaly": False,
        "message": "Not enough usable historical financial data for anomaly detection.",
        "anomaly_score": None, "training_periods": 0,
        "features_used": [], "model_name": "Isolation Forest",
        "explanations": [], "unusual_indicators": [],
        "explanation_summary": "Insufficient historical data for indicator comparisons."
    }
    try:
        if not latest_row:
            return empty
        frame = pd.DataFrame(history_rows or [])
        if frame.empty:
            return empty
        available = [f for f in FEATURES if f in frame.columns and pd.to_numeric(frame[f], errors="coerce").notna().sum() >= 3 and _number(latest_row.get(f)) == _number(latest_row.get(f))]
        if len(available) < 2:
            return empty
        X = frame[available].apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan)
        X = X.dropna(how="all")
        latest_values = pd.DataFrame([{f: _number(latest_row.get(f)) for f in available}])
        if len(X) < 10 or latest_values.notna().sum(axis=1).iloc[0] < 2:
            return empty
        model = Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", RobustScaler()),
            ("isolation_forest", IsolationForest(n_estimators=150, contamination=0.15, random_state=42))
        ])
        model.fit(X)
        prediction = int(model.predict(latest_values)[0])
        score = float(model.decision_function(latest_values)[0])
        explanations = explain_indicators(history_rows, latest_row)
        unusual = [x for x in explanations if x["is_unusual"]]
        status = "anomaly" if prediction == -1 else "normal"
        message = ("The model identified an unusual overall financial pattern." if prediction == -1
                   else "The model did not identify the latest financial indicators as an unusual overall pattern.")
        summary = (f"{len(unusual)} available indicator(s) fell outside their historical comparison range."
                   if unusual else "No available indicator was identified outside its historical range using the comparison method.")
        return {
            "status": status, "is_anomaly": prediction == -1,
            "message": message, "anomaly_score": round(score, 4),
            "training_periods": int(len(X)), "features_used": available,
            "model_name": "Isolation Forest", "explanations": explanations,
            "unusual_indicators": unusual, "explanation_summary": summary
        }
    except Exception as exc:
        result = dict(empty)
        result["message"] = "Anomaly detection could not be completed: " + str(exc)
        return result

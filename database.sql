CREATE DATABASE IF NOT EXISTS cashflow_sentinel CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE cashflow_sentinel;

CREATE TABLE IF NOT EXISTS companies (
  company_id INT AUTO_INCREMENT PRIMARY KEY,
  company_name VARCHAR(255) NOT NULL UNIQUE,
  ticker_symbol VARCHAR(50) NOT NULL DEFAULT '',
  industry VARCHAR(150) NOT NULL DEFAULT '',
  country VARCHAR(100) NOT NULL DEFAULT 'Pakistan',
  currency VARCHAR(20) NOT NULL DEFAULT 'PKR',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS financial_periods (
  period_id INT AUTO_INCREMENT PRIMARY KEY,
  company_id INT NOT NULL,
  period_start DATE NULL,
  period_end DATE NOT NULL,
  statement_type VARCHAR(50) NOT NULL DEFAULT 'Annual',
  statement_basis VARCHAR(50) NOT NULL DEFAULT 'Consolidated',
  source_file VARCHAR(255) NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_period_company FOREIGN KEY (company_id) REFERENCES companies(company_id) ON DELETE CASCADE,
  UNIQUE KEY uq_company_period (company_id, period_end, statement_type, statement_basis),
  INDEX idx_period_end (period_end)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS financial_metrics (
  metric_id BIGINT AUTO_INCREMENT PRIMARY KEY,
  period_id INT NOT NULL,
  metric_name VARCHAR(255) NOT NULL,
  metric_value DECIMAL(24,6) NULL,
  metric_category VARCHAR(100) NOT NULL DEFAULT '',
  unit VARCHAR(80) NOT NULL DEFAULT '',
  source_reference TEXT NULL,
  CONSTRAINT fk_metric_period FOREIGN KEY (period_id) REFERENCES financial_periods(period_id) ON DELETE CASCADE,
  INDEX idx_metric_period (period_id),
  INDEX idx_metric_name (metric_name)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS users (
  user_id INT AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(100) NOT NULL UNIQUE,
  email VARCHAR(255) NULL,
  password_hash VARCHAR(255) NOT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS predictions (
  prediction_id BIGINT AUTO_INCREMENT PRIMARY KEY,
  company_id INT NOT NULL,
  period_id INT NULL,
  prediction_type VARCHAR(100) NOT NULL,
  prediction_status VARCHAR(100) NOT NULL,
  score DECIMAL(12,6) NULL,
  explanation TEXT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (company_id) REFERENCES companies(company_id) ON DELETE CASCADE,
  FOREIGN KEY (period_id) REFERENCES financial_periods(period_id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS alerts (
  alert_id BIGINT AUTO_INCREMENT PRIMARY KEY,
  company_id INT NOT NULL,
  period_id INT NULL,
  alert_type VARCHAR(100) NOT NULL,
  severity VARCHAR(50) NOT NULL DEFAULT 'info',
  message TEXT NOT NULL,
  is_read TINYINT(1) NOT NULL DEFAULT 0,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (company_id) REFERENCES companies(company_id) ON DELETE CASCADE,
  FOREIGN KEY (period_id) REFERENCES financial_periods(period_id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS audit_logs (
  audit_id BIGINT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NULL,
  action VARCHAR(150) NOT NULL,
  details TEXT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE SET NULL
) ENGINE=InnoDB;

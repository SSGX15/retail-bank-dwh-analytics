-- ВИТРИНА 1: Аналитика кредитного портфеля и расчет рисков (NPL 90+, PDN)
CREATE OR REPLACE VIEW mart_credit_portfolio AS
WITH loan_overdue AS (
    SELECT 
        loan_id,
        MAX(days_past_due) AS max_dpd,
        SUM(plan_amount) AS total_plan_paid,
        SUM(fact_amount) AS total_fact_paid,
        SUM(plan_amount - fact_amount) AS overdue_amount,
        AVG(plan_amount) AS avg_monthly_payment
    FROM fact_payments
    GROUP BY loan_id
)
SELECT 
    l.loan_id,
    l.client_id,
    c.full_name,
    c.region,
    c.segment,
    c.monthly_income,
    l.product_type,
    DATE_TRUNC('month', l.issue_date)::date AS issue_month,
    l.loan_amount,
    l.interest_rate,
    l.term_months,
    COALESCE(o.max_dpd, 0) AS max_dpd,
    COALESCE(o.overdue_amount, 0) AS overdue_amount,
    -- Флаг проблемного кредита (NPL 90+ — просрочка свыше 90 дней)
    CASE WHEN COALESCE(o.max_dpd, 0) > 90 THEN 1 ELSE 0 END AS is_npl_90,
    -- Показатель долговой нагрузки (PDN: ежемесячный платеж / доход клиента)
    ROUND((COALESCE(o.avg_monthly_payment, 0) / NULLIF(c.monthly_income, 0))::numeric, 2) AS pdn_ratio
FROM fact_loans l
JOIN dim_clients c ON l.client_id = c.client_id
LEFT JOIN loan_overdue o ON l.loan_id = o.loan_id;

-- ВИТРИНА 2: Динамика выдач по месяцам (Оконные функции: MoM и накопительный итог)
CREATE OR REPLACE VIEW mart_monthly_dynamics AS
WITH monthly_stats AS (
    SELECT 
        DATE_TRUNC('month', issue_date)::date AS report_month,
        product_type,
        COUNT(loan_id) AS loans_count,
        SUM(loan_amount) AS total_issued_byn
    FROM fact_loans
    GROUP BY 1, 2
)
SELECT 
    report_month,
    product_type,
    loans_count,
    total_issued_byn,
    -- Объем выдач за предыдущий месяц (оконная функция LAG)
    LAG(total_issued_byn) OVER (PARTITION BY product_type ORDER BY report_month) AS prev_month_issued,
    -- Темп прироста месяц к месяцу (MoM %)
    ROUND(
        ((total_issued_byn - LAG(total_issued_byn) OVER (PARTITION BY product_type ORDER BY report_month)) 
        / NULLIF(LAG(total_issued_byn) OVER (PARTITION BY product_type ORDER BY report_month), 0) * 100)::numeric, 
    2) AS mom_growth_pct,
    -- Накопительный итог выдач по продукту с начала периода
    SUM(total_issued_byn) OVER (PARTITION BY product_type ORDER BY report_month) AS cumulative_issued_byn
FROM monthly_stats;

-- ВИТРИНА 3: Анализ карточной активности и ранний отток клиентов (Churn)
CREATE OR REPLACE VIEW mart_card_activity AS
WITH last_tx AS (
    -- Находим последнюю транзакцию каждого клиента с помощью ROW_NUMBER
    SELECT 
        client_id,
        tx_date,
        amount,
        category,
        ROW_NUMBER() OVER (PARTITION BY client_id ORDER BY tx_date DESC) AS rn
    FROM fact_transactions
),
client_tx_summary AS (
    SELECT 
        client_id,
        COUNT(tx_id) AS total_tx_count,
        SUM(amount) AS total_spent_byn,
        ROUND(AVG(amount)::numeric, 2) AS avg_check_byn
    FROM fact_transactions
    GROUP BY client_id
)
SELECT 
    c.client_id,
    c.full_name,
    c.region,
    c.segment,
    COALESCE(s.total_tx_count, 0) AS total_tx_count,
    COALESCE(s.total_spent_byn, 0) AS total_spent_byn,
    COALESCE(s.avg_check_byn, 0) AS avg_check_byn,
    l.tx_date::date AS last_tx_date,
    l.category AS last_tx_category,
    -- Сколько дней прошло с последней покупки (относительно 27 декабря 2026)
    ('2026-12-27'::date - l.tx_date::date) AS days_since_last_tx,
    -- Статус клиента: не платил картой > 60 дней -> в зоне риска оттока
    CASE 
        WHEN l.tx_date IS NULL THEN 'Не активировал карту'
        WHEN ('2026-12-27'::date - l.tx_date::date) > 60 THEN 'Отток (Churn > 60 дней)'
        ELSE 'Активный'
    END AS churn_status
FROM dim_clients c
LEFT JOIN last_tx l ON c.client_id = l.client_id AND l.rn = 1
LEFT JOIN client_tx_summary s ON c.client_id = s.client_id;
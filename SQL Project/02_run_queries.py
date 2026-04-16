"""
Consumer Lending Analytics — eight analytical queries.
Each query answers a specific product/business question.
Results are saved to /home/claude/navi-sql-project/outputs/ for reference.
"""

import sqlite3
import pandas as pd
import os

os.makedirs('/home/claude/navi-sql-project/outputs', exist_ok=True)
conn = sqlite3.connect('/home/claude/navi-sql-project/lending_analytics.db')

def run(label, sql, save_as=None):
    print("=" * 78)
    print(f"QUERY: {label}")
    print("=" * 78)
    df = pd.read_sql(sql, conn)
    print(df.to_string(index=False))
    print()
    if save_as:
        df.to_csv(f'/home/claude/navi-sql-project/outputs/{save_as}.csv', index=False)
    return df

# ---------------------------------------------------------------------------
# Q1 — STAGE-WISE FUNNEL CONVERSION
# Concepts: conditional aggregation, CASE WHEN, percentage math
# ---------------------------------------------------------------------------
Q1 = """
WITH funnel AS (
    SELECT
        COUNT(*)                                                        AS started,
        SUM(CASE WHEN final_stage IN ('kyc','bureau','offer','accepted','disbursed') THEN 1 ELSE 0 END) AS reached_kyc,
        SUM(CASE WHEN final_stage IN ('bureau','offer','accepted','disbursed')       THEN 1 ELSE 0 END) AS reached_bureau,
        SUM(CASE WHEN final_stage IN ('offer','accepted','disbursed')                THEN 1 ELSE 0 END) AS reached_offer,
        SUM(CASE WHEN final_stage IN ('accepted','disbursed')                        THEN 1 ELSE 0 END) AS reached_accepted,
        SUM(CASE WHEN final_stage = 'disbursed'                                      THEN 1 ELSE 0 END) AS disbursed
    FROM applications
)
SELECT
    'Started'           AS stage, started          AS users, 100.0                                    AS pct_of_top,  NULL                                                                   AS step_conversion_pct FROM funnel
UNION ALL
SELECT 'KYC',        reached_kyc,      ROUND(100.0 * reached_kyc      / started, 2), ROUND(100.0 * reached_kyc      / started, 2)          FROM funnel
UNION ALL
SELECT 'Bureau',     reached_bureau,   ROUND(100.0 * reached_bureau   / started, 2), ROUND(100.0 * reached_bureau   / reached_kyc, 2)       FROM funnel
UNION ALL
SELECT 'Offer',      reached_offer,    ROUND(100.0 * reached_offer    / started, 2), ROUND(100.0 * reached_offer    / reached_bureau, 2)    FROM funnel
UNION ALL
SELECT 'Accepted',   reached_accepted, ROUND(100.0 * reached_accepted / started, 2), ROUND(100.0 * reached_accepted / reached_offer, 2)     FROM funnel
UNION ALL
SELECT 'Disbursed',  disbursed,        ROUND(100.0 * disbursed        / started, 2), ROUND(100.0 * disbursed        / reached_accepted, 2)  FROM funnel;
"""
run("Q1 — Stage-wise Funnel Conversion", Q1, "q1_funnel")

# ---------------------------------------------------------------------------
# Q2 — CHANNEL-LEVEL FUNNEL (where is spend wasted?)
# Concepts: JOIN, GROUP BY, conditional aggregation
# ---------------------------------------------------------------------------
Q2 = """
SELECT
    u.acquisition_channel                                                           AS channel,
    COUNT(*)                                                                        AS total_apps,
    SUM(CASE WHEN a.final_stage = 'disbursed' THEN 1 ELSE 0 END)                    AS disbursed,
    ROUND(100.0 * SUM(CASE WHEN a.final_stage = 'disbursed' THEN 1 ELSE 0 END)
                 / COUNT(*), 2)                                                      AS disbursal_rate_pct,
    ROUND(100.0 * SUM(CASE WHEN a.final_stage IN ('started','kyc') THEN 1 ELSE 0 END)
                 / COUNT(*), 2)                                                      AS early_dropoff_pct,
    ROUND(AVG(a.requested_amount), 0)                                                AS avg_requested_amt
FROM applications a
JOIN users u ON u.user_id = a.user_id
GROUP BY u.acquisition_channel
ORDER BY disbursal_rate_pct DESC;
"""
run("Q2 — Channel-Level Funnel Economics", Q2, "q2_channel_funnel")

# ---------------------------------------------------------------------------
# Q3 — MONTHLY APPLICATION COHORTS: DISBURSAL RATE TREND
# Concepts: CTE, date truncation, window function (vintage trend)
# ---------------------------------------------------------------------------
Q3 = """
WITH monthly AS (
    SELECT
        substr(applied_at, 1, 7)                                        AS cohort_month,
        COUNT(*)                                                        AS apps,
        SUM(CASE WHEN final_stage = 'disbursed' THEN 1 ELSE 0 END)      AS disbursed
    FROM applications
    GROUP BY substr(applied_at, 1, 7)
)
SELECT
    cohort_month,
    apps,
    disbursed,
    ROUND(100.0 * disbursed / apps, 2)                                   AS disbursal_rate_pct,
    ROUND(AVG(100.0 * disbursed / apps) OVER (
        ORDER BY cohort_month ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
    ), 2)                                                                AS rolling_3mo_avg_pct
FROM monthly
ORDER BY cohort_month;
"""
run("Q3 — Monthly Cohort Disbursal Rate + 3-Month Rolling Average", Q3, "q3_cohort_trend")

# ---------------------------------------------------------------------------
# Q4 — RISK-TIER SEGMENTATION VIA NTILE
# Concepts: window function (NTILE), subquery, aggregation
# ---------------------------------------------------------------------------
Q4 = """
WITH borrower_dpd AS (
    SELECT
        d.user_id,
        d.disbursal_id,
        MAX(r.dpd)                                                       AS worst_dpd,
        AVG(r.dpd)                                                       AS avg_dpd,
        COUNT(*)                                                         AS n_emis
    FROM disbursals d
    JOIN repayments r ON r.disbursal_id = d.disbursal_id
    GROUP BY d.user_id, d.disbursal_id
    HAVING n_emis >= 3
),
tiered AS (
    SELECT
        user_id,
        worst_dpd,
        avg_dpd,
        NTILE(5) OVER (ORDER BY worst_dpd, avg_dpd)                      AS risk_tier
    FROM borrower_dpd
)
SELECT
    risk_tier,
    COUNT(*)                                                             AS borrowers,
    ROUND(AVG(worst_dpd), 1)                                             AS avg_worst_dpd,
    ROUND(AVG(avg_dpd), 2)                                               AS avg_mean_dpd,
    SUM(CASE WHEN worst_dpd > 90 THEN 1 ELSE 0 END)                      AS npa_count,
    ROUND(100.0 * SUM(CASE WHEN worst_dpd > 90 THEN 1 ELSE 0 END) / COUNT(*), 2) AS npa_rate_pct
FROM tiered
GROUP BY risk_tier
ORDER BY risk_tier;
"""
run("Q4 — Risk-Tier Segmentation (NTILE quintiles on DPD)", Q4, "q4_risk_tiers")

# ---------------------------------------------------------------------------
# Q5 — CHANNEL × RISK CROSS-TAB: RISK-ADJUSTED CHANNEL RANKING
# Concepts: multiple JOINs, GROUP BY, conditional aggregation
# ---------------------------------------------------------------------------
Q5 = """
WITH borrower_worst AS (
    SELECT disbursal_id, MAX(dpd) AS worst_dpd, COUNT(*) AS n_emis
    FROM repayments
    GROUP BY disbursal_id
)
SELECT
    u.acquisition_channel                                                  AS channel,
    COUNT(DISTINCT d.disbursal_id)                                         AS loans,
    ROUND(AVG(d.disbursed_amount), 0)                                      AS avg_ticket,
    ROUND(AVG(d.interest_rate), 2)                                         AS avg_interest_rate,
    SUM(CASE WHEN bw.worst_dpd > 90 THEN 1 ELSE 0 END)                     AS npa_loans,
    ROUND(100.0 * SUM(CASE WHEN bw.worst_dpd > 90 THEN 1 ELSE 0 END)
                 / COUNT(DISTINCT d.disbursal_id), 2)                      AS npa_rate_pct,
    ROUND(100.0 * SUM(CASE WHEN bw.worst_dpd BETWEEN 1 AND 30 THEN 1 ELSE 0 END)
                 / COUNT(DISTINCT d.disbursal_id), 2)                      AS early_delinq_pct
FROM disbursals d
JOIN users u          ON u.user_id      = d.user_id
JOIN borrower_worst bw ON bw.disbursal_id = d.disbursal_id
WHERE bw.n_emis >= 3
GROUP BY u.acquisition_channel
ORDER BY npa_rate_pct DESC;
"""
run("Q5 — Channel × Risk Cross-Tab (Risk-Adjusted Performance)", Q5, "q5_channel_risk")

# ---------------------------------------------------------------------------
# Q6 — VINTAGE DEFAULT CURVES: DPD ESCALATION BY MONTHS-ON-BOOK
# Concepts: window function (ROW_NUMBER via emi_number), cumulative aggregation
# ---------------------------------------------------------------------------
Q6 = """
WITH emi_flags AS (
    SELECT
        r.disbursal_id,
        r.emi_number                                                        AS months_on_book,
        MAX(CASE WHEN r.dpd > 30 THEN 1 ELSE 0 END) OVER (
            PARTITION BY r.disbursal_id
            ORDER BY r.emi_number
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        )                                                                   AS ever_30plus_cum,
        MAX(CASE WHEN r.dpd > 90 THEN 1 ELSE 0 END) OVER (
            PARTITION BY r.disbursal_id
            ORDER BY r.emi_number
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        )                                                                   AS ever_90plus_cum
    FROM repayments r
)
SELECT
    months_on_book,
    COUNT(*)                                                                AS loans_observed,
    ROUND(100.0 * SUM(ever_30plus_cum) / COUNT(*), 2)                       AS ever_30plus_pct,
    ROUND(100.0 * SUM(ever_90plus_cum) / COUNT(*), 2)                       AS ever_90plus_pct
FROM emi_flags
WHERE months_on_book <= 12
GROUP BY months_on_book
ORDER BY months_on_book;
"""
run("Q6 — Vintage Default Curves (Cumulative DPD by Months on Book)", Q6, "q6_vintage_curves")

# ---------------------------------------------------------------------------
# Q7 — EARLY-DELINQUENCY EARLY-WARNING: FIRST 3 EMIs
# Concepts: self-join / subquery, LAG, conditional logic
# ---------------------------------------------------------------------------
Q7 = """
WITH first_three AS (
    SELECT
        r.disbursal_id,
        r.emi_number,
        r.dpd,
        LAG(r.dpd) OVER (PARTITION BY r.disbursal_id ORDER BY r.emi_number) AS prev_dpd
    FROM repayments r
    WHERE r.emi_number <= 3
),
flags AS (
    SELECT
        disbursal_id,
        MAX(CASE WHEN dpd > 0 THEN 1 ELSE 0 END)          AS any_delay_in_first3,
        MAX(dpd)                                           AS worst_dpd_first3,
        SUM(CASE WHEN dpd > prev_dpd THEN 1 ELSE 0 END)   AS escalating_emis
    FROM first_three
    GROUP BY disbursal_id
),
full_history AS (
    SELECT disbursal_id, MAX(dpd) AS lifetime_worst_dpd
    FROM repayments
    GROUP BY disbursal_id
)
SELECT
    CASE WHEN f.any_delay_in_first3 = 1 THEN 'Delay in first 3 EMIs'
         ELSE 'Clean first 3 EMIs' END                                     AS early_behavior,
    COUNT(*)                                                                AS loans,
    SUM(CASE WHEN fh.lifetime_worst_dpd > 90 THEN 1 ELSE 0 END)             AS eventual_npas,
    ROUND(100.0 * SUM(CASE WHEN fh.lifetime_worst_dpd > 90 THEN 1 ELSE 0 END)
                 / COUNT(*), 2)                                             AS npa_rate_pct
FROM flags f
JOIN full_history fh ON fh.disbursal_id = f.disbursal_id
GROUP BY early_behavior
ORDER BY npa_rate_pct DESC;
"""
run("Q7 — Early-Delinquency Early-Warning Signal", Q7, "q7_early_warning")

# ---------------------------------------------------------------------------
# Q8 — CROSS-SELL PROPENSITY: RFM-STYLE SEGMENTATION OF HEALTHY BORROWERS
# Concepts: multiple NTILE window functions, composite scoring
# ---------------------------------------------------------------------------
Q8 = """
WITH borrower_metrics AS (
    SELECT
        d.user_id,
        u.acquisition_channel,
        u.income_bracket,
        julianday('2025-03-31') - julianday(MAX(r.paid_date))   AS recency_days,
        COUNT(r.repayment_id)                                    AS frequency_emis,
        SUM(r.emi_amount)                                        AS monetary_paid,
        MAX(r.dpd)                                               AS worst_dpd
    FROM disbursals d
    JOIN users u      ON u.user_id      = d.user_id
    JOIN repayments r ON r.disbursal_id = d.disbursal_id
    WHERE r.paid_date IS NOT NULL
    GROUP BY d.user_id, u.acquisition_channel, u.income_bracket
    HAVING worst_dpd <= 15
),
scored AS (
    SELECT
        *,
        NTILE(5) OVER (ORDER BY recency_days ASC)      AS r_score,
        NTILE(5) OVER (ORDER BY frequency_emis DESC)   AS f_score,
        NTILE(5) OVER (ORDER BY monetary_paid DESC)    AS m_score
    FROM borrower_metrics
)
SELECT
    CASE
        WHEN r_score <= 2 AND f_score <= 2 AND m_score <= 2 THEN 'Champions (cross-sell priority)'
        WHEN r_score <= 3 AND f_score <= 3                   THEN 'Loyal (upsell tenure/ticket)'
        WHEN r_score >= 4                                    THEN 'At-risk of dormancy'
        ELSE 'Mid-tier (nurture)'
    END                                                      AS segment,
    COUNT(*)                                                 AS borrowers,
    ROUND(AVG(monetary_paid), 0)                             AS avg_repaid_amt,
    ROUND(AVG(frequency_emis), 1)                            AS avg_emis,
    ROUND(AVG(recency_days), 1)                              AS avg_recency_days
FROM scored
GROUP BY segment
ORDER BY avg_repaid_amt DESC;
"""
run("Q8 — RFM Cross-Sell Segmentation", Q8, "q8_rfm_crosssell")

print("\nAll eight queries executed and saved to outputs/")
conn.close()

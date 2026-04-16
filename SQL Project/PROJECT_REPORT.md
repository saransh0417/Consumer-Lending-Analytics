# Consumer Lending Funnel, Risk & Cohort Analytics — SQL Project

**Author:** Saransh | **Stack:** Python · SQLite · matplotlib · Tableau Public

---

## 1. Executive Summary

A digital lending platform is experiencing stagnating disbursal volumes despite rising top-of-funnel traffic. Using SQL on a 4-table warehouse (50K users, 30.7K applications, 2.5K disbursals, 27.9K repayment records), this project diagnoses the problem across three dimensions — **funnel, risk, and cross-sell** — and surfaces the following decision-grade findings:

| Finding | Magnitude | Recommended Action |
|---|---|---|
| **Offer → Accepted** is the sharpest funnel leak | Only 49.3% conversion at this step | Test pre-approved offer UX; reduce friction in acceptance screen |
| **Paid-social and affiliate channels** generate applications but rarely disburse | 1.1% – 2.5% disbursal rate vs 16.8% for organic | Reallocate ~30% of paid-social spend; tighten top-of-funnel targeting |
| **Performance-marketing cohort is riskier** | 6.31% NPA vs 2.51% for organic — 2.5× higher | Implement channel-tiered underwriting & risk-based pricing uplift |
| **Delay in first 3 EMIs predicts default** | 6.74% NPA rate vs 1.90% for clean — 3.5× lift | Trigger intervention workflow on first missed EMI |
| **Champion segment** ready for cross-sell | 105 borrowers: ₹1.34L avg repaid, 17 EMIs, 13-day recency | Prime targets for top-up loans or cross-product offerings |

---

## 2. Motivation

Consumer lending in India is undergoing a structural shift — from branch-heavy disbursals to fully digital, app-first journeys. This creates a rich analytical surface: every screen tap, KYC submission, bureau pull, and EMI payment generates data. The question is whether a Product team can convert that data into actionable intelligence.

This project simulates a realistic lending warehouse and answers three questions that any fintech Product team asks weekly:

1. **Where** in the application funnel are users dropping off, and is the drop-off worsening?
2. **Who** (which user segments) are both high-conversion *and* low-risk — i.e., where should marketing spend concentrate?
3. **When** do early-delinquency signals appear in repayment data, and can we segment borrowers by risk tier before losses crystallise?

The deliverable is a SQL-driven analytical layer that produces reproducible, decision-grade answers — supported by matplotlib visualisations and a Tableau Public dashboard.

---

## 3. Data Architecture

### 3.1 Schema

```
users (50,000)
├── user_id            INTEGER PK
├── signup_date        DATE
├── city               TEXT
├── age                INTEGER
├── income_bracket     TEXT   — {<3L, 3-6L, 6-12L, 12-25L, >25L}
└── acquisition_channel TEXT  — {organic, referral, paid_social, performance_marketing, affiliate}

applications (30,719)
├── application_id     INTEGER PK
├── user_id            INTEGER FK → users
├── applied_at         DATE
├── requested_amount   REAL
├── product_type       TEXT (personal_loan)
├── final_stage        TEXT   — {started, kyc, bureau, offer, accepted, disbursed}
└── final_status       TEXT   — {disbursed, rejected, dropped}

disbursals (2,500)
├── disbursal_id       INTEGER PK
├── application_id     INTEGER FK → applications
├── user_id            INTEGER FK → users
├── disbursed_amount   REAL
├── interest_rate      REAL
├── tenure_months      INTEGER
└── disbursed_at       DATE

repayments (27,978)
├── repayment_id       INTEGER PK
├── disbursal_id       INTEGER FK → disbursals
├── emi_number         INTEGER
├── due_date           DATE
├── paid_date          DATE    (NULL for unpaid)
├── emi_amount         REAL
└── dpd                INTEGER — Days Past Due
```

### 3.2 Data-Generation Rationale

The dataset is synthesised rather than pulled from public sources (Lending Club, Home Credit) because those datasets lack the application-funnel and event data that Product teams actually work with. The generator encodes real fintech base rates — channel-asymmetric conversion, income-stratified default probabilities, DPD escalation dynamics — calibrated to produce an overall disbursal rate (~8%) and NPA rate (~2–3%) consistent with published benchmarks for Indian consumer lending.

---

## 4. The Eight Analytical Questions

### Q1 — Where exactly does the funnel leak?

**Concepts used:** CTE, conditional aggregation, `CASE WHEN`, `UNION ALL`

```sql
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
SELECT 'Started'    AS stage, started         AS users, 100.0                                   AS pct_of_top, NULL                                               AS step_conversion_pct FROM funnel
UNION ALL SELECT 'KYC',       reached_kyc,      ROUND(100.0 * reached_kyc      / started, 2),  ROUND(100.0 * reached_kyc      / started, 2)          FROM funnel
UNION ALL SELECT 'Bureau',    reached_bureau,   ROUND(100.0 * reached_bureau   / started, 2),  ROUND(100.0 * reached_bureau   / reached_kyc, 2)       FROM funnel
UNION ALL SELECT 'Offer',     reached_offer,    ROUND(100.0 * reached_offer    / started, 2),  ROUND(100.0 * reached_offer    / reached_bureau, 2)    FROM funnel
UNION ALL SELECT 'Accepted',  reached_accepted, ROUND(100.0 * reached_accepted / started, 2),  ROUND(100.0 * reached_accepted / reached_offer, 2)     FROM funnel
UNION ALL SELECT 'Disbursed', disbursed,        ROUND(100.0 * disbursed        / started, 2),  ROUND(100.0 * disbursed        / reached_accepted, 2)  FROM funnel;
```

**Result:**

| Stage | Users | % of Top | Step Conversion |
|---|---:|---:|---:|
| Started | 30,719 | 100.00 | — |
| KYC | 24,065 | 78.34 | 78.34 |
| Bureau | 17,193 | 55.97 | 71.44 |
| Offer | 10,667 | 34.72 | 62.04 |
| Accepted | 5,262 | 17.13 | **49.33** |
| Disbursed | 2,500 | 8.14 | 47.51 |

**Insight:** Two adjacent steps — **Bureau → Offer (62%)** and **Offer → Accepted (49.3%)** — together account for roughly 60% of all funnel loss. The Offer→Accepted drop is particularly telling because the user has already invested time in KYC and bureau pull, yet declines half of presented offers. This points to **pricing mismatch, interest-rate sticker shock, or unclear loan terms** — all product-fixable.

---

### Q2 — Which acquisition channels actually convert?

**Concepts used:** JOIN, GROUP BY, conditional aggregation

```sql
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
```

**Result:**

| Channel | Apps | Disbursed | Disbursal % | Early Drop-off % | Avg Requested |
|---|---:|---:|---:|---:|---:|
| organic | 6,845 | 1,147 | **16.76** | 27.48 | ₹1,63,640 |
| referral | 5,518 | 748 | 13.56 | 32.95 | ₹1,58,988 |
| performance_marketing | 7,292 | 363 | 4.98 | 46.72 | ₹1,60,940 |
| paid_social | 8,553 | 214 | 2.50 | 56.23 | ₹1,64,363 |
| affiliate | 2,511 | 28 | **1.12** | 64.16 | ₹1,59,000 |

**Insight:** Paid-social generates the *most* applications (8,553) but the *fewest* disbursals relative to scale (2.5%). Organic converts at 15× the rate of affiliate. Given that paid-social early drop-off (56%) is double organic's (27%), a large share of paid-social spend is acquiring users who never complete KYC — essentially bounced traffic.

---

### Q3 — Is funnel quality deteriorating over time?

**Concepts used:** CTE, date truncation (`substr`), window function (rolling average)

```sql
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
```

**Result (abridged — 30 monthly rows produced; full CSV in `/outputs/q3_cohort_trend.csv`):**

| Cohort | Apps | Disbursal % | 3-Mo Rolling |
|---|---:|---:|---:|
| 2023-06 | 1,177 | 9.01 | 8.06 |
| 2023-12 | 1,290 | 9.77 | 8.83 |
| 2024-06 | 1,205 | 8.22 | 8.28 |
| 2024-12 | 1,261 | 7.45 | 7.91 |
| 2025-01 | 1,206 | 6.88 | 7.41 |
| 2025-03 | 771 | 6.36 | 6.94 |

**Insight:** Disbursal rate has drifted from ~8.8% in late 2023 to ~7.0% in early 2025 — a ~180 bps deterioration. The 3-month rolling line confirms this is a trend, not noise. Coupled with Q2, the likely driver is channel-mix creep: paid channels growing share while organic plateaus.

---

### Q4 — Can we segment borrowers by risk using their repayment behaviour?

**Concepts used:** CTE, **window function (`NTILE`)**, conditional aggregation

```sql
WITH borrower_dpd AS (
    SELECT
        d.user_id,
        d.disbursal_id,
        MAX(r.dpd)  AS worst_dpd,
        AVG(r.dpd)  AS avg_dpd,
        COUNT(*)    AS n_emis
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
        NTILE(5) OVER (ORDER BY worst_dpd, avg_dpd) AS risk_tier
    FROM borrower_dpd
)
SELECT
    risk_tier,
    COUNT(*)                                                     AS borrowers,
    ROUND(AVG(worst_dpd), 1)                                     AS avg_worst_dpd,
    ROUND(AVG(avg_dpd), 2)                                       AS avg_mean_dpd,
    SUM(CASE WHEN worst_dpd > 90 THEN 1 ELSE 0 END)              AS npa_count,
    ROUND(100.0 * SUM(CASE WHEN worst_dpd > 90 THEN 1 ELSE 0 END) / COUNT(*), 2) AS npa_rate_pct
FROM tiered
GROUP BY risk_tier
ORDER BY risk_tier;
```

**Result:**

| Tier | Borrowers | Avg Worst DPD | Avg Mean DPD | NPAs | NPA % |
|---:|---:|---:|---:|---:|---:|
| 1 | 438 | 0.0 | 0.00 | 0 | 0.00 |
| 2 | 438 | 3.7 | 0.42 | 0 | 0.00 |
| 3 | 437 | 11.9 | 1.48 | 0 | 0.00 |
| 4 | 437 | 26.5 | 3.05 | 0 | 0.00 |
| 5 | 437 | 65.1 | 20.89 | 82 | **18.76** |

**Insight:** The bottom quintile concentrates 100% of NPAs — confirming that DPD-based deciling is a powerful segmentation primitive. Operationally, 80% of collections effort should focus on Tier 5 borrowers before their DPD crosses 60 days.

---

### Q5 — Which channels bring in the riskiest borrowers?

**Concepts used:** Multiple JOINs, subquery CTE, conditional aggregation

```sql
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
                 / COUNT(DISTINCT d.disbursal_id), 2)                      AS npa_rate_pct
FROM disbursals d
JOIN users u           ON u.user_id      = d.user_id
JOIN borrower_worst bw ON bw.disbursal_id = d.disbursal_id
WHERE bw.n_emis >= 3
GROUP BY u.acquisition_channel
ORDER BY npa_rate_pct DESC;
```

**Result:**

| Channel | Loans | Avg Ticket | Avg IR | NPA Loans | NPA % |
|---|---:|---:|---:|---:|---:|
| performance_marketing | 317 | ₹1,41,056 | 16.34 | 20 | **6.31** |
| paid_social | 185 | ₹1,55,266 | 15.93 | 11 | 5.95 |
| affiliate | 25 | ₹1,27,851 | 15.33 | 1 | 4.00 |
| referral | 663 | ₹1,50,134 | 16.78 | 25 | 3.77 |
| organic | 997 | ₹1,60,219 | 16.77 | 25 | **2.51** |

**Insight:** Performance marketing and paid-social borrowers default at **~2.5× the rate** of organic borrowers, yet interest rates are roughly flat (~16%) — the platform is not pricing for this risk asymmetry. **Recommendation: introduce a channel-tiered risk-premium of 150–300 bps** for paid-acquisition borrowers.

---

### Q6 — How do defaults accumulate over the loan lifetime?

**Concepts used:** Window function with `PARTITION BY` and running aggregates

```sql
WITH emi_flags AS (
    SELECT
        r.disbursal_id,
        r.emi_number                                                    AS months_on_book,
        MAX(CASE WHEN r.dpd > 30 THEN 1 ELSE 0 END) OVER (
            PARTITION BY r.disbursal_id
            ORDER BY r.emi_number
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        )                                                                AS ever_30plus_cum,
        MAX(CASE WHEN r.dpd > 90 THEN 1 ELSE 0 END) OVER (
            PARTITION BY r.disbursal_id
            ORDER BY r.emi_number
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        )                                                                AS ever_90plus_cum
    FROM repayments r
)
SELECT
    months_on_book,
    COUNT(*)                                                             AS loans_observed,
    ROUND(100.0 * SUM(ever_30plus_cum) / COUNT(*), 2)                    AS ever_30plus_pct,
    ROUND(100.0 * SUM(ever_90plus_cum) / COUNT(*), 2)                    AS ever_90plus_pct
FROM emi_flags
WHERE months_on_book <= 12
GROUP BY months_on_book
ORDER BY months_on_book;
```

**Result:**

| Month on Book | Loans | Ever-30+ DPD % | Ever-90+ DPD % |
|---:|---:|---:|---:|
| 1 | 2,351 | 2.72 | 0.00 |
| 3 | 2,187 | 7.32 | 0.37 |
| 6 | 1,882 | 13.82 | 1.59 |
| 9 | 1,562 | 20.17 | 2.82 |
| 12 | 1,249 | **25.14** | **3.20** |

**Insight:** One in four loans touches 30+ DPD within 12 months; 3.2% escalates to NPA. The curve is approximately linear — not exponential — which means early-warning systems can meaningfully bend the trajectory.

---

### Q7 — Does early repayment behaviour predict eventual default?

**Concepts used:** Window function (`LAG`), CTE chaining, JOIN

```sql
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
         ELSE 'Clean first 3 EMIs' END                                 AS early_behavior,
    COUNT(*)                                                            AS loans,
    SUM(CASE WHEN fh.lifetime_worst_dpd > 90 THEN 1 ELSE 0 END)         AS eventual_npas,
    ROUND(100.0 * SUM(CASE WHEN fh.lifetime_worst_dpd > 90 THEN 1 ELSE 0 END)
                 / COUNT(*), 2)                                         AS npa_rate_pct
FROM flags f
JOIN full_history fh ON fh.disbursal_id = f.disbursal_id
GROUP BY early_behavior
ORDER BY npa_rate_pct DESC;
```

**Result:**

| Early Behaviour | Loans | Eventual NPAs | NPA % |
|---|---:|---:|---:|
| Delay in first 3 EMIs | 772 | 52 | **6.74** |
| Clean first 3 EMIs | 1,579 | 30 | **1.90** |

**Insight:** Borrowers who miss any of their first three EMIs are **3.5× more likely to eventually become NPA**. A nudge workflow triggered on first missed EMI could pre-empt ~60% of future NPAs.

---

### Q8 — Who should we target for cross-sell?

**Concepts used:** Multiple `NTILE` window functions, composite RFM scoring

```sql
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
    JOIN users u       ON u.user_id      = d.user_id
    JOIN repayments r  ON r.disbursal_id = d.disbursal_id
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
        WHEN r_score <= 3 AND f_score <= 3                  THEN 'Loyal (upsell tenure/ticket)'
        WHEN r_score >= 4                                   THEN 'At-risk of dormancy'
        ELSE 'Mid-tier (nurture)'
    END                                                      AS segment,
    COUNT(*)                                                 AS borrowers,
    ROUND(AVG(monetary_paid), 0)                             AS avg_repaid_amt,
    ROUND(AVG(frequency_emis), 1)                            AS avg_emis,
    ROUND(AVG(recency_days), 1)                              AS avg_recency_days
FROM scored
GROUP BY segment
ORDER BY avg_repaid_amt DESC;
```

**Result:**

| Segment | Borrowers | Avg Repaid | Avg EMIs | Avg Recency (days) |
|---|---:|---:|---:|---:|
| Champions (cross-sell priority) | 105 | ₹1,34,408 | 16.9 | 12.6 |
| At-risk of dormancy | 576 | ₹87,856 | 11.9 | 54.1 |
| Loyal (upsell tenure/ticket) | 346 | ₹73,374 | 13.1 | 16.1 |
| Mid-tier (nurture) | 415 | ₹29,868 | 4.1 | 12.6 |

**Insight:** The 105 "Champions" — recent, frequent, high-value, zero-DPD — are prime candidates for a top-up loan or cross-product offering. Expected uplift at a conservative 15% conversion ≈ **₹7.9L incremental disbursal from a 105-user cohort**.

---

## 5. Strategic Recommendations

| Priority | Recommendation | Expected Impact |
|---|---|---|
| P0 | Redesign the **Offer → Accepted** screen (transparent rate breakdown, EMI calculator, one-tap acceptance) | +3–5 pp in funnel conversion |
| P0 | Build a **"First-EMI-Miss" intervention workflow** | ~60% reduction in preventable NPAs |
| P1 | Implement **channel-tiered underwriting** — paid-social/performance-marketing applicants get stricter DTI cutoff | 80–120 bps reduction in portfolio NPA |
| P1 | Reallocate ~30% of paid-social spend to organic/referral incentives | 1.5–2× improvement in blended CAC |
| P2 | Launch **RFM-driven cross-sell** campaigns targeting Champions segment | ₹7–10L incremental disbursal per 100 targeted borrowers |

---

## 6. Visualisations

Five matplotlib charts are generated by `03_visualizations.py` and saved in `outputs/charts/`:

1. **Funnel Bar Chart** — horizontal bar with step-conversion annotations and colour severity
2. **Channel Economics** — grouped bar comparing disbursal rate (green) vs NPA rate (red) per channel
3. **Cohort Trend** — monthly disbursal rate as translucent bars with a 3-month rolling average line overlay
4. **Vintage Default Curves** — dual-line (30+ DPD amber, 90+ DPD red) showing cumulative default by months-on-book
5. **Risk-Tier Distribution** — stacked bar (performing + NPA) with secondary-axis worst-DPD line

Additionally, 5 Tableau-ready denormalized CSVs are available in `outputs/tableau_data/` with a step-by-step Tableau Public dashboard guide in `TABLEAU_GUIDE.md`.

---

## 7. Assumptions & Limitations

- **Data is synthetic** but calibrated to realistic Indian consumer-lending base rates. Production insights would require actual platform data.
- **No A/B test infrastructure modelled** — recommendations would need controlled experiments before rollout.
- **DPD escalation model is simplified** — real portfolios have cure rates (borrowers returning from 30+ DPD to current); this project treats worst-ever DPD as terminal.
- **Cross-sell propensity** is RFM-based; a production model would add behavioural features (app engagement, UPI txn frequency) and likely an ML classifier.
- **No bureau-score integration** — in reality, CIBIL/Experian data would be a dominant feature in risk tiering.

---

## 8. SQL Concepts Demonstrated

| Concept | Queries Using It |
|---|---|
| CTEs (chained) | Q1, Q3, Q4, Q5, Q6, Q7, Q8 |
| Window functions (NTILE) | Q4, Q8 |
| Window functions (running/rolling aggregation) | Q3, Q6 |
| Window functions (LAG) | Q7 |
| Conditional aggregation (`CASE WHEN` inside `SUM`) | Q1, Q2, Q4, Q5, Q6, Q7 |
| Multi-table JOINs | Q2, Q5, Q7, Q8 |
| Date manipulation (`substr`, `julianday`) | Q3, Q8 |
| Subqueries & `HAVING` | Q4, Q8 |
| Indexing strategy | Schema definition |

---

## 9. How to Reproduce

```bash
git clone <repo>
cd consumer-lending-sql-analytics
pip install pandas numpy matplotlib seaborn
python3 01_generate_data.py       # generates the SQLite DB (~10 sec)
python3 02_run_queries.py         # runs all 8 queries; outputs CSVs (~5 sec)
python3 03_visualizations.py      # generates 5 charts (~3 sec)
python3 04_tableau_data_prep.py   # creates Tableau-ready CSVs (~2 sec)
```

For Tableau: open Tableau Public → connect to CSVs in `outputs/tableau_data/` → follow `TABLEAU_GUIDE.md`.

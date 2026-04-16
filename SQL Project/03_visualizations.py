"""
03_visualizations.py
Generates 5 product-analytics charts from the lending_analytics.db database.
Outputs PNG files to /outputs/charts/ and displays inline in Jupyter.
"""

import sqlite3
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import seaborn as sns
import os

# ---------- Setup ----------
conn = sqlite3.connect('/home/claude/navi-sql-project/lending_analytics.db')
charts_dir = '/home/claude/navi-sql-project/outputs/charts'
os.makedirs(charts_dir, exist_ok=True)

sns.set_theme(style="whitegrid", font_scale=1.1)
CLR_DARK  = '#1B1B2F'
CLR_GREEN = '#00C896'
CLR_PURPLE = '#6C63FF'
CLR_RED    = '#E74C3C'
CLR_GRAY   = '#95A5A6'
PALETTE_5   = [CLR_GREEN, '#3498DB', CLR_PURPLE, '#F39C12', CLR_RED]

def save(fig, name):
    fig.savefig(f'{charts_dir}/{name}.png', dpi=180, bbox_inches='tight', facecolor='white')
    print(f"  Saved: {name}.png")


# ================================================================
# CHART 1 — FUNNEL BAR CHART (horizontal, with step conversion %)
# ================================================================
print("Chart 1: Funnel...")
funnel_data = {
    'stage':    ['Started', 'KYC', 'Bureau', 'Offer', 'Accepted', 'Disbursed'],
    'users':    [30719, 24065, 17193, 10667, 5262, 2500],
    'step_pct': ['', '78.3%', '71.4%', '62.0%', '49.3%', '47.5%']
}
df_f = pd.DataFrame(funnel_data)

fig, ax = plt.subplots(figsize=(10, 5))
colors = [CLR_GREEN if i < 3 else ('#F39C12' if i < 5 else CLR_RED) for i in range(6)]
# Reverse for horizontal bar (top = first stage)
bars = ax.barh(df_f['stage'][::-1], df_f['users'][::-1], color=colors[::-1], height=0.6, edgecolor='white', linewidth=0.5)

for bar, pct in zip(bars, df_f['step_pct'][::-1]):
    width = bar.get_width()
    # User count inside bar
    ax.text(width - 200, bar.get_y() + bar.get_height()/2,
            f'{int(width):,}', ha='right', va='center', fontweight='bold', color='white', fontsize=11)
    # Step conversion outside
    if pct:
        ax.text(width + 300, bar.get_y() + bar.get_height()/2,
                f'← {pct}', ha='left', va='center', fontsize=9.5, color='#555')

ax.set_xlabel('')
ax.set_title('Loan Application Funnel — Stage-wise Drop-off', fontsize=14, fontweight='bold', pad=15)
ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f'{int(x/1000)}K'))
ax.set_xlim(0, 36000)
sns.despine(left=True, bottom=True)
ax.tick_params(left=False)
ax.xaxis.set_visible(False)
save(fig, 'chart1_funnel')
plt.close()


# ================================================================
# CHART 2 — CHANNEL COMPARISON (grouped bar: disbursal % + NPA %)
# ================================================================
print("Chart 2: Channel comparison...")
channel_data = pd.DataFrame({
    'channel':         ['Organic', 'Referral', 'Perf. Mktg', 'Paid Social', 'Affiliate'],
    'disbursal_rate':  [16.76, 13.56, 4.98, 2.50, 1.12],
    'npa_rate':        [2.51, 3.77, 6.31, 5.95, 4.00]
})

fig, ax1 = plt.subplots(figsize=(10, 5.5))
x = range(len(channel_data))
w = 0.35

bars1 = ax1.bar([i - w/2 for i in x], channel_data['disbursal_rate'], w,
                label='Disbursal Rate %', color=CLR_GREEN, edgecolor='white', linewidth=0.5)
bars2 = ax1.bar([i + w/2 for i in x], channel_data['npa_rate'], w,
                label='NPA Rate %', color=CLR_RED, edgecolor='white', linewidth=0.5)

for bar in bars1:
    ax1.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.3,
             f'{bar.get_height():.1f}%', ha='center', va='bottom', fontsize=9.5, fontweight='bold', color=CLR_DARK)
for bar in bars2:
    ax1.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.3,
             f'{bar.get_height():.1f}%', ha='center', va='bottom', fontsize=9.5, fontweight='bold', color=CLR_RED)

ax1.set_xticks(x)
ax1.set_xticklabels(channel_data['channel'], fontsize=10)
ax1.set_ylabel('Rate (%)')
ax1.set_title('Channel Economics — Conversion vs Risk Trade-off', fontsize=14, fontweight='bold', pad=15)
ax1.legend(loc='upper right', framealpha=0.9)
ax1.set_ylim(0, 22)
sns.despine()
save(fig, 'chart2_channel_comparison')
plt.close()


# ================================================================
# CHART 3 — COHORT TREND LINE (monthly disbursal % + rolling avg)
# ================================================================
print("Chart 3: Cohort trend...")
cohort_sql = """
WITH monthly AS (
    SELECT substr(applied_at,1,7) AS cohort_month,
           COUNT(*) AS apps,
           SUM(CASE WHEN final_stage='disbursed' THEN 1 ELSE 0 END) AS disbursed
    FROM applications GROUP BY substr(applied_at,1,7)
)
SELECT cohort_month, apps, disbursed,
       ROUND(100.0*disbursed/apps,2) AS disbursal_rate_pct,
       ROUND(AVG(100.0*disbursed/apps) OVER (
           ORDER BY cohort_month ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
       ),2) AS rolling_3mo
FROM monthly ORDER BY cohort_month;
"""
df_c = pd.read_sql(cohort_sql, conn)
# Filter out very early/late months with low volume
df_c = df_c[df_c['apps'] >= 200].reset_index(drop=True)

fig, ax = plt.subplots(figsize=(12, 5))
ax.bar(range(len(df_c)), df_c['disbursal_rate_pct'], color=CLR_GREEN, alpha=0.35, label='Monthly disbursal %', width=0.7)
ax.plot(range(len(df_c)), df_c['rolling_3mo'], color=CLR_PURPLE, linewidth=2.5, marker='o', markersize=4, label='3-month rolling avg')

# Annotate start and end of rolling
ax.annotate(f"{df_c['rolling_3mo'].iloc[2]:.1f}%",
            xy=(2, df_c['rolling_3mo'].iloc[2]),
            xytext=(2, df_c['rolling_3mo'].iloc[2]+1.2),
            fontsize=9, fontweight='bold', color=CLR_PURPLE,
            arrowprops=dict(arrowstyle='->', color=CLR_PURPLE, lw=1))
ax.annotate(f"{df_c['rolling_3mo'].iloc[-1]:.1f}%",
            xy=(len(df_c)-1, df_c['rolling_3mo'].iloc[-1]),
            xytext=(len(df_c)-1, df_c['rolling_3mo'].iloc[-1]+1.2),
            fontsize=9, fontweight='bold', color=CLR_PURPLE,
            arrowprops=dict(arrowstyle='->', color=CLR_PURPLE, lw=1))

ax.set_xticks(range(0, len(df_c), 3))
ax.set_xticklabels(df_c['cohort_month'].iloc[::3], rotation=45, ha='right', fontsize=9)
ax.set_ylabel('Disbursal Rate (%)')
ax.set_title('Monthly Cohort Disbursal Rate — Deteriorating Trend', fontsize=14, fontweight='bold', pad=15)
ax.legend(loc='upper right', framealpha=0.9)
ax.set_ylim(0, 14)
sns.despine()
save(fig, 'chart3_cohort_trend')
plt.close()


# ================================================================
# CHART 4 — VINTAGE DEFAULT CURVES (dual line: 30+ and 90+ DPD)
# ================================================================
print("Chart 4: Vintage curves...")
vintage_sql = """
WITH emi_flags AS (
    SELECT r.disbursal_id, r.emi_number AS mob,
           MAX(CASE WHEN r.dpd>30 THEN 1 ELSE 0 END) OVER (
               PARTITION BY r.disbursal_id ORDER BY r.emi_number
               ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS ever_30,
           MAX(CASE WHEN r.dpd>90 THEN 1 ELSE 0 END) OVER (
               PARTITION BY r.disbursal_id ORDER BY r.emi_number
               ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS ever_90
    FROM repayments r
)
SELECT mob,
       ROUND(100.0*SUM(ever_30)/COUNT(*),2) AS ever_30plus,
       ROUND(100.0*SUM(ever_90)/COUNT(*),2) AS ever_90plus
FROM emi_flags WHERE mob <= 12
GROUP BY mob ORDER BY mob;
"""
df_v = pd.read_sql(vintage_sql, conn)

fig, ax = plt.subplots(figsize=(10, 5.5))
ax.plot(df_v['mob'], df_v['ever_30plus'], color='#F39C12', linewidth=2.5, marker='s', markersize=6, label='Ever 30+ DPD')
ax.plot(df_v['mob'], df_v['ever_90plus'], color=CLR_RED, linewidth=2.5, marker='^', markersize=6, label='Ever 90+ DPD (NPA)')
ax.fill_between(df_v['mob'], df_v['ever_30plus'], alpha=0.1, color='#F39C12')
ax.fill_between(df_v['mob'], df_v['ever_90plus'], alpha=0.1, color=CLR_RED)

ax.set_xlabel('Months on Book', fontsize=11)
ax.set_ylabel('Cumulative % of Loans', fontsize=11)
ax.set_title('Vintage Default Curves — DPD Escalation by Loan Age', fontsize=14, fontweight='bold', pad=15)
ax.set_xticks(range(1, 13))
ax.legend(loc='upper left', framealpha=0.9)
ax.set_ylim(0, 30)

# Annotate month-12 values
ax.annotate(f"{df_v['ever_30plus'].iloc[-1]:.1f}%", xy=(12, df_v['ever_30plus'].iloc[-1]),
            xytext=(11, df_v['ever_30plus'].iloc[-1]+2.5), fontsize=9.5, fontweight='bold', color='#F39C12')
ax.annotate(f"{df_v['ever_90plus'].iloc[-1]:.1f}%", xy=(12, df_v['ever_90plus'].iloc[-1]),
            xytext=(11, df_v['ever_90plus'].iloc[-1]+2), fontsize=9.5, fontweight='bold', color=CLR_RED)
sns.despine()
save(fig, 'chart4_vintage_curves')
plt.close()


# ================================================================
# CHART 5 — RISK TIER DISTRIBUTION (stacked: clean vs NPA)
# ================================================================
print("Chart 5: Risk tiers...")
risk_data = pd.DataFrame({
    'tier':      ['Tier 1\n(Safest)', 'Tier 2', 'Tier 3', 'Tier 4', 'Tier 5\n(Riskiest)'],
    'borrowers': [438, 438, 437, 437, 437],
    'npa_count': [0, 0, 0, 0, 82],
    'avg_worst_dpd': [0.0, 3.7, 11.9, 26.5, 65.1]
})
risk_data['clean'] = risk_data['borrowers'] - risk_data['npa_count']

fig, ax1 = plt.subplots(figsize=(10, 5.5))

ax1.bar(risk_data['tier'], risk_data['clean'], color=CLR_GREEN, label='Performing', edgecolor='white', linewidth=0.5)
ax1.bar(risk_data['tier'], risk_data['npa_count'], bottom=risk_data['clean'], color=CLR_RED, label='NPA (90+ DPD)', edgecolor='white', linewidth=0.5)

# Secondary y-axis for avg worst DPD line
ax2 = ax1.twinx()
ax2.plot(risk_data['tier'], risk_data['avg_worst_dpd'], color=CLR_PURPLE, linewidth=2.5, marker='D', markersize=7, label='Avg Worst DPD', zorder=5)
ax2.set_ylabel('Avg Worst DPD (days)', color=CLR_PURPLE, fontsize=11)
ax2.tick_params(axis='y', labelcolor=CLR_PURPLE)
ax2.set_ylim(0, 80)

# NPA label on tier 5
ax1.text(4, risk_data['clean'].iloc[-1] + risk_data['npa_count'].iloc[-1] + 10,
         f'82 NPAs\n(18.8%)', ha='center', fontsize=9.5, fontweight='bold', color=CLR_RED)

ax1.set_ylabel('Number of Borrowers', fontsize=11)
ax1.set_title('Risk-Tier Distribution — NTILE Quintiles on DPD', fontsize=14, fontweight='bold', pad=15)
ax1.set_ylim(0, 530)

# Combined legend
lines1, labels1 = ax1.get_legend_handles_labels()
lines2, labels2 = ax2.get_legend_handles_labels()
ax1.legend(lines1 + lines2, labels1 + labels2, loc='upper left', framealpha=0.9)
sns.despine(right=False)
save(fig, 'chart5_risk_tiers')
plt.close()


conn.close()
print("\nAll 5 charts generated successfully.")

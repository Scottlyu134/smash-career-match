# Smash CareerMatch

An end-to-end labor-market analytics and career-matching project built with Python, SQL, SQLite, O*NET, and BLS OEWS data.

## Project Overview

CareerMatch integrates occupational requirements with national labor-market outcomes to evaluate how well a sample learner profile aligns with six target occupations. The project produces explainable recommendation scores, assessed skill gaps, technology-demand comparisons, employment and wage metrics, and sensitivity results across alternative model weights.

The implementation separates:

1. raw public source files;
2. cleaned and standardized datasets;
3. normalized SQLite tables;
4. analytical match results;
5. reporting-ready SQLite views and CSV exports.

This is a scoped analytical MVP, not a deployed hiring or career-advising platform.

## Power BI Dashboard

The completed Power BI report turns the pipeline outputs into a three-page interactive portfolio dashboard:

### Executive Overview

Recommendation KPIs, occupation ranking, wage-versus-employment context, top-three recommendations, and rank-change stability.

![CareerMatch Executive Overview](outputs/dashboard/executive-overview.png)

### Skill Gap Analysis

Occupation selection, priority skill gaps, matched skills, learner level versus O*NET importance, and skill-level detail.

![CareerMatch Skill Gap Analysis](outputs/dashboard/skill-gap-analysis.png)

### Labor Market Comparison

Wage and employment trade-offs, rank stability across weighting scenarios, wage comparison, and technology importance by occupation.

![CareerMatch Labor Market Comparison](outputs/dashboard/labor-market-comparison.png)

### Dashboard highlights

- **Database Architects** rank first, with an **85.7% overall match score** and a **$134,700 annual median wage**.
- **Business Intelligence Analysts** rank second at **83.0%**, using parent-level Data Scientists OEWS estimates where a separate BLS estimate is unavailable.
- Recommendations are robust across the three tested weighting scenarios: four occupations do not move and the maximum rank change is one position.
- Skill-gap priority combines the learner's proficiency gap with O*NET occupation importance, making each recommendation explainable and actionable.
- The labor-market page distinguishes fit from opportunity by comparing recommendation results with national employment and wage measures.
- The technology matrix shows how demand differs across 11 normalized tools and platforms, including SQL, Python, Power BI, Tableau, Excel, and Azure.

## Business Questions

The project is designed to answer:

- Which target occupations best align with the learner's assessed skills and technologies?
- Which assessed skill gaps should be prioritized for each occupation?
- How do employment size and wage levels differ across the recommended occupations?
- Which normalized technologies are most strongly associated with each occupation?
- How stable are the recommendations when skill and technology weights change?
- Are source mappings, analytical results, and reporting outputs complete and internally consistent?

## Target Occupations

The MVP includes six occupations with complete O*NET skill and technology coverage:

- Business Intelligence Analysts
- Computer Systems Analysts
- Database Administrators
- Database Architects
- Information Security Analysts
- Operations Research Analysts

## Data Sources

### O*NET 28.3

Release: May 2024.

The downloaded O*NET release contains 40 Excel workbooks. The current pipeline intentionally reads the three files required for this analytical scope:

- `Occupation Data.xlsx`
- `Skills.xlsx`
- `Technology Skills.xlsx`

They provide occupation definitions, skill importance, technology examples, and Hot Technology/In Demand flags.

### BLS OEWS May 2023

The national OEWS file provides employment estimates, hourly and annual wage metrics, and wage percentiles.

Five occupations map directly between O*NET and BLS. Business Intelligence Analysts use the parent Data Scientists SOC (`15-2051`) because BLS does not publish a separate OEWS estimate for the detailed O*NET occupation.

## Architecture and Pipeline

```text
O*NET + BLS raw Excel files
            |
            v
Python cleaning and standardization
            |
            v
Processed occupation, skill, technology, and market CSVs
            |
            v
Normalized SQLite source tables
            |
            +-----------------------------+
            |                             |
            v                             v
Explainable matching              SQL analytical queries
and sensitivity analysis          and validation checks
            |                             |
            +--------------+--------------+
                           |
                           v
                Reporting-ready SQLite views
                           |
                           v
          CSV exports for Power BI and repeatable reporting
```

`src/run_pipeline.py` is the unified entry point. It runs seven ordered steps:

1. clean O*NET data;
2. clean BLS data;
3. build normalized tables and reporting views;
4. run matching and generate the recommendation report;
5. run three sensitivity scenarios;
6. validate the analytical database;
7. export reporting datasets.

Critical failures stop the pipeline. Each run also creates a timestamped log under `logs/`.

## Relational and Reporting Model

### Normalized and analytical tables

- `occupations`: one row per target O*NET occupation
- `occupation_skills`: one row per occupation and O*NET skill element
- `occupation_technologies`: normalized technology records linked to source examples
- `market_data`: national BLS employment and wage metrics with mapping metadata
- `match_results`: one learner-profile result per occupation
- `match_skill_details`: one evaluated learner skill per occupation
- `sensitivity_results`: one learner profile, scenario, and occupation per row

### Reporting views

- `vw_occupation_summary`: one learner profile and occupation per row
- `vw_skill_gap_detail`: one evaluated learner skill and occupation per row
- `vw_technology_demand`: one normalized technology and occupation per row
- `vw_sensitivity_analysis`: one learner profile, scenario, and occupation per row

The views aggregate one-to-many sources before joining them. This prevents skill and technology rows from multiplying one another and distorting counts, sums, wages, or recommendation scores.

## Matching Methodology

The primary recommendation uses:

```text
Overall Match Score
=
40% General Skill Match
+
60% Technology Match
```

### General skill alignment

O*NET importance is used as the occupation-specific weight. Only learner-provided skills are evaluated. Unreported skills are excluded rather than treated as zero proficiency.

For each evaluated skill, the reporting layer retains:

- occupation importance;
- learner level;
- matched/gap status;
- gap size;
- gap priority score (`skill gap × occupation importance`).

### Technology alignment

Technology examples are normalized into 11 categories, including SQL, Python, Power BI, Tableau, Excel, R, AWS, Azure, Hadoop, Spark, and Redshift.

Source-derived technology weight is calculated as:

```text
Base appearance: 1
Hot Technology: +1
In Demand: +2
```

Technology alignment uses an F1-style score combining precision and weighted recall.

## Sensitivity Analysis

The automated sensitivity step reruns all six occupations under three scenarios:

| Scenario | General skill weight | Technology weight |
|---|---:|---:|
| Skill heavy | 70% | 30% |
| Balanced | 50% | 50% |
| Technology heavy | 30% | 70% |

The pipeline produces 18 scenario–occupation results. In the current sample:

- Database Architects remain ranked first in all three scenarios;
- four occupations have no rank change;
- the maximum rank change is one position.

The project treats this as a stability check, not as predictive-model accuracy or validation against observed hiring outcomes.

## SQL Analytics

`sql/analysis_queries.sql` contains reusable queries organized into:

- Reporting Queries
- Ranking Queries
- Skill Gap Queries
- Labor Market Queries
- Sensitivity Analysis Queries
- Data Quality Checks

The queries use multi-table joins, multi-stage CTEs, `ROW_NUMBER()`, `RANK()`, `DENSE_RANK()`, windowed averages, `SUM`, `AVG`, `COUNT`, grouping, and conditional aggregation.

Each query answers an analytical or validation question. Window functions are used for occupation recommendations, top skills, technology tiers, wage/employment rankings, skill-gap priorities, and scenario stability.

## Automated Data Quality

`src/validate_data.py` checks:

- required tables, views, and columns;
- expected MVP row counts;
- O*NET and BLS SOC formats;
- duplicate business keys;
- required null values;
- missing wage or employment metrics;
- valid skill, technology, match, and sensitivity score ranges;
- technology-score formula consistency;
- foreign-key integrity;
- direct and parent-level mapping coverage;
- recommendation and sensitivity rank consistency;
- reporting-view row counts and declared grains.

The validation status system is:

- `PASS`: expected result
- `WARNING`: output remains usable but requires review
- `FAIL`: critical schema, integrity, or consistency problem; returns a non-zero exit code

The current pipeline passes 45 of 45 checks with no warnings or failures.

## Example Learner Profile

General skills:

- Critical Thinking: 4/5
- Reading Comprehension: 4/5
- Active Listening: 3/5
- Complex Problem Solving: 4/5
- Mathematics: 3/5
- Programming: 4/5
- Systems Analysis: 3/5
- Writing: 3/5
- Speaking: 3/5

Technologies:

- Python
- SQL
- Excel
- Power BI
- Tableau
- Azure

## Example Recommendation Output

| Rank | Occupation | Overall match | Annual median wage | Employment |
|---:|---|---:|---:|---:|
| 1 | Database Architects | 85.7% | $134,700 | 59,920 |
| 2 | Business Intelligence Analysts | 83.0% | $108,020* | 192,710* |
| 3 | Database Administrators | 81.7% | $101,510 | 76,140 |

\* Parent-level BLS estimates from Data Scientists (`15-2051`).

## Reporting Outputs

```text
outputs/
├── career_match_report.md
├── dashboard/
│   ├── executive-overview.png
│   ├── labor-market-comparison.png
│   └── skill-gap-analysis.png
├── figures/
│   ├── annual_median_wage_by_occupation.png
│   ├── employment_by_occupation.png
│   ├── technology_score_heatmap.png
│   └── ranking_sensitivity.png
└── tables/
    ├── career_match_recommendations.csv
    ├── data_validation_summary.csv
    ├── reporting_occupation_summary.csv
    ├── reporting_skill_gap_detail.csv
    ├── reporting_technology_demand.csv
    └── reporting_sensitivity_analysis.csv
```

Current reporting grains and row counts:

| Dataset | Grain | Rows |
|---|---|---:|
| Occupation summary | Profile × occupation | 6 |
| Skill-gap detail | Profile × occupation × evaluated skill | 54 |
| Technology demand | Occupation × normalized technology | 59 |
| Sensitivity analysis | Profile × scenario × occupation | 18 |

## Power BI Implementation

The Power BI dashboard has been built and reviewed in Power BI Desktop. It uses the four reporting CSVs as a compact semantic model for the Executive Overview, Skill Gap Analysis, and Labor Market Comparison pages.

The report includes KPI cards, ranked bar charts, scatter plots, a scenario-stability line chart, an occupation slicer, skill-gap detail, and a technology-importance matrix. Visual titles, axis labels, report theme, and page layout were standardized for portfolio presentation.

The `.pbix` file is not currently distributed in the repository. The committed reporting CSVs preserve the dashboard inputs, and the full analytical pipeline remains reproducible from source.

## Repository Structure

```text
smash-career-match/
├── data/
│   ├── raw/
│   └── processed/
├── database/
│   └── career_match.db
├── logs/
├── notebooks/
│   ├── 01_data_audit.ipynb
│   ├── 02_exploratory_analysis.ipynb
│   └── 03_model_validation.ipynb
├── outputs/
│   ├── figures/
│   └── tables/
├── sql/
│   ├── schema.sql
│   ├── reporting_views.sql
│   └── analysis_queries.sql
├── src/
│   ├── clean_onet.py
│   ├── clean_bls.py
│   ├── build_database.py
│   ├── matching.py
│   ├── sample_profile.py
│   ├── generate_report.py
│   ├── run_sensitivity_analysis.py
│   ├── validate_data.py
│   └── run_pipeline.py
├── README.md
├── requirements.txt
└── .gitignore
```

## Reproduce the Project

### Acquire the public source files

Raw source files are not stored in this repository because the full releases are large and can be downloaded from their official publishers.

1. Download the **O*NET 28.3 Excel database** from the [O*NET Database Releases Archive](https://www.onetcenter.org/db_releases.html), extract it, and place the workbooks under:

   ```text
   data/raw/onet/db_28_3_excel/
   ```

2. Download the **May 2023 national OEWS XLSX file** from the [BLS May 2023 National Occupational Employment and Wage Estimates](https://www.bls.gov/oes/2023/may/oes_nat.htm) and place it at:

   ```text
   data/raw/bls/oesm23nat/national_M2023_dl.xlsx
   ```

The pipeline reads three selected O*NET workbooks from the 40-workbook release plus the BLS national file. The small reporting CSVs under `outputs/tables/` are committed so the analytical results and future Power BI dashboard inputs can be reviewed without downloading the raw sources.

### Run the pipeline

Create and activate a virtual environment:

Python 3.10 or newer is recommended.

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
python3 -m pip install -r requirements.txt
```

Run the complete pipeline:

```bash
python3 src/run_pipeline.py
```

Expected summary:

```text
Pipeline completed successfully
Occupations loaded: 6
Skill records loaded: 210
Technology records loaded: 115
Market records loaded: 6
Match results created: 6
Sensitivity results created: 18
Reporting views available: 4
Validation: 45 passed, 0 warnings, 0 failures
```

Run SQL analysis separately:

```bash
sqlite3 -readonly database/career_match.db \
  ".read sql/analysis_queries.sql"
```

Run validation separately:

```bash
python3 src/validate_data.py
```

Each complete pipeline run creates a detailed timestamped log:

```text
logs/pipeline_YYYYMMDD_HHMMSS.log
```

## Limitations

- The MVP includes only six occupations.
- Learner proficiency is self-reported.
- Only learner-provided skills are evaluated; unreported skills are not interpreted as gaps.
- Technology normalization uses manually defined regex rules.
- O*NET technology records indicate occupational relevance, not strict hiring requirements.
- Business Intelligence Analysts use parent-level BLS market estimates.
- The data is historical and national; it does not represent current regional job availability.
- The project has no observed hiring-outcome labels and does not report predictive accuracy.
- The Power BI report is a portfolio-oriented analytical artifact rather than a deployed production application.

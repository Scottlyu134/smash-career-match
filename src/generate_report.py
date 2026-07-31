from pathlib import Path
import sqlite3

import pandas as pd

from matching import rank_occupations
from sample_profile import PROFILE_ID, SAMPLE_LEARNER


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATABASE_FILE = PROJECT_ROOT / "database" / "career_match.db"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
TABLES_DIR = OUTPUTS_DIR / "tables"

REPORT_FILE = OUTPUTS_DIR / "career_match_report.md"
SUMMARY_FILE = TABLES_DIR / "career_match_recommendations.csv"

GENERAL_SKILL_WEIGHT = 0.40
TECHNOLOGY_WEIGHT = 0.60


def load_market_data() -> pd.DataFrame:
    query = """
    SELECT
        o.onet_soc_code,
        o.title,
        m.total_employment,
        m.annual_median,
        m.annual_mean,
        m.mapping_level,
        m.bls_soc_code,
        m.bls_occupation_title,
        m.data_year,
        m.geography,
        m.source
    FROM occupations AS o
    JOIN market_data AS m
        ON o.onet_soc_code = m.onet_soc_code;
    """

    with sqlite3.connect(DATABASE_FILE) as connection:
        market_data = pd.read_sql_query(
            query,
            connection,
        )

    return market_data


def format_currency(value: float) -> str:
    if pd.isna(value):
        return "Not available"

    return f"${value:,.0f}"


def format_integer(value: float) -> str:
    if pd.isna(value):
        return "Not available"

    return f"{int(value):,}"


def format_percent(value: float) -> str:
    return f"{value * 100:.1f}%"


def format_skill_list(
    skills: list[dict],
    limit: int = 5,
) -> list[str]:
    return [
        skill["skill"]
        for skill in skills[:limit]
    ]


def format_technology_gaps(
    technologies: list[dict],
    limit: int = 5,
) -> list[str]:
    return [
        technology["technology"]
        for technology in technologies[:limit]
    ]


def build_recommendation_summary(
    matching_results: pd.DataFrame,
    market_data: pd.DataFrame,
    top_n: int = 3,
) -> pd.DataFrame:
    top_matches = matching_results.head(top_n).copy()

    summary = top_matches.merge(
        market_data,
        on=["onet_soc_code", "title"],
        how="left",
        validate="one_to_one",
    )

    summary["matched_technologies_text"] = (
        summary["matched_technologies"]
        .apply(lambda values: ", ".join(values))
    )

    summary["missing_technologies_text"] = (
        summary["missing_technologies"]
        .apply(
            lambda values: ", ".join(
                format_technology_gaps(values)
            )
        )
    )

    summary["matched_skills_text"] = (
        summary["matched_skills"]
        .apply(
            lambda values: ", ".join(
                format_skill_list(values)
            )
        )
    )

    summary["skill_gaps_text"] = (
        summary["missing_skills"]
        .apply(
            lambda values: ", ".join(
                format_skill_list(values)
            )
        )
    )

    selected_columns = [
        "rank",
        "onet_soc_code",
        "title",
        "overall_score",
        "general_skill_score",
        "profile_completeness",
        "technology_precision",
        "technology_recall",
        "technology_score",
        "matched_technologies_text",
        "missing_technologies_text",
        "matched_skills_text",
        "skill_gaps_text",
        "total_employment",
        "annual_median",
        "annual_mean",
        "mapping_level",
        "bls_soc_code",
        "bls_occupation_title",
        "source",
    ]

    return summary[selected_columns]


def persist_match_results(
    matching_results: pd.DataFrame,
    profile_id: str,
    general_skill_weight: float,
    technology_weight: float,
) -> None:
    result_rows = []
    skill_detail_rows = []

    for _, result in matching_results.iterrows():
        onet_soc_code = result["onet_soc_code"]

        result_rows.append(
            (
                profile_id,
                onet_soc_code,
                int(result["rank"]),
                float(result["baseline_score"]),
                float(result["general_skill_score"]),
                float(result["profile_completeness"]),
                float(result["technology_precision"]),
                float(result["technology_recall"]),
                float(result["technology_score"]),
                float(result["overall_score"]),
                general_skill_weight,
                technology_weight,
            )
        )

        evaluated_skills = [
            (detail, "matched")
            for detail in result["matched_skills"]
        ] + [
            (detail, "gap")
            for detail in result["missing_skills"]
        ]

        for detail, match_status in evaluated_skills:
            skill_detail_rows.append(
                (
                    profile_id,
                    onet_soc_code,
                    detail["element_id"],
                    float(detail["learner_level"]),
                    float(detail.get("gap", 0.0)),
                    match_status,
                )
            )

    with sqlite3.connect(DATABASE_FILE) as connection:
        connection.execute("PRAGMA foreign_keys = ON;")
        connection.execute(
            "DELETE FROM match_skill_details WHERE profile_id = ?",
            (profile_id,),
        )
        connection.execute(
            "DELETE FROM match_results WHERE profile_id = ?",
            (profile_id,),
        )
        connection.executemany(
            """
            INSERT INTO match_results (
                profile_id,
                onet_soc_code,
                recommendation_rank,
                baseline_score,
                general_skill_score,
                profile_completeness,
                technology_precision,
                technology_recall,
                technology_score,
                overall_score,
                general_skill_weight,
                technology_weight
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            result_rows,
        )
        connection.executemany(
            """
            INSERT INTO match_skill_details (
                profile_id,
                onet_soc_code,
                element_id,
                learner_level,
                skill_gap,
                match_status
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            skill_detail_rows,
        )

        foreign_key_issues = connection.execute(
            "PRAGMA foreign_key_check;"
        ).fetchall()

        if foreign_key_issues:
            raise ValueError(
                "Match-result foreign key validation failed: "
                f"{foreign_key_issues}"
            )

        connection.commit()


def build_markdown_report(
    learner_profile: dict,
    recommendation_summary: pd.DataFrame,
) -> str:
    lines = [
        "# Career Match Recommendation Report",
        "",
        "## Learner Profile",
        "",
        "### General Skills",
        "",
    ]

    for skill, level in learner_profile[
        "general_skills"
    ].items():
        lines.append(
            f"- {skill}: {level}/5"
        )

    lines.extend(
        [
            "",
            "### Technologies",
            "",
        ]
    )

    for technology in learner_profile[
        "technologies"
    ]:
        lines.append(
            f"- {technology}"
        )

    lines.extend(
        [
            "",
            "## Top Career Recommendations",
            "",
        ]
    )

    for _, row in recommendation_summary.iterrows():
        lines.extend(
            [
                f"## #{int(row['rank'])} {row['title']}",
                "",
                f"**Overall Match:** "
                f"{format_percent(row['overall_score'])}",
                "",
                f"**General Skill Match:** "
                f"{format_percent(row['general_skill_score'])}",
                "",
                f"**Technology Match:** "
                f"{format_percent(row['technology_score'])}",
                "",
                f"**Technology Precision:** "
                f"{format_percent(row['technology_precision'])}",
                "",
                f"**Technology Recall:** "
                f"{format_percent(row['technology_recall'])}",
                "",
                f"**Profile Completeness:** "
                f"{format_percent(row['profile_completeness'])}",
                "",
                "### Strong Matches",
                "",
                "**Matched technologies**",
                "",
            ]
        )

        matched_technologies = [
            value.strip()
            for value in row[
                "matched_technologies_text"
            ].split(",")
            if value.strip()
        ]

        for technology in matched_technologies:
            lines.append(
                f"- {technology}"
            )

        lines.extend(
            [
                "",
                "**Matched general skills**",
                "",
            ]
        )

        matched_skills = [
            value.strip()
            for value in row[
                "matched_skills_text"
            ].split(",")
            if value.strip()
        ]

        if matched_skills:
            for skill in matched_skills:
                lines.append(
                    f"- {skill}"
                )
        else:
            lines.append(
                "- No fully matched general skills "
                "among the provided inputs."
            )

        lines.extend(
            [
                "",
                "### Priority Gaps",
                "",
                "**Technology gaps**",
                "",
            ]
        )

        technology_gaps = [
            value.strip()
            for value in row[
                "missing_technologies_text"
            ].split(",")
            if value.strip()
        ]

        if technology_gaps:
            for technology in technology_gaps:
                lines.append(
                    f"- {technology}"
                )
        else:
            lines.append(
                "- No identified technology gaps."
            )

        lines.extend(
            [
                "",
                "**General skill gaps**",
                "",
            ]
        )

        skill_gaps = [
            value.strip()
            for value in row[
                "skill_gaps_text"
            ].split(",")
            if value.strip()
        ]

        if skill_gaps:
            for skill in skill_gaps:
                lines.append(
                    f"- {skill}"
                )
        else:
            lines.append(
                "- No identified general skill gaps "
                "among the provided inputs."
            )

        lines.extend(
            [
                "",
                "### Market Information",
                "",
                f"- Total employment: "
                f"{format_integer(row['total_employment'])}",
                f"- Annual median wage: "
                f"{format_currency(row['annual_median'])}",
                f"- Annual mean wage: "
                f"{format_currency(row['annual_mean'])}",
                f"- BLS SOC: {row['bls_soc_code']}",
                f"- BLS occupation: "
                f"{row['bls_occupation_title']}",
                f"- Mapping level: "
                f"{row['mapping_level']}",
                f"- Source: {row['source']}",
                "",
            ]
        )

        if row["mapping_level"] == "parent":
            lines.extend(
                [
                    "> Note: BLS does not report this "
                    "O*NET occupation separately. Market "
                    "estimates use the parent SOC category.",
                    "",
                ]
            )

    lines.extend(
        [
            "## Methodology",
            "",
            "- General skills are weighted using O*NET "
            "occupation importance scores.",
            "- Technology alignment uses an F1-style score "
            "combining precision and recall.",
            "- Final ranking uses 40% general skill match "
            "and 60% technology match.",
            "- Unreported learner skills are excluded from "
            "the skill score rather than treated as zero.",
            "",
            "## Limitations",
            "",
            "- Learner proficiency is self-reported.",
            "- The technology taxonomy is manually normalized.",
            "- O*NET technology records indicate relevance, "
            "not strict hiring requirements.",
            "- The model has no observed hiring-outcome labels.",
            "- Business Intelligence Analysts use parent-level "
            "BLS market estimates.",
            "",
        ]
    )

    return "\n".join(lines)


def save_outputs(
    recommendation_summary: pd.DataFrame,
    report_text: str,
) -> None:
    OUTPUTS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    TABLES_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    recommendation_summary.to_csv(
        SUMMARY_FILE,
        index=False,
    )

    REPORT_FILE.write_text(
        report_text,
        encoding="utf-8",
    )


def main() -> None:
    matching_results = rank_occupations(
        SAMPLE_LEARNER,
        general_skill_weight=GENERAL_SKILL_WEIGHT,
        technology_weight=TECHNOLOGY_WEIGHT,
    )

    persist_match_results(
        matching_results,
        profile_id=PROFILE_ID,
        general_skill_weight=GENERAL_SKILL_WEIGHT,
        technology_weight=TECHNOLOGY_WEIGHT,
    )

    market_data = load_market_data()

    recommendation_summary = (
        build_recommendation_summary(
            matching_results,
            market_data,
            top_n=3,
        )
    )

    report_text = build_markdown_report(
        SAMPLE_LEARNER,
        recommendation_summary,
    )

    save_outputs(
        recommendation_summary,
        report_text,
    )

    print("Recommendation report generated.")
    print(f"Markdown report: {REPORT_FILE}")
    print(f"CSV summary: {SUMMARY_FILE}")
    print()
    print(
        recommendation_summary[
            [
                "rank",
                "title",
                "overall_score",
                "annual_median",
                "total_employment",
            ]
        ]
        .round(3)
        .to_string(index=False)
    )


if __name__ == "__main__":
    main()

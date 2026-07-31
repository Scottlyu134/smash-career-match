from pathlib import Path
import re

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ONET_RAW_DIR = PROJECT_ROOT / "data" / "raw" / "onet" / "db_28_3_excel"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

TARGET_TITLES = [
    "Computer Systems Analysts",
    "Information Security Analysts",
    "Database Administrators",
    "Database Architects",
    "Operations Research Analysts",
    "Business Intelligence Analysts",
]

TECHNOLOGY_PATTERNS = {
    "SQL": [
        r"\bSQL\b",
        r"MySQL",
        r"PostgreSQL",
        r"SQL Server",
        r"SSIS",
        r"SSRS",
    ],
    "Python": [
        r"\bPython\b",
    ],
    "Power BI": [
        r"Power BI",
    ],
    "Tableau": [
        r"Tableau",
    ],
    "Excel": [
        r"\bExcel\b",
    ],
    "R": [
        r"^R$",
        r"R programming",
        r"The R Project",
    ],
    "AWS": [
        r"Amazon Web Services",
        r"\bAWS\b",
    ],
    "Azure": [
        r"Microsoft Azure",
        r"\bAzure\b",
    ],
    "Snowflake": [
        r"Snowflake",
    ],
    "Redshift": [
        r"Redshift",
    ],
    "Hadoop": [
        r"Hadoop",
    ],
    "Spark": [
        r"Apache Spark",
        r"PySpark",
    ],
}


def load_onet_files() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    occupation_df = pd.read_excel(
        ONET_RAW_DIR / "Occupation Data.xlsx"
    )

    skills_df = pd.read_excel(
        ONET_RAW_DIR / "Skills.xlsx"
    )

    technology_df = pd.read_excel(
        ONET_RAW_DIR / "Technology Skills.xlsx"
    )

    return occupation_df, skills_df, technology_df


def clean_occupations(
    occupation_df: pd.DataFrame,
) -> pd.DataFrame:
    cleaned = occupation_df[
        occupation_df["Title"].isin(TARGET_TITLES)
    ].copy()

    cleaned = cleaned[
        [
            "O*NET-SOC Code",
            "Title",
            "Description",
        ]
    ].sort_values("O*NET-SOC Code")

    return cleaned.reset_index(drop=True)


def clean_skills(
    skills_df: pd.DataFrame,
    target_codes: list[str],
) -> pd.DataFrame:
    cleaned = skills_df[
        (skills_df["O*NET-SOC Code"].isin(target_codes))
        & (skills_df["Scale ID"] == "IM")
    ].copy()

    cleaned = cleaned[
        [
            "O*NET-SOC Code",
            "Title",
            "Element ID",
            "Element Name",
            "Data Value",
            "Not Relevant",
            "Date",
        ]
    ].rename(
        columns={
            "Element Name": "Skill",
            "Data Value": "Importance",
        }
    )

    cleaned = cleaned.sort_values(
        ["O*NET-SOC Code", "Importance"],
        ascending=[True, False],
    )

    return cleaned.reset_index(drop=True)


def normalize_technology(
    technology_df: pd.DataFrame,
    target_codes: list[str],
) -> pd.DataFrame:
    filtered = technology_df[
        technology_df["O*NET-SOC Code"].isin(target_codes)
    ].copy()

    normalized_rows = []

    for _, row in filtered.iterrows():
        example = str(row["Example"])

        for category, patterns in TECHNOLOGY_PATTERNS.items():
            matched = any(
                re.search(
                    pattern,
                    example,
                    flags=re.IGNORECASE,
                )
                for pattern in patterns
            )

            if matched:
                technology_score = (
                    1
                    + int(row["Hot Technology"] == "Y")
                    + 2 * int(row["In Demand"] == "Y")
                )

                normalized_rows.append(
                    {
                        "O*NET-SOC Code": row["O*NET-SOC Code"],
                        "Title": row["Title"],
                        "Technology": category,
                        "Original Example": row["Example"],
                        "Hot Technology": row["Hot Technology"],
                        "In Demand": row["In Demand"],
                        "Technology Score": technology_score,
                    }
                )

    normalized = pd.DataFrame(normalized_rows)

    normalized = normalized.sort_values(
        [
            "O*NET-SOC Code",
            "Technology",
            "Technology Score",
        ],
        ascending=[True, True, False],
    )

    return normalized.reset_index(drop=True)


def build_technology_matrix(
    normalized_technology: pd.DataFrame,
) -> pd.DataFrame:
    matrix = (
        normalized_technology
        .pivot_table(
            index=["O*NET-SOC Code", "Title"],
            columns="Technology",
            values="Technology Score",
            aggfunc="max",
            fill_value=0,
        )
        .reset_index()
    )

    matrix.columns.name = None

    return matrix


def save_outputs(
    occupations: pd.DataFrame,
    skills: pd.DataFrame,
    technology: pd.DataFrame,
    technology_matrix: pd.DataFrame,
) -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    occupations.to_csv(
        PROCESSED_DIR / "onet_occupations.csv",
        index=False,
    )

    skills.to_csv(
        PROCESSED_DIR / "onet_skills.csv",
        index=False,
    )

    technology.to_csv(
        PROCESSED_DIR / "onet_technology.csv",
        index=False,
    )

    technology_matrix.to_csv(
        PROCESSED_DIR / "onet_technology_matrix.csv",
        index=False,
    )


def main() -> None:
    occupation_df, skills_df, technology_df = load_onet_files()

    occupations = clean_occupations(occupation_df)
    target_codes = occupations["O*NET-SOC Code"].tolist()

    skills = clean_skills(
        skills_df,
        target_codes,
    )

    technology = normalize_technology(
        technology_df,
        target_codes,
    )

    technology_matrix = build_technology_matrix(
        technology
    )

    save_outputs(
        occupations,
        skills,
        technology,
        technology_matrix,
    )

    print("O*NET cleaning pipeline completed.")
    print(f"Occupations: {len(occupations)}")
    print(f"Skill rows: {len(skills)}")
    print(f"Technology rows: {len(technology)}")
    print(f"Processed directory: {PROCESSED_DIR}")


if __name__ == "__main__":
    main()
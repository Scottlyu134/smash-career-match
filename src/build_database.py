from pathlib import Path
import sqlite3

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]

PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
DATABASE_DIR = PROJECT_ROOT / "database"
DATABASE_FILE = DATABASE_DIR / "career_match.db"
SCHEMA_FILE = PROJECT_ROOT / "sql" / "schema.sql"
REPORTING_VIEWS_FILE = PROJECT_ROOT / "sql" / "reporting_views.sql"


def load_processed_data() -> dict[str, pd.DataFrame]:
    occupations = pd.read_csv(
        PROCESSED_DIR / "onet_occupations.csv",
        dtype={"O*NET-SOC Code": str},
    )

    skills = pd.read_csv(
        PROCESSED_DIR / "onet_skills.csv",
        dtype={
            "O*NET-SOC Code": str,
            "Element ID": str,
        },
    )

    technologies = pd.read_csv(
        PROCESSED_DIR / "onet_technology.csv",
        dtype={"O*NET-SOC Code": str},
    )

    market_data = pd.read_csv(
        PROCESSED_DIR / "bls_national_market_2023.csv",
        dtype={
            "O*NET-SOC Code": str,
            "BLS_SOC_CODE": str,
        },
    )

    return {
        "occupations": occupations,
        "skills": skills,
        "technologies": technologies,
        "market_data": market_data,
    }


def prepare_occupations(
    occupations: pd.DataFrame,
) -> pd.DataFrame:
    cleaned = occupations.rename(
        columns={
            "O*NET-SOC Code": "onet_soc_code",
            "Title": "title",
            "Description": "description",
        }
    )

    return cleaned[
        [
            "onet_soc_code",
            "title",
            "description",
        ]
    ]


def prepare_skills(
    skills: pd.DataFrame,
) -> pd.DataFrame:
    cleaned = skills.rename(
        columns={
            "O*NET-SOC Code": "onet_soc_code",
            "Element ID": "element_id",
            "Skill": "skill",
            "Importance": "importance",
            "Not Relevant": "not_relevant",
            "Date": "data_date",
        }
    )

    return cleaned[
        [
            "onet_soc_code",
            "element_id",
            "skill",
            "importance",
            "not_relevant",
            "data_date",
        ]
    ]


def prepare_technologies(
    technologies: pd.DataFrame,
) -> pd.DataFrame:
    cleaned = technologies.rename(
        columns={
            "O*NET-SOC Code": "onet_soc_code",
            "Technology": "technology",
            "Original Example": "original_example",
            "Hot Technology": "hot_technology",
            "In Demand": "in_demand",
            "Technology Score": "technology_score",
        }
    )

    return cleaned[
        [
            "onet_soc_code",
            "technology",
            "original_example",
            "hot_technology",
            "in_demand",
            "technology_score",
        ]
    ]


def prepare_market_data(
    market_data: pd.DataFrame,
) -> pd.DataFrame:
    cleaned = market_data.rename(
        columns={
            "O*NET-SOC Code": "onet_soc_code",
            "BLS_SOC_CODE": "bls_soc_code",
            "OCC_TITLE": "bls_occupation_title",
            "TOT_EMP": "total_employment",
            "H_MEAN": "hourly_mean",
            "A_MEAN": "annual_mean",
            "H_MEDIAN": "hourly_median",
            "A_MEDIAN": "annual_median",
            "A_PCT10": "annual_pct10",
            "A_PCT25": "annual_pct25",
            "A_PCT75": "annual_pct75",
            "A_PCT90": "annual_pct90",
        }
    )

    return cleaned[
        [
            "onet_soc_code",
            "bls_soc_code",
            "bls_occupation_title",
            "mapping_level",
            "total_employment",
            "hourly_mean",
            "annual_mean",
            "hourly_median",
            "annual_median",
            "annual_pct10",
            "annual_pct25",
            "annual_pct75",
            "annual_pct90",
            "data_year",
            "geography",
            "source",
        ]
    ]


def create_schema(
    connection: sqlite3.Connection,
) -> None:
    schema_sql = SCHEMA_FILE.read_text(
        encoding="utf-8"
    )

    connection.executescript(schema_sql)


def create_reporting_views(
    connection: sqlite3.Connection,
) -> None:
    reporting_views_sql = REPORTING_VIEWS_FILE.read_text(
        encoding="utf-8"
    )

    connection.executescript(reporting_views_sql)


def insert_data(
    connection: sqlite3.Connection,
    tables: dict[str, pd.DataFrame],
) -> None:
    tables["occupations"].to_sql(
        "occupations",
        connection,
        if_exists="append",
        index=False,
    )

    tables["skills"].to_sql(
        "occupation_skills",
        connection,
        if_exists="append",
        index=False,
    )

    tables["technologies"].to_sql(
        "occupation_technologies",
        connection,
        if_exists="append",
        index=False,
    )

    tables["market_data"].to_sql(
        "market_data",
        connection,
        if_exists="append",
        index=False,
    )


def validate_database(
    connection: sqlite3.Connection,
) -> None:
    expected_counts = {
        "occupations": 6,
        "occupation_skills": 210,
        "occupation_technologies": 115,
        "market_data": 6,
    }

    for table_name, expected_count in expected_counts.items():
        query = f"""
            SELECT COUNT(*)
            FROM {table_name}
        """

        actual_count = connection.execute(
            query
        ).fetchone()[0]

        if actual_count != expected_count:
            raise ValueError(
                f"{table_name}: expected "
                f"{expected_count} rows, "
                f"found {actual_count}."
            )

        print(
            f"{table_name}: "
            f"{actual_count} rows"
        )

    foreign_key_issues = connection.execute(
        "PRAGMA foreign_key_check;"
    ).fetchall()

    if foreign_key_issues:
        raise ValueError(
            "Foreign key validation failed: "
            f"{foreign_key_issues}"
        )


def main() -> None:
    DATABASE_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    raw_data = load_processed_data()

    prepared_tables = {
        "occupations": prepare_occupations(
            raw_data["occupations"]
        ),
        "skills": prepare_skills(
            raw_data["skills"]
        ),
        "technologies": prepare_technologies(
            raw_data["technologies"]
        ),
        "market_data": prepare_market_data(
            raw_data["market_data"]
        ),
    }

    with sqlite3.connect(DATABASE_FILE) as connection:
        connection.execute(
            "PRAGMA foreign_keys = ON;"
        )

        create_schema(connection)

        insert_data(
            connection,
            prepared_tables,
        )

        create_reporting_views(connection)

        validate_database(connection)

        connection.commit()

    print("Database build completed.")
    print(f"Database file: {DATABASE_FILE}")


if __name__ == "__main__":
    main()

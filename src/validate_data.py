from __future__ import annotations

import argparse
import csv
from dataclasses import asdict, dataclass
from pathlib import Path
import re
import sqlite3


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATABASE_FILE = PROJECT_ROOT / "database" / "career_match.db"
DEFAULT_OUTPUT_FILE = (
    PROJECT_ROOT
    / "outputs"
    / "tables"
    / "data_validation_summary.csv"
)

ONET_SOC_PATTERN = re.compile(r"^\d{2}-\d{4}\.\d{2}$")
BLS_SOC_PATTERN = re.compile(r"^\d{2}-\d{4}$")

REQUIRED_COLUMNS = {
    "occupations": {
        "onet_soc_code",
        "title",
        "description",
    },
    "occupation_skills": {
        "onet_soc_code",
        "element_id",
        "skill",
        "importance",
        "not_relevant",
        "data_date",
    },
    "occupation_technologies": {
        "technology_id",
        "onet_soc_code",
        "technology",
        "original_example",
        "hot_technology",
        "in_demand",
        "technology_score",
    },
    "market_data": {
        "market_id",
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
    },
    "match_results": {
        "profile_id",
        "onet_soc_code",
        "recommendation_rank",
        "baseline_score",
        "general_skill_score",
        "profile_completeness",
        "technology_precision",
        "technology_recall",
        "technology_score",
        "overall_score",
        "general_skill_weight",
        "technology_weight",
    },
    "match_skill_details": {
        "profile_id",
        "onet_soc_code",
        "element_id",
        "learner_level",
        "skill_gap",
        "match_status",
    },
    "sensitivity_results": {
        "profile_id",
        "scenario",
        "onet_soc_code",
        "recommendation_rank",
        "general_skill_weight",
        "technology_weight",
        "general_skill_score",
        "technology_score",
        "overall_score",
    },
}

REQUIRED_REPORTING_VIEW_COLUMNS = {
    "vw_occupation_summary": {
        "profile_id",
        "onet_soc_code",
        "title",
        "recommendation_rank",
        "overall_score",
        "skill_gap_count",
        "weighted_skill_gap",
        "total_employment",
        "annual_median",
        "mapping_level",
    },
    "vw_skill_gap_detail": {
        "profile_id",
        "onet_soc_code",
        "element_id",
        "skill",
        "occupation_importance",
        "learner_level",
        "skill_gap",
        "match_status",
        "gap_priority_score",
        "gap_priority_rank",
    },
    "vw_technology_demand": {
        "onet_soc_code",
        "title",
        "technology",
        "technology_score",
        "technology_rank",
        "source_example_count",
        "is_hot_technology",
        "is_in_demand",
    },
    "vw_sensitivity_analysis": {
        "profile_id",
        "scenario",
        "scenario_order",
        "onet_soc_code",
        "title",
        "recommendation_rank",
        "general_skill_weight",
        "technology_weight",
        "overall_score",
        "best_rank",
        "worst_rank",
        "rank_change_range",
        "rank_change_vs_balanced",
    },
}

# These counts describe the intentionally scoped six-occupation MVP.
# A source or scope change should update the pipeline and these baselines
# together, rather than silently changing the reporting grain.
EXPECTED_ROW_COUNTS = {
    "occupations": 6,
    "occupation_skills": 210,
    "occupation_technologies": 115,
    "market_data": 6,
    "match_results": 6,
    "match_skill_details": 54,
    "sensitivity_results": 18,
}


@dataclass
class ValidationResult:
    category: str
    check_name: str
    status: str
    issue_count: int
    expected: str
    actual: str
    details: str


def add_result(
    results: list[ValidationResult],
    *,
    category: str,
    check_name: str,
    issue_count: int,
    failure_status: str = "FAIL",
    expected: str = "0 issues",
    actual: str | None = None,
    pass_details: str = "Check passed.",
    failure_details: str = "Validation issue detected.",
) -> None:
    status = "PASS" if issue_count == 0 else failure_status
    details = pass_details if issue_count == 0 else failure_details
    results.append(
        ValidationResult(
            category=category,
            check_name=check_name,
            status=status,
            issue_count=issue_count,
            expected=expected,
            actual=actual if actual is not None else str(issue_count),
            details=details,
        )
    )


def scalar(
    connection: sqlite3.Connection,
    query: str,
    parameters: tuple = (),
) -> int:
    return int(connection.execute(query, parameters).fetchone()[0])


def validate_schema(
    connection: sqlite3.Connection,
    results: list[ValidationResult],
) -> bool:
    existing_tables = {
        row[0]
        for row in connection.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            """
        )
    }

    missing_tables = set(REQUIRED_COLUMNS) - existing_tables
    add_result(
        results,
        category="schema",
        check_name="required_tables",
        issue_count=len(missing_tables),
        expected=f"{len(REQUIRED_COLUMNS)} required tables",
        actual=f"{len(REQUIRED_COLUMNS) - len(missing_tables)} present",
        pass_details="All required tables are present.",
        failure_details=(
            "Missing tables: " + ", ".join(sorted(missing_tables))
        ),
    )

    existing_views = {
        row[0]
        for row in connection.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'view'
            """
        )
    }
    missing_views = set(REQUIRED_REPORTING_VIEW_COLUMNS) - existing_views
    add_result(
        results,
        category="schema",
        check_name="required_reporting_views",
        issue_count=len(missing_views),
        expected=f"{len(REQUIRED_REPORTING_VIEW_COLUMNS)} reporting views",
        actual=(
            f"{len(REQUIRED_REPORTING_VIEW_COLUMNS) - len(missing_views)} "
            "present"
        ),
        pass_details="All required reporting views are present.",
        failure_details=(
            "Missing reporting views: " + ", ".join(sorted(missing_views))
        ),
    )

    missing_column_count = 0
    missing_column_details = []

    for table_name, required_columns in REQUIRED_COLUMNS.items():
        if table_name not in existing_tables:
            continue

        table_columns = {
            row[1]
            for row in connection.execute(
                f"PRAGMA table_info({table_name})"
            )
        }
        missing_columns = required_columns - table_columns
        missing_column_count += len(missing_columns)

        if missing_columns:
            missing_column_details.append(
                f"{table_name}: {', '.join(sorted(missing_columns))}"
            )

    add_result(
        results,
        category="schema",
        check_name="required_columns",
        issue_count=missing_column_count,
        expected="all required columns",
        actual=f"{missing_column_count} missing",
        pass_details="All required columns are present.",
        failure_details="; ".join(missing_column_details),
    )

    missing_view_column_count = 0
    missing_view_column_details = []

    for view_name, required_columns in (
        REQUIRED_REPORTING_VIEW_COLUMNS.items()
    ):
        if view_name not in existing_views:
            continue

        view_columns = {
            row[1]
            for row in connection.execute(
                f"PRAGMA table_info({view_name})"
            )
        }
        missing_columns = required_columns - view_columns
        missing_view_column_count += len(missing_columns)

        if missing_columns:
            missing_view_column_details.append(
                f"{view_name}: {', '.join(sorted(missing_columns))}"
            )

    add_result(
        results,
        category="schema",
        check_name="required_reporting_view_columns",
        issue_count=missing_view_column_count,
        expected="all required reporting columns",
        actual=f"{missing_view_column_count} missing",
        pass_details="All required reporting-view columns are present.",
        failure_details="; ".join(missing_view_column_details),
    )

    return (
        missing_tables == set()
        and missing_column_count == 0
        and missing_views == set()
        and missing_view_column_count == 0
    )


def validate_row_counts(
    connection: sqlite3.Connection,
    results: list[ValidationResult],
) -> None:
    for table_name, expected_count in EXPECTED_ROW_COUNTS.items():
        actual_count = scalar(
            connection,
            f"SELECT COUNT(*) FROM {table_name}",
        )
        difference = abs(actual_count - expected_count)
        add_result(
            results,
            category="row_count",
            check_name=f"{table_name}_row_count",
            issue_count=difference,
            expected=str(expected_count),
            actual=str(actual_count),
            pass_details=(
                f"{table_name} contains the expected {expected_count} rows."
            ),
            failure_details=(
                f"Expected {expected_count} rows but found {actual_count}."
            ),
        )


def validate_soc_codes(
    connection: sqlite3.Connection,
    results: list[ValidationResult],
) -> None:
    onet_codes = {
        row[0]
        for row in connection.execute(
            "SELECT onet_soc_code FROM occupations"
        )
    }
    invalid_onet_codes = sorted(
        code
        for code in onet_codes
        if not ONET_SOC_PATTERN.fullmatch(code or "")
    )
    add_result(
        results,
        category="soc_mapping",
        check_name="onet_soc_format",
        issue_count=len(invalid_onet_codes),
        pass_details="All O*NET-SOC codes use the NN-NNNN.NN format.",
        failure_details=(
            "Invalid O*NET-SOC codes: " + ", ".join(invalid_onet_codes)
        ),
    )

    bls_codes = {
        row[0]
        for row in connection.execute(
            "SELECT bls_soc_code FROM market_data"
        )
    }
    invalid_bls_codes = sorted(
        code
        for code in bls_codes
        if not BLS_SOC_PATTERN.fullmatch(code or "")
    )
    add_result(
        results,
        category="soc_mapping",
        check_name="bls_soc_format",
        issue_count=len(invalid_bls_codes),
        pass_details="All BLS SOC codes use the NN-NNNN format.",
        failure_details=(
            "Invalid BLS SOC codes: " + ", ".join(invalid_bls_codes)
        ),
    )


def validate_duplicates(
    connection: sqlite3.Connection,
    results: list[ValidationResult],
) -> None:
    duplicate_queries = {
        "duplicate_occupation_codes": """
            SELECT COUNT(*)
            FROM (
                SELECT onet_soc_code
                FROM occupations
                GROUP BY onet_soc_code
                HAVING COUNT(*) > 1
            )
        """,
        "duplicate_skill_keys": """
            SELECT COUNT(*)
            FROM (
                SELECT onet_soc_code, element_id
                FROM occupation_skills
                GROUP BY onet_soc_code, element_id
                HAVING COUNT(*) > 1
            )
        """,
        "duplicate_technology_records": """
            SELECT COUNT(*)
            FROM (
                SELECT onet_soc_code, technology, original_example
                FROM occupation_technologies
                GROUP BY onet_soc_code, technology, original_example
                HAVING COUNT(*) > 1
            )
        """,
        "duplicate_market_records": """
            SELECT COUNT(*)
            FROM (
                SELECT onet_soc_code, data_year, geography
                FROM market_data
                GROUP BY onet_soc_code, data_year, geography
                HAVING COUNT(*) > 1
            )
        """,
        "duplicate_match_ranks": """
            SELECT COUNT(*)
            FROM (
                SELECT profile_id, recommendation_rank
                FROM match_results
                GROUP BY profile_id, recommendation_rank
                HAVING COUNT(*) > 1
            )
        """,
    }

    for check_name, query in duplicate_queries.items():
        add_result(
            results,
            category="duplicates",
            check_name=check_name,
            issue_count=scalar(connection, query),
            pass_details="No duplicate business keys were found.",
            failure_details="Duplicate business keys were found.",
        )


def validate_nulls_and_ranges(
    connection: sqlite3.Connection,
    results: list[ValidationResult],
) -> None:
    add_result(
        results,
        category="completeness",
        check_name="missing_wage_or_employment",
        issue_count=scalar(
            connection,
            """
            SELECT COUNT(*)
            FROM market_data
            WHERE annual_median IS NULL
                OR total_employment IS NULL
            """,
        ),
        failure_status="WARNING",
        pass_details="All market rows include wage and employment values.",
        failure_details=(
            "Market rows with missing wage or employment will remain usable "
            "but produce incomplete dashboard metrics."
        ),
    )

    required_null_queries = {
        "null_required_occupation_values": """
            SELECT COUNT(*) FROM occupations
            WHERE onet_soc_code IS NULL OR title IS NULL
        """,
        "null_required_skill_values": """
            SELECT COUNT(*) FROM occupation_skills
            WHERE onet_soc_code IS NULL
                OR element_id IS NULL
                OR skill IS NULL
                OR importance IS NULL
        """,
        "null_required_technology_values": """
            SELECT COUNT(*) FROM occupation_technologies
            WHERE onet_soc_code IS NULL
                OR technology IS NULL
                OR original_example IS NULL
                OR technology_score IS NULL
        """,
        "null_required_match_values": """
            SELECT COUNT(*) FROM match_results
            WHERE profile_id IS NULL
                OR onet_soc_code IS NULL
                OR recommendation_rank IS NULL
                OR overall_score IS NULL
        """,
    }

    for check_name, query in required_null_queries.items():
        add_result(
            results,
            category="completeness",
            check_name=check_name,
            issue_count=scalar(connection, query),
            pass_details="No required values are null.",
            failure_details="Required null values were found.",
        )

    range_queries = {
        "invalid_skill_importance": """
            SELECT COUNT(*) FROM occupation_skills
            WHERE importance < 0 OR importance > 5
        """,
        "invalid_technology_score": """
            SELECT COUNT(*) FROM occupation_technologies
            WHERE technology_score < 1 OR technology_score > 4
        """,
        "technology_score_flag_mismatch": """
            SELECT COUNT(*) FROM occupation_technologies
            WHERE technology_score != (
                1
                + CASE WHEN hot_technology = 'Y' THEN 1 ELSE 0 END
                + CASE WHEN in_demand = 'Y' THEN 2 ELSE 0 END
            )
        """,
        "invalid_match_scores": """
            SELECT COUNT(*) FROM match_results
            WHERE baseline_score NOT BETWEEN 0 AND 1
                OR general_skill_score NOT BETWEEN 0 AND 1
                OR profile_completeness NOT BETWEEN 0 AND 1
                OR technology_precision NOT BETWEEN 0 AND 1
                OR technology_recall NOT BETWEEN 0 AND 1
                OR technology_score NOT BETWEEN 0 AND 1
                OR overall_score NOT BETWEEN 0 AND 1
        """,
        "invalid_skill_gaps": """
            SELECT COUNT(*) FROM match_skill_details
            WHERE skill_gap < 0
                OR match_status NOT IN ('matched', 'gap')
                OR (match_status = 'matched' AND skill_gap != 0)
                OR (match_status = 'gap' AND skill_gap <= 0)
        """,
        "invalid_sensitivity_results": """
            SELECT COUNT(*) FROM sensitivity_results
            WHERE general_skill_weight NOT BETWEEN 0 AND 1
                OR technology_weight NOT BETWEEN 0 AND 1
                OR general_skill_score NOT BETWEEN 0 AND 1
                OR technology_score NOT BETWEEN 0 AND 1
                OR overall_score NOT BETWEEN 0 AND 1
                OR ABS(
                    general_skill_weight
                    + technology_weight
                    - 1.0
                ) >= 0.000001
                OR ABS(
                    overall_score
                    - (
                        general_skill_weight * general_skill_score
                        + technology_weight * technology_score
                    )
                ) >= 0.000001
        """,
    }

    for check_name, query in range_queries.items():
        add_result(
            results,
            category="validity",
            check_name=check_name,
            issue_count=scalar(connection, query),
            pass_details="All values are within the expected domain.",
            failure_details="Values outside the expected domain were found.",
        )


def validate_relationships(
    connection: sqlite3.Connection,
    results: list[ValidationResult],
) -> None:
    foreign_key_issues = connection.execute(
        "PRAGMA foreign_key_check;"
    ).fetchall()
    add_result(
        results,
        category="referential_integrity",
        check_name="foreign_key_integrity",
        issue_count=len(foreign_key_issues),
        pass_details="All foreign-key relationships are valid.",
        failure_details=f"Foreign-key issues: {foreign_key_issues}",
    )


def validate_reporting_views(
    connection: sqlite3.Connection,
    results: list[ValidationResult],
) -> None:
    row_count_checks = {
        "occupation_summary_row_count": (
            "SELECT COUNT(*) FROM vw_occupation_summary",
            "SELECT COUNT(*) FROM match_results",
        ),
        "skill_gap_detail_row_count": (
            "SELECT COUNT(*) FROM vw_skill_gap_detail",
            "SELECT COUNT(*) FROM match_skill_details",
        ),
        "technology_demand_row_count": (
            "SELECT COUNT(*) FROM vw_technology_demand",
            """
            SELECT COUNT(*)
            FROM (
                SELECT onet_soc_code, technology
                FROM occupation_technologies
                GROUP BY onet_soc_code, technology
            )
            """,
        ),
        "sensitivity_analysis_row_count": (
            "SELECT COUNT(*) FROM vw_sensitivity_analysis",
            "SELECT COUNT(*) FROM sensitivity_results",
        ),
    }

    for check_name, (actual_query, expected_query) in (
        row_count_checks.items()
    ):
        actual_count = scalar(connection, actual_query)
        expected_count = scalar(connection, expected_query)
        add_result(
            results,
            category="reporting_consistency",
            check_name=check_name,
            issue_count=abs(actual_count - expected_count),
            expected=str(expected_count),
            actual=str(actual_count),
            pass_details="Reporting row count matches its source grain.",
            failure_details=(
                "Reporting row count does not match its source grain."
            ),
        )

    duplicate_grain_queries = {
        "occupation_summary_duplicate_grain": """
            SELECT COUNT(*)
            FROM (
                SELECT profile_id, onet_soc_code
                FROM vw_occupation_summary
                GROUP BY profile_id, onet_soc_code
                HAVING COUNT(*) > 1
            )
        """,
        "skill_gap_detail_duplicate_grain": """
            SELECT COUNT(*)
            FROM (
                SELECT profile_id, onet_soc_code, element_id
                FROM vw_skill_gap_detail
                GROUP BY profile_id, onet_soc_code, element_id
                HAVING COUNT(*) > 1
            )
        """,
        "technology_demand_duplicate_grain": """
            SELECT COUNT(*)
            FROM (
                SELECT onet_soc_code, technology
                FROM vw_technology_demand
                GROUP BY onet_soc_code, technology
                HAVING COUNT(*) > 1
            )
        """,
        "sensitivity_analysis_duplicate_grain": """
            SELECT COUNT(*)
            FROM (
                SELECT profile_id, scenario, onet_soc_code
                FROM vw_sensitivity_analysis
                GROUP BY profile_id, scenario, onet_soc_code
                HAVING COUNT(*) > 1
            )
        """,
    }

    for check_name, query in duplicate_grain_queries.items():
        add_result(
            results,
            category="reporting_consistency",
            check_name=check_name,
            issue_count=scalar(connection, query),
            pass_details="Reporting view preserves its declared grain.",
            failure_details="Duplicate rows violate the declared grain.",
        )


def validate_mapping_relationships(
    connection: sqlite3.Connection,
    results: list[ValidationResult],
) -> None:
    unmatched_count = scalar(
        connection,
        """
        SELECT COUNT(*)
        FROM occupations AS o
        LEFT JOIN market_data AS m
            ON o.onet_soc_code = m.onet_soc_code
        WHERE m.onet_soc_code IS NULL
        """,
    )
    direct_count = scalar(
        connection,
        "SELECT COUNT(*) FROM market_data WHERE mapping_level = 'direct'",
    )
    parent_count = scalar(
        connection,
        "SELECT COUNT(*) FROM market_data WHERE mapping_level = 'parent'",
    )
    invalid_mapping_levels = scalar(
        connection,
        """
        SELECT COUNT(*) FROM market_data
        WHERE mapping_level NOT IN ('direct', 'parent')
        """,
    )

    add_result(
        results,
        category="soc_mapping",
        check_name="mapping_coverage",
        issue_count=unmatched_count,
        expected="all 6 target occupations mapped",
        actual=(
            f"{EXPECTED_ROW_COUNTS['occupations'] - unmatched_count} mapped"
        ),
        pass_details=(
            f"Coverage is 100%: {direct_count} direct and "
            f"{parent_count} parent-level mappings."
        ),
        failure_details=(
            f"{unmatched_count} target occupations lack market mappings."
        ),
    )
    add_result(
        results,
        category="soc_mapping",
        check_name="valid_mapping_levels",
        issue_count=invalid_mapping_levels,
        pass_details="All mappings are classified as direct or parent.",
        failure_details="Unknown mapping levels were found.",
    )

    missing_match_results = scalar(
        connection,
        """
        SELECT COUNT(*)
        FROM occupations AS o
        LEFT JOIN match_results AS mr
            ON o.onet_soc_code = mr.onet_soc_code
            AND mr.profile_id = 'sample_learner'
        WHERE mr.onet_soc_code IS NULL
        """,
    )
    add_result(
        results,
        category="reporting_consistency",
        check_name="sample_profile_occupation_coverage",
        issue_count=missing_match_results,
        pass_details="The sample profile has one result per occupation.",
        failure_details="Sample-profile match results are incomplete.",
    )

    rank_mismatches = scalar(
        connection,
        """
        WITH calculated_ranks AS (
            SELECT
                profile_id,
                onet_soc_code,
                recommendation_rank AS stored_rank,
                ROW_NUMBER() OVER (
                    PARTITION BY profile_id
                    ORDER BY overall_score DESC, onet_soc_code
                ) AS calculated_rank
            FROM match_results
        )
        SELECT COUNT(*)
        FROM calculated_ranks
        WHERE stored_rank != calculated_rank
        """,
    )
    add_result(
        results,
        category="reporting_consistency",
        check_name="recommendation_rank_consistency",
        issue_count=rank_mismatches,
        pass_details="Stored recommendation ranks match SQL-calculated ranks.",
        failure_details="Stored recommendation ranks are inconsistent.",
    )

    incomplete_scenarios = scalar(
        connection,
        """
        SELECT COUNT(*)
        FROM (
            SELECT profile_id, scenario, COUNT(*) AS occupation_count
            FROM sensitivity_results
            GROUP BY profile_id, scenario
            HAVING occupation_count != (SELECT COUNT(*) FROM occupations)
        )
        """,
    )
    add_result(
        results,
        category="reporting_consistency",
        check_name="sensitivity_scenario_coverage",
        issue_count=incomplete_scenarios,
        pass_details="Every scenario contains all target occupations.",
        failure_details="Sensitivity scenarios have incomplete coverage.",
    )

    sensitivity_rank_mismatches = scalar(
        connection,
        """
        WITH calculated_ranks AS (
            SELECT
                profile_id,
                scenario,
                onet_soc_code,
                recommendation_rank AS stored_rank,
                ROW_NUMBER() OVER (
                    PARTITION BY profile_id, scenario
                    ORDER BY overall_score DESC, onet_soc_code
                ) AS calculated_rank
            FROM sensitivity_results
        )
        SELECT COUNT(*)
        FROM calculated_ranks
        WHERE stored_rank != calculated_rank
        """,
    )
    add_result(
        results,
        category="reporting_consistency",
        check_name="sensitivity_rank_consistency",
        issue_count=sensitivity_rank_mismatches,
        pass_details="Sensitivity ranks match SQL-calculated ranks.",
        failure_details="Sensitivity ranks are inconsistent.",
    )

    unstable_occupations = scalar(
        connection,
        """
        SELECT COUNT(*)
        FROM (
            SELECT
                profile_id,
                onet_soc_code,
                MAX(recommendation_rank) - MIN(recommendation_rank)
                    AS rank_change_range
            FROM sensitivity_results
            GROUP BY profile_id, onet_soc_code
            HAVING rank_change_range > 1
        )
        """,
    )
    add_result(
        results,
        category="model_stability",
        check_name="maximum_rank_change",
        issue_count=unstable_occupations,
        failure_status="WARNING",
        expected="no occupation changes by more than 1 rank",
        pass_details="Maximum rank change remains one position or less.",
        failure_details=(
            "One or more occupations changed by more than one rank; "
            "review the sensitivity output rather than treating this as "
            "a data-integrity failure."
        ),
    )


def write_summary(
    results: list[ValidationResult],
    output_file: Path,
) -> None:
    output_file.parent.mkdir(parents=True, exist_ok=True)
    with output_file.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=list(asdict(results[0]).keys()),
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(asdict(result) for result in results)


def print_summary(
    results: list[ValidationResult],
    database_file: Path,
    output_file: Path,
) -> None:
    passed = sum(result.status == "PASS" for result in results)
    warnings = sum(result.status == "WARNING" for result in results)
    failures = sum(result.status == "FAIL" for result in results)

    print("Validation Summary")
    print(f"Database: {database_file}")
    print(f"Checks passed: {passed}/{len(results)}")
    print(f"Warnings: {warnings}")
    print(f"Failures: {failures}")
    print()

    for result in results:
        print(
            f"[{result.status}] {result.check_name}: "
            f"{result.details}"
        )

    print()
    print(f"CSV summary: {output_file}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate the CareerMatch SQLite analytical database."
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=DEFAULT_DATABASE_FILE,
        help="SQLite database to validate.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_FILE,
        help="CSV validation-summary destination.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    database_file = args.database.resolve()
    output_file = args.output.resolve()

    if not database_file.exists():
        results = [
            ValidationResult(
                category="schema",
                check_name="database_exists",
                status="FAIL",
                issue_count=1,
                expected="database file exists",
                actual="missing",
                details=f"Database file not found: {database_file}",
            )
        ]
        write_summary(results, output_file)
        print_summary(results, database_file, output_file)
        return 1

    results: list[ValidationResult] = []

    with sqlite3.connect(database_file) as connection:
        schema_is_valid = validate_schema(connection, results)

        if schema_is_valid:
            validate_row_counts(connection, results)
            validate_soc_codes(connection, results)
            validate_duplicates(connection, results)
            validate_nulls_and_ranges(connection, results)
            validate_relationships(connection, results)
            validate_mapping_relationships(connection, results)
            validate_reporting_views(connection, results)

    write_summary(results, output_file)
    print_summary(results, database_file, output_file)

    return 1 if any(result.status == "FAIL" for result in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())

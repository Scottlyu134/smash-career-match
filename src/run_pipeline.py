from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime
import logging
from pathlib import Path
import sqlite3
import subprocess
import sys
from time import perf_counter


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = PROJECT_ROOT / "src"
DATABASE_FILE = PROJECT_ROOT / "database" / "career_match.db"
ONET_RAW_DIR = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "onet"
    / "db_28_3_excel"
)
OUTPUT_TABLES_DIR = PROJECT_ROOT / "outputs" / "tables"
VALIDATION_FILE = OUTPUT_TABLES_DIR / "data_validation_summary.csv"
LOG_DIR = PROJECT_ROOT / "logs"

LOGGER = logging.getLogger("career_match.pipeline")

REPORTING_EXPORTS = {
    "reporting_occupation_summary.csv": """
        SELECT *
        FROM vw_occupation_summary
        ORDER BY profile_id, recommendation_rank
    """,
    "reporting_skill_gap_detail.csv": """
        SELECT *
        FROM vw_skill_gap_detail
        ORDER BY
            profile_id,
            recommendation_rank,
            CASE WHEN match_status = 'gap' THEN 0 ELSE 1 END,
            gap_priority_rank,
            skill
    """,
    "reporting_technology_demand.csv": """
        SELECT *
        FROM vw_technology_demand
        ORDER BY title, technology_rank, technology
    """,
    "reporting_sensitivity_analysis.csv": """
        SELECT *
        FROM vw_sensitivity_analysis
        ORDER BY profile_id, scenario_order, recommendation_rank
    """,
}


@dataclass(frozen=True)
class PipelineStep:
    name: str
    script_name: str


class PipelineStepError(RuntimeError):
    def __init__(
        self,
        step_name: str,
        return_code: int,
        output: str,
    ) -> None:
        super().__init__(f"{step_name} failed with exit code {return_code}.")
        self.step_name = step_name
        self.return_code = return_code
        self.output = output


def configure_logging() -> tuple[Path, datetime]:
    start_time = datetime.now().astimezone()
    timestamp = start_time.strftime("%Y%m%d_%H%M%S")
    log_file = LOG_DIR / f"pipeline_{timestamp}.log"
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    LOGGER.setLevel(logging.DEBUG)
    LOGGER.propagate = False
    LOGGER.handlers.clear()

    file_handler = logging.FileHandler(
        log_file,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(
        logging.Formatter(
            "%(asctime)s | %(levelname)s | %(message)s"
        )
    )

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(logging.Formatter("%(message)s"))

    LOGGER.addHandler(file_handler)
    LOGGER.addHandler(console_handler)
    return log_file, start_time


def run_script_step(
    step: PipelineStep,
    step_number: int,
    total_steps: int,
) -> None:
    LOGGER.info("[%s/%s] %s...", step_number, total_steps, step.name)
    LOGGER.debug("Running script: %s", step.script_name)

    completed = subprocess.run(
        [sys.executable, str(SOURCE_DIR / step.script_name)],
        cwd=PROJECT_ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )

    if completed.returncode != 0:
        raise PipelineStepError(
            step_name=step.name,
            return_code=completed.returncode,
            output=completed.stdout,
        )

    LOGGER.debug(
        "%s output:\n%s",
        step.name,
        completed.stdout.rstrip(),
    )
    LOGGER.info(
        "[%s/%s] %s: completed",
        step_number,
        total_steps,
        step.name,
    )


def export_reporting_views(
    step_number: int,
    total_steps: int,
) -> dict[str, int]:
    LOGGER.info(
        "[%s/%s] Export reporting datasets...",
        step_number,
        total_steps,
    )
    OUTPUT_TABLES_DIR.mkdir(parents=True, exist_ok=True)
    row_counts = {}

    database_uri = f"file:{DATABASE_FILE}?mode=ro"
    with sqlite3.connect(database_uri, uri=True) as connection:
        for file_name, query in REPORTING_EXPORTS.items():
            cursor = connection.execute(query)
            rows = cursor.fetchall()
            column_names = [
                description[0]
                for description in cursor.description
            ]
            output_file = OUTPUT_TABLES_DIR / file_name

            with output_file.open(
                "w",
                encoding="utf-8",
                newline="",
            ) as file:
                writer = csv.writer(
                    file,
                    lineterminator="\n",
                )
                writer.writerow(column_names)
                writer.writerows(rows)

            row_counts[file_name] = len(rows)
            LOGGER.debug(
                "Exported %s rows to %s",
                len(rows),
                output_file,
            )

    LOGGER.info(
        "[%s/%s] Export reporting datasets: completed",
        step_number,
        total_steps,
    )
    return row_counts


def load_validation_summary() -> dict[str, int]:
    counts = {
        "PASS": 0,
        "WARNING": 0,
        "FAIL": 0,
    }

    with VALIDATION_FILE.open(
        "r",
        encoding="utf-8",
        newline="",
    ) as file:
        for row in csv.DictReader(file):
            counts[row["status"]] += 1

    return counts


def load_database_summary() -> dict[str, int]:
    count_queries = {
        "occupations": "SELECT COUNT(*) FROM occupations",
        "occupation_skills": "SELECT COUNT(*) FROM occupation_skills",
        "occupation_technologies": (
            "SELECT COUNT(*) FROM occupation_technologies"
        ),
        "market_data": "SELECT COUNT(*) FROM market_data",
        "match_results": "SELECT COUNT(*) FROM match_results",
        "match_skill_details": (
            "SELECT COUNT(*) FROM match_skill_details"
        ),
        "sensitivity_results": (
            "SELECT COUNT(*) FROM sensitivity_results"
        ),
        "reporting_views": """
            SELECT COUNT(*)
            FROM sqlite_master
            WHERE type = 'view'
                AND name LIKE 'vw_%'
        """,
    }

    database_uri = f"file:{DATABASE_FILE}?mode=ro"
    with sqlite3.connect(database_uri, uri=True) as connection:
        return {
            name: int(connection.execute(query).fetchone()[0])
            for name, query in count_queries.items()
        }


def log_run_summary(
    runtime_seconds: float,
    database_summary: dict[str, int],
    validation_summary: dict[str, int],
    export_counts: dict[str, int],
) -> None:
    workbook_count = len(list(ONET_RAW_DIR.glob("*.xlsx")))

    LOGGER.info("")
    LOGGER.info("Pipeline completed successfully")
    LOGGER.info("O*NET source workbooks available: %s", workbook_count)
    LOGGER.info("Occupations loaded: %s", database_summary["occupations"])
    LOGGER.info(
        "Skill records loaded: %s",
        database_summary["occupation_skills"],
    )
    LOGGER.info(
        "Technology records loaded: "
        "%s",
        database_summary["occupation_technologies"],
    )
    LOGGER.info("Market records loaded: %s", database_summary["market_data"])
    LOGGER.info(
        "Match results created: %s",
        database_summary["match_results"],
    )
    LOGGER.info(
        "Match skill details created: "
        "%s",
        database_summary["match_skill_details"],
    )
    LOGGER.info(
        "Sensitivity results created: %s",
        database_summary["sensitivity_results"],
    )
    LOGGER.info(
        "Reporting views available: %s",
        database_summary["reporting_views"],
    )
    LOGGER.info(
        "Validation: "
        "%s passed, %s warnings, %s failures",
        validation_summary["PASS"],
        validation_summary["WARNING"],
        validation_summary["FAIL"],
    )
    LOGGER.info("Reporting CSV exports:")
    for file_name, row_count in export_counts.items():
        LOGGER.info("- %s: %s rows", file_name, row_count)
    LOGGER.info("Runtime: %.2f seconds", runtime_seconds)


def main() -> int:
    timer_start = perf_counter()
    log_file, wall_clock_start = configure_logging()
    LOGGER.info("Pipeline started")
    LOGGER.info("Start time: %s", wall_clock_start.isoformat())
    LOGGER.info("Log file: %s", log_file)
    LOGGER.debug("Python executable: %s", sys.executable)
    LOGGER.debug("Project root: %s", PROJECT_ROOT)
    steps = [
        PipelineStep("Clean O*NET source data", "clean_onet.py"),
        PipelineStep("Clean BLS labor-market data", "clean_bls.py"),
        PipelineStep(
            "Build normalized database and reporting views",
            "build_database.py",
        ),
        PipelineStep(
            "Run matching and generate recommendation outputs",
            "generate_report.py",
        ),
        PipelineStep(
            "Run recommendation sensitivity analysis",
            "run_sensitivity_analysis.py",
        ),
        PipelineStep("Validate analytical database", "validate_data.py"),
    ]
    total_steps = len(steps) + 1

    try:
        for step_number, step in enumerate(steps, start=1):
            run_script_step(step, step_number, total_steps)

        export_counts = export_reporting_views(
            step_number=total_steps,
            total_steps=total_steps,
        )
        database_summary = load_database_summary()
        validation_summary = load_validation_summary()

    except PipelineStepError as error:
        runtime_seconds = perf_counter() - timer_start
        LOGGER.error("")
        LOGGER.error(
            "Pipeline failed during: %s",
            error.step_name,
        )
        LOGGER.error("Failed step output:\n%s", error.output.rstrip())
        LOGGER.error("Pipeline status: FAILED")
        LOGGER.error("Runtime: %.2f seconds", runtime_seconds)
        return 1
    except (OSError, sqlite3.Error, KeyError, ValueError) as error:
        runtime_seconds = perf_counter() - timer_start
        LOGGER.exception("Pipeline failed: %s", error)
        LOGGER.error("Pipeline status: FAILED")
        LOGGER.error("Runtime: %.2f seconds", runtime_seconds)
        return 1

    runtime_seconds = perf_counter() - timer_start
    LOGGER.debug("Database summary: %s", database_summary)
    LOGGER.debug("Validation summary: %s", validation_summary)
    LOGGER.debug("Export row counts: %s", export_counts)
    log_run_summary(
        runtime_seconds=runtime_seconds,
        database_summary=database_summary,
        validation_summary=validation_summary,
        export_counts=export_counts,
    )
    LOGGER.info("Pipeline status: SUCCESS")
    LOGGER.info("End time: %s", datetime.now().astimezone().isoformat())
    LOGGER.info("Detailed log: %s", log_file)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

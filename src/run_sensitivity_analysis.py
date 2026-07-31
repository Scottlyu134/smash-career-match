import os
from pathlib import Path
import sqlite3

import pandas as pd

from matching import rank_occupations
from sample_profile import PROFILE_ID, SAMPLE_LEARNER


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MATPLOTLIB_CACHE_DIR = PROJECT_ROOT / ".cache" / "matplotlib"
MATPLOTLIB_CACHE_DIR.mkdir(parents=True, exist_ok=True)
os.environ.setdefault(
    "MPLCONFIGDIR",
    str(MATPLOTLIB_CACHE_DIR),
)
os.environ.setdefault(
    "XDG_CACHE_HOME",
    str(PROJECT_ROOT / ".cache"),
)

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


DATABASE_FILE = PROJECT_ROOT / "database" / "career_match.db"
FIGURES_DIR = PROJECT_ROOT / "outputs" / "figures"
SENSITIVITY_FIGURE = FIGURES_DIR / "ranking_sensitivity.png"

WEIGHT_SCENARIOS = {
    "skill_heavy": {
        "general_skill_weight": 0.70,
        "technology_weight": 0.30,
    },
    "balanced": {
        "general_skill_weight": 0.50,
        "technology_weight": 0.50,
    },
    "technology_heavy": {
        "general_skill_weight": 0.30,
        "technology_weight": 0.70,
    },
}


def calculate_sensitivity_results() -> pd.DataFrame:
    scenario_results = []

    for scenario, weights in WEIGHT_SCENARIOS.items():
        results = rank_occupations(
            SAMPLE_LEARNER,
            **weights,
        ).copy()
        results["profile_id"] = PROFILE_ID
        results["scenario"] = scenario
        results["general_skill_weight"] = weights[
            "general_skill_weight"
        ]
        results["technology_weight"] = weights[
            "technology_weight"
        ]
        scenario_results.append(results)

    return pd.concat(scenario_results, ignore_index=True)


def persist_sensitivity_results(results: pd.DataFrame) -> None:
    selected_columns = [
        "profile_id",
        "scenario",
        "onet_soc_code",
        "rank",
        "general_skill_weight",
        "technology_weight",
        "general_skill_score",
        "technology_score",
        "overall_score",
    ]
    database_rows = results[selected_columns].rename(
        columns={"rank": "recommendation_rank"}
    )

    with sqlite3.connect(DATABASE_FILE) as connection:
        connection.execute("PRAGMA foreign_keys = ON;")
        connection.execute(
            "DELETE FROM sensitivity_results WHERE profile_id = ?",
            (PROFILE_ID,),
        )
        database_rows.to_sql(
            "sensitivity_results",
            connection,
            if_exists="append",
            index=False,
        )

        foreign_key_issues = connection.execute(
            "PRAGMA foreign_key_check;"
        ).fetchall()
        if foreign_key_issues:
            raise ValueError(
                "Sensitivity-result foreign key validation failed: "
                f"{foreign_key_issues}"
            )

        connection.commit()


def save_sensitivity_figure(results: pd.DataFrame) -> None:
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    scenario_order = list(WEIGHT_SCENARIOS)
    figure, axis = plt.subplots(figsize=(11, 7))

    for title, occupation_results in results.groupby("title"):
        ordered = (
            occupation_results
            .set_index("scenario")
            .loc[scenario_order]
        )
        axis.plot(
            scenario_order,
            ordered["rank"],
            marker="o",
            linewidth=2,
            label=title,
        )

    axis.invert_yaxis()
    axis.set_yticks(range(1, 7))
    axis.set_xlabel("Weighting scenario")
    axis.set_ylabel("Recommendation rank (1 = highest)")
    axis.set_title("Occupation Ranking Stability Across Weight Scenarios")
    axis.grid(axis="y", alpha=0.25)
    axis.legend(bbox_to_anchor=(1.02, 1), loc="upper left")
    figure.tight_layout()
    figure.savefig(SENSITIVITY_FIGURE, dpi=180, bbox_inches="tight")
    plt.close(figure)


def main() -> None:
    results = calculate_sensitivity_results()
    persist_sensitivity_results(results)
    save_sensitivity_figure(results)

    rank_ranges = (
        results.groupby("title")["rank"].agg(["min", "max"])
    )
    maximum_rank_change = int(
        (rank_ranges["max"] - rank_ranges["min"]).max()
    )

    print("Sensitivity analysis completed.")
    print(f"Scenarios: {len(WEIGHT_SCENARIOS)}")
    print(f"Result rows: {len(results)}")
    print(f"Maximum rank change: {maximum_rank_change}")
    print(f"Figure: {SENSITIVITY_FIGURE}")


if __name__ == "__main__":
    main()

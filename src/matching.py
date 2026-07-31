from pathlib import Path
import sqlite3

import pandas as pd

from sample_profile import SAMPLE_LEARNER


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATABASE_FILE = PROJECT_ROOT / "database" / "career_match.db"


def load_matching_data() -> tuple[
    pd.DataFrame,
    pd.DataFrame,
    pd.DataFrame,
]:
    with sqlite3.connect(DATABASE_FILE) as connection:

        occupations = pd.read_sql_query(
            """
            SELECT
                onet_soc_code,
                title
            FROM occupations
            """,
            connection,
        )

        skills = pd.read_sql_query(
            """
            SELECT
                onet_soc_code,
                element_id,
                skill,
                importance
            FROM occupation_skills
            """,
            connection,
        )

        technologies = pd.read_sql_query(
            """
            SELECT
                onet_soc_code,
                technology,
                MAX(technology_score) AS technology_score
            FROM occupation_technologies
            GROUP BY
                onet_soc_code,
                technology
            """,
            connection,
        )

    return occupations, skills, technologies


def calculate_baseline_score(
    learner_technologies: set[str],
    occupation_technologies: pd.DataFrame,
) -> float:

    required_technologies = set(
        occupation_technologies["technology"]
    )

    if not required_technologies:
        return 0.0

    overlap = (
        learner_technologies
        & required_technologies
    )

    return len(overlap) / len(required_technologies)


def calculate_general_skill_score(
    learner_skills: dict[str, float],
    occupation_skills: pd.DataFrame,
) -> tuple[float, float]:

    provided_skills = occupation_skills[
        occupation_skills["skill"].isin(
            learner_skills.keys()
        )
    ].copy()

    if provided_skills.empty:
        return 0.0, 0.0

    numerator = 0.0
    denominator = 0.0

    for _, row in provided_skills.iterrows():

        skill = row["skill"]
        importance = float(row["importance"])

        learner_level = float(
            learner_skills[skill]
        )

        matched_level = min(
            learner_level,
            importance,
        )

        numerator += (
            matched_level
            * importance
        )

        denominator += (
            importance ** 2
        )

    general_skill_score = (
        numerator / denominator
        if denominator > 0
        else 0.0
    )

    total_importance = occupation_skills[
        "importance"
    ].sum()

    provided_importance = provided_skills[
        "importance"
    ].sum()

    profile_completeness = (
        provided_importance
        / total_importance
        if total_importance > 0
        else 0.0
    )

    return (
        general_skill_score,
        profile_completeness,
    )


def calculate_technology_score(
    learner_technologies: set[str],
    occupation_technologies: pd.DataFrame,
) -> tuple[float, float, float]:

    if not learner_technologies:
        return 0.0, 0.0, 0.0

    total_weight = occupation_technologies[
        "technology_score"
    ].sum()

    if total_weight == 0:
        return 0.0, 0.0, 0.0


    matched_rows = occupation_technologies[
        occupation_technologies["technology"].isin(
            learner_technologies
        )
    ]


    matched_weight = matched_rows[
        "technology_score"
    ].sum()


    technology_recall = (
        matched_weight
        / total_weight
    )


    matched_count = matched_rows[
        "technology"
    ].nunique()


    technology_precision = (
        matched_count
        / len(learner_technologies)
    )


    if (
        technology_precision
        + technology_recall
        == 0
    ):
        technology_score = 0.0

    else:
        technology_score = (
            2
            * technology_precision
            * technology_recall
            /
            (
                technology_precision
                + technology_recall
            )
        )


    return (
        technology_score,
        technology_precision,
        technology_recall,
    )


def get_match_details(
    learner_skills: dict[str, float],
    learner_technologies: set[str],
    occupation_skills: pd.DataFrame,
    occupation_technologies: pd.DataFrame,
) -> dict:


    matched_skills = []
    missing_skills = []


    for _, row in occupation_skills.iterrows():

        skill = row["skill"]
        importance = float(
            row["importance"]
        )


        if skill not in learner_skills:
            continue


        learner_level = float(
            learner_skills[skill]
        )


        detail = {
            "element_id": row["element_id"],
            "skill": skill,
            "importance": importance,
            "learner_level": learner_level,
        }


        if learner_level >= importance:

            matched_skills.append(
                detail
            )

        else:

            detail["gap"] = (
                importance
                - learner_level
            )

            missing_skills.append(
                detail
            )


    matched_skills = sorted(
        matched_skills,
        key=lambda x: x["importance"],
        reverse=True,
    )


    missing_skills = sorted(
        missing_skills,
        key=lambda x: (
            x["gap"],
            x["importance"],
        ),
        reverse=True,
    )


    required_technologies = set(
        occupation_technologies["technology"]
    )


    matched_technologies = sorted(
        learner_technologies
        &
        required_technologies
    )


    missing_technologies = (
        occupation_technologies[
            ~occupation_technologies[
                "technology"
            ].isin(
                learner_technologies
            )
        ]
        .sort_values(
            "technology_score",
            ascending=False,
        )
        [
            [
                "technology",
                "technology_score",
            ]
        ]
        .to_dict("records")
    )


    return {
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
        "matched_technologies": matched_technologies,
        "missing_technologies": missing_technologies,
    }


def rank_occupations(
    learner_profile: dict,
    general_skill_weight: float = 0.40,
    technology_weight: float = 0.60,
) -> pd.DataFrame:


    if not abs(
        general_skill_weight
        + technology_weight
        - 1.0
    ) < 1e-9:

        raise ValueError(
            "Model weights must sum to 1.0."
        )


    occupations, skills, technologies = (
        load_matching_data()
    )


    learner_skills = learner_profile[
        "general_skills"
    ]


    learner_technologies = set(
        learner_profile[
            "technologies"
        ]
    )


    results = []


    for _, occupation in occupations.iterrows():

        onet_soc_code = occupation[
            "onet_soc_code"
        ]


        occupation_skills = skills[
            skills["onet_soc_code"]
            == onet_soc_code
        ]


        occupation_technologies = technologies[
            technologies["onet_soc_code"]
            == onet_soc_code
        ]


        baseline_score = (
            calculate_baseline_score(
                learner_technologies,
                occupation_technologies,
            )
        )


        (
            general_skill_score,
            profile_completeness,
        ) = calculate_general_skill_score(
            learner_skills,
            occupation_skills,
        )


        (
            technology_score,
            technology_precision,
            technology_recall,
        ) = calculate_technology_score(
            learner_technologies,
            occupation_technologies,
        )


        overall_score = (
            general_skill_weight
            * general_skill_score
            +
            technology_weight
            * technology_score
        )


        details = get_match_details(
            learner_skills,
            learner_technologies,
            occupation_skills,
            occupation_technologies,
        )


        results.append(
            {
                "onet_soc_code": onet_soc_code,
                "title": occupation["title"],
                "baseline_score": baseline_score,
                "general_skill_score": general_skill_score,
                "profile_completeness": profile_completeness,
                "technology_precision": technology_precision,
                "technology_recall": technology_recall,
                "technology_score": technology_score,
                "overall_score": overall_score,
                **details,
            }
        )


    results_df = pd.DataFrame(results)


    results_df = results_df.sort_values(
        "overall_score",
        ascending=False,
    ).reset_index(
        drop=True
    )


    results_df["rank"] = (
        results_df.index + 1
    )


    return results_df



def main() -> None:
    results = rank_occupations(
        SAMPLE_LEARNER
    )


    summary_columns = [

        "rank",
        "title",
        "baseline_score",
        "general_skill_score",
        "profile_completeness",
        "technology_precision",
        "technology_recall",
        "technology_score",
        "overall_score",

    ]


    print(
        results[
            summary_columns
        ]
        .round(3)
        .to_string(index=False)
    )


    print(
        "\nTechnology match details:"
    )


    for _, row in results.iterrows():

        print("=" * 80)

        print(
            row["title"]
        )

        print(
            "Matched technologies:",
            row["matched_technologies"],
        )

        print(
            "Missing technologies:",
            [
                (
                    item["technology"],
                    item["technology_score"],
                )

                for item
                in row["missing_technologies"]
            ],
        )



    print(
        "\nTop general skill gaps:"
    )


    for _, row in results.iterrows():

        print("=" * 80)

        print(
            row["title"]
        )


        top_gaps = (
            row["missing_skills"][:5]
        )


        for gap in top_gaps:

            print(
                gap["skill"],
                "| learner:",
                gap["learner_level"],
                "| importance:",
                gap["importance"],
                "| gap:",
                round(
                    gap["gap"],
                    2,
                ),
            )



if __name__ == "__main__":
    main()

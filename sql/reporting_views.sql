-- CareerMatch reporting layer
--
-- These views preserve the normalized source tables and expose three
-- stable analytical grains for reporting tools. No source data is copied.

DROP VIEW IF EXISTS vw_sensitivity_analysis;
DROP VIEW IF EXISTS vw_technology_demand;
DROP VIEW IF EXISTS vw_skill_gap_detail;
DROP VIEW IF EXISTS vw_occupation_summary;


-- Grain: one learner profile and occupation per row.
-- Supports executive recommendation and labor-market comparisons.
CREATE VIEW vw_occupation_summary AS
WITH skill_metrics AS (
    SELECT
        onet_soc_code,
        COUNT(*) AS occupation_skill_count,
        ROUND(AVG(importance), 2) AS average_skill_importance
    FROM occupation_skills
    GROUP BY onet_soc_code
),
technology_rollup AS (
    SELECT
        onet_soc_code,
        technology,
        MAX(technology_score) AS technology_score
    FROM occupation_technologies
    GROUP BY
        onet_soc_code,
        technology
),
technology_metrics AS (
    SELECT
        onet_soc_code,
        COUNT(*) AS normalized_technology_count,
        SUM(technology_score) AS total_technology_weight
    FROM technology_rollup
    GROUP BY onet_soc_code
),
skill_gap_metrics AS (
    SELECT
        msd.profile_id,
        msd.onet_soc_code,
        COUNT(*) AS evaluated_skill_count,
        SUM(
            CASE WHEN msd.match_status = 'matched' THEN 1 ELSE 0 END
        ) AS matched_skill_count,
        SUM(
            CASE WHEN msd.match_status = 'gap' THEN 1 ELSE 0 END
        ) AS skill_gap_count,
        ROUND(SUM(msd.skill_gap), 2) AS total_skill_gap,
        ROUND(SUM(msd.skill_gap * os.importance), 2)
            AS weighted_skill_gap
    FROM match_skill_details AS msd
    JOIN occupation_skills AS os
        ON msd.onet_soc_code = os.onet_soc_code
        AND msd.element_id = os.element_id
    GROUP BY
        msd.profile_id,
        msd.onet_soc_code
)
SELECT
    mr.profile_id,
    o.onet_soc_code,
    o.title,
    mr.recommendation_rank,
    mr.baseline_score,
    mr.general_skill_score,
    mr.profile_completeness,
    mr.technology_precision,
    mr.technology_recall,
    mr.technology_score,
    mr.overall_score,
    mr.general_skill_weight,
    mr.technology_weight,
    sm.occupation_skill_count,
    sm.average_skill_importance,
    tm.normalized_technology_count,
    tm.total_technology_weight,
    COALESCE(sgm.evaluated_skill_count, 0) AS evaluated_skill_count,
    COALESCE(sgm.matched_skill_count, 0) AS matched_skill_count,
    COALESCE(sgm.skill_gap_count, 0) AS skill_gap_count,
    COALESCE(sgm.total_skill_gap, 0) AS total_skill_gap,
    COALESCE(sgm.weighted_skill_gap, 0) AS weighted_skill_gap,
    m.total_employment,
    m.hourly_mean,
    m.annual_mean,
    m.hourly_median,
    m.annual_median,
    m.annual_pct10,
    m.annual_pct25,
    m.annual_pct75,
    m.annual_pct90,
    m.mapping_level,
    m.bls_soc_code,
    m.bls_occupation_title,
    m.data_year,
    m.geography,
    m.source
FROM match_results AS mr
JOIN occupations AS o
    ON mr.onet_soc_code = o.onet_soc_code
JOIN skill_metrics AS sm
    ON o.onet_soc_code = sm.onet_soc_code
JOIN technology_metrics AS tm
    ON o.onet_soc_code = tm.onet_soc_code
LEFT JOIN skill_gap_metrics AS sgm
    ON mr.profile_id = sgm.profile_id
    AND mr.onet_soc_code = sgm.onet_soc_code
LEFT JOIN market_data AS m
    ON o.onet_soc_code = m.onet_soc_code;


-- Grain: one evaluated learner skill and occupation per row.
-- Unreported learner skills remain absent rather than being treated as zero.
CREATE VIEW vw_skill_gap_detail AS
WITH gap_ranks AS (
    SELECT
        msd.profile_id,
        msd.onet_soc_code,
        msd.element_id,
        DENSE_RANK() OVER (
            PARTITION BY msd.profile_id, msd.onet_soc_code
            ORDER BY msd.skill_gap * os.importance DESC
        ) AS gap_priority_rank
    FROM match_skill_details AS msd
    JOIN occupation_skills AS os
        ON msd.onet_soc_code = os.onet_soc_code
        AND msd.element_id = os.element_id
    WHERE msd.match_status = 'gap'
)
SELECT
    msd.profile_id,
    msd.onet_soc_code,
    o.title,
    mr.recommendation_rank,
    mr.overall_score,
    msd.element_id,
    os.skill,
    os.importance AS occupation_importance,
    msd.learner_level,
    msd.skill_gap,
    msd.match_status,
    ROUND(msd.skill_gap * os.importance, 2) AS gap_priority_score,
    gr.gap_priority_rank
FROM match_skill_details AS msd
JOIN occupation_skills AS os
    ON msd.onet_soc_code = os.onet_soc_code
    AND msd.element_id = os.element_id
JOIN occupations AS o
    ON msd.onet_soc_code = o.onet_soc_code
JOIN match_results AS mr
    ON msd.profile_id = mr.profile_id
    AND msd.onet_soc_code = mr.onet_soc_code
LEFT JOIN gap_ranks AS gr
    ON msd.profile_id = gr.profile_id
    AND msd.onet_soc_code = gr.onet_soc_code
    AND msd.element_id = gr.element_id;


-- Grain: one normalized technology and occupation per row.
-- Multiple source examples are aggregated before reporting.
CREATE VIEW vw_technology_demand AS
WITH technology_rollup AS (
    SELECT
        onet_soc_code,
        technology,
        MAX(technology_score) AS technology_score,
        COUNT(*) AS source_example_count,
        MAX(
            CASE WHEN hot_technology = 'Y' THEN 1 ELSE 0 END
        ) AS is_hot_technology,
        MAX(
            CASE WHEN in_demand = 'Y' THEN 1 ELSE 0 END
        ) AS is_in_demand
    FROM occupation_technologies
    GROUP BY
        onet_soc_code,
        technology
),
ranked_technologies AS (
    SELECT
        *,
        DENSE_RANK() OVER (
            PARTITION BY onet_soc_code
            ORDER BY technology_score DESC
        ) AS technology_rank
    FROM technology_rollup
)
SELECT
    rt.onet_soc_code,
    o.title,
    rt.technology,
    rt.technology_score,
    rt.technology_rank,
    rt.source_example_count,
    rt.is_hot_technology,
    rt.is_in_demand
FROM ranked_technologies AS rt
JOIN occupations AS o
    ON rt.onet_soc_code = o.onet_soc_code;


-- Grain: one learner profile, weighting scenario, and occupation per row.
-- Supports recommendation-stability reporting across the three scenarios.
CREATE VIEW vw_sensitivity_analysis AS
SELECT
    sr.profile_id,
    sr.scenario,
    CASE sr.scenario
        WHEN 'skill_heavy' THEN 1
        WHEN 'balanced' THEN 2
        WHEN 'technology_heavy' THEN 3
    END AS scenario_order,
    sr.onet_soc_code,
    o.title,
    sr.recommendation_rank,
    sr.general_skill_weight,
    sr.technology_weight,
    sr.general_skill_score,
    sr.technology_score,
    sr.overall_score,
    MIN(sr.recommendation_rank) OVER (
        PARTITION BY sr.profile_id, sr.onet_soc_code
    ) AS best_rank,
    MAX(sr.recommendation_rank) OVER (
        PARTITION BY sr.profile_id, sr.onet_soc_code
    ) AS worst_rank,
    MAX(sr.recommendation_rank) OVER (
        PARTITION BY sr.profile_id, sr.onet_soc_code
    )
    - MIN(sr.recommendation_rank) OVER (
        PARTITION BY sr.profile_id, sr.onet_soc_code
    ) AS rank_change_range,
    ABS(
        sr.recommendation_rank
        - MAX(
            CASE
                WHEN sr.scenario = 'balanced'
                THEN sr.recommendation_rank
            END
        ) OVER (
            PARTITION BY sr.profile_id, sr.onet_soc_code
        )
    ) AS rank_change_vs_balanced
FROM sensitivity_results AS sr
JOIN occupations AS o
    ON sr.onet_soc_code = o.onet_soc_code;

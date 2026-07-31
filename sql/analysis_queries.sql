-- CareerMatch reusable analytics queries
--
-- The reporting queries aggregate each one-to-many source independently
-- before joining at occupation level. This prevents skill and technology
-- rows from multiplying one another and distorting analytical metrics.


-- =====================================================================
-- Reporting Queries
-- =====================================================================

-- 1. Occupation-level reporting dataset for the sample learner.
-- Question: What recommendation, skill, technology, and labor-market
-- metrics should appear together in an occupation comparison report?
WITH skill_metrics AS (
    SELECT
        onet_soc_code,
        COUNT(*) AS skill_record_count,
        ROUND(AVG(importance), 2) AS average_skill_importance,
        ROUND(SUM(importance), 2) AS total_skill_importance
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
        COUNT(*) AS technology_count,
        SUM(technology_score) AS total_technology_weight,
        ROUND(AVG(technology_score), 2) AS average_technology_score
    FROM technology_rollup
    GROUP BY onet_soc_code
),
skill_gap_metrics AS (
    SELECT
        msd.profile_id,
        msd.onet_soc_code,
        COUNT(*) AS evaluated_skill_count,
        SUM(
            CASE WHEN match_status = 'matched' THEN 1 ELSE 0 END
        ) AS matched_skill_count,
        SUM(
            CASE WHEN match_status = 'gap' THEN 1 ELSE 0 END
        ) AS skill_gap_count,
        ROUND(SUM(skill_gap), 2) AS total_skill_gap,
        ROUND(SUM(msd.skill_gap * s.importance), 2)
            AS weighted_skill_gap
    FROM match_skill_details AS msd
    JOIN occupation_skills AS s
        ON msd.onet_soc_code = s.onet_soc_code
        AND msd.element_id = s.element_id
    GROUP BY
        msd.profile_id,
        msd.onet_soc_code
),
ranking_preparation AS (
    SELECT
        mr.*,
        RANK() OVER (
            PARTITION BY mr.profile_id
            ORDER BY mr.overall_score DESC
        ) AS calculated_recommendation_rank,
        AVG(mr.overall_score) OVER (
            PARTITION BY mr.profile_id
        ) AS average_profile_score
    FROM match_results AS mr
)
SELECT
    rp.profile_id,
    o.onet_soc_code,
    o.title,
    rp.calculated_recommendation_rank AS recommendation_rank,
    ROUND(rp.overall_score, 4) AS overall_score,
    ROUND(rp.overall_score - rp.average_profile_score, 4)
        AS score_vs_profile_average,
    ROUND(rp.general_skill_score, 4) AS general_skill_score,
    ROUND(rp.technology_score, 4) AS technology_score,
    sm.skill_record_count,
    sm.average_skill_importance,
    tm.technology_count,
    tm.total_technology_weight,
    sgm.evaluated_skill_count,
    sgm.matched_skill_count,
    sgm.skill_gap_count,
    sgm.weighted_skill_gap,
    m.total_employment,
    m.annual_median,
    m.annual_mean,
    m.mapping_level,
    m.bls_soc_code,
    m.data_year,
    m.geography
FROM ranking_preparation AS rp
JOIN occupations AS o
    ON rp.onet_soc_code = o.onet_soc_code
JOIN skill_metrics AS sm
    ON o.onet_soc_code = sm.onet_soc_code
JOIN technology_metrics AS tm
    ON o.onet_soc_code = tm.onet_soc_code
JOIN skill_gap_metrics AS sgm
    ON rp.profile_id = sgm.profile_id
    AND o.onet_soc_code = sgm.onet_soc_code
LEFT JOIN market_data AS m
    ON o.onet_soc_code = m.onet_soc_code
ORDER BY
    rp.profile_id,
    recommendation_rank;


-- =====================================================================
-- Ranking Queries
-- =====================================================================

-- 2. Top 10 occupational skills using deterministic row numbers.
-- Question: Which ten skills have the highest O*NET importance for each
-- occupation when exactly ten rows are required?
WITH ranked_skills AS (
    SELECT
        o.onet_soc_code,
        o.title,
        s.element_id,
        s.skill,
        s.importance,
        ROW_NUMBER() OVER (
            PARTITION BY o.onet_soc_code
            ORDER BY
                s.importance DESC,
                s.skill,
                s.element_id
        ) AS skill_row_number
    FROM occupations AS o
    JOIN occupation_skills AS s
        ON o.onet_soc_code = s.onet_soc_code
)
SELECT
    onet_soc_code,
    title,
    skill_row_number,
    skill,
    importance
FROM ranked_skills
WHERE skill_row_number <= 10
ORDER BY
    title,
    skill_row_number;


-- 3. Top technology tiers, preserving ties.
-- Question: Which normalized technologies have the highest source-derived
-- relevance score for each occupation?
WITH technology_rollup AS (
    SELECT
        onet_soc_code,
        technology,
        MAX(technology_score) AS technology_score,
        COUNT(*) AS source_example_count
    FROM occupation_technologies
    GROUP BY
        onet_soc_code,
        technology
),
ranked_technologies AS (
    SELECT
        o.title,
        tr.*,
        DENSE_RANK() OVER (
            PARTITION BY tr.onet_soc_code
            ORDER BY tr.technology_score DESC
        ) AS technology_rank
    FROM technology_rollup AS tr
    JOIN occupations AS o
        ON tr.onet_soc_code = o.onet_soc_code
)
SELECT
    onet_soc_code,
    title,
    technology_rank,
    technology,
    technology_score,
    source_example_count
FROM ranked_technologies
WHERE technology_rank <= 3
ORDER BY
    title,
    technology_rank,
    technology;


-- 4. Recommendation ranking with a window average.
-- Question: How does each occupation's match score compare with the
-- average score for the same learner profile?
SELECT
    mr.profile_id,
    o.title,
    RANK() OVER (
        PARTITION BY mr.profile_id
        ORDER BY mr.overall_score DESC
    ) AS recommendation_rank,
    ROUND(mr.overall_score, 4) AS overall_score,
    ROUND(
        AVG(mr.overall_score) OVER (
            PARTITION BY mr.profile_id
        ),
        4
    ) AS average_profile_score,
    ROUND(
        mr.overall_score
        - AVG(mr.overall_score) OVER (
            PARTITION BY mr.profile_id
        ),
        4
    ) AS score_vs_profile_average
FROM match_results AS mr
JOIN occupations AS o
    ON mr.onet_soc_code = o.onet_soc_code
ORDER BY
    mr.profile_id,
    recommendation_rank;


-- =====================================================================
-- Skill Gap Queries
-- =====================================================================

-- 5. Occupation-level evaluated-skill summary.
-- Question: For explicitly assessed learner skills, how many are matched,
-- how many are gaps, and what is the weighted size of those gaps?
SELECT
    msd.profile_id,
    o.title,
    COUNT(*) AS evaluated_skill_count,
    SUM(
        CASE WHEN msd.match_status = 'matched' THEN 1 ELSE 0 END
    ) AS matched_skill_count,
    SUM(
        CASE WHEN msd.match_status = 'gap' THEN 1 ELSE 0 END
    ) AS skill_gap_count,
    ROUND(AVG(msd.learner_level), 2) AS average_learner_level,
    ROUND(AVG(s.importance), 2) AS average_required_importance,
    ROUND(SUM(msd.skill_gap), 2) AS total_skill_gap,
    ROUND(SUM(msd.skill_gap * s.importance), 2)
        AS weighted_skill_gap
FROM match_skill_details AS msd
JOIN occupations AS o
    ON msd.onet_soc_code = o.onet_soc_code
JOIN occupation_skills AS s
    ON msd.onet_soc_code = s.onet_soc_code
    AND msd.element_id = s.element_id
GROUP BY
    msd.profile_id,
    msd.onet_soc_code,
    o.title
ORDER BY
    msd.profile_id,
    weighted_skill_gap DESC;


-- 6. Skill-gap priority ranking.
-- Question: Which assessed skill gaps combine the largest proficiency
-- shortfall with the highest occupational importance?
WITH gap_preparation AS (
    SELECT
        msd.profile_id,
        msd.onet_soc_code,
        o.title,
        msd.element_id,
        s.skill,
        msd.learner_level,
        s.importance,
        msd.skill_gap,
        msd.skill_gap * s.importance AS gap_priority_score
    FROM match_skill_details AS msd
    JOIN occupations AS o
        ON msd.onet_soc_code = o.onet_soc_code
    JOIN occupation_skills AS s
        ON msd.onet_soc_code = s.onet_soc_code
        AND msd.element_id = s.element_id
    WHERE msd.match_status = 'gap'
),
ranked_gaps AS (
    SELECT
        *,
        DENSE_RANK() OVER (
            PARTITION BY profile_id, onet_soc_code
            ORDER BY gap_priority_score DESC
        ) AS gap_priority_rank
    FROM gap_preparation
)
SELECT
    profile_id,
    onet_soc_code,
    title,
    gap_priority_rank,
    skill,
    learner_level,
    importance,
    ROUND(skill_gap, 2) AS skill_gap,
    ROUND(gap_priority_score, 2) AS gap_priority_score
FROM ranked_gaps
WHERE gap_priority_rank <= 10
ORDER BY
    profile_id,
    title,
    gap_priority_rank,
    skill;


-- =====================================================================
-- Labor Market Queries
-- =====================================================================

-- 7. Wage and employment comparison with independent rankings.
-- Question: Which occupations lead on wages versus employment size, and
-- how does each wage compare with the six-occupation average?
SELECT
    o.onet_soc_code,
    o.title,
    m.total_employment,
    RANK() OVER (
        ORDER BY m.total_employment DESC
    ) AS employment_rank,
    m.annual_median,
    RANK() OVER (
        ORDER BY m.annual_median DESC
    ) AS wage_rank,
    ROUND(AVG(m.annual_median) OVER (), 2) AS average_annual_median,
    ROUND(
        m.annual_median - AVG(m.annual_median) OVER (),
        2
    ) AS wage_vs_average,
    m.mapping_level,
    m.bls_soc_code
FROM occupations AS o
LEFT JOIN market_data AS m
    ON o.onet_soc_code = m.onet_soc_code
ORDER BY wage_rank;


-- 8. Mapping coverage summary.
-- Question: How much of the target occupation set has labor-market data,
-- and how much relies on parent-level SOC mapping?
SELECT
    COUNT(*) AS target_occupation_count,
    SUM(
        CASE WHEN m.onet_soc_code IS NOT NULL THEN 1 ELSE 0 END
    ) AS mapped_occupation_count,
    SUM(
        CASE WHEN m.mapping_level = 'direct' THEN 1 ELSE 0 END
    ) AS direct_mapping_count,
    SUM(
        CASE WHEN m.mapping_level = 'parent' THEN 1 ELSE 0 END
    ) AS parent_mapping_count,
    ROUND(
        100.0 * SUM(
            CASE WHEN m.onet_soc_code IS NOT NULL THEN 1 ELSE 0 END
        ) / COUNT(*),
        1
    ) AS mapping_coverage_pct
FROM occupations AS o
LEFT JOIN market_data AS m
    ON o.onet_soc_code = m.onet_soc_code;


-- =====================================================================
-- Sensitivity Analysis Queries
-- =====================================================================

-- 9. Recommendation stability across the three weighting scenarios.
-- Question: Which occupations retain similar rankings when the balance
-- between general skills and technology alignment changes?
SELECT
    profile_id,
    title,
    scenario,
    general_skill_weight,
    technology_weight,
    recommendation_rank,
    ROUND(overall_score, 4) AS overall_score,
    best_rank,
    worst_rank,
    rank_change_range,
    rank_change_vs_balanced
FROM vw_sensitivity_analysis
ORDER BY
    profile_id,
    title,
    scenario_order;


-- =====================================================================
-- Data Quality Checks
-- =====================================================================

-- 10. Duplicate business-key checks.
-- Expected result: zero issues for every check.
SELECT
    'duplicate_occupation_codes' AS check_name,
    COUNT(*) AS issue_count
FROM (
    SELECT onet_soc_code
    FROM occupations
    GROUP BY onet_soc_code
    HAVING COUNT(*) > 1
)
UNION ALL
SELECT
    'duplicate_skill_keys',
    COUNT(*)
FROM (
    SELECT onet_soc_code, element_id
    FROM occupation_skills
    GROUP BY onet_soc_code, element_id
    HAVING COUNT(*) > 1
)
UNION ALL
SELECT
    'duplicate_technology_records',
    COUNT(*)
FROM (
    SELECT onet_soc_code, technology, original_example
    FROM occupation_technologies
    GROUP BY onet_soc_code, technology, original_example
    HAVING COUNT(*) > 1
)
UNION ALL
SELECT
    'duplicate_market_records',
    COUNT(*)
FROM (
    SELECT onet_soc_code, data_year, geography
    FROM market_data
    GROUP BY onet_soc_code, data_year, geography
    HAVING COUNT(*) > 1
)
UNION ALL
SELECT
    'duplicate_match_ranks',
    COUNT(*)
FROM (
    SELECT profile_id, recommendation_rank
    FROM match_results
    GROUP BY profile_id, recommendation_rank
    HAVING COUNT(*) > 1
)
UNION ALL
SELECT
    'duplicate_sensitivity_ranks',
    COUNT(*)
FROM (
    SELECT profile_id, scenario, recommendation_rank
    FROM sensitivity_results
    GROUP BY profile_id, scenario, recommendation_rank
    HAVING COUNT(*) > 1
);


-- 11. Unmatched SOC and orphan-record checks.
-- Expected result: zero issues for every check.
SELECT
    'occupations_without_market_data' AS check_name,
    COUNT(*) AS issue_count
FROM occupations AS o
LEFT JOIN market_data AS m
    ON o.onet_soc_code = m.onet_soc_code
WHERE m.onet_soc_code IS NULL
UNION ALL
SELECT
    'orphan_skill_records',
    COUNT(*)
FROM occupation_skills AS s
LEFT JOIN occupations AS o
    ON s.onet_soc_code = o.onet_soc_code
WHERE o.onet_soc_code IS NULL
UNION ALL
SELECT
    'orphan_technology_records',
    COUNT(*)
FROM occupation_technologies AS t
LEFT JOIN occupations AS o
    ON t.onet_soc_code = o.onet_soc_code
WHERE o.onet_soc_code IS NULL
UNION ALL
SELECT
    'orphan_market_records',
    COUNT(*)
FROM market_data AS m
LEFT JOIN occupations AS o
    ON m.onet_soc_code = o.onet_soc_code
WHERE o.onet_soc_code IS NULL
UNION ALL
SELECT
    'occupations_without_match_results',
    COUNT(*)
FROM occupations AS o
LEFT JOIN match_results AS mr
    ON o.onet_soc_code = mr.onet_soc_code
    AND mr.profile_id = 'sample_learner'
WHERE mr.onet_soc_code IS NULL;


-- 12. Null and invalid-value checks.
-- Technology score follows 1 + hot flag + 2 * in-demand flag, so its
-- valid range is 1-4. Match scores use the 0-1 scale.
SELECT
    'null_wage_or_employment' AS check_name,
    COUNT(*) AS issue_count
FROM market_data
WHERE annual_median IS NULL
    OR total_employment IS NULL
UNION ALL
SELECT
    'invalid_skill_importance',
    COUNT(*)
FROM occupation_skills
WHERE importance < 0 OR importance > 5
UNION ALL
SELECT
    'invalid_technology_score',
    COUNT(*)
FROM occupation_technologies
WHERE technology_score < 1 OR technology_score > 4
UNION ALL
SELECT
    'technology_score_flag_mismatch',
    COUNT(*)
FROM occupation_technologies
WHERE technology_score != (
    1
    + CASE WHEN hot_technology = 'Y' THEN 1 ELSE 0 END
    + CASE WHEN in_demand = 'Y' THEN 2 ELSE 0 END
)
UNION ALL
SELECT
    'invalid_match_score',
    COUNT(*)
FROM match_results
WHERE baseline_score NOT BETWEEN 0 AND 1
    OR general_skill_score NOT BETWEEN 0 AND 1
    OR profile_completeness NOT BETWEEN 0 AND 1
    OR technology_precision NOT BETWEEN 0 AND 1
    OR technology_recall NOT BETWEEN 0 AND 1
    OR technology_score NOT BETWEEN 0 AND 1
    OR overall_score NOT BETWEEN 0 AND 1
UNION ALL
SELECT
    'invalid_skill_gap',
    COUNT(*)
FROM match_skill_details
WHERE skill_gap < 0
    OR match_status NOT IN ('matched', 'gap')
    OR (match_status = 'matched' AND skill_gap != 0)
    OR (match_status = 'gap' AND skill_gap <= 0)
UNION ALL
SELECT
    'invalid_sensitivity_result',
    COUNT(*)
FROM sensitivity_results
WHERE general_skill_weight NOT BETWEEN 0 AND 1
    OR technology_weight NOT BETWEEN 0 AND 1
    OR overall_score NOT BETWEEN 0 AND 1
    OR ABS(general_skill_weight + technology_weight - 1.0) >= 0.000001
    OR ABS(
        overall_score
        - (
            general_skill_weight * general_skill_score
            + technology_weight * technology_score
        )
    ) >= 0.000001;


-- 13. Row-count and reporting-grain consistency.
-- Expected source counts are fixed for the current six-occupation MVP.
SELECT
    'occupations' AS table_name,
    6 AS expected_count,
    COUNT(*) AS actual_count,
    CASE WHEN COUNT(*) = 6 THEN 'PASS' ELSE 'FAIL' END AS status
FROM occupations
UNION ALL
SELECT
    'occupation_skills',
    210,
    COUNT(*),
    CASE WHEN COUNT(*) = 210 THEN 'PASS' ELSE 'FAIL' END
FROM occupation_skills
UNION ALL
SELECT
    'occupation_technologies',
    115,
    COUNT(*),
    CASE WHEN COUNT(*) = 115 THEN 'PASS' ELSE 'FAIL' END
FROM occupation_technologies
UNION ALL
SELECT
    'market_data',
    6,
    COUNT(*),
    CASE WHEN COUNT(*) = 6 THEN 'PASS' ELSE 'FAIL' END
FROM market_data
UNION ALL
SELECT
    'sample_learner_match_results',
    (SELECT COUNT(*) FROM occupations),
    COUNT(*),
    CASE
        WHEN COUNT(*) = (SELECT COUNT(*) FROM occupations)
        THEN 'PASS'
        ELSE 'FAIL'
    END
FROM match_results
WHERE profile_id = 'sample_learner'
UNION ALL
SELECT
    'sample_learner_sensitivity_results',
    18,
    COUNT(*),
    CASE WHEN COUNT(*) = 18 THEN 'PASS' ELSE 'FAIL' END
FROM sensitivity_results
WHERE profile_id = 'sample_learner';


-- 14. Recommendation-rank consistency.
-- Expected result: zero issues; stored Python ranks must match SQL ranks.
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
SELECT
    'recommendation_rank_mismatch' AS check_name,
    COUNT(*) AS issue_count
FROM calculated_ranks
WHERE stored_rank != calculated_rank;


-- 15. Sensitivity-rank consistency.
-- Expected result: zero issues for all scenarios.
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
SELECT
    'sensitivity_rank_mismatch' AS check_name,
    COUNT(*) AS issue_count
FROM calculated_ranks
WHERE stored_rank != calculated_rank;

DROP TABLE IF EXISTS match_skill_details;
DROP TABLE IF EXISTS sensitivity_results;
DROP TABLE IF EXISTS match_results;
DROP TABLE IF EXISTS market_data;
DROP TABLE IF EXISTS occupation_technologies;
DROP TABLE IF EXISTS occupation_skills;
DROP TABLE IF EXISTS occupations;

CREATE TABLE occupations (
    onet_soc_code TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT
);

CREATE TABLE occupation_skills (
    onet_soc_code TEXT NOT NULL,
    element_id TEXT NOT NULL,
    skill TEXT NOT NULL,
    importance REAL NOT NULL,
    not_relevant TEXT,
    data_date TEXT,
    PRIMARY KEY (onet_soc_code, element_id),
    FOREIGN KEY (onet_soc_code)
        REFERENCES occupations(onet_soc_code)
);

CREATE TABLE occupation_technologies (
    technology_id INTEGER PRIMARY KEY AUTOINCREMENT,
    onet_soc_code TEXT NOT NULL,
    technology TEXT NOT NULL,
    original_example TEXT NOT NULL,
    hot_technology TEXT NOT NULL,
    in_demand TEXT NOT NULL,
    technology_score INTEGER NOT NULL,
    FOREIGN KEY (onet_soc_code)
        REFERENCES occupations(onet_soc_code)
);

CREATE TABLE market_data (
    market_id INTEGER PRIMARY KEY AUTOINCREMENT,
    onet_soc_code TEXT NOT NULL,
    bls_soc_code TEXT NOT NULL,
    bls_occupation_title TEXT NOT NULL,
    mapping_level TEXT NOT NULL,
    total_employment INTEGER,
    hourly_mean REAL,
    annual_mean REAL,
    hourly_median REAL,
    annual_median REAL,
    annual_pct10 REAL,
    annual_pct25 REAL,
    annual_pct75 REAL,
    annual_pct90 REAL,
    data_year INTEGER NOT NULL,
    geography TEXT NOT NULL,
    source TEXT NOT NULL,
    FOREIGN KEY (onet_soc_code)
        REFERENCES occupations(onet_soc_code)
);

CREATE TABLE match_results (
    profile_id TEXT NOT NULL,
    onet_soc_code TEXT NOT NULL,
    recommendation_rank INTEGER NOT NULL,
    baseline_score REAL NOT NULL,
    general_skill_score REAL NOT NULL,
    profile_completeness REAL NOT NULL,
    technology_precision REAL NOT NULL,
    technology_recall REAL NOT NULL,
    technology_score REAL NOT NULL,
    overall_score REAL NOT NULL,
    general_skill_weight REAL NOT NULL,
    technology_weight REAL NOT NULL,
    PRIMARY KEY (profile_id, onet_soc_code),
    UNIQUE (profile_id, recommendation_rank),
    CHECK (recommendation_rank >= 1),
    CHECK (baseline_score BETWEEN 0 AND 1),
    CHECK (general_skill_score BETWEEN 0 AND 1),
    CHECK (profile_completeness BETWEEN 0 AND 1),
    CHECK (technology_precision BETWEEN 0 AND 1),
    CHECK (technology_recall BETWEEN 0 AND 1),
    CHECK (technology_score BETWEEN 0 AND 1),
    CHECK (overall_score BETWEEN 0 AND 1),
    CHECK (general_skill_weight BETWEEN 0 AND 1),
    CHECK (technology_weight BETWEEN 0 AND 1),
    CHECK (
        ABS(
            general_skill_weight
            + technology_weight
            - 1.0
        ) < 0.000001
    ),
    FOREIGN KEY (onet_soc_code)
        REFERENCES occupations(onet_soc_code)
);

CREATE TABLE match_skill_details (
    profile_id TEXT NOT NULL,
    onet_soc_code TEXT NOT NULL,
    element_id TEXT NOT NULL,
    learner_level REAL NOT NULL,
    skill_gap REAL NOT NULL,
    match_status TEXT NOT NULL,
    PRIMARY KEY (
        profile_id,
        onet_soc_code,
        element_id
    ),
    CHECK (learner_level BETWEEN 0 AND 5),
    CHECK (skill_gap BETWEEN 0 AND 5),
    CHECK (match_status IN ('matched', 'gap')),
    FOREIGN KEY (profile_id, onet_soc_code)
        REFERENCES match_results(
            profile_id,
            onet_soc_code
        ),
    FOREIGN KEY (onet_soc_code, element_id)
        REFERENCES occupation_skills(
            onet_soc_code,
            element_id
        )
);

CREATE TABLE sensitivity_results (
    profile_id TEXT NOT NULL,
    scenario TEXT NOT NULL,
    onet_soc_code TEXT NOT NULL,
    recommendation_rank INTEGER NOT NULL,
    general_skill_weight REAL NOT NULL,
    technology_weight REAL NOT NULL,
    general_skill_score REAL NOT NULL,
    technology_score REAL NOT NULL,
    overall_score REAL NOT NULL,
    PRIMARY KEY (
        profile_id,
        scenario,
        onet_soc_code
    ),
    UNIQUE (
        profile_id,
        scenario,
        recommendation_rank
    ),
    CHECK (
        scenario IN (
            'skill_heavy',
            'balanced',
            'technology_heavy'
        )
    ),
    CHECK (recommendation_rank >= 1),
    CHECK (general_skill_weight BETWEEN 0 AND 1),
    CHECK (technology_weight BETWEEN 0 AND 1),
    CHECK (general_skill_score BETWEEN 0 AND 1),
    CHECK (technology_score BETWEEN 0 AND 1),
    CHECK (overall_score BETWEEN 0 AND 1),
    CHECK (
        ABS(
            general_skill_weight
            + technology_weight
            - 1.0
        ) < 0.000001
    ),
    CHECK (
        ABS(
            overall_score
            - (
                general_skill_weight * general_skill_score
                + technology_weight * technology_score
            )
        ) < 0.000001
    ),
    FOREIGN KEY (profile_id, onet_soc_code)
        REFERENCES match_results(
            profile_id,
            onet_soc_code
        )
        ON DELETE CASCADE
);

CREATE INDEX idx_skills_onet_code
    ON occupation_skills(onet_soc_code);

CREATE INDEX idx_technologies_onet_code
    ON occupation_technologies(onet_soc_code);

CREATE INDEX idx_technologies_name
    ON occupation_technologies(technology);

CREATE INDEX idx_market_onet_code
    ON market_data(onet_soc_code);

CREATE INDEX idx_match_results_onet_code
    ON match_results(onet_soc_code);

CREATE INDEX idx_match_skill_details_onet_code
    ON match_skill_details(onet_soc_code);

CREATE INDEX idx_sensitivity_results_onet_code
    ON sensitivity_results(onet_soc_code);

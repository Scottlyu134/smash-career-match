from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]

BLS_RAW_FILE = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "bls"
    / "oesm23nat"
    / "national_M2023_dl.xlsx"
)

ONET_OCCUPATIONS_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "onet_occupations.csv"
)

PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"


def load_data() -> tuple[pd.DataFrame, pd.DataFrame]:
    bls_df = pd.read_excel(BLS_RAW_FILE)
    occupations_df = pd.read_csv(
        ONET_OCCUPATIONS_FILE,
        dtype={"O*NET-SOC Code": str},
    )

    return bls_df, occupations_df


def build_soc_mapping(
    occupations_df: pd.DataFrame,
) -> pd.DataFrame:
    mapping = occupations_df[
        ["O*NET-SOC Code", "Title"]
    ].copy()

    mapping["BLS_SOC_CODE"] = (
        mapping["O*NET-SOC Code"]
        .str.split(".")
        .str[0]
    )

    mapping["mapping_level"] = "direct"

    mapping.loc[
        mapping["O*NET-SOC Code"] == "15-2051.01",
        "mapping_level",
    ] = "parent"

    return mapping


def clean_bls_market_data(
    bls_df: pd.DataFrame,
    soc_mapping: pd.DataFrame,
) -> pd.DataFrame:
    target_bls_codes = soc_mapping[
        "BLS_SOC_CODE"
    ].unique()

    target_bls = bls_df[
        (bls_df["OCC_CODE"].isin(target_bls_codes))
        & (bls_df["O_GROUP"] == "detailed")
    ].copy()

    selected_columns = [
        "OCC_CODE",
        "OCC_TITLE",
        "TOT_EMP",
        "EMP_PRSE",
        "H_MEAN",
        "A_MEAN",
        "MEAN_PRSE",
        "H_PCT10",
        "H_PCT25",
        "H_MEDIAN",
        "H_PCT75",
        "H_PCT90",
        "A_PCT10",
        "A_PCT25",
        "A_MEDIAN",
        "A_PCT75",
        "A_PCT90",
    ]

    target_bls = target_bls[selected_columns]

    market_data = soc_mapping.merge(
        target_bls,
        left_on="BLS_SOC_CODE",
        right_on="OCC_CODE",
        how="left",
        validate="many_to_one",
    )

    market_data["data_year"] = 2023
    market_data["geography"] = "United States"
    market_data["source"] = "BLS OEWS May 2023"

    numeric_columns = [
        "TOT_EMP",
        "EMP_PRSE",
        "H_MEAN",
        "A_MEAN",
        "MEAN_PRSE",
        "H_PCT10",
        "H_PCT25",
        "H_MEDIAN",
        "H_PCT75",
        "H_PCT90",
        "A_PCT10",
        "A_PCT25",
        "A_MEDIAN",
        "A_PCT75",
        "A_PCT90",
    ]

    for column in numeric_columns:
        market_data[column] = pd.to_numeric(
            market_data[column],
            errors="coerce",
        )

    return market_data


def validate_outputs(
    market_data: pd.DataFrame,
) -> None:
    expected_rows = 6

    if len(market_data) != expected_rows:
        raise ValueError(
            f"Expected {expected_rows} rows, "
            f"but found {len(market_data)}."
        )

    if market_data["TOT_EMP"].isna().any():
        missing_titles = market_data.loc[
            market_data["TOT_EMP"].isna(),
            "Title",
        ].tolist()

        raise ValueError(
            "Missing BLS employment data for: "
            f"{missing_titles}"
        )


def save_output(
    market_data: pd.DataFrame,
) -> None:
    PROCESSED_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    output_file = (
        PROCESSED_DIR
        / "bls_national_market_2023.csv"
    )

    market_data.to_csv(
        output_file,
        index=False,
    )


def main() -> None:
    bls_df, occupations_df = load_data()

    soc_mapping = build_soc_mapping(
        occupations_df
    )

    market_data = clean_bls_market_data(
        bls_df,
        soc_mapping,
    )

    validate_outputs(
        market_data
    )

    save_output(
        market_data
    )

    print("BLS cleaning pipeline completed.")
    print(f"Market rows: {len(market_data)}")
    print(
        "Direct mappings:",
        (market_data["mapping_level"] == "direct").sum(),
    )
    print(
        "Parent mappings:",
        (market_data["mapping_level"] == "parent").sum(),
    )
    print(
        "Output:",
        PROCESSED_DIR / "bls_national_market_2023.csv",
    )


if __name__ == "__main__":
    main()
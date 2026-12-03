"""Join the saved World Bank snapshots into one analysis panel with DuckDB.

Run this script from the top folder of the repository, after the pull
scripts have saved their CSV files in data/raw/:

    python scripts/process_data.py

It never calls the API. It reads only the three tidy CSV files in
data/raw/, so it gives the same answer on any machine, with or without
an internet connection.

It writes one file, data/processed/panel.csv, with one row per country
and year and one column per indicator, plus a few derived columns that
the report uses. The Docker container runs this script before it renders
the report, so the report always reads a panel built from the snapshot.
"""

from pathlib import Path

import duckdb

# ---------------------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
PANEL_PATH = PROCESSED_DIR / "panel.csv"

# Each World Bank indicator code, the CSV file the pull scripts saved it
# to, and the column name it gets in the panel.
INDICATORS = {
    "SP.DYN.LE00.IN": ("life_expectancy.csv", "life_expectancy"),
    "SH.XPD.CHEX.PC.CD": ("healthcare_per_capita.csv", "health_spend_per_capita_usd"),
    "SH.XPD.CHEX.GD.ZS": ("healthcare_pct_gdp.csv", "health_spend_pct_gdp"),
}

# The sample we expect. The script stops if the data does not match, so
# a bad pull cannot slip silently into the report.
COUNTRIES = {"CAN", "MEX", "USA"}
FIRST_YEAR = 2000
LAST_YEAR = 2022


# ---------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------


def load_long(con: duckdb.DuckDBPyConnection) -> None:
    """Stack the three tidy CSV files into one long table, raw_long."""
    files = [str(RAW_DIR / file_name) for file_name, _ in INDICATORS.values()]

    # read_csv accepts a list of files and stacks them. Every file has the
    # same five columns, so the result is one long table with one row per
    # country, indicator and year.
    con.execute(
        """
        CREATE TABLE raw_long AS
        SELECT country_code, country, indicator, CAST(year AS INTEGER) AS year,
               CAST(value AS DOUBLE) AS value
        FROM read_csv($files)
        """,
        {"files": files},
    )


def check_long(con: duckdb.DuckDBPyConnection) -> None:
    """Stop if raw_long has duplicates, unknown codes or the wrong sample."""
    duplicates = con.sql(
        """
        SELECT country_code, indicator, year, count(*) AS n
        FROM raw_long
        GROUP BY ALL
        HAVING count(*) > 1
        """
    ).fetchall()
    if duplicates:
        raise RuntimeError(f"Duplicate country-indicator-years: {duplicates}")

    indicators = {row[0] for row in con.sql("SELECT DISTINCT indicator FROM raw_long").fetchall()}
    if indicators != set(INDICATORS):
        raise RuntimeError(f"Expected indicators {set(INDICATORS)}, found {indicators}")

    countries = {row[0] for row in con.sql("SELECT DISTINCT country_code FROM raw_long").fetchall()}
    if countries != COUNTRIES:
        raise RuntimeError(f"Expected countries {COUNTRIES}, found {countries}")

    first, last = con.sql("SELECT min(year), max(year) FROM raw_long").fetchone()
    if (first, last) != (FIRST_YEAR, LAST_YEAR):
        raise RuntimeError(f"Expected years {FIRST_YEAR}-{LAST_YEAR}, found {first}-{last}")


def build_panel(con: duckdb.DuckDBPyConnection) -> None:
    """Pivot raw_long to one row per country-year and add derived columns."""
    # Conditional aggregation turns the long table into a wide one:
    # max(value) FILTER (WHERE indicator = ...) picks the single value of
    # that indicator for each country and year, and NULL if it is missing.
    pivot_columns = ",\n".join(
        f"max(value) FILTER (WHERE indicator = '{code}') AS {column}"
        for code, (_, column) in INDICATORS.items()
    )
    con.sql(
        f"""
        CREATE TABLE wide AS
        SELECT country_code, country, year,
               {pivot_columns}
        FROM raw_long
        GROUP BY country_code, country, year
        """
    )

    # Window functions compare each year with earlier years of the same
    # country. PARTITION BY restarts the calculation for each country, and
    # ORDER BY year makes first_value() the 2000 value and lag() the
    # previous year's value.
    con.sql(
        """
        CREATE TABLE panel AS
        SELECT
            country_code,
            country,
            year,
            life_expectancy,
            health_spend_per_capita_usd,
            health_spend_pct_gdp,

            -- Years of life expectancy gained since 2000.
            life_expectancy - first_value(life_expectancy) OVER w
                AS life_expectancy_change_since_2000,

            -- Spending per person as an index, 2000 = 100. The three
            -- countries spend very different amounts, so an index puts
            -- their growth on one scale.
            100 * health_spend_per_capita_usd
                / first_value(health_spend_per_capita_usd) OVER w
                AS spend_index_2000,

            -- Year-on-year changes. NULL in 2000, which has no prior year.
            life_expectancy - lag(life_expectancy) OVER w
                AS life_expectancy_yoy_change,
            100 * (health_spend_per_capita_usd
                   / lag(health_spend_per_capita_usd) OVER w - 1)
                AS spend_yoy_pct_change
        FROM wide
        WINDOW w AS (PARTITION BY country_code ORDER BY year)
        ORDER BY country, year
        """
    )


def check_panel(con: duckdb.DuckDBPyConnection) -> None:
    """Stop if the panel has the wrong number of rows or a missing value."""
    expected = len(COUNTRIES) * (LAST_YEAR - FIRST_YEAR + 1)
    rows = con.sql("SELECT count(*) FROM panel").fetchone()[0]
    if rows != expected:
        raise RuntimeError(f"Expected {expected} country-years, found {rows}")

    value_columns = [column for _, column in INDICATORS.values()]
    any_missing = " OR ".join(f"{column} IS NULL" for column in value_columns)
    gaps = con.sql(
        f"SELECT country_code, year FROM panel WHERE {any_missing}"
    ).fetchall()
    if gaps:
        raise RuntimeError(f"Country-years with a missing indicator: {gaps}")


def main() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    # An in-memory database: nothing is written to disk except the CSV.
    con = duckdb.connect()

    load_long(con)
    check_long(con)
    build_panel(con)
    check_panel(con)

    con.execute(f"COPY panel TO '{PANEL_PATH}' (HEADER, DELIMITER ',')")

    rows = con.sql("SELECT count(*) FROM panel").fetchone()[0]
    print(f"Saved {rows} country-years to {PANEL_PATH.relative_to(ROOT)}")
    print(con.sql("SELECT * FROM panel WHERE year IN (2000, 2022)"))


if __name__ == "__main__":
    main()

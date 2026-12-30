"""Daily ingestion of the data sources (playbook step 2.1).

Every download is kept as it arrived (the landing layer, D-025), read into raw tables with
fixed columns (one Parquet file per year, D-027) and copied between machines through the
project folder (D-026). The daily load and the backfill run the same code.
"""

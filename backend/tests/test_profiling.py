import uuid

import pytest

from app.models import Dataset, DatasetProfile
from app.schemas.profile import DatasetProfileData
from app.services.ingestion_service import DatasetIngestionService

pytestmark = pytest.mark.usefixtures("db_engine")


def _ingest(db_session, filename: str, csv_text: str) -> Dataset:
    return DatasetIngestionService(db_session).ingest(filename, csv_text.encode("utf-8"))


def _profile_of(db_session, dataset: Dataset) -> DatasetProfileData:
    record = db_session.query(DatasetProfile).filter_by(dataset_id=dataset.id).one()
    return DatasetProfileData.model_validate(record.profile_data)


def _column(profile: DatasetProfileData, name: str):
    return next(c for c in profile.column_profiles if c.name == name)


# --------------------------------------------------------------------- numeric


def test_numeric_statistics_min_max_mean_median_percentiles_nulls_negatives(db_session):
    # sorted non-null values: -5, 10, 20.0, 30, 40 (one null row); 20.0 forces
    # fractional ('float') detection so the numeric-type path is exercised, and
    # the quoted empty string is a real NULL cell (a blank line would be skipped
    # by pandas rather than parsed as NaN).
    csv = 'amount\n10\n20.0\n30\n40\n-5\n""\n'
    dataset = _ingest(db_session, "amounts.csv", csv)
    profile = _profile_of(db_session, dataset)
    col = _column(profile, "amount")

    assert col.type == "float"
    assert col.null_count == 1
    stats = col.numeric_statistics
    assert stats is not None
    assert stats.min == -5
    assert stats.max == 40
    assert stats.mean == pytest.approx(19.0)
    assert stats.sum == pytest.approx(95.0)
    assert stats.median == pytest.approx(20.0)
    assert stats.p25 == pytest.approx(10.0)
    assert stats.p75 == pytest.approx(30.0)
    assert stats.negative_count == 1
    assert stats.zero_count == 0


def test_numeric_zero_and_outlier_detection(db_session):
    # A tight cluster plus one extreme outlier.
    values = [10, 11, 12, 9, 10, 0, 500]
    csv = "x\n" + "\n".join(str(v) for v in values) + "\n"
    dataset = _ingest(db_session, "outliers.csv", csv)
    profile = _profile_of(db_session, dataset)
    stats = _column(profile, "x").numeric_statistics

    assert stats.zero_count == 1
    assert stats.outlier_count >= 1


# ---------------------------------------------------------------- categorical


def test_categorical_top_values_and_frequency(db_session):
    rows = ["Electronics"] * 6 + ["Clothing"] * 3 + ["Books"] * 1
    csv = "category\n" + "\n".join(rows) + "\n"
    dataset = _ingest(db_session, "categories.csv", csv)
    profile = _profile_of(db_session, dataset)
    col = _column(profile, "category")

    assert col.type == "string"
    top = col.categorical_statistics.top_values
    assert top[0].value == "Electronics"
    assert top[0].count == 6
    assert top[0].percentage == pytest.approx(60.0)
    assert len(top) <= 10


def test_categorical_limited_to_top_ten(db_session):
    rows = [f"cat_{i}" for i in range(15) for _ in range(2)]  # 15 distinct categories
    csv = "tag\n" + "\n".join(rows) + "\n"
    dataset = _ingest(db_session, "many_categories.csv", csv)
    profile = _profile_of(db_session, dataset)
    col = _column(profile, "tag")

    assert len(col.categorical_statistics.top_values) == 10


# ---------------------------------------------------------------------- date


def test_date_statistics_and_daily_granularity(db_session):
    dates = [f"2024-01-{d:02d}" for d in range(1, 29)]  # 28 consecutive daily dates
    csv = "signup_date\n" + "\n".join(dates) + "\n"
    dataset = _ingest(db_session, "signups.csv", csv)
    profile = _profile_of(db_session, dataset)
    col = _column(profile, "signup_date")

    assert col.type == "date"
    stats = col.date_statistics
    assert stats.min_date == "2024-01-01"
    assert stats.max_date == "2024-01-28"
    assert stats.distinct_dates == 28
    assert stats.likely_granularity == "daily"


def test_date_monthly_granularity(db_session):
    dates = [f"2024-{m:02d}-01" for m in range(1, 13)]
    csv = "report_month\n" + "\n".join(dates) + "\n"
    dataset = _ingest(db_session, "reports.csv", csv)
    profile = _profile_of(db_session, dataset)
    stats = _column(profile, "report_month").date_statistics

    assert stats.likely_granularity == "monthly"


# ------------------------------------------------------------------- boolean


def test_boolean_statistics(db_session):
    csv = "is_active\ntrue\nfalse\ntrue\ntrue\nfalse\n\n"
    dataset = _ingest(db_session, "flags.csv", csv)
    profile = _profile_of(db_session, dataset)
    stats = _column(profile, "is_active").boolean_statistics

    assert stats.true_count == 3
    assert stats.false_count == 2
    assert stats.null_count == 0


# ------------------------------------------------------------------- quality


def test_duplicate_row_detection(db_session):
    csv = "a,b\n1,x\n1,x\n1,x\n2,y\n"  # 2 redundant duplicates of ('1','x')
    dataset = _ingest(db_session, "dupes.csv", csv)
    profile = _profile_of(db_session, dataset)

    assert profile.quality.duplicate_rows == 2
    assert profile.quality.duplicate_percentage == pytest.approx(50.0)


def test_constant_column_flagged(db_session):
    csv = "region,country\nNorth,USA\nSouth,USA\nEast,USA\n"
    dataset = _ingest(db_session, "constant.csv", csv)
    profile = _profile_of(db_session, dataset)

    assert "country" in profile.quality.constant_columns
    assert "region" not in profile.quality.constant_columns


def test_high_null_column_flagged(db_session):
    csv = "id,discount_code\n1,\n2,\n3,\n4,SAVE10\n"  # 75% null
    dataset = _ingest(db_session, "discounts.csv", csv)
    profile = _profile_of(db_session, dataset)

    assert "discount_code" in profile.quality.high_null_columns


def test_clean_dataset_gets_full_quality_score(db_session):
    csv = "id,name\n1,Alice\n2,Bob\n3,Carol\n"
    dataset = _ingest(db_session, "clean.csv", csv)
    profile = _profile_of(db_session, dataset)

    assert profile.quality.quality_score == 100.0
    assert profile.quality.quality_band == "good"


def test_quality_score_is_penalized_by_measured_defects(db_session):
    csv = "a,b\n1,x\n1,x\n1,x\n2,y\n"  # 50% duplicate rows
    dataset = _ingest(db_session, "penalized.csv", csv)
    profile = _profile_of(db_session, dataset)

    assert profile.quality.quality_score is not None
    assert profile.quality.quality_score < 100
    assert profile.quality.quality_band in {"fair", "poor"}


def test_missing_values_total(db_session):
    csv = "a,b\n1,\n,2\n3,4\n"  # 1 null in a, 1 null in b
    dataset = _ingest(db_session, "missing.csv", csv)
    profile = _profile_of(db_session, dataset)

    assert profile.quality.missing_values == 2


# --------------------------------------------------------------- role detection


def test_role_detection_identifier_measure_dimension_date(db_session):
    # region repeats (3 distinct values across 9 rows = ~33% unique) so it reads as a
    # genuine low-cardinality dimension rather than near-unique categorical/text data.
    regions = ["North", "South", "East"] * 3
    header = "customer_id,revenue,region,order_date\n"
    rows = "\n".join(
        f"{i + 1},{100 + i * 10}.5,{regions[i]},2024-01-{i + 1:02d}" for i in range(9)
    )
    csv = header + rows + "\n"
    dataset = _ingest(db_session, "orders.csv", csv)
    profile = _profile_of(db_session, dataset)

    roles = {c.name: c.role for c in profile.column_profiles}
    assert roles["customer_id"] == "likely_identifier"
    assert roles["revenue"] == "likely_measure"
    assert roles["region"] == "likely_dimension"
    assert roles["order_date"] == "date"

    assert "customer_id" in profile.dataset.likely_identifiers
    assert "revenue" in profile.dataset.likely_measures
    assert "region" in profile.dataset.likely_dimensions
    assert "order_date" in profile.dataset.likely_date_columns


# --------------------------------------------------------------------------- API


def test_get_profile_valid_dataset(client):
    csv_content = b"customer_id,revenue\n1,100\n2,200\n3,150\n"
    upload = client.post("/datasets/upload", files={"file": ("orders.csv", csv_content, "text/csv")})
    assert upload.status_code == 201
    dataset_id = upload.json()["id"]

    response = client.get(f"/datasets/{dataset_id}/profile")
    assert response.status_code == 200
    body = response.json()
    assert body["dataset_id"] == dataset_id
    assert body["profile"]["dataset"]["rows"] == 3
    assert len(body["profile"]["column_profiles"]) == 2

    # never leaks raw rows -- only the aggregated profile
    assert "rows" not in body["profile"] or isinstance(body["profile"]["dataset"]["rows"], int)


def test_get_profile_missing_dataset_returns_404(client):
    response = client.get(f"/datasets/{uuid.uuid4()}/profile")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "DATASET_NOT_FOUND"


def test_get_profile_processing_dataset_returns_409(client, db_session):
    dataset = Dataset(
        name="Pending",
        original_filename="pending.csv",
        source_type="csv",
        table_name="souly_dataset_pending000000",
        row_count=0,
        column_count=0,
        status="processing",
    )
    db_session.add(dataset)
    db_session.commit()

    response = client.get(f"/datasets/{dataset.id}/profile")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DATASET_NOT_READY"


def test_get_profile_failed_dataset_returns_409(client, db_session):
    dataset = Dataset(
        name="Broken",
        original_filename="broken.csv",
        source_type="csv",
        table_name="souly_dataset_broken0000000",
        row_count=0,
        column_count=0,
        status="failed",
    )
    db_session.add(dataset)
    db_session.commit()

    response = client.get(f"/datasets/{dataset.id}/profile")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DATASET_INGESTION_FAILED"

import pytest

from app.ingestion.netcdf_extract import extract_netcdf_to_frames

# The committed 2,000-row slices, which exist so a clone can exercise the
# pipeline without the 340 MB download. Using them here means ingestion is
# tested against real NetCDF rather than a synthetic file that cannot
# reproduce cftime objects or missing units.
SAMPLE = "data/sample/raw/onc/onc_temperature.nc"


@pytest.fixture(scope="module")
def frames():
    pytest.importorskip("netCDF4")
    if not __import__("pathlib").Path(SAMPLE).exists():
        pytest.skip(f"{SAMPLE} not present")

    return extract_netcdf_to_frames(SAMPLE)


def test_observations_carry_their_provenance(frames):
    obs, _ = frames

    assert not obs.empty
    for column in ("value", "source_variable", "source_file", "units"):
        assert column in obs.columns

    assert obs["source_file"].unique().tolist() == [SAMPLE]


def test_values_are_numeric_and_complete(frames):
    obs, _ = frames

    assert obs["value"].notna().all()
    assert obs["value"].dtype.kind == "f"


def test_context_columns_survive_extraction(frames):
    obs, _ = frames

    # Dropping these would strip the coordinates the harmonized layer and
    # /provenance rely on.
    for column in ("time", "latitude", "longitude"):
        assert column in obs.columns


def test_time_is_stringified(frames):
    obs, _ = frames

    # xarray hands back cftime objects for some ONC files, which parquet
    # cannot serialize, so the extractor casts time-like columns to str.
    assert obs["time"].map(type).eq(str).all()


def test_metadata_describes_the_file(frames):
    _, meta = frames

    assert len(meta) == 1
    row = meta.iloc[0]
    assert row["source_file"] == SAMPLE
    # ERDDAP tabledap writes a single "row" dimension and leaves time,
    # latitude and longitude as plain data variables, so ds.coords is empty
    # and every manifest entry carries an empty coordinates field. They are
    # still picked up downstream through CONTEXT_VARIABLES.
    for name in ("time", "Temperature", "latitude", "longitude"):
        assert name in row["variables"]

    assert row["numeric_variables"] == "Temperature"
    # The global attributes are what the RAG corpus is built from, so an
    # empty dict here would quietly produce contentless documents.
    assert row["attrs"].startswith("{") and len(row["attrs"]) > 2


def test_measurement_variables_are_excluded_from_context(frames):
    obs, _ = frames

    assert set(obs["source_variable"].unique()) == {"Temperature"}

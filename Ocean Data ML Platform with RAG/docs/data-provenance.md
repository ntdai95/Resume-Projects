# Data provenance and recovery

Where the six NetCDF sources came from, which of them no longer resolve,
and how to rebuild the project without them. Summarised in the
[Data section of the README](../README.md#data).

### Re-downloading the six files, and what no longer resolves

ERDDAP records the request it served in each file's `history` global
attribute, so the manifest preserves not just what the data is but how it
was asked for. These are the exact queries behind the six files, with the same
variable selection and the same 2021-05-04 to 2021-06-15 window:

```bash
W='time%3E=2021-05-04T22%3A30%3A00.000Z&time%3C=2021-06-15T17%3A30%3A00.000Z'
O=https://dap.oceannetworks.ca/erddap/tabledap
N=https://www.ncei.noaa.gov/erddap/tabledap

curl -o data/raw/onc/onc_oxygen.nc      "$O/scalar_1206034.nc?time%2Coxygen_corrected%2Clatitude%2Clongitude&$W"
curl -o data/raw/onc/onc_salinity.nc    "$O/scalar_1205756.nc?time%2Csalinity%2Clatitude%2Clongitude&$W"
curl -o data/raw/onc/onc_temperature.nc "$O/scalar_1205756.nc?time%2CTemperature%2Clatitude%2Clongitude&$W"
curl -o data/raw/noaa/noaa_wind.nc      "$N/bedi_PMN.nc?time%2Clatitude%2Clongitude%2Cwindspeed&$W"
```

Oxygen comes from a different ONC device (`scalar_1206034`, a Sea-Bird
SBE 63) than salinity and temperature (`scalar_1205756`, a Sea-Bird
SeaCAT SBE19plus), which is why those two share a DOI and oxygen has its
own.

**Two of the six sources are no longer retrievable.** As of 2026-12-05,
NOAA's ERDDAP answers `Not Found: Currently unknown datasetID` for both:

| File | Withdrawn dataset ID | Was |
|---|---|---|
| `noaa_pressure.nc` | `CRCP_Carbonate_Chemistry_Atlantic` | Barometric pressure, 75 rows |
| `noaa_sst.nc` | `CRCP_Subsurface_Temp_USVI` | Sea surface temperature, 145,152 rows |

Searching NCEI's ERDDAP for `carbonate`, `USVI` and `subsurface_temp`
returns no matches, so these were withdrawn rather than renamed. The IDs
are kept here because a withdrawn identifier is still the correct citation
of record, and it is what NOAA would need to locate the series in its
archive. No substitute dataset is listed: the numbers in this README were
computed from those specific files, and pointing at a similar-looking
series would quietly break the provenance chain rather than restore it.

This is why `data/silver/` is tracked in git. The harmonized layer those
two files fed into is committed, so the project rebuilds without them.

### Running the full pipeline from the committed silver layer

`data/silver/` holds all 10,794,094 harmonized rows, every one of the
five canonical variables rather than just the forecasting target:

| Variable | Rows |
|---|---|
| `sea_water_temperature` | 3,693,080 |
| `oxygen_corrected` | 3,552,866 |
| `sea_water_salinity` | 3,547,928 |
| `windspeed` | 145 |
| `Pressure_db` | 75 |

It is stored as zstd-compressed parquet (93 MB, down from 179 MB as
Spark's default snappy, with identical rows and 46% less on disk).
**There is nothing
to unzip.** The compression is internal to the parquet format and both
Spark and pyarrow read the codec out of the file footer, so a clone runs
the pipeline directly:

```bash
make features    # silver -> gold, rebuilds the feature table
make train
make evaluate
make index       # builds the RAG corpus from data/manifests/
make benchmark
```

`make harmonize` is the one step a clone cannot run, since it reads
`data/bronze/` and bronze is not tracked: its `observations.parquet` is a
single 136 MB file, past GitHub's 100 MB per-file ceiling. Rebuilding
bronze needs the raw NetCDF, which is where the two withdrawn NOAA
datasets bite. Everything downstream of harmonization runs from the
committed silver layer.

`data/gold/` is deliberately **not** tracked: it is silver filtered to
temperature, so `make features` regenerates it in one step and committing
both would duplicate 95 MB. `data/manifests/` is tracked despite being
18.7 KB, because it is the one artifact that cannot be regenerated from
anything in the repo: `extract_manifest` builds it from the raw `.nc`
files, and `load_docs()` builds the RAG corpus from it.

Expect a fresh download of the four surviving files to produce a
**different** SHA256 from the manifest even when the observations match:
ERDDAP stamps the generation time into the `history` attribute it writes,
so the bytes differ by construction. The manifest hashes authenticate the
archived copies and let `/provenance` tie a prediction to a specific file;
they are not a checksum you can verify a re-download against.

---

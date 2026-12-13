# Planet Postcards

Real exoplanets, explained for fun. A friendly way into NASA's exoplanet data:
no lessons, no quizzes, just the weird and wonderful worlds scientists have found.

> Planet Postcards is an unofficial project. It is not run or endorsed by NASA.

## Status

Work in progress. Step 1, the data pipeline, is done. The website (Flask) comes next.

## Project layout

```
planet-postcards/
├── pipeline/
│   └── update_data.py       downloads NASA's data, cleans it, loads it into SQLite
├── tests/
│   ├── test_pipeline.py     tests for the pipeline (run offline)
│   └── sample_pscomppars.csv  a tiny made-up sample file used by the tests
├── data/                    planets.db and raw downloads go here (not in Git)
├── requirements.txt         Python packages the project needs
└── README.md
```

## Setup (Windows, PowerShell)

From the project folder:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If PowerShell refuses to run `Activate.ps1`, run this once and try again:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

## Get the planet data

```powershell
python pipeline/update_data.py
```

This downloads every confirmed exoplanet from the NASA Exoplanet Archive
(the `pscomppars` table, one row per planet), cleans it and saves it to
`data/planets.db`. Run it again any time for fresh data.

To rebuild the database from a file you already downloaded:

```powershell
python pipeline/update_data.py --from-file data/raw/pscomppars_2026-12-13.csv
```

## Run the tests

```powershell
python -m unittest
```

## What's in the database

**`planets`**: one row per planet. Columns have plain names with units, for
example `radius_earth`, `orbital_period_days`, `temperature_k`, `distance_pc`.
Blank values are stored as NULL, meaning unknown. Nothing is guessed.
The `*_ref` and `*_ref_url` columns name the scientific paper each key value
came from. `radius_is_calculated` and `mass_is_calculated` are 1 when NASA
estimated the value from a formula rather than measuring it.

**`data_refresh`**: one row saying when the data was downloaded, from where,
and how many planets it had.

## Data source

Data comes from the [NASA Exoplanet Archive](https://exoplanetarchive.ipac.caltech.edu/).

This research has made use of the NASA Exoplanet Archive, which is operated by
the California Institute of Technology, under contract with the National
Aeronautics and Space Administration under the Exoplanet Exploration Program.

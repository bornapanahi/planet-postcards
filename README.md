# Planet Postcards

Real planets. Real data. Wish you were there.

Every confirmed world beyond our sun, as a postcard: exact values from the
NASA Exoplanet Archive, translated into Earth terms, with every number's source.

> Planet Postcards is an unofficial project. It is not run or endorsed by NASA.

## Status

Work in progress. Done so far: the data pipeline (step 1) and the planet pages (step 2).

## Project layout

```
planet-postcards/
├── pipeline/
│   └── update_data.py       downloads NASA's data, cleans it, loads it into SQLite
├── website/                 the Flask website
│   ├── __init__.py          create_app(): builds the app
│   ├── db.py                reads planets from data/planets.db
│   ├── facts.py             turns raw numbers into facts in Earth terms
│   ├── views.py             the pages: / and /planet/<slug>
│   ├── templates/           Jinja HTML templates (base.html is the shared layout)
│   └── static/css/style.css the look of the site
├── tests/
│   ├── test_pipeline.py     tests for the pipeline (run offline)
│   ├── test_website.py      tests for the website (run offline)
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

## Run the website

After the planet data is downloaded (see above):

```powershell
flask --app website run --debug
```

Then open http://127.0.0.1:5000 in your browser. A planet page lives at
`/planet/<slug>`, for example http://127.0.0.1:5000/planet/kepler-22-b.
`--debug` reloads the site whenever you save a file. Press Ctrl+C to stop it.

## How a planet page labels its numbers

Every fact gets one of three labels:

- **Measured**: observed by astronomers and reported in a published study.
- **Estimated**: worked out from other values, either by NASA (its "Calculated
  Value" entries) or because the thing can't be measured directly, like a
  planet's temperature.
- **Unknown**: NASA has no value yet. The site says so instead of guessing.

Each fact links to its source: the published paper when NASA names one,
otherwise the planet's page on the NASA Exoplanet Archive.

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

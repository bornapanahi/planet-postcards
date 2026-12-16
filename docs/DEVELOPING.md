# Developer notes

The technical details behind [Planet Postcards](../README.md): how the code is
laid out, how to run it, how the live site is deployed and refreshed, and the
settings each part reads. The README covers the short version.

## Project layout

```
planet-postcards/
├── pipeline/
│   ├── update_data.py       downloads NASA's data, cleans it, loads it into SQLite
│   └── refresh_live_site.py the daily refresh: redeploys on Render, checks the new data is live
├── website/                 the Flask website
│   ├── __init__.py          create_app(): builds the app
│   ├── db.py                reads planets from data/planets.db
│   ├── facts.py             turns raw numbers into facts in Earth terms
│   ├── you.py               "You on that planet": surface gravity, your age in its years, travel times
│   ├── how.py               the "How do we know this?" note for each number, picked from NASA's seen-by flags
│   ├── views.py             the pages: /, /planet/<slug>, /surprise, /explore, /planets, /records, /weird and the /api docs
│   ├── api.py               the JSON API: /api/planets, /api/planets/<slug>, /api/random
│   ├── explore.py           the Explore page's helpers (/explore: filters, search, sort, pages)
│   ├── highlights.py        the records (biggest, hottest...) for /records and today's postcard
│   ├── weird.py             the Weird worlds entries (/weird): headlines filled from real numbers
│   ├── ask.py               "Ask about this planet": the question route and the planet's fact sheet for the AI
│   ├── ai.py                the AI providers (Cloudflare, Groq, a fake one for tests) behind one ask()
│   ├── ask_limits.py        fair-use limits: 400 a day site-wide, 10 a day and 3 a minute per visitor
│   ├── seo.py               page titles and summaries, structured data, link previews, /robots.txt, /sitemap.xml, /favicon.ico, the 500 page, static caching
│   ├── directory.py         the A to Z list of every planet (/planets): natural sorting, cut into pages
│   ├── systems.py           star system pages (/system/<star>, /systems): one star's planets side by side
│   ├── art.py               the SVG illustrations on star system pages (stamp, orbits to scale, sizes, star vs Sun)
│   ├── templates/           Jinja HTML templates (base.html is the shared layout)
│   ├── static/js/ask.js     sends a question from the box and shows the answer
│   ├── static/js/you.js     redoes the weight and age sums in the browser as you type (sends nothing)
│   ├── static/fonts/        Inter and Space Grotesk, served from the site itself (with their licenses)
│   └── static/css/style.css the look of the site
├── tests/
│   ├── test_pipeline.py     tests for the pipeline (run offline)
│   ├── test_website.py      tests for the website (run offline)
│   ├── test_api.py          tests for the JSON API (run offline)
│   ├── test_explore.py      tests for the Explore page (run offline)
│   ├── test_records_weird.py  tests for Record breakers and Weird worlds (run offline)
│   ├── test_launch_polish.py  tests for link previews, sitemap, caching and error pages
│   ├── test_seo.py          tests for titles, summaries, structured data, the A to Z list, system links and fonts
│   ├── test_systems.py      tests for the star system pages and their list
│   ├── test_deploy.py       tests for hosting: https behind Render's proxy, /healthz, download retries
│   ├── test_ask.py          tests for the AI box: providers, fallback, limits, privacy (no real AI calls)
│   ├── test_daily_refresh.py  tests for the daily refresh script, its workflow, and the refresh date on every page
│   ├── test_you.py          tests for "You on that planet": gravity, ages, trips, unknowns, privacy
│   ├── test_how.py          tests for the "How do we know this?" notes, on the page, in the API and for the AI
│   ├── sample_pscomppars.csv  a tiny made-up sample file used by the tests
│   └── sample_weird.csv     made-up planets that each win one record or weird entry
├── tools/make_share_card.py  remakes static/img/share-card.jpg, the backup of the link-preview picture
├── data/                    planets.db and raw downloads go here (not in Git)
├── docs/DEVELOPING.md       these notes
├── screenshots/             the pictures in the README
├── requirements.txt         Python packages the project needs
├── .github/workflows/daily-refresh.yml  the daily data refresh (GitHub Actions)
├── render.yaml              how Render builds and runs the live site (a "Blueprint")
├── .python-version          the Python version Render uses (3.14)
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
The Explore page, with every planet in a filterable list, is at
http://127.0.0.1:5000/explore. Record breakers is at
http://127.0.0.1:5000/records and Weird worlds at http://127.0.0.1:5000/weird.
`--debug` reloads the site whenever you save a file. Press Ctrl+C to stop it.

The site's public address, used in link previews, the sitemap and canonical
links, is set by the `SITE_URL` environment variable and defaults to
https://planet-postcards.onrender.com. For a custom domain later, set
`SITE_URL` on the host (for example `SITE_URL=https://example.com`).

## How the live site is deployed

The live site, https://planet-postcards.onrender.com, runs on
[Render](https://render.com)'s free plan as a Python web service. Its settings
are written down in `render.yaml` (a Render "Blueprint"), so the setup lives in
the repo and not only in a dashboard; the same file can recreate the service
with **New → Blueprint**. Every push to `main` deploys again by itself.

A deploy has two steps:

1. **Build** (once per deploy): `pip install -r requirements.txt`, then
   `python pipeline/update_data.py`, which downloads fresh data from NASA and
   builds `data/planets.db`. The database isn't in Git, so the server makes its own.
2. **Start**: `gunicorn "website:create_app()"`. `flask run` is a development
   server meant for one person; gunicorn is a production server that runs
   several copies of the app ("workers") and handles many visitors at once.

Some things worth knowing:

- **Fresh data at every deploy.** Render's free servers have no permanent disk:
  anything written while the site runs is lost on restart. So the database is
  built during the build step, and each deploy downloads the newest NASA data.
  A daily GitHub Actions workflow redeploys the site to keep it fresh (see below).
- **If NASA is down, the deploy fails on purpose.** The pipeline tries the download
  3 times. If every try fails, the build stops with an error and Render keeps the
  previous version of the site live. Nobody ever sees an empty site.
- **Health check.** Render calls `/healthz` before putting a new version live. It
  answers 200 with the planet count when the database works, and 503 when it doesn't.
- **https behind a proxy.** Visitors reach Render's proxy over https, and the proxy
  passes requests to the app over plain http. `TRUST_PROXY=1` tells the app to
  believe the proxy's `X-Forwarded-Proto` header, so links the app builds itself
  (like the API's example links) start with `https://`.
- **Cold starts.** A free service goes to sleep after 15 minutes without visitors.
  The next visit wakes it up, which takes about a minute; after that it's fast again.

## Daily data refresh

Once a day at **09:17 UTC** (1:17 AM Pacific, 4:17 AM Eastern), a GitHub Actions
workflow, `.github/workflows/daily-refresh.yml`, refreshes the live site's data:

1. It reads `/healthz` on the live site to see when its data was downloaded.
2. It calls Render's **deploy hook**, a secret address that starts a new deploy.
   The build step downloads fresh NASA data, as on any deploy.
3. It checks `/healthz` every 30 seconds until the download time changes, for
   up to 25 minutes.

The script is `pipeline/refresh_live_site.py`. The hook address is a GitHub
repository secret named `RENDER_DEPLOY_HOOK_URL` (Settings → Secrets and
variables → Actions); it is never stored in the repo.

If the secret is missing, Render refuses the hook, or the new date never shows up
(usually because NASA's archive was down and the build failed), the run fails and
GitHub emails the repo owner. The previous version of the site stays live meanwhile.
To refresh right away, open the **Actions** tab, pick **Daily NASA data refresh**
and click **Run workflow**.

GitHub turns off scheduled workflows in a public repo after 60 days without any
commits; it emails a warning first, and the **Enable workflow** button on the
Actions tab turns it back on.

Settings (environment variables, listed in `render.yaml`):

| Name | What it does |
|---|---|
| `SITE_URL` | The public address used in link previews, the sitemap and canonical links. |
| `TRUST_PROXY` | `1` on Render. Leave it unset on your own computer. |
| `GOOGLE_SITE_VERIFICATION` | The code from Google Search Console's "HTML tag" check (only the `content` value). Adds the `google-site-verification` meta tag to every page; no tag when unset. Set it on Render under **Environment**. |
| `PORT` | Set by Render itself; gunicorn listens on it. |

## How search engines find and read the site

Everything here lives in `website/seo.py` unless noted.

- **One address per page.** Every page names its official address in a
  `<link rel="canonical">` tag built from `SITE_URL`. Filtered and sorted
  Explore views (`?sort=...`, `?size=...`) point at `/explore`, because they are
  views of one list. The pages of the plain list (`/explore?page=2`...) each point
  at themselves, because each holds different planets.
- **Titles and summaries.** `planet_title()` leads with the planet's name and
  says what the page holds. `planet_summary()` writes the planet in two
  sentences from its NASA values (size band only when the radius was measured,
  star, distance, discovery year and method) and leaves out whatever is unknown.
  The summary is shown under the postcard.
- **Structured data.** Each page carries a small JSON-LD block (schema.org):
  the home page describes the site, every other page gives its breadcrumb
  trail, and a planet page also lists the planet's known values and links to
  its NASA entry. It repeats what the page already shows; nothing is added.
  Check a page with Google's Rich Results Test.
- **Every planet within three clicks.** `/planets` (`directory.py`,
  `templates/planets.html`) lists every planet by name, 500 to a page, sorted
  so that Kepler-9 b comes before Kepler-10 b. It is linked from the footer of
  every page. Each planet page also links to the other planets of its star
  (`db.get_system()`).
- **Star systems.** Every star with two or more planets has a page,
  `/system/<star>` (e.g. `/system/trappist-1`, the address people land on from
  searches like "TRAPPIST-1 planets"), built by `systems.py` and
  `templates/system.html`: a summary written from the data, every planet side
  by side in a table, and the star's facts in the same boxes as a planet page.
  NASA's table repeats the star's values in each planet's row, and different
  studies sometimes disagree; the page shows the value most rows give (on a
  tie, the closest planet's), keeps that row's source, and says what the
  range is. `/systems` lists them all, most planets first. A star with one
  planet redirects to that planet. A planet that shares its star has the
  system in its breadcrumb trail (Home / Star systems / star / planet).
- **System illustrations.** `art.py` draws each system page's pictures as
  inline SVG in the stamp "screenprint" style: a stamp of the star (color from
  its temperature), the orbits from slightly above (sizes from the semi-major
  axes, switching to a log scale when they span more than 20 times, which the
  caption says), the planets at true relative size beside Earth (and Jupiter
  when there are big planets), and the star beside the Sun. Unknown values
  are drawn as dashed "?" outlines, never guessed; every picture has an
  accessible label and says it is an illustration from NASA data.
- **The sitemap.** `/sitemap.xml` lists the main pages, the pages of the A to Z
  list, every star system and every planet. Only the main pages carry `<lastmod>`: NASA's table
  doesn't say when a single planet's values last changed, so the planet pages
  don't claim a date.
- **Fonts.** Inter and Space Grotesk are served from `static/fonts/` instead of
  Google Fonts, so a page needs no connection to another server before it can
  draw its text. `base.html` preloads the two files nearly every page uses.

## Ask about this planet

Every planet page ends with a question box. A visitor asks something like
"Could I stand on it?", and an AI writes a short answer.

- **Answers come only from NASA's data.** The server builds a "fact sheet" from
  the same facts the page shows (with their measured/estimated/unknown labels
  and sources) and sends only that, with rules: use only the sheet, never
  invent numbers, and say so when the sheet doesn't cover the question.
- **Providers.** [Cloudflare Workers AI](https://developers.cloudflare.com/workers-ai/)
  (Gemma 4 26B) answers first; [Groq](https://console.groq.com) (gpt-oss-120b)
  is the backup if Cloudflare fails. Both use the OpenAI-compatible chat format,
  so one class in `website/ai.py` talks to both. Switching provider is a
  settings change.
- **Fair use.** 400 questions a day for the whole site, 10 a day and 3 a minute
  per visitor, questions up to 300 characters, answers up to about 250 tokens.
- **Privacy.** No cookies and no sign-up. Visitors are counted by a hash of
  their IP address mixed with a random salt that changes every day, so the IP
  is never stored. Only counts are kept, never questions or answers.
- **No keys, no box.** Without any provider keys the box simply doesn't appear.

Settings (environment variables, set on Render under **Environment**, never in the repo):

| Name | What it does |
|---|---|
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | Cloudflare Workers AI account and token. |
| `GROQ_API_KEY` | Groq key, for the backup. |
| `AI_PROVIDER`, `AI_FALLBACK` | Which provider goes first and second: `cloudflare`, `groq`, `fake` or `off`. Defaults: `cloudflare`, `groq`. |
| `CLOUDFLARE_MODEL`, `GROQ_MODEL` | Optional: a different model name. |

To try the box on your own computer without any keys, use the fake provider,
which answers with a test message:

```powershell
$env:AI_PROVIDER = "fake"
flask --app website run --debug
```

## How a planet page labels its numbers

Every fact gets one of three labels:

- **Measured**: observed by astronomers and reported in a published study.
- **Estimated**: worked out from other values, either by NASA (its "Calculated
  Value" entries) or because the thing can't be measured directly, like a
  planet's temperature.
- **Unknown**: NASA has no value yet. The site says so instead of guessing.

Each fact links to its source: the published paper when NASA names one,
otherwise the planet's page on the NASA Exoplanet Archive.

## The API

Every planet is also available as JSON, for other programs to use. With the
site running, open http://127.0.0.1:5000/api for the full guide.

| Address | What you get |
|---|---|
| `GET /api/planets` | Planets 25 at a time. Filters: `max_distance_ly`, `min_radius_earth`, `max_radius_earth`, `discovery_method`, `discovered_since`. Also `sort`, `order`, `page`, `per_page` (up to 100). |
| `GET /api/planets/<slug>` | One planet: every value with its unit, Earth-terms translation, measured/estimated/unknown label and source. |
| `GET /api/random` | One random planet, same shape as above. |

Unknown values are `null` with the status `unknown`. Every response says when
the data was last refreshed from NASA. Errors come back as JSON with a status
code (400 for a bad parameter, 404 for an unknown planet).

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

## Data source and acknowledgment

Data comes from the [NASA Exoplanet Archive](https://exoplanetarchive.ipac.caltech.edu/).

This research has made use of the NASA Exoplanet Archive, which is operated by
the California Institute of Technology, under contract with the National
Aeronautics and Space Administration under the Exoplanet Exploration Program.

# Planet Postcards

Every confirmed planet beyond our sun, each one sent to you as a postcard, built on NASA's real measurements.

**Visit the site:** https://planet-postcards.onrender.com

Live since December 2026. 6,477 planets, refreshed from the NASA Exoplanet Archive every day. Nothing to install and no sign-up. It runs on a free server, so the first visit after a quiet spell can take about a minute to wake up.

![The Planet Postcards home page: "Real planets. Real data. Wish you were there.", a Surprise me stamp and today's postcard with its planet drawn as a stamp](screenshots/home.png)

## What you can do

**Open a planet's postcard.** Every planet has its own page, fronted by a postage stamp drawn from its data: colored by its temperature, sized by its radius, gray with a "?" where NASA has no value. Inside: how big it is, how heavy, how long its year lasts, how hot it gets, what its star is like, how far away it is and how it was found. Every number is NASA's exact value with its unit, next to what it means in Earth terms. Research terms like *semi-major axis* or *M sin i* are kept and explained right where they appear.

**Send it on.** Every planet's postcard is also a picture: its stamp, its name and its real numbers, drawn from the current NASA data. Under the postcard you can share it, copy the link or download the image, and the same picture shows up as the link preview when you paste a planet's link into a chat or a post.

**Know what's solid and what isn't.** Each number carries a label. **Measured** means astronomers observed it. **Estimated** means it was worked out from other values. **Unknown** means nobody knows yet, and the site says so instead of guessing. Every value links to the paper it came from.

![A planet page for TRAPPIST-1 e: its stamp, its quick facts and a two-sentence summary on the back of the postcard](screenshots/planet-page.png)

**See how we know.** Every number has a "How do we know this?" note that names the technique behind it. A transit measured the radius. The star's wobble gave a minimum mass. Transit timing weighed it. The notes are written by hand and picked from NASA's records of which techniques have detected each planet. When those records can't say which technique produced a value, the note says so and points to the source study instead of guessing. Each section opens with its lead fact beside a drawing made from the data: the planet next to Earth and Jupiter at true scale, its orbit on one line with the Sun's planets, and its star next to the Sun.

![TRAPPIST-1 e's radius beside a true-scale drawing of it next to Earth and Jupiter, then its mass and density, each with its "How do we know this?" note open](screenshots/how-we-know.png)

**Go there yourself.** Every planet page has a "You on that planet" section. Type your weight and age and see what you'd weigh there (from its surface gravity, worked out from NASA's mass and radius), how old you'd be in its years, and how long the trip takes at the speed of light, aboard the Parker Solar Probe, aboard Voyager 1 and by passenger jet. The sums run in your browser, so nothing you type is sent or saved. Where NASA has no mass, radius, year or distance, that part says unknown.

![You on TRAPPIST-1 e: 57.2 kg instead of 70, 1,796 years old instead of 30, and 40.5 years away at light speed](screenshots/you-on-that-planet.png)

**Ask about a planet.** Each planet page has a question box. The answer is written by an AI that is given only that planet's NASA facts, told to answer from them and to say when they don't cover the question. No sign-up, no cookies, and questions aren't stored. In browsers that support it (Chrome, Edge, Safari), you can also speak your question instead of typing it, and any browser that can talk can read the answer aloud. Both use the browser's built-in Web Speech API, so no audio reaches the site's server.

**Surprise me.** One click, one random world out of all 6,477.

**Explore.** Opens on the nearest planets first. Search every planet by name or star, filter by size, distance, discovery method and year, and sort by any of them.

**Look one up.** Every planet is also on one plain A to Z list, grouped by catalog (Kepler, TOI, HD...) so it's quick to scan, and each planet's page links to the other planets around its star. Well-known worlds answer to their friendly names too: search Dimidium to find 51 Pegasi b, or Kepler-90 to find the planets NASA lists under KOI-351.

**Star systems.** Every star with more than one known planet has its own page, like [TRAPPIST-1](https://planet-postcards.onrender.com/system/trappist-1): all its planets side by side in one table, closest orbit first, with the star's own facts below. Each one is illustrated from the data: a stamp of the star colored by its temperature, the orbits drawn to scale from above, and the planets side by side at true size next to Earth. When NASA's entries for different planets give the star different values from different studies, the page says so and shows the range. The [Star systems list](https://planet-postcards.onrender.com/systems) opens with a few standout systems, picked from the data on every refresh: the most crowded, the one with the most Earth-size planets, and the closest to us.

![The TRAPPIST-1 system page: a stamp of the red dwarf star and the seven orbits drawn to scale](screenshots/star-system.png)

**Record breakers.** The closest and the most distant, the hottest and the coldest, the biggest, the smallest and the heaviest, the shortest and the longest years, plus the first planets ever confirmed and the newest. Each record is a small postcard with the holder's stamp.

![Record breakers: the largest, smallest and most massive known exoplanets, each with its stamp](screenshots/records.png)

**Weird worlds.** A planet wider than the star it orbits. One that circles a dead star. One lighter than water. The headlines are written by hand, the numbers under them are NASA's, and anything worked out from them shows its formula.

**Just discovered.** The newest planets in the archive, grouped by the month their discovery paper came out. Each card has the planet's stamp, one sentence written from its numbers, its size, mass, year and distance with their labels, how it was found and the paper that announced it. Everything else from the last 12 months follows as a list.

![Just discovered: the newest planets, December 2026 first, each on a card with its stamp](screenshots/just-discovered.png)

**Charts.** Six questions, answered with every planet in the archive: how did we find thousands of worlds, what sizes of planets are out there, how far away are they, where do the hot Jupiters live, why are there so few scorched Neptunes, and how many planets share a star?

**Today's postcard.** The home page features a different planet every day.

**Follow new planets.** Add [/feed.xml](https://planet-postcards.onrender.com/feed.xml) to any feed reader and the newest planets arrive as they're added to the archive.

![Weird worlds: "Stranger than fiction, and measured"](screenshots/weird-worlds.png)

## Public API

Every planet is also available as JSON: free, read-only, no key, and callable from any website. The data, labels and sources are the same ones the pages show, built by the same code. Full docs: https://planet-postcards.onrender.com/api

| Try it | What you get |
|---|---|
| [`/api/random`](https://planet-postcards.onrender.com/api/random) | One planet drawn at random |
| [`/api/planets/kepler-22-b`](https://planet-postcards.onrender.com/api/planets/kepler-22-b) | Every value for one planet, with its unit, label and source |
| [`/api/planets?sort=distance&per_page=1`](https://planet-postcards.onrender.com/api/planets?sort=distance&per_page=1) | The closest known exoplanet |
| [`/api/planets?max_distance_ly=50&max_radius_earth=1.5&sort=distance`](https://planet-postcards.onrender.com/api/planets?max_distance_ly=50&max_radius_earth=1.5&sort=distance) | Small planets within 50 light-years, nearest first |
| [`/api/planets?sort=discovery_date&order=desc&per_page=10`](https://planet-postcards.onrender.com/api/planets?sort=discovery_date&order=desc&per_page=10) | The 10 newest planets |

Lists are paginated, can be filtered by size, distance, discovery method and year, and use ETags for caching.

## Built with

Python, Flask, SQLite, Jinja, hand-written HTML and CSS, SVG, JavaScript, the Web Speech API, Chart.js, Cloudflare Workers AI, resvg (for the link-preview pictures), GoatCounter (for cookie-free visitor stats), unittest, GitHub Actions, Render and gunicorn.

## How it works

1. **Data pipeline.** A Python script asks NASA's Exoplanet Archive for every confirmed planet through its TAP service, cleans each row, and rebuilds a SQLite database in one atomic swap. If a download looks wrong, the old data stays.
2. **Website and API.** One Flask app turns the raw numbers into pages and JSON. A single set of fact functions decides every label, unit, Earth-terms translation and "How do we know this?" note, so the pages and the API can never disagree.
3. **Hosting.** Render rebuilds the database from fresh NASA data on every deploy, and a health check keeps a broken build from going live.
4. **Daily refresh.** A scheduled GitHub Actions workflow redeploys the site every day, then watches it until the new download date shows up. If it doesn't, the old version stays live and an alert email goes out.

5. **Link previews.** Each planet's postcard picture, and the site's own, is drawn as SVG in Python and turned into a PNG with resvg, then cached until the next data refresh.
6. **Visitor stats.** Page views are counted on the server with no cookies and no script in the browser. Each visitor becomes a one-way hash that changes daily, and only the counts go to GoatCounter.

Automated tests check the pipeline, pages, API, refresh and deployment, offline, against a small sample database.

## Run it locally

Needs Python 3.14.

```
python -m venv .venv
.venv\Scripts\activate          # on macOS or Linux: source .venv/bin/activate
pip install -r requirements.txt
python pipeline/update_data.py   # downloads NASA's data into data/planets.db
flask --app website run
```

Then open http://127.0.0.1:5000. Run the tests with `python -m unittest`. The project layout, deployment and settings are in [docs/DEVELOPING.md](docs/DEVELOPING.md).

## Credits

**Designed and built by [Borna Panahi](https://github.com/bornapanahi).**

Data from the [NASA Exoplanet Archive](https://exoplanetarchive.ipac.caltech.edu/). This research has made use of the NASA Exoplanet Archive, which is operated by the California Institute of Technology, under contract with the National Aeronautics and Space Administration under the Exoplanet Exploration Program.

Planet Postcards is an unofficial project. It is not run or endorsed by NASA. Planet pictures are illustrations generated from the data, not photos.

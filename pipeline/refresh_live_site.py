"""
Refresh the live site's planet data, then check that it really worked.

GitHub Actions runs this once a day (see .github/workflows/daily-refresh.yml).
It does three things:

1. Asks the live site's /healthz when its data was last downloaded from NASA.
2. Calls Render's deploy hook: a secret web address that tells Render
   "build and deploy the site again". Every build runs
   pipeline/update_data.py, so a new deploy means fresh NASA data.
3. Checks /healthz every 30 seconds until the download time changes,
   which proves the new data is live. If that doesn't happen within
   25 minutes, it gives up with an error.

Any failure ends the script with exit code 1. GitHub then marks the run
as failed and emails the repo owner. If NASA is down, Render's build fails
and the old version of the site stays live, so visitors never see a broken
page; step 3 is what notices that and turns it into an email.

The deploy hook address is a secret (anyone who has it can redeploy the
site), so it is read from the RENDER_DEPLOY_HOOK_URL environment variable
and never printed.

Standard library only. Run it by hand with:

    RENDER_DEPLOY_HOOK_URL=... python pipeline/refresh_live_site.py
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request

SITE_URL = os.environ.get("SITE_URL", "https://planet-postcards.onrender.com").rstrip("/")
HOOK_ENV = "RENDER_DEPLOY_HOOK_URL"

# A free Render site sleeps after 15 minutes without visitors and takes
# about a minute to wake up, so each request may wait up to 90 seconds.
REQUEST_TIMEOUT = 90
# How long a deploy may take before we call it failed. A normal one (install
# packages, download NASA data, start the app) takes about 3 to 8 minutes;
# the NASA download alone can retry for a couple of minutes.
WAIT_LIMIT = 25 * 60
POLL_EVERY = 30


class RefreshError(Exception):
    """Something went wrong; the message says what, without the secret."""


def get_health(site_url=SITE_URL):
    """The live site's /healthz answer as a dict, or None if it didn't answer."""
    try:
        with urllib.request.urlopen(site_url + "/healthz", timeout=REQUEST_TIMEOUT) as response:
            return json.load(response)
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None


def trigger_deploy(hook_url):
    """Call the deploy hook. Returns the HTTP status (200 or 202 mean it worked)."""
    request = urllib.request.Request(hook_url, method="POST", data=b"")
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            status = response.status
    except urllib.error.HTTPError as error:
        status = error.code
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        # str(error) can include the address, so only say what kind of error it was.
        raise RefreshError(f"Couldn't reach Render's deploy hook ({type(error).__name__}).") from None

    # 200: a deploy started. 202: one is already running and ours is queued after it.
    if status in (200, 202):
        return status
    hints = {401: "the address is incomplete", 404: "the hook was regenerated or the address is wrong",
             409: "the service is suspended"}
    hint = hints.get(status, "unexpected answer")
    raise RefreshError(f"Render refused the deploy hook: HTTP {status} ({hint}). "
                       f"Copy the hook from Render again into the {HOOK_ENV} secret.")


def wait_for_new_data(before, site_url=SITE_URL, wait_limit=WAIT_LIMIT, poll_every=POLL_EVERY,
                      sleep=time.sleep, clock=time.monotonic):
    """Check /healthz until data_downloaded_at differs from `before`.
    Returns the new health answer; raises RefreshError on timeout."""
    started = clock()
    while clock() - started < wait_limit:
        sleep(poll_every)
        health = get_health(site_url)
        now = health.get("data_downloaded_at") if health else None
        minutes = (clock() - started) / 60
        if now and now != before:
            return health
        print(f"  {minutes:4.1f} min: still showing {now or 'no answer'}", flush=True)
    raise RefreshError(
        f"The live site still shows data from {before} after {wait_limit // 60} minutes. "
        "The Render build probably failed (often because NASA's archive was down); "
        "the previous version is still live. Check the deploy's logs in the Render dashboard.")


def main():
    hook_url = os.environ.get(HOOK_ENV, "").strip()
    if not hook_url:
        print(f"::error::The {HOOK_ENV} secret is missing. Add it under the repo's "
              "Settings > Secrets and variables > Actions.")
        return 1

    try:
        health = get_health()
        before = health.get("data_downloaded_at") if health else None
        print(f"Live site's data is from: {before or 'unknown (site did not answer)'}")

        status = trigger_deploy(hook_url)
        print(f"Asked Render to redeploy (HTTP {status}). Waiting for the new data...")

        after = wait_for_new_data(before)
    except RefreshError as error:
        # "::error::" makes GitHub show the message in red on the run's page.
        print(f"::error::{error}")
        return 1

    print(f"Done. Live data is now from {after['data_downloaded_at']} "
          f"({after.get('planets')} planets).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

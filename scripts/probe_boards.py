"""Probe candidate ATS board tokens against the live APIs.

Only tokens that return HTTP 200 and at least one job are printed, so the
registry never gets tokens we have not confirmed exist. Run:

    apps/api/.venv/Scripts/python scripts/probe_boards.py
"""

from __future__ import annotations

import asyncio
import json

import httpx

GH = """
airtable benchling block carta checkr chime cloudflare coalition coinbase criteo
dbtlabs deel discord doordash fivetran fountain gopuff grammarly gumroad hinge
hubspot jumpcloud kajabi klaviyo loom lucid marqeta medium miro moloco mongodb
nerdwallet netlify notion nuro opendoor patreon peloton pendo plex postman
qualtrics quizlet reddit remitly replicated roblox rocketlab segment sentry
sonos soundcloud strava tailscale toast tripadvisor tumblr twitch upwork wayfair
wolt yelp zendesk zillow highradius hackerrank druva groww inmobi slice
thoughtworks chargebee freshworks cleartax hasura browserstack makemytrip deepl
sentrydata systems verified trueaccord dlocal khatabook
""".split()

LEVER = """
farfetch neon binance meesho cred zeta mindtickle paytm navi jupiter smallcase
unacademy vedantu interviewbit scaler newton sharechat dailyhunt dream11 mpl
porter blackbuck zepto blinkit purplle curefit healthifyme practo toppr
simplilearn upgrad lenskart plaid ripple kraken bitpanda deliveroo mistral
attentive palantir plaid2 coinbase2 robinhood2
""".split()

ASHBY = """
linear ramp decagon harvey elevenlabs supabase replit modal warp notion sierra
langchain openai vercel atlan anthropic clerk resend railway turso anysphere
perplexity together groq hightouch census airbyte retool vanta rippling deepgram
assemblyai runway jasper browserbase astral cohere huggingface
""".split()


async def gh(client: httpx.AsyncClient, token: str):
    try:
        r = await client.get(
            f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs", timeout=8
        )
        if r.status_code != 200:
            return None
        jobs = r.json().get("jobs", [])
        india = sum(
            1
            for j in jobs
            if any(
                k in ((j.get("location") or {}).get("name") or "").lower()
                for k in ("india", "bengaluru", "bangalore", "mumbai", "pune",
                          "delhi", "hyderabad", "gurugram", "noida", "chennai")
            )
        )
        return (token, len(jobs), india) if jobs else None
    except Exception:
        return None


async def lever(client: httpx.AsyncClient, token: str):
    try:
        r = await client.get(
            f"https://api.lever.co/v0/postings/{token}", params={"mode": "json"}, timeout=8
        )
        if r.status_code != 200:
            return None
        jobs = r.json()
        if not isinstance(jobs, list) or not jobs:
            return None
        india = 0
        for j in jobs:
            cats = j.get("categories") or {}
            locs = " ".join(
                [str(cats.get("location") or "")]
                + [str(x) for x in (cats.get("allLocations") or [])]
            ).lower()
            if any(k in locs for k in ("india", "bengaluru", "bangalore", "mumbai",
                                       "pune", "delhi", "hyderabad", "gurugram")):
                india += 1
        return token, len(jobs), india
    except Exception:
        return None


async def ashby(client: httpx.AsyncClient, token: str):
    try:
        r = await client.get(
            f"https://api.ashbyhq.com/posting-api/job-board/{token}", timeout=8
        )
        if r.status_code != 200:
            return None
        jobs = [j for j in r.json().get("jobs", []) if j.get("isListed") is not False]
        if not jobs:
            return None
        india = 0
        for j in jobs:
            locs = " ".join(
                [str(j.get("location") or "")]
                + [str(x) for x in (j.get("secondaryLocations") or [])]
            ).lower()
            if any(k in locs for k in ("india", "bengaluru", "bangalore", "mumbai",
                                       "pune", "delhi", "hyderabad", "gurugram")):
                india += 1
        return token, len(jobs), india
    except Exception:
        return None


async def main():
    sem = asyncio.Semaphore(12)
    async with httpx.AsyncClient(
        trust_env=False,
        headers={"User-Agent": "AutoApplyBot/1.0 (+coverage probe)"},
    ) as client:

        async def run(fn, token):
            async with sem:
                return await fn(client, token)

        results = {}
        for name, tokens, fn in (
            ("greenhouse", GH, gh),
            ("lever", LEVER, lever),
            ("ashby", ASHBY, ashby),
        ):
            out = await asyncio.gather(*(run(fn, t) for t in tokens))
            results[name] = sorted(
                (r for r in out if r), key=lambda x: (-x[2], -x[1])
            )
            valid = results[name]
            print(f"\n{name}: {len(valid)}/{len(tokens)} valid")
            for token, jobs, india in valid:
                print(f"  {token:24s} jobs={jobs:5d} india={india}")

    with open("scripts/board_probe.json", "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2)


if __name__ == "__main__":
    asyncio.run(main())

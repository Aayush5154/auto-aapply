"""Seed registry of company job boards.

There is no global search endpoint on Greenhouse, Lever or Ashby - each board is
fetched per company. This registry is therefore explicitly a *coverage list*, and
the UI reports it as such. Tokens here were validated against the live APIs; a
failing token is recorded in `source_companies.last_error` rather than breaking
ingestion.
"""

from __future__ import annotations

# (board_token, company_name, domain)
GREENHOUSE: list[tuple[str, str, str | None]] = [
    ("figma", "Figma", "figma.com"),
    ("gitlab", "GitLab", "gitlab.com"),
    ("brex", "Brex", "brex.com"),
    ("dropbox", "Dropbox", "dropbox.com"),
    ("twilio", "Twilio", "twilio.com"),
    ("instacart", "Instacart", "instacart.com"),
    ("pinterest", "Pinterest", "pinterest.com"),
    ("lyft", "Lyft", "lyft.com"),
    ("flexport", "Flexport", "flexport.com"),
    ("affirm", "Affirm", "affirm.com"),
    ("scaleai", "Scale AI", "scale.com"),
    ("samsara", "Samsara", "samsara.com"),
    ("asana", "Asana", "asana.com"),
    ("squarespace", "Squarespace", "squarespace.com"),
    ("cloudflare", "Cloudflare", "cloudflare.com"),
    ("datadog", "Datadog", "datadoghq.com"),
    ("duolingo", "Duolingo", "duolingo.com"),
    ("faire", "Faire", "faire.com"),
    ("gusto", "Gusto", "gusto.com"),
    ("intercom", "Intercom", "intercom.com"),
    ("lattice", "Lattice", "lattice.com"),
    ("mercury", "Mercury", "mercury.com"),
    ("mixpanel", "Mixpanel", "mixpanel.com"),
    ("okta", "Okta", "okta.com"),
    ("pagerduty", "PagerDuty", "pagerduty.com"),
    ("sofi", "SoFi", "sofi.com"),
    ("spacex", "SpaceX", "spacex.com"),
    ("udemy", "Udemy", "udemy.com"),
    ("upstart", "Upstart", "upstart.com"),
    ("warp", "Warp", "warp.dev"),
    ("robinhood", "Robinhood", "robinhood.com"),
    ("airbnb", "Airbnb", "airbnb.com"),
    ("ramp", "Ramp", "ramp.com"),
    # India-hiring employers (token + India listing counts validated against the
    # live boards API). The registry is still a coverage list, not a global index.
    ("databricks", "Databricks", "databricks.com"),
    ("stripe", "Stripe", "stripe.com"),
    ("highradius", "HighRadius", "highradius.com"),
    ("hackerrank", "HackerRank", "hackerrank.com"),
    ("druva", "Druva", "druva.com"),
    ("groww", "Groww", "groww.in"),
    ("inmobi", "InMobi", "inmobi.com"),
    ("glance", "Glance", "glance.com"),
    ("slice", "Slice", "sliceit.com"),
    ("mongodb", "MongoDB", "mongodb.com"),
    ("fivetran", "Fivetran", "fivetran.com"),
    ("toast", "Toast", "toasttab.com"),
    ("roblox", "Roblox", "roblox.com"),
    ("coinbase", "Coinbase", "coinbase.com"),
    ("block", "Block", "block.xyz"),
    ("moloco", "Moloco", "moloco.com"),
    ("rocketlab", "Rocket Lab", "rocketlabusa.com"),
    ("wolt", "Wolt", "wolt.com"),
    ("qualtrics", "Qualtrics", "qualtrics.com"),
    ("reddit", "Reddit", "redditinc.com"),
    ("klaviyo", "Klaviyo", "klaviyo.com"),
    ("nuro", "Nuro", "nuro.ai"),
    ("tailscale", "Tailscale", "tailscale.com"),
    ("carta", "Carta", "carta.com"),
    ("chime", "Chime", "chime.com"),
    ("twitch", "Twitch", "twitch.tv"),
    ("peloton", "Peloton", "onepeloton.com"),
    ("coalition", "Coalition", "coalitioninc.com"),
    ("checkr", "Checkr", "checkr.com"),
    ("discord", "Discord", "discord.com"),
    ("pendo", "Pendo", "pendo.io"),
    ("tripadvisor", "Tripadvisor", "tripadvisor.com"),
    ("airtable", "Airtable", "airtable.com"),
    ("netlify", "Netlify", "netlify.com"),
    ("upwork", "Upwork", "upwork.com"),
]

LEVER: list[tuple[str, str, str | None]] = [
    ("farfetch", "Farfetch", "farfetch.com"),
    ("neon", "Neon", "neon.tech"),
    ("binance", "Binance", "binance.com"),
    ("meesho", "Meesho", "meesho.com"),
    ("cred", "CRED", "cred.club"),
    ("zeta", "Zeta", "zetaglobal.com"),
    ("mindtickle", "Mindtickle", "mindtickle.com"),
    ("paytm", "Paytm", "paytm.com"),
    ("palantir", "Palantir", "palantir.com"),
    ("porter", "Porter", "porter.in"),
    ("newton", "Newton", "newton.co"),
]

ASHBY: list[tuple[str, str, str | None]] = [
    ("linear", "Linear", "linear.app"),
    ("ramp", "Ramp", "ramp.com"),
    ("decagon", "Decagon", "decagon.ai"),
    ("harvey", "Harvey", "harvey.ai"),
    ("elevenlabs", "ElevenLabs", "elevenlabs.io"),
    ("supabase", "Supabase", "supabase.com"),
    ("replit", "Replit", "replit.com"),
    ("modal", "Modal", "modal.com"),
    ("warp", "Warp", "warp.dev"),
    ("notion", "Notion", "notion.so"),
    ("sierra", "Sierra", "sierra.ai"),
    ("langchain", "LangChain", "langchain.com"),
    ("openai", "OpenAI", "openai.com"),
    ("vercel", "Vercel", "vercel.com"),
    ("atlan", "Atlan", "atlan.com"),
    ("cohere", "Cohere", "cohere.com"),
    ("clickhouse", "ClickHouse", "clickhouse.com"),
    ("perplexity", "Perplexity", "perplexity.ai"),
    ("deepgram", "Deepgram", "deepgram.com"),
    ("vanta", "Vanta", "vanta.com"),
    ("airbyte", "Airbyte", "airbyte.com"),
    ("resend", "Resend", "resend.com"),
    ("railway", "Railway", "railway.app"),
    ("runway", "Runway", "runwayml.com"),
    ("clerk", "Clerk", "clerk.com"),
    ("zip", "Zip", "zip.co"),
]

AGGREGATORS: list[tuple[str, str]] = [
    ("remotive", "all"),
    ("arbeitnow", "all"),
    ("himalayas", "all"),
    ("remoteok", "all"),
    ("jobicy", "all"),
    ("workingnomads", "all"),
    ("weworkremotely", "all"),
    ("adzuna", "all"),
    ("jooble", "all"),
    ("jsearch", "all"),
]


def seed_entries() -> list[dict]:
    entries: list[dict] = []
    for token, name, domain in GREENHOUSE:
        entries.append({"source_key": "greenhouse", "board_token": token,
                        "company_name": name, "company_domain": domain, "priority": 10})
    for token, name, domain in LEVER:
        entries.append({"source_key": "lever", "board_token": token,
                        "company_name": name, "company_domain": domain, "priority": 20})
    for token, name, domain in ASHBY:
        entries.append({"source_key": "ashby", "board_token": token,
                        "company_name": name, "company_domain": domain, "priority": 10})
    for source_key, token in AGGREGATORS:
        entries.append({"source_key": source_key, "board_token": token,
                        "company_name": "All listings", "company_domain": None, "priority": 50})
    return entries

# Deploying to Render (free, no credit card)

Everything in the repo is ready: `Dockerfile`, `render.yaml`, `/health` endpoint.
Only the account work is left, and it has to be done by a human in a browser.

## What the deploy needs

| Thing | Value |
|---|---|
| Host | Render, free web service, Docker runtime |
| Repo | the contents of this zip, at the root of a Git repo |
| `BOT_TOKEN` | the token from BotFather (@Hamodlbot) |
| `ALLOWED_USER_IDS` | Hamo's numeric Telegram id, or leave empty and use pairing |
| `PAIRING_MODE` | `1` if you leave `ALLOWED_USER_IDS` empty |
| `PORT` | set by Render automatically (the bot reads it) |
| `DATA_DIR` | `/data` (already in render.yaml) |

## Steps

1. **Repo.** Create a private repo (GitHub) and upload the contents of this
   folder to the root, so `Dockerfile` and `render.yaml` sit at the top level.
2. **Render.** Sign in with GitHub (no card needed for the free plan).
3. **Blueprint.** New → Blueprint → pick the repo. Render reads `render.yaml`
   and creates one free Docker web service. If it asks, confirm the free plan.
   (Manual alternative: New → Web Service → Docker → Free instance,
   health check path `/health`.)
4. **Secrets.** In the service's Environment tab set `BOT_TOKEN`. Then either
   set `ALLOWED_USER_IDS` to Hamo's Telegram id, or set `PAIRING_MODE=1`.
5. **Deploy.** First build takes 5-10 minutes (ffmpeg, yt-dlp, deno).
6. **Check.** The logs should show `running as @Hamodlbot` and
   `health endpoint listening on 0.0.0.0:...`. Opening the service URL should
   return `ok`.
7. **Keep it awake.** Free services sleep after 15 idle minutes. Make a free
   account at cron-job.org and hit `https://<service>.onrender.com/health`
   every 5 minutes. 750 free instance hours a month covers a full month
   (744 h); if the hours run out, Render pauses the service until the next
   month.
8. **Pairing (only if you used `PAIRING_MODE=1`).** With no allowlist set, the
   bot prints `waiting for the pairing code (XXXXXX)` in the logs and answers
   nobody. Send that code to the bot from Hamo's Telegram account; it replies
   "البوت بقى بتاعك" and is bound to that id for good. Then `/id` gives the
   number to put in `ALLOWED_USER_IDS` so a rebuild can never unpair him.

## What survives a restart, and what does not

- **Survives:** everything in the environment variables, so `BOT_TOKEN` and
  `ALLOWED_USER_IDS`. With `ALLOWED_USER_IDS` set, a wiped disk does not
  unpair him.
- **Does not survive:** the SQLite file in `/data` (usage counters, download
  log, and the paired-owner row if you relied on pairing). Render's free
  services have no persistent disk, and no free host with a persistent disk
  and no card was found. If the counters start to matter (when he charges
  money), add a free Postgres (Neon or Supabase, no card) and point
  `store.py` at it - that is the only file that has to change.
- **Fallback:** if the service is ever rebuilt from scratch with no allowlist,
  the logs print a fresh pairing code and Hamo re-pairs in one message.

## YouTube from a host: the honest state

YouTube refuses datacenter IPs at the page level, so on Render (or any cloud
host) YouTube downloads fail with "Sign in to confirm you're not a bot".
Measured on 2026-12-15 from a datacenter IP with yt-dlp 2026.10.21:

- every player client (`web`, `web_safari`, `web_embedded`, `tv`, `tv_simply`,
  `tv_embedded`, `mweb`, `android`, `android_vr`, `android_music`,
  `android_testsuite`, `ios`): refused
- with a Node JS runtime (solves the JS challenge), with curl_cffi browser
  impersonation (Chrome-146/macOS), and with `--remote-components ejs:github`:
  refused
- with the bgutil PO token provider 2.0.2 running (HTTP and script modes),
  including `player_skip=webpage,configs`: refused, and the provider was never
  even asked for a token because the block happens before the player request
- the watch page fetched with curl from the same IP already contains the
  "Sign in to confirm you're not a bot" interstitial, while oembed metadata
  still works: the block is on the IP, not on a parameter

So no yt-dlp option fixes YouTube on a free host today. The realistic options:

1. **Residential proxy** (works, costs money). Set `PROXY_URL` in the service
   environment and the bot routes yt-dlp through it; nothing else changes.
   Residential traffic is sold per GB: IPRoyal quotes 7 USD/GB for 1 GB and
   5.95 USD/GB at 2 GB. A 20 MB video costs about 12-14 US cents of proxy
   traffic, so 100 downloads a month is roughly 10-15 USD/month.
2. **His own cookies** from a logged-in browser: works, but it is his Google
   account travelling through a bot, and it can put the account he publishes
   from at risk. Not built into this version.
3. **A phone on mobile data** running the bot (Termux): free, residential-ish
   IP, but Android kills background apps and his phone is his only phone.

TikTok, X, Facebook and Instagram do work from a datacenter IP (TikTok needs
the curl_cffi impersonation that `requirements.txt` already installs).

## Costs if it grows

- Render free: 0 USD, one sleeping service, wiped disk.
- Render Starter: 7 USD/month, never sleeps.
- A small VPS (Hetzner/DigitalOcean, 1-2 GB RAM): about 5 USD/month, and
  `docker-compose.yml` works there as is, with a persistent `./data` folder.

# Running Chennai Mobility Pulse on a server

Nothing here is needed on a laptop: `start.bat` still opens the dashboard at `127.0.0.1:8000`.

## What you need
- One small Linux server with Docker, about 1 GB of memory and 5 GB of disk. No GPU.
- A domain name and a reverse proxy with HTTPS (Caddy or nginx). The review and sync keys travel with each request, so plain HTTP is not safe.

## Settings
Put these in a file such as `/srv/pulse/pulse.env`, readable only by you. Never commit it.

| Name | Needed | Meaning |
|---|---|---|
| `REVIEW_KEY` | yes | Secret word for reviewing, pinning, message drafts, upcoming notices and new commitments |
| `SYNC_KEY` | yes | Secret word for "Sync now" |
| `ALLOWED_ORIGINS` | yes | The address people open, for example `https://pulse.example.org` |
| `GROQ_API_KEY` and the others in `.env.example` | no | Same as on a laptop. Without them that source or model is skipped |
| `PULSE_HOST`, `PULSE_PORT`, `PULSE_DB` | no | Already set in the image: `0.0.0.0`, `8000`, `/data/pulse.db` |
| `FORWARDED_ALLOW_IPS` | behind a proxy | The proxy's address as the container sees it, so the limit of 5 reports in 10 minutes counts each visitor and not the proxy |

Make the two keys with `openssl rand -hex 24`. If the host is not local and either key is missing, the server refuses to start.

## Start
```
docker build -t chennai-mobility-pulse pulse
docker run -d --name pulse --restart unless-stopped \
  --env-file /srv/pulse/pulse.env -v pulse_data:/data -p 127.0.0.1:8000:8000 chennai-mobility-pulse
```
Port 8000 is open only to the server itself. Caddy then needs two lines:
```
pulse.example.org {
    reverse_proxy 127.0.0.1:8000
}
```
With nginx, also set `proxy_buffering off;` and `proxy_set_header Host $host;`, or live updates arrive late and changes are refused.

## One process only
The daily fetch, the analysis worker and SQLite live inside the server process. Do not use `--workers`, a second container or autoscaling: a second
process on the same database refuses to start.

## Health and backups
- `GET /healthz` answers 200 while the database and the analysis worker run, else 503. Docker checks it every minute.
  It also answers 503, with `stuck`, when posts are ready but none was read for 30 minutes: restart the server then. A wait for the free AI limit does not count.
- Once a day the database is copied to `/data/backups/daily_YYYY-MM-DD.db`. The newest 7 are kept; copies with other names are never deleted.
  They are on the same disk, so also copy that folder elsewhere.
- To restore: stop the container, delete `/data/pulse.db-wal` and `/data/pulse.db-shm`, replace `/data/pulse.db` with a backup, start again.

## Bringing your laptop's data
Stop the server on both sides, take the newest file from `backups/` and put it in the volume as `/data/pulse.db`, owned by user 10001. If that database
still holds TomTom records, run `python purge_tomtom.py --delete` first: TomTom's terms do not allow keeping or publishing them.

## Who can do what
Reading is open to everyone who can reach the address. `/report` and "Report a problem" are open too, with a limit of 5 in 10 minutes for each sender;
such reports stay "Unverified" until another source says the same. Everything else that changes data needs a key.

# Deploying CiteFlow

One container holds the API, the MCP tools (in process) and the built web UI (`TRD.md` section 13). SQLite lives on a volume at `/data`. The service runs as a non-root user (uid 10001); the container starts as root only to give `/data` to that user, because a host volume mounts root-owned (D-060) and has a health check on `GET /api/status`. All data in the demo is synthetic.

Commands are for Windows PowerShell, run from the repository root. Docker Desktop is needed for the local container; `flyctl` only for the online deploy.

## 1. Local container (Phase 9a, no cost)

Build the image:

```powershell
docker build -t citeflow:dev .
```

Make a git-ignored env file with a new session secret. The default local provider is Ollama on the host machine:

```powershell
New-Item -ItemType Directory -Force data\container | Out-Null
$secret = .venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
Set-Content -Encoding ascii data\container\local.env "CITEFLOW_SESSION_SECRET=$secret`nCITEFLOW_PROVIDER=ollama`nCITEFLOW_OLLAMA_URL=http://host.docker.internal:11434"
```

Run it with a named volume. Host port 8401 keeps it apart from a local dev API on 8400:

```powershell
docker run -d --name citeflow -p 127.0.0.1:8401:8400 --env-file data\container\local.env -v citeflow-data:/data citeflow:dev
```

```powershell
docker exec -u citeflow citeflow python -m citeflow.db load-demo
```

Open `http://localhost:8401`. The session cookie is `Secure` (`CITEFLOW_DEPLOYED=true` in the image); browsers accept it on `localhost` without HTTPS.

## 2. Invite a tester

There is no sign-up page. An admin adds each tester with a password of at least 12 characters, then gives the username and password to the tester by a private channel. The command asks for the password twice and stores only an argon2id hash:

```powershell
docker exec -it -u citeflow citeflow python -m citeflow.db add-user tester1
```

Use `--role admin` for an admin. The invite note says that the demo holds synthetic data only and that no real business data may be entered (RAID R-09).

## 3. Demo reset

An admin resets the demo from the UI, or with `POST /api/demo/reset`. It deletes all business and work data and loads the demo set again. Users stay, and the hosted spend so far stays counted against the limits.

## 4. Back-up and restore

Back up while the service runs (SQLite online backup, a consistent copy):

```powershell
docker exec -u citeflow citeflow python -m citeflow.db backup /data/backup.db
```

```powershell
docker cp citeflow:/data/backup.db data\container\backup.db
```

Restore: stop the container, copy the back-up over the database, delete the old WAL files, start again:

```powershell
docker stop citeflow
```

```powershell
docker run --rm -v citeflow-data:/data -v "${PWD}\data\container:/backup" --user 10001 citeflow:dev sh -c "cp /backup/backup.db /data/citeflow.db && rm -f /data/citeflow.db-wal /data/citeflow.db-shm"
```

```powershell
docker start citeflow
```

## 5. Spending limit

Hosted spend is checked before every hosted model call (D-047). `CITEFLOW_SPEND_LIMIT_DAILY_USD` and `CITEFLOW_SPEND_LIMIT_TOTAL_USD` set the limits; a run that would pass one stops with the reason `spend_limit` and makes no call. The limits count the spend recorded in the service's own database only.

## 6. Online deploy on Fly.io (Phase 9b)

Starts only after an explicit go-ahead: it creates a paid account. Check the prices again first (D-061, RAID R-11). The settings are in `fly.toml`: one `shared-cpu-1x` machine with 512 MB, always on, a 1 GB volume with daily snapshots kept 5 days, HTTPS forced, the health check, and spending limits of $0.50 a day and $2.00 in total.

1. Install `flyctl` and log in (the account and its payment card are set up by the account holder):

   ```powershell
   iwr https://fly.io/install.ps1 -useb | iex
   ```

   ```powershell
   fly auth login
   ```

2. Create the app and the volume without deploying. If the name `citeflow-demo` is taken, change `app` in `fly.toml`:

   ```powershell
   fly launch --no-deploy --copy-config
   ```

   ```powershell
   fly volumes create citeflow_data --size 1 --region sjc
   ```

3. Put the secrets in Fly's secret store. Run these in a terminal only; never paste a key into a chat, a file in the repository or `fly.toml`:

   ```powershell
   fly secrets set --stage CITEFLOW_SESSION_SECRET=$(.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))")
   ```

   ```powershell
   fly secrets set --stage ANTHROPIC_API_KEY=<the key>
   ```

4. Deploy, then load the demo and add the first admin:

   ```powershell
   fly deploy
   ```

   ```powershell
   fly ssh console --user citeflow -C "python -m citeflow.db load-demo"
   ```

   ```powershell
   fly ssh console --pty --user citeflow -C "python -m citeflow.db add-user admin1 --role admin"
   ```

5. Before each later deploy, take a back-up and copy it out:

   ```powershell
   fly ssh console --user citeflow -C "python -m citeflow.db backup /data/pre-deploy.db"
   ```

   ```powershell
   fly ssh sftp get /data/pre-deploy.db data\container\pre-deploy.db
   ```

   Fly also keeps daily volume snapshots (`fly volumes snapshots list`). To restore one, create a new volume from it with `fly volumes create citeflow_data --snapshot-id <id>` and destroy the old volume.

6. Repeat the Phase 9a acceptance online at `https://<app>.fly.dev`.

## 7. Stop the service so billing ends

At the end of the live-use window, take a back-up (step 6.5), then stop the machine:

```powershell
fly scale count 0
```

A stopped app still pays for its volume ($0.15 per GB a month) and snapshots. To end all charges, destroy the app, which deletes the volume and its data:

```powershell
fly apps destroy citeflow-demo
```

To start a stopped (not destroyed) app again:

```powershell
fly scale count 1
```

After `fly apps destroy`, check that the Fly.io billing page shows no running resources. To deploy again later, start from step 6.2 and restore the back-up.

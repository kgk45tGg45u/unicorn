# Unicorn on your box: step by step

For the owner. Every step says what to paste, what you should see, and how to undo it. If a step does not show what it says under **You should see**, stop and send me the screen. Nothing here changes the server, its settings or its database server: everything happens in the site's own folder and in the site's own databases.

**Changed since you started (2026-12-16), in case you missed it:**
- Step 4: `CONVERT_TZ` giving `NULL` is fine, and the old step 4b (loading time zone tables) is gone. Nothing is loaded into your database server.
- **Step 9b is new**, right after step 9: the fix for "Error 404" on the home page.
- "Getting to the right user", point 4: the two lines of each site are now written out separately, one block for staging and one for production, so that they cannot be mixed up. The values themselves did not change. (A different staging line was suggested in a chat message; it was wrong. Yours is the one below, checked on your box.)
- **Step 12b is new**, right after step 12: staging sends its email from the main domain, because the sub-server has no email of its own (Gmail refused the mail otherwise).
- **Step 15 is new (2026-12-20), staging only:** your account becomes the staging operator, new members' verification is off, and the test world of fake people can be run with a button.

Words to replace before you paste anything (write them in a note first):

| Word in the steps | Your value |
|---|---|
| `YOURDOMAIN` | the domain for Unicorn, for example `example.org` |
| `BOXHOST` | the name you use to log in to the box |
| `SSHUSER` | the one user that is allowed to log in by SSH |
| `SITEUSER` | the Unix user of the virtual server (Virtualmin → *Virtual Server Details*) |
| `YOUR@EMAIL` | your email address |
| the database | name, user and password of the staging database, later of the production one (Virtualmin → *Edit Databases*) |

## How to work

You use **two Terminal windows** (Applications → Utilities → Terminal on the Mac):

- **Mac window:** type `cd ~/code/Unicorn` and press Enter. Everything marked **[Mac]** is done here.
- **Box window:** everything marked **[box as site user]** (or **[box as root]** where it says so) is done here (how to get there is just below).

To run something: copy it, paste it with Cmd+V, press Enter, and wait until the prompt comes back before you paste the next thing. On your box only `SSHUSER` can log in by SSH. That is fine: nothing in Unicorn needs the site user to log in. You log in as `SSHUSER` and switch to the user you need.

### Getting to the right user on the box

1. **[Mac]** `ssh SSHUSER@BOXHOST`
2. Become root: `sudo -i` and your own password. If it says you are "not in the sudoers file", type `su -` instead, with root's password. **You should see:** a prompt that ends in `#`.
3. Become the site user (only when a step says **[box as site user]**):
   ```
   su -s /bin/bash - SITEUSER
   whoami
   ```
   **You should see:** `SITEUSER`. This works although the site user cannot log in by SSH, and you do not need its password.
4. **Every time you become the site user, paste the two lines of the site you work on, then look at what they print.** There are two sites, and each has its own two lines. Mixing them up is the one mistake to avoid: a staging step done with the production lines would put files into the live site.

   **Staging** (`staging.YOURDOMAIN`):
   ```
   SITE=$HOME/unicorn-staging; WEB=$HOME/domains/staging.YOURDOMAIN/public_html
   echo "$SITE"; ls -d "$WEB"
   ```
   **Production** (`YOURDOMAIN`):
   ```
   SITE=$HOME/unicorn; WEB=$HOME/public_html
   echo "$SITE"; ls -d "$WEB"
   ```
   (Write your real domain instead of `YOURDOMAIN`, for example `staging.example.org`.) `$HOME` is the home folder of the site user, for example `/home/SITEUSER`. `SITE` is where Unicorn lives (code, libraries, `.env`). `WEB` is the folder Apache serves for that address (`.htaccess` and `static/` go there). `SITE` is never inside `WEB`.

   **You should see:** the two folder names, `echo` first and `ls -d` second. If `ls -d` says "No such file", the `WEB` is wrong: stop and tell me. (Find the folders that exist with `ls -d ~/public_html ~/domains/*/public_html`; Virtualmin shows the same under *Services → Configure Website → Document Options → Document root directory*.)

To leave, type `exit` once for each level (site user → root → `SSHUSER` → closed).

---

## Step 1 — [registrar] The domain

Register the domain for Unicorn and point it at the box the way you do for your other domains: an A record (and AAAA if the box has IPv6) for `YOURDOMAIN` and for `staging.YOURDOMAIN`, to the box's address; or give the registrar the box's name servers if Virtualmin does your DNS.

**You should see:** after a while, `ping YOURDOMAIN` answers with the box's address.

**Undo:** delete the DNS records.

## Step 2 — [Virtualmin] The virtual server for the domain (production)

*Create Virtual Server*: name `YOURDOMAIN`, your usual template, the default features (website, SSL website, MariaDB database, mail). Change no setting. Then *Server Configuration → SSL Certificate → Let's Encrypt*: request a certificate for `YOURDOMAIN` (and `www.YOURDOMAIN` if you use it), automatic renewal on.

Write down: the **user name**, the **database name and password** (*Edit Databases*), and the **home directory**.

**You should see:** `https://YOURDOMAIN/` shows Virtualmin's placeholder page with a valid lock.

**Undo:** Virtualmin → select the domain → *Delete Virtual Server*.

## Step 3 — [Virtualmin] The sub-server for staging

*Create Sub-Server* under the domain: name `staging.YOURDOMAIN`, same defaults, with its own **MariaDB database** (write down its name and password), and a Let's Encrypt certificate for it. Staging uses the same Unix user as the domain: that is normal for a sub-server.

**You should see:** `https://staging.YOURDOMAIN/` shows a placeholder page with a valid lock.

**Undo:** Virtualmin → select `staging.YOURDOMAIN` → *Delete Virtual Server*.

## Step 4 — [box as site user] Look at the database (staging first)

Ask the database six questions:

```
mariadb -h 127.0.0.1 -u DATABASEUSER -p DATABASENAME
```

(Use the staging database's user and name; it asks for the password.) Then paste these three lines:

```
SELECT @@version, @@log_bin, @@log_bin_trust_function_creators, @@character_set_database;
SELECT CONVERT_TZ('2026-01-01 00:00:00','UTC','Europe/Berlin');
SHOW GRANTS;
```

What the answers must be:

1. **Connecting works** at all. If not, send me the message.
2. `@@version`: 10.6 or newer.
3. `@@character_set_database`: `utf8mb4`. If not, and the database is still empty: `ALTER DATABASE DATABASENAME CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;`
4. `CONVERT_TZ` gives `2026-01-01 01:00:00` or `NULL`: **both are fine.** Unicorn converts times to Berlin time itself and does not use the database server's time zone tables. Do nothing about it.
5. `SHOW GRANTS` includes `TRIGGER` (or `ALL PRIVILEGES`).
6. `@@log_bin` is `0` **or** `@@log_bin_trust_function_creators` is `1`. (`0` and `0` is fine: it means the database keeps no binary log.)

Type `exit` to leave the database.

**Undo:** nothing was changed (except possibly point 3, which only sets the default of an empty database).

## Step 5 — The code gets to the box

On your box only `SSHUSER` can log in, so the code does not travel by `git push`. Your Mac packs it into one file (a "bundle"), you copy that to the box, and the site user takes it from there.

**[Mac]**

```
cd ~/code/Unicorn
git tag -a v0.0.1 -m "first install"
git bundle create ~/unicorn.bundle main --tags
scp ~/unicorn.bundle SSHUSER@BOXHOST:/tmp/unicorn.bundle
```

**You should see:** `unicorn.bundle  100%` at the end.

**[box as site user]** (with the `SITE` and `WEB` lines)

```
mkdir -p "$SITE" && install -m 600 /tmp/unicorn.bundle "$SITE/unicorn.bundle"
git clone --no-checkout "$SITE/unicorn.bundle" "$SITE/app"
cd "$SITE/app" && git checkout --detach v0.0.1 && echo v0.0.1 > .version
ls "$SITE/app"; cat "$SITE/app/.version"
```

**You should see:** `manage.py` and `deploy` in the list, then `v0.0.1`.

The copy in `/tmp` can stay: it holds only the code, no passwords or keys.

**Undo:** **[box as site user]** `rm -rf "$SITE"`.

## Step 6 — [box as site user] Python libraries, in the site's own folder

First `df -h ~`: the "Avail" column should show at least 2G (each site has its own copy of the libraries, about 700 MB). Then:

```
python3.12 -m venv "$SITE/venv"
"$SITE/venv/bin/pip" install --upgrade pip
"$SITE/venv/bin/pip" install -r "$SITE/app/requirements-server.txt"
mkdir -p "$SITE/run" "$SITE/private_media" "$WEB/static" && chmod 700 "$SITE/private_media"
"$SITE/venv/bin/python" -c "import django, pymysql; print(django.__version__)"
```

It takes a few minutes. **You should see:** `Successfully installed …` and, on the last line, `5.2.19`.

**Undo:** `rm -rf "$SITE/venv"`.

## Step 7 — [box as site user] The settings file (`.env`)

Paste the whole block below at once; it needs no changes. It asks you five questions:

1. the address: `staging.YOURDOMAIN` (for production: `YOURDOMAIN`)
2. the database name
3. the database user
4. the database password (you will not see it while you type; awkward characters are fine)
5. your email address

It makes every secret key itself, picks a free port, and writes `$SITE/.env` readable by you only. It refuses to run if the file already exists.

```
unicorn_env() {
  local PY="$SITE/venv/bin/python"
  [ -n "${SITE:-}" ] && [ -d "${WEB:-}" ] || { echo "First paste the two lines SITE=... and WEB=... (see the top)."; return 1; }
  [ -x "$PY" ] || { echo "Step 6 is not done yet: there is no $PY"; return 1; }
  [ -e "$SITE/.env" ] && { echo "There is already a file $SITE/.env. Stop here and tell me."; return 1; }
  local HOST DBNAME DBUSER DBPASS MAIL PASS_URL PORT HOSTS
  read -r -p "Address of this site, without https:// : " HOST
  read -r -p "Database name: " DBNAME
  read -r -p "Database user: " DBUSER
  read -r -s -p "Database password (you will not see it while you type): " DBPASS; echo
  read -r -p "Your email address: " MAIL
  PASS_URL=$(DBPASS="$DBPASS" "$PY" -c 'import os, urllib.parse; print(urllib.parse.quote(os.environ["DBPASS"], safe=""))')
  PORT=$("$PY" -c 'import random, socket
for p in random.sample(range(18000, 19000), 1000):
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", p))
    except OSError:
        s.close()
        continue
    s.close()
    print(p)
    break')
  HOSTS="$HOST"; case "$HOST" in staging.*) ;; *) HOSTS="$HOST,www.$HOST" ;; esac
  ( umask 077; cat > "$SITE/.env" <<EOF
SECRET_KEY=$("$PY" -c 'import secrets; print(secrets.token_urlsafe(50))')
DEBUG=False
ALLOWED_HOSTS=$HOSTS
SITE_URL=https://$HOST
DATABASE_URL=mysql://$DBUSER:$PASS_URL@127.0.0.1:3306/$DBNAME
UNICORN_MASTER_KEY=$("$PY" -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')
UNICORN_HMAC_KEY=$("$PY" -c 'import secrets; print(secrets.token_hex(32))')
ADMIN_PATH=$("$PY" -c 'import secrets; print(secrets.token_hex(8))')
GUNICORN_PORT=$PORT
GUNICORN_WORKERS=2
USE_X_FORWARDED_HOST=True
EMAIL_URL=smtp://localhost:25
DEFAULT_FROM_EMAIL=no-reply@$HOST
SERVER_EMAIL=unicorn@$HOST
ADMIN_EMAILS=$MAIL
SECURITY_CONTACT=$MAIL
SOURCE_URL=
SECURE_HSTS_SECONDS=3600
STATIC_ROOT=$WEB/static
PRIVATE_MEDIA_ROOT=$SITE/private_media
BACKUP_RUN_DIR=$SITE/run
DISK_CHECK_PATH=$SITE
REQUIREMENTS_FILE=requirements-server.txt
EOF
  )
  echo
  echo "Done. Copy these two keys into your password manager NOW, and into a second safe place:"
  grep -E '^(UNICORN_MASTER_KEY|UNICORN_HMAC_KEY)=' "$SITE/.env"
  echo "And this one too (the hidden address of the admin pages):"
  grep '^ADMIN_PATH=' "$SITE/.env"
  ls -l "$SITE/.env"
}
unicorn_env
```

**You should see:** `Done. Copy these two keys…`, then three lines, then a line starting with `-rw-------`.

**Now, before anything else:** save the master key, the HMAC key and the `ADMIN_PATH` line in your password manager, labelled "Unicorn staging" (or "production"), and the two keys in a second place too (another person's manager, or a printed sheet in a safe). **If the master key is lost, every member's personal data is lost for good, and nobody can get it back.** The keys must not be only in the same place as your database backup. Production gets its own, different keys: the block makes new ones each time.

Then check that the database login works:

```
"$SITE/app/deploy/manage.sh" check --database default
```

**You should see:** `System check identified no issues`. If it says `Access denied`, the password was wrong: `rm "$SITE/.env"` and paste the block again.

**Undo:** `rm "$SITE/.env"`. Only before step 8: afterwards the master key is needed to read the data.

## Step 8 — [box as site user] First setup (once)

```
"$SITE/app/deploy/first_setup.sh"
```

It makes the tables, loads the contracts and the democratic defaults, collects the static files and checks the settings. Run it **once**; later releases never run it again.

**You should see:** many lines `Applying … OK`, and at the end `First setup done.` The two warnings `security.W005` and `security.W021` are expected and kept on purpose. **Stop and send me the screen** if you see the word `ERROR`, or a line starting with `Triggers not created`.

**Undo:** Virtualmin → *Edit Databases* → delete the site's database and create it again, empty (utf8mb4), and `rm -rf "$WEB/static"/*`.

## Step 9 — [box as site user] Apache sends the pages to Unicorn (test with a dummy first)

```
PORT=$(grep '^GUNICORN_PORT=' "$SITE/.env" | cut -d= -f2); echo "port $PORT"
test -e "$WEB/.htaccess" && echo "A .htaccess ALREADY EXISTS - stop here and send it to me" || sed "s/<PORT>/$PORT/" "$SITE/app/deploy/htaccess_template" > "$WEB/.htaccess"
mkdir -p "$SITE/proxytest" "$WEB/.well-known/acme-challenge"
echo "the forwarding works" > "$SITE/proxytest/index.html"
echo "apache answered" > "$WEB/.well-known/acme-challenge/test"
python3.12 -m http.server "$PORT" --bind 127.0.0.1 --directory "$SITE/proxytest"
```

The last line keeps running (`Serving HTTP on 127.0.0.1 …`). Leave that window alone and open in your browser:

- `https://staging.YOURDOMAIN/` shows **the forwarding works**;
- `http://staging.YOURDOMAIN/` (without the s) switches to https by itself;
- `https://staging.YOURDOMAIN/.well-known/acme-challenge/test` shows **apache answered** (so Let's Encrypt renewals keep working).

Then, in the box window, press **Ctrl+C** and paste:

```
rm -rf "$SITE/proxytest" "$WEB/.well-known/acme-challenge/test"
```

**If you see an error page (500) or Virtualmin's placeholder page** instead of "the forwarding works": the box does not honour the `.htaccess` in your web folder. Send me the last lines of the site's Apache error log (Virtualmin → *Logs and Reports → View Logs*). The fallback is a setting of this one virtual server, and I will not suggest it without your yes.

**Undo:** `rm "$WEB/.htaccess"`.

## Step 9b — NEW (added 2026-12-16): [box as site user] If the home page showed "Error 404 File not found"

Do this step if, in step 9, `https://staging.YOURDOMAIN/` showed **Error 404, File not found** and the window with the dummy printed `GET /index.php HTTP/1.1" 404`. (If step 9 worked completely, skip this step; it is harmless but not needed.)

What happened: Apache is told by Virtualmin to look for a file `index.php` when someone opens the home page `/`. Our forwarding rule "has" every file, so Apache found one, and sent `/index.php` to the program instead of `/`. One extra line in `.htaccess` switches that lookup off. Only the page `/` was affected; the certificate check (the third address) worked, as you saw.

1. In the box window where the dummy is still running, press **Ctrl+C**.
2. Add the line (it adds it only once) and look at the end of the file:
   ```
   grep -q '^DirectoryIndex' "$WEB/.htaccess" || printf '\nDirectoryIndex disabled\n' >> "$WEB/.htaccess"
   tail -4 "$WEB/.htaccess"
   ```
   **You should see:** `DirectoryIndex disabled` among the last lines.
3. Start the dummy again:
   ```
   PORT=$(grep '^GUNICORN_PORT=' "$SITE/.env" | cut -d= -f2); echo "port $PORT"
   python3.12 -m http.server "$PORT" --bind 127.0.0.1 --directory "$SITE/proxytest"
   ```
4. In the browser (a private window, so that nothing old is remembered) open the three addresses of step 9 again:
   - `https://staging.YOURDOMAIN/` shows **the forwarding works**;
   - `http://staging.YOURDOMAIN/` (without the s) switches to https by itself;
   - `https://staging.YOURDOMAIN/.well-known/acme-challenge/test` shows **apache answered**.
5. In the box window press **Ctrl+C** again and clean up, as at the end of step 9:
   ```
   rm -rf "$SITE/proxytest" "$WEB/.well-known/acme-challenge/test"
   ```

**If every page now shows a server error (500):** the box does not allow that line in `.htaccess`. Take it out again and send me the screen:
```
sed -i '/^DirectoryIndex disabled$/d' "$WEB/.htaccess"
```
**If the home page still shows 404:** send me the answer of `ls -la "$WEB"` and the last lines of the Apache error log.

**Undo:** `sed -i '/^DirectoryIndex disabled$/d' "$WEB/.htaccess"`.

The file `deploy/htaccess_template` has the line already, so for production (step 14) the `.htaccess` made in step 9 comes with it, and this step is not needed there.

## Step 10 — [box as site user] Start Unicorn

```
"$SITE/app/deploy/run_site.sh" start
"$SITE/app/deploy/run_site.sh" status
```

**You should see:** `Started on 127.0.0.1:…` and `Running (process …)`. In the browser, `https://staging.YOURDOMAIN/` shows the Unicorn home page with its colours and layout, and `https://staging.YOURDOMAIN/healthz` shows `{"status": "fail", "checks": ["jobs", "daily"]}`. That is right for now: the repeating job does not run yet.

If it says `Did not start`, the last lines of `$SITE/run/gunicorn.log` are shown; send them to me.

**Undo:** `"$SITE/app/deploy/run_site.sh" stop`.

## Step 11 — [box as site user] The one repeating job

```
crontab -l
```

- **`no crontab for SITEUSER`:** paste this (your email in place of `YOUR@EMAIL`):
  ```
  printf 'MAILTO=%s\n*/20 * * * * %s/app/deploy/tick.sh\n' "YOUR@EMAIL" "$SITE" | crontab -
  crontab -l
  ```
  **You should see:** two lines, `MAILTO=…` and `*/20 * * * * /home/…/unicorn-staging/app/deploy/tick.sh`.
- **Some lines already there:** stop and send them to me, so nothing gets overwritten.
- **"You are not allowed to use crontab":** tell me; we use Virtualmin → *Scheduled Cron Jobs* instead (as the site's user, once per site, command `<site folder>/app/deploy/tick.sh`, every 20 minutes).

That is the only repeating job Unicorn needs. It starts the web app if it is not running (after a reboot or a crash) and does whatever is due: the queued background jobs, and once a day the daily work (which includes closing last month). It says nothing when all is well and emails you only when it had to start the app or when something failed. After a crash the app can stay down for up to 20 minutes before it is started again; if you want a shorter wait, change `*/20` to `*/10`.

Then run it once by hand, so you do not wait:

```
"$SITE/app/deploy/tick.sh"
```

It prints nothing, and that is correct. **You should see:** `https://staging.YOURDOMAIN/healthz` now shows `{"status": "ok"}`.

**Undo:** `crontab -e` and delete the line (or `crontab -r` to remove all lines of this user, only if staging is the only site).

## Step 12 — Email

1. If Virtualmin runs the DNS of the domain, nothing to add. If the DNS is at your registrar, add the SPF, DKIM and DMARC records Virtualmin lists (*DNS Settings → Suggested DNS Records*, or *Email Settings*; send me a screenshot if you cannot find them).
2. **[box as site user]** send a test message:
   ```
   "$SITE/app/deploy/manage.sh" sendtestemail YOUR@EMAIL
   ```

**You should see:** the message in your inbox, not in spam. In Gmail: open it → ⋮ → *Show original*: `DKIM` says `PASS`.

**Undo:** delete the DNS records.

## Step 12b — NEW (added 2026-12-16): [box as site user] If the test email or the login code does not arrive

Do this step if Gmail (or another provider) refuses the messages of the staging site. In Virtualmin's mail log (*Logs and Reports → System Logs → /var/log/maillog*) the line says `status=bounced` and `550-5.7.26 … sender is unauthenticated … DKIM did not pass … SPF [staging.…] did not pass`. (If step 12 already worked, skip this step.)

What happened: the site sends its mail "from" `no-reply@staging.YOURDOMAIN`, a sub-domain. The email feature is switched on for the main domain only, so only the main domain has SPF and DKIM records, and these are not inherited by a sub-domain. Gmail refuses mail it cannot check. The fix: let the staging site send from the main domain, which has the records. Nothing changes in Virtualmin or at the registrar.

1. With the **staging** `SITE` line pasted (see "Getting to the right user"), paste (write your main domain instead of `YOURDOMAIN`, for example `example.org`; **not** `staging.`):
   ```
   sed -i \
     -e 's|^DEFAULT_FROM_EMAIL=.*|DEFAULT_FROM_EMAIL=no-reply@YOURDOMAIN|' \
     -e 's|^SERVER_EMAIL=.*|SERVER_EMAIL=unicorn@YOURDOMAIN|' "$SITE/.env"
   chmod 600 "$SITE/.env"
   grep -E '^(DEFAULT_FROM_EMAIL|SERVER_EMAIL)=' "$SITE/.env" | cat -A | cut -c1-90
   "$SITE/app/deploy/run_site.sh" restart
   ```
   **You should see:** two lines, `DEFAULT_FROM_EMAIL=no-reply@YOURDOMAIN$` and `SERVER_EMAIL=unicorn@YOURDOMAIN$` (the `$` right after the address, with no space), then `Stopped.` and `Started on 127.0.0.1:…`.
2. Send the test message again:
   ```
   "$SITE/app/deploy/manage.sh" sendtestemail YOUR@EMAIL
   ```
   **You should see:** the message in your inbox, not in spam. In Gmail: open it → ⋮ → *Show original*: `SPF` says `PASS` and `DKIM` says `PASS`.
3. Then try the login code on `https://staging.YOURDOMAIN/`.

**If it is still refused:** send me the new lines of the mail log for that message.

**Undo:** the same `sed` with `no-reply@staging.YOURDOMAIN` and `unicorn@staging.YOURDOMAIN`, then `run_site.sh restart`.

For production nothing changes: the domain itself already is the main domain, so step 7 writes the right addresses.

## Step 13 — A new version, and the automatic undo (staging first)

This is how every new version gets onto a site.

**[Mac]**

```
cd ~/code/Unicorn
git tag -a v0.0.2 -m "test release"
git bundle create ~/unicorn.bundle main --tags
scp ~/unicorn.bundle SSHUSER@BOXHOST:/tmp/unicorn.bundle
```

**[box as site user]**

(`SSHUSER` in the `scp` is the admin user that can log in, never the site user. If the site user cannot read `/tmp/unicorn.bundle`, let root run the `install` with `-o SITEUSER -g SITEUSER`. To become the site user: `su -s /bin/bash - SITEUSER`.)

```
install -m 600 /tmp/unicorn.bundle "$SITE/unicorn.bundle"
BACKUP_DONE=1 "$SITE/app/deploy/release.sh" v0.0.2
```

If it says `Release failed, rolled back` straight away, the bundle on the box is old and lacks the new tag: copy and install it again. (`cd "$SITE/app" && git fetch --tags && git tag -l` shows what the box knows.)

`BACKUP_DONE=1` means "I made a backup". On staging there is no real data, so skipping it is fine. **On production, always make your Borg backup first.** (Or put your Borg command into an executable file `$SITE/before_release.sh`: the release script then runs it first and releases nothing if it fails.)

The release script remembers the current version, switches the code, installs the libraries, runs the checks, the database migrations and the static files, restarts the app, waits 5 seconds and asks `/healthz`. If anything goes wrong it puts the old version back by itself.

**You should see:** `Released v0.0.2.`

Now make it fail on purpose, to see the automatic undo:

```
BACKUP_DONE=1 HEALTH_URL=https://staging.YOURDOMAIN/no-such-page "$SITE/app/deploy/release.sh" v0.0.2
```

**You should see:** `Release failed, rolled back to v0.0.2`, and the staging site still opens in the browser.

Then the founders or testers click through the main pages, you go through `docs/security_checklist.md`, and the release is written in `docs/deploy_log.md`.

**Undo:** release the earlier tag again: `BACKUP_DONE=1 "$SITE/app/deploy/release.sh" v0.0.1`.

## Step 14 — Production

Only after a version has run well on staging. Do steps 4 to 12 again for the domain itself, with these changes:

| | Staging | Production |
|---|---|---|
| The two lines for each session | `SITE=$HOME/unicorn-staging; WEB=$HOME/domains/staging.YOURDOMAIN/public_html` | `SITE=$HOME/unicorn; WEB=$HOME/public_html` |
| Address | `staging.YOURDOMAIN` | `YOURDOMAIN` |
| Database | the sub-server's | the domain's (from step 2) |
| Port, keys | its own | its own, **different** (step 7 makes new ones) |

Specifics:

- **Step 4:** ask the production database.
- **Step 5:** no new tag, and the code is the version tested on staging. If the file in `/tmp` is gone, **[Mac]** run `scp ~/unicorn.bundle SSHUSER@BOXHOST:/tmp/unicorn.bundle` again (the bundle already contains v0.0.2). Then **[box as site user]**:
  ```
  mkdir -p "$SITE" && install -m 600 /tmp/unicorn.bundle "$SITE/unicorn.bundle"
  git clone --no-checkout "$SITE/unicorn.bundle" "$SITE/app"
  cd "$SITE/app" && git checkout --detach v0.0.2 && echo v0.0.2 > .version
  ```
- **Step 7:** answer with `YOURDOMAIN`; the block adds `www.YOURDOMAIN` to the allowed addresses by itself. Save the new keys, labelled "Unicorn production".
- **Step 11:** `crontab -l` now shows the staging lines. Add one line instead of replacing:
  ```
  ( crontab -l; echo "*/20 * * * * $SITE/app/deploy/tick.sh" ) | crontab -
  crontab -l
  ```
  **You should see:** `MAILTO=…` and two job lines, one for `unicorn-staging` and one for `unicorn`.
- **Step 13:** skip it now; use it for every later version, staging first, then production, after a real Borg backup.

**Undo:** the same undo lines, step by step, for the production names.

---

## Step 15 — NEW (added 2026-12-20): staging only: the operator page and the test world

On staging, your own account becomes the operator. You then switch new members' verification on or off, verify people by hand, change any setting directly, see every fund's balance, and run the test world of fake people. **None of this may ever be done on production:** there the line of part 2 must never be in `.env` (`launch_check` refuses to launch while it is there).

**1. The new version on staging.** [Mac] (`git tag` lists the versions there already; take the next number if `v0.0.2` exists):

```
cd ~/code/Unicorn
git tag -a v0.0.2 -m "staging operator and test world"
git bundle create ~/unicorn.bundle main --tags
scp ~/unicorn.bundle SSHUSER@BOXHOST:/tmp/unicorn.bundle
```

[box as site user], with the **staging** two lines pasted:

```
install -m 600 /tmp/unicorn.bundle "$SITE/unicorn.bundle"
BACKUP_DONE=1 "$SITE/app/deploy/release.sh" v0.0.2
```

**You should see:** `Released v0.0.2.`

**2. Switch the staging powers on.** Still [box as site user], **staging lines only**:

```
grep -q '^UNICORN_STAGING=' "$SITE/.env" || echo 'UNICORN_STAGING=on' >> "$SITE/.env"
chmod 600 "$SITE/.env"
grep '^UNICORN_STAGING=' "$SITE/.env"
"$SITE/app/deploy/run_site.sh" restart
```

**You should see:** `UNICORN_STAGING=on`, then `Stopped.` and `Started on 127.0.0.1:…`.

**3. Your account becomes the operator** (the email you signed up with on staging):

```
"$SITE/app/deploy/manage.sh" make_operator --email YOUR@EMAIL
```

**You should see:** `Done: this account is now an operator.` and the address of the operator page.

**4. In the browser:** log in on `https://staging.YOURDOMAIN/` with the code by email as usual (on staging no passkey is needed). The menu now shows **Staging operator**. There:
- **Verification**: it starts **off**, so new people are verified the moment they sign the contract. Under "Waiting to be verified" you see yourself: press **Verify now**. The button "Switch verification on" brings back the real rules (two vouches and an in-person check); you can still verify single people by hand.
- **Settings**: every democratic default, with a box to change it and a reason. Values outside a default's limits are refused, as in the real Unicorn.
- **Balances**: Fund 1, Fund 2, members' UNIQ, and the trade fund with each holder.
- **Test world**: press **Run step 1**. A step stands for 12 hours of life and takes up to about a minute; its log shows what every fake person did and, in the app's own words, what the app refused. The first step also sets one setting the test world needs (new members can be drawn as confirmers at once), shown on the settings page. **Test people** lists them all; on the normal pages they carry a small "test person" mark.

The real clock is not changed: a session booked for tomorrow happens tomorrow, and the month closes at the real end of the month. Pressing the button often makes people do more in less real time; once or twice a day is closest to life. From the box, `"$SITE/app/deploy/manage.sh" testworld_step --steps 3` runs three steps at once.

**Fake people never get mail:** their addresses end in `.invalid`, a name that cannot exist, and Unicorn leaves such addresses out of every mail. You can still get mail from them: when you are drawn as a confirmer, or when they comment on your tickets.

**Starting over:** the books can never be changed or deleted (rule HF-7), so fake people cannot be removed one by one. A fresh test world needs an empty staging database: step 8's undo, then step 8 again, then this step's parts 3 and 4. Your staging account is gone then too: sign up again first.

**Undo:** delete the line `UNICORN_STAGING=on` from `$SITE/.env` and `"$SITE/app/deploy/run_site.sh" restart`. The operator page disappears, verification follows the real rules again, and the fake people simply stop doing anything.

---

## When something does not work

| You see | Probably | Do |
|---|---|---|
| `pip` stops with `error: ... mysql.h` | the list `requirements.txt` was used instead of `requirements-server.txt` | `"$SITE/venv/bin/pip" install -r "$SITE/app/requirements-server.txt"` |
| The page says "Bad Request (400)" | `ALLOWED_HOSTS` does not name this site, or `USE_X_FORWARDED_HOST` is not `True` | fix `$SITE/.env`, then `"$SITE/app/deploy/run_site.sh" restart` |
| The browser loops ("too many redirects") | the app does not know the visit was https | the `RequestHeader` line of `.htaccess` is not honoured: send me the Apache error log |
| An error page (500) on every page, also the dummy page of step 9 | the web folder's `.htaccess` is not honoured | step 9, last paragraph |
| `/healthz` says `jobs` or `daily` | the repeating job does not run | step 11; run `"$SITE/app/deploy/tick.sh"` by hand, look at your mail |
| `/healthz` says `audit` | the audit of the books found something | open the open-books page; do not release anything; send me the text |
| The styles are missing | `static/` is empty | `ls "$WEB/static"`; if empty: `"$SITE/app/deploy/manage.sh" collectstatic --noinput` |
| `run_site.sh` says `Did not start` | the last lines of the log say why | send them to me |
| `release.sh` says "Make your backup first" | it wants a backup | make it, then `BACKUP_DONE=1` |
| `su: user SITEUSER does not exist` or a permission error | wrong user name | Virtualmin → *Virtual Server Details* shows the Unix user |

## Afterwards

- **Backups** are yours (Borg). Before each release a fresh one; each backup holds a dump of the database, the folder `$SITE/private_media`, and, kept apart, the master key and the HMAC key. Details, the monthly restore test and what to do after a disaster: `deploy/README.md`, sections "Your backups" and "After a restore".
- **Changing things in Virtualmin** (certificates, DNS, mail, logs, the user's password) is free. If you change the database password, put the new one in `$SITE/.env` (`DATABASE_URL`) and run `"$SITE/app/deploy/run_site.sh" restart`. Do not delete or rename the site folder, do not delete the cron job, and do not add a *Website Redirect* or *Proxy* for the same domain in Virtualmin.
- **Write every step you take, with the date, in `docs/deploy_log.md`** (never a secret).

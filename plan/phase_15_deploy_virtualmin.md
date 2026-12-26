# Phase 15 — Running Unicorn on the Virtualmin box

*Changed again 2026-11-23 by the owner: **nothing is changed on the server itself**: no systemd unit, no sudoers file, no Apache or Virtualmin setting. Only the owner's own Virtualmin virtual servers (a new domain, and a sub-server for staging) and their cron jobs are used. So: `run_site.sh` and a cron watchdog replace the systemd service; a `.htaccess` file in the site's web folder (`deploy/htaccess_template`) replaces the Apache directives; `unicorn.service` and `sudoers_unicorn` were removed; every script finds its site folder from where it lies, so staging and production share one Unix user; the root steps of T02, T03 and T05 are gone.*

*Earlier the same day: nothing new is installed on the box (no `age`, no database development files: the database driver is PyMySQL, `requirements-server.txt`), backups are the owner's own (Borg), and `release.sh` asks for a backup instead of making one. The steps are now in `deploy/README.md`, numbered, each with an undo line.*

**Goal:** Unicorn runs on the owner's Virtualmin server (AlmaLinux, Apache, MariaDB), with a staging copy and production. Releases are tested on staging first. Cron runs the jobs, the daily work and the monthly close. Email reaches people's inboxes. Backups go off-site and are restore-tested. The founders can launch.
**Read first:** docs/09 sections 3–4; docs/08 section 6; plan/phase_14_security_privacy.md T09 (backups).

**For the founders' pilot,** do T01–T07 right after phase 09 and P14's pilot tasks (T01, T03, T04, T06–T09; see PLAN.md). The steps marked **(root)** need the server's administrator: the owner, or an operator the owner trusts. Write every step you do, its date and anything unexpected in `docs/deploy_log.md`. Never write secrets into that file.

---

### - [ ] P15.T01 — Check the server

*Status 2026-11-23: the files and the written steps are in the repository; the steps on the server itself have not been done yet (they need the box and its administrator). See docs/deploy_log.md.*

**Files:** `deploy/check_server.sh`, `docs/deploy_log.md`

**Do:**
1. **`deploy/check_server.sh`** only reads and changes nothing. It prints:
   - the operating system: `cat /etc/almalinux-release`;
   - the database: `mariadb --version` (or `mysql --version`), and from the database `SELECT @@version, @@log_bin, @@log_bin_trust_function_creators, @@character_set_server, @@innodb_file_per_table;`;
   - (the time zone tables of the database server are not needed: the app converts times itself, docs/12);
   - Apache: `httpd -v`, and whether `httpd -M` lists `proxy_module`, `proxy_http_module`, `headers_module` and `ssl_module`;
   - Python: `python3.12 --version`, if installed;
   - SELinux: `getenforce`;
   - time: `timedatectl` (the clock must be synchronised);
   - space: `df -h /home`, `free -m`, `nproc`.
2. **What the answers mean.** Write them in `docs/deploy_log.md`:

   | Check | Needed | If not |
   |---|---|---|
   | AlmaLinux | 8.10 or 9.x | ask the owner (docs/12) |
   | MariaDB | 10.6 or newer (10.11 or 11.4 recommended) | 10.5 still works: Django 5.2 supports it, and the job runner falls back without "skip locked" (P00.T06). Upgrading to 10.11 is an owner decision, after a full backup (docs/12) |
   | Time zone tables | loaded | T03 step 5 |
   | Apache modules | all four | `dnf install mod_ssl`; the proxy and headers modules come with `httpd` |
   | SELinux | `Disabled` or `Permissive`, or `Enforcing` with T03 step 6 | T03 step 6 |
   | Free space | at least 10 GB in `/home` | ask the owner |
   | Location | the box is in the EU/EEA (the owner answers) | open question in docs/12 |

**Done when:** `docs/deploy_log.md` has the answers and lists what T02–T03 must change.

---

### - [ ] P15.T02 — Install the packages (root)

*Status 2026-11-23: the files and the written steps are in the repository; the steps on the server itself have not been done yet (they need the box and its administrator). See docs/deploy_log.md.*

**Files:** `docs/deploy_log.md`

**Do:**
1. **Install:**

   ```
   dnf install -y epel-release
   dnf install -y python3.12 python3.12-devel gcc git pkgconf-pkg-config mariadb-connector-c-devel age
   ```

   - If MariaDB comes from the official MariaDB repository instead of AlmaLinux, the development package is called `MariaDB-devel`.
   - If `age` is not available, `gnupg2` is used instead (P14.T09).
2. **Check that the database driver builds:**

   ```
   python3.12 -m venv /tmp/check && /tmp/check/bin/pip install mysqlclient && rm -rf /tmp/check
   ```

**Done when:** the driver builds, and the versions are in the deploy log.

---

### - [ ] P15.T03 — Virtual servers, databases, certificates (root)

*Status 2026-11-23: the files and the written steps are in the repository; the steps on the server itself have not been done yet (they need the box and its administrator). See docs/deploy_log.md.*

**Files:** `docs/deploy_log.md`

**Do:**
1. **Two virtual servers** in Virtualmin ("Create Virtual Server"):
   - `unicorn.<domain>` (production) and `staging.unicorn.<domain>` (staging; the founders' pilot runs here first);
   - features: Apache website, SSL website, MariaDB database, and mail for the domain (needed for DKIM, T07);
   - each has its own Unix user, home folder and database.
2. **DNS:** A (and AAAA, if the box has IPv6) records for both names.
3. **Certificates:** "Server Configuration → SSL Certificate → Let's Encrypt" for each, with automatic renewal. Also tick "Redirect HTTP to HTTPS".
4. **Databases:**
   - set the character set of each: `ALTER DATABASE <db> CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;`;
   - on staging, also create `<staging user>_test` (for the tests, T06) and `<staging user>_restore` (for the restore test, P14.T09);
   - the virtual server's database user needs all rights on its own databases, including `TRIGGER`. Virtualmin normally grants them; check with `SHOW GRANTS`.
   - If `@@log_bin` is ON, add `log_bin_trust_function_creators = 1` under `[mysqld]` in `/etc/my.cnf.d/server.cnf` and restart MariaDB. Without it, the append-only triggers cannot be created, and P02.T05's fallback (model guards plus the nightly audit) is all that protects the books.
5. **Time zone tables:** not needed. The app converts times to Berlin time itself, so the database server is used as it is.
6. **SELinux:** if `getenforce` says `Enforcing`, allow Apache to connect to gunicorn: `setsebool -P httpd_can_network_connect 1`.

**Done when:** both sites show Virtualmin's placeholder page over HTTPS, and `SHOW GRANTS` includes `TRIGGER`.

---

### - [ ] P15.T04 — The app, its settings and its files

*Status 2026-11-23: the files and the written steps are in the repository; the steps on the server itself have not been done yet (they need the box and its administrator). See docs/deploy_log.md.*

**Read:** docs/09 section 3, items 4–5.
**Files:** `deploy/manage.sh`, `deploy/first_setup.sh`, `.env.example` (the production variables), `unicorn/settings.py` (`STATIC_ROOT`, `PRIVATE_MEDIA_ROOT`, `UNICORN_VERSION` and `TEST_DATABASE_NAME` from the environment)

**Do:**
1. **Get the code**, as the virtual server's user (not root). Use a read-only deploy key for the repository; where the repository lives is an open question in docs/12.

   ```
   cd ~ && git clone <repository URL> app && cd app && git checkout <tag>
   python3.12 -m venv ~/venv
   ~/venv/bin/pip install --upgrade pip && ~/venv/bin/pip install -r requirements.txt
   mkdir -p ~/private_media ~/backups ~/run && chmod 700 ~/private_media ~/backups
   ```

2. **`~/.env`** (chmod 600, outside the code and the web root) has every variable of `.env.example`:
   - `DEBUG=False`, `ALLOWED_HOSTS`, `SITE_URL`, `DATABASE_URL`;
   - `SECRET_KEY`, `UNICORN_MASTER_KEY`, `UNICORN_HMAC_KEY`, made with the commands in `.env.example` (or `generate_keys` once P14.T05 exists);
   - `EMAIL_URL=smtp://localhost:25`, `DEFAULT_FROM_EMAIL=no-reply@<site host>`, `ADMINS`, `SECURITY_CONTACT`;
   - `ADMIN_PATH` (a random path), `SOURCE_URL`, `SECURE_HSTS_SECONDS=3600`;
   - `STATIC_ROOT=/home/<user>/public_html/static`, `PRIVATE_MEDIA_ROOT=/home/<user>/private_media`;
   - on staging also `TEST_DATABASE_NAME=<staging user>_test`.
3. **The keys are written down twice.** Two operators keep the master key and the HMAC key in their password managers. Losing the master key means losing every member's personal data, and no one can recover it.
4. **`deploy/manage.sh`**, used by cron and by operators:

   ```bash
   #!/usr/bin/env bash
   set -euo pipefail
   export UNICORN_ENV_FILE="$HOME/.env"
   cd "$HOME/app"
   exec "$HOME/venv/bin/python" manage.py "$@"
   ```

5. **`deploy/first_setup.sh`**, run once per virtual server: `migrate`, `createcachetable`, `collectstatic --noinput`, `load_defaults`, and `check --deploy`. On later releases, `load_defaults` is never run again, because parameters then change only through tickets (P07.T05).
6. **Settings:** `UNICORN_VERSION` comes from the file `.version` in the code folder (written by the release script, git-ignored), or `"dev"`. `DATABASES["default"]["TEST"]["NAME"]` comes from `TEST_DATABASE_NAME` when it is set.

**Done when:** `deploy/manage.sh check --deploy` prints no errors on staging.

---

### - [ ] P15.T05 — gunicorn and the Apache proxy (root)

*Status 2026-11-23: the files and the written steps are in the repository; the steps on the server itself have not been done yet (they need the box and its administrator). See docs/deploy_log.md.*

**Files:** `deploy/unicorn.service`, `deploy/apache_directives.conf`, `deploy/sudoers_unicorn`, `deploy/README.md`

**Do:**
1. **`deploy/unicorn.service`**, a template. Copy it to `/etc/systemd/system/unicorn.service` for production, and as `unicorn-staging.service` with port 8002 for staging:

   ```
   [Unit]
   Description=Unicorn web app (gunicorn)
   After=network.target mariadb.service

   [Service]
   User=<user>
   Group=<user>
   WorkingDirectory=/home/<user>/app
   Environment=UNICORN_ENV_FILE=/home/<user>/.env
   ExecStart=/home/<user>/venv/bin/gunicorn unicorn.wsgi:application --bind 127.0.0.1:8001 --workers 3 --timeout 60 --max-requests 1000 --max-requests-jitter 100
   Restart=on-failure
   RestartSec=5
   NoNewPrivileges=true
   PrivateTmp=true

   [Install]
   WantedBy=multi-user.target
   ```

   Then `systemctl daemon-reload && systemctl enable --now unicorn`.
2. **Restarting without root:** `deploy/sudoers_unicorn`, copied to `/etc/sudoers.d/unicorn` and checked with `visudo -c`, lets the user only restart and query its own service:

   ```
   <user> ALL=(root) NOPASSWD: /usr/bin/systemctl restart unicorn.service, /usr/bin/systemctl status unicorn.service
   ```

   Staging gets the same line for its own user and `unicorn-staging.service`.

3. **Apache:** in Virtualmin, "Web Configuration → Edit Directives" of the SSL site, add `deploy/apache_directives.conf`:

   ```
   ProxyPreserveHost On
   ProxyPass /.well-known/acme-challenge/ !
   ProxyPass /static/ !
   ProxyPass / http://127.0.0.1:8001/ timeout=60
   ProxyPassReverse / http://127.0.0.1:8001/
   RequestHeader set X-Forwarded-Proto "https"
   LimitRequestBody 12582912
   ```

   - The `acme-challenge` line keeps the Let's Encrypt renewals working.
   - `/static/` is served by Apache from `public_html/static`.
   - `private_media` is outside `public_html`, so Apache never serves it.
   - Then `apachectl configtest && systemctl reload httpd`.
4. **Check:** `curl -fsS https://staging.unicorn.<domain>/healthz` returns `{"status": "ok"}`.

**Done when:** the staging site works over HTTPS with its static files, and the user can restart the service.

---

### - [ ] P15.T06 — Releases: staging first, then production

*Status 2026-11-23: the files and the written steps are in the repository; the steps on the server itself have not been done yet (they need the box and its administrator). See docs/deploy_log.md.*

**Read:** P07.T06 (hard-frame releases).
**Files:** `deploy/release.sh`, `CHANGELOG.md`, `deploy/README.md`

**Do:**
1. **Version tags** look like `v0.9.0`. Each release adds a section to `CHANGELOG.md` in plain words. A release that carries an approved hard-frame change names its ticket (`T-…`) in the changelog, and the operator records it with the action `record_release` (P07.T06).
2. **`deploy/release.sh <tag> [service]`**, run as the virtual server's user (`set -euo pipefail`; the service defaults to `unicorn.service`, and staging passes `unicorn-staging.service`):
   1. remember the current tag;
   2. `git fetch --tags` and `git checkout --detach <tag>`, then write the tag to `.version`;
   3. `pip install -r requirements.txt`;
   4. run `deploy/backup.sh` (a fresh backup before any migration);
   5. `deploy/manage.sh check --deploy`, `migrate --noinput`, `createcachetable`, `collectstatic --noinput`;
   6. `sudo /usr/bin/systemctl restart <service>`;
   7. wait 5 seconds and fetch `/healthz`. If it fails, check out the previous tag, reinstall, restart, and print "Release failed, rolled back to <tag>". The database stays migrated, which is safe because of the migration rule below.
3. **The migration rule** (CLAUDE.md, "Database"): every migration must let the previous release still run. New columns are nullable or have a default; a column is removed or renamed only one release later.
4. **On staging, before production:**
   - `release.sh <tag>`;
   - install `requirements-dev.txt` and run `~/venv/bin/pytest -q --reuse-db` against the staging test database (MariaDB). If the test runner cannot use that database, write it in docs/12 for the owner;
   - the founders or testers click through the main pages;
   - the security checklist (P14.T13), once that phase exists.
5. **Then on production:** `release.sh <tag>`.

**Done when:** a test release `v0.0.1` goes through staging and production, and the rollback works when `/healthz` is made to fail on purpose (on staging).

---

### - [ ] P15.T07 — Cron, email and backups

*Status 2026-11-23: the files and the written steps are in the repository; the steps on the server itself have not been done yet (they need the box and its administrator). See docs/deploy_log.md.*

**Read:** docs/09 section 3, item 7; P14.T09.
**Files:** `deploy/crontab.txt`, `deploy/README.md`, `docs/deploy_log.md`

**Do:**
1. **Cron**: ONE job for each virtual server's user ("Scheduled Cron Jobs" in Virtualmin, or `crontab -e`), from `deploy/crontab.txt` (owner decision 2026-11-24: one job, every 20 minutes or so):

   ```
   MAILTO=<operators' address>
   */20 * * * *  ~/app/deploy/tick.sh
   ```

   `tick.sh` runs `run_site.sh ensure` (the watchdog), then, with `flock -n`, `manage.sh tick`. `manage.py tick` runs the daily work once per Berlin day on the first tick after 00:05 (it includes `macro.close_period`, so there is no separate monthly line), and the queued jobs that are due. `SiteState.last_daily_at` remembers the daily work, so a late or repeated tick is harmless. The backup is the owner's own (Borg), outside this file. Staging gets the same line.
2. **Email** through the box's Postfix:
   - DKIM on in Virtualmin ("Email Settings → DomainKeys Identified Mail"), and the DKIM record published in DNS;
   - SPF: `v=spf1 a mx -all` (or with the box's IP address);
   - DMARC: `v=DMARC1; p=quarantine; rua=mailto:<operators' address>`;
   - test with `deploy/manage.sh sendtestemail <operator's address>`, and check that the message arrives in the inbox with DKIM passed.
3. **Backups:**
   - put the `age` public key in `~/backup_recipient.txt`, and set `BACKUP_TARGET` and the restricted SSH key for the second machine (P14.T09);
   - run `deploy/backup.sh` once by hand, and then the first restore test on staging (P14.T09);
   - until the second machine exists, the backups stay only on the box, and the deploy log says so in capitals. Choosing the second machine (in the EU) is an open question for the owner.

**Done when:** the one cron job runs every 20 minutes, `daily` ran on the first tick after 00:05, a login code arrives by email, and a backup exists and has been restore-tested.

---

### - [x] P15.T08 — Watching the service

**Files:** `apps/core/views.py` (`/healthz`), `apps/members/models.py` (SiteState: `last_jobs_run_at`, `last_daily_at`), `deploy/uptime_check.sh`, `deploy/README.md`, `apps/core/tests/test_healthz.py`

**Do:**
1. **`/healthz`** also checks:
   - the job runner finished a run in the last 45 minutes (`tick` writes `SiteState.last_jobs_run_at`);
   - `daily` ran in the last 26 hours (`SiteState.last_daily_at`);
   - the last book audit is OK (P02.T07);
   - `~/run/last_backup` is less than 26 hours old (production only, `BACKUP_EXPECTED=True` in `.env`).

   It answers `{"status": "ok"}`, or HTTP 503 with `{"status": "fail", "checks": [<names of the failed checks>]}`. It never gives details beyond the names.
2. **The uptime check** runs from the second machine every 5 minutes (`deploy/uptime_check.sh`: `curl -fsS --max-time 20 <site>/healthz`, and an email to the operators on the first failure and on recovery). No outside monitoring company is needed.
3. **Logs:**
   - journald keeps gunicorn's logs for 30 days (`SystemMaxUse` and `MaxRetentionSec=30day` in `/etc/systemd/journald.conf`, root);
   - Apache's access logs are rotated weekly and kept for 2 weeks (Virtualmin "Log file rotation"), because they contain IP addresses. Write both times in the data map (P14.T01).
4. **Disk space:** `daily` warns the operators by email when `/home` is more than 80% full.

**Tests:** `/healthz` fails with `jobs` when no runner has run for 6 minutes (`freezegun`).

---

### - [x] P15.T09 — The founders' launch

**Read:** docs/00 ("How Unicorn starts: inside capitalism"); docs/02 section 5; P01.T05–T06; P03.T01; P08.T02; P11.T01.
**Files:** `apps/core/management/commands/launch_check.py`, `docs/launch_checklist.md`, `apps/core/tests/test_launch_check.py`

**Do:**
1. **`launch_check`** prints a table of OK, WARN and FAIL lines:
   - the defaults are loaded, and no parameter differs from `config/defaults.yaml` without a `ParameterChange`;
   - the contracts (membership, holder agreement, council rules, mandate, assist consent, outside seller) have current versions, with a WARN while any still says "DRAFT";
   - the legal pages are filled in (WARN while "DRAFT" or `<to fill in>` remains, P14.T07);
   - `bootstrap_founders` has run, and every founder has been checked in person by two others (P01.T05);
   - the coordination unit exists (P03.T01), and the starter services of `sectors.starter_services` are shown on the needs board;
   - the first plan referendum has been started (P11.T01; before phase 11, the founders' meeting adopts the defaults and records it in the deploy log);
   - the trial year is on in `SiteState` (P01.T06);
   - at least two founders are active holders with signed holder agreements (P08.T02);
   - the ECB rates were fetched today (P08.T01);
   - last night's backup exists, and a restore test is less than 35 days old;
   - `scripts/hf_coverage.py` shows no MISSING;
   - `check --deploy` is clean.
2. **`docs/launch_checklist.md`** gives the founders' meeting its order of business, in plain words:
   1. sign the statute, and register the association;
   2. sign the digital contract in the app;
   3. verify each other in person;
   4. choose two holders and two operators;
   5. adopt the default plan;
   6. open the coordination unit and the first services;
   7. agree when the trial year ends.

**Tests:** `launch_check` reports FAIL on an empty database and OK on a fully set-up test database.

---

### - [x] P15.T10 — Every hard-frame rule is tested

**Files:** `scripts/hf_coverage.py`, any test files that are missing

**Do:**
1. Run `scripts/hf_coverage.py`. For every rule shown as MISSING, write the missing test, named `test_hf<NN>_…`, in the app where the rule is enforced (docs/01 section 1, column "where").
2. Make the script exit with code 1 when anything is MISSING, and add it to `make check`.

**Done when:** `make check` passes, and `scripts/hf_coverage.py` lists at least one test for each of HF-1 to HF-20.

---

## Staging: the operator and the test world (owner's request, 2026-12-20)

*The owner signed up on staging and could not go on: nobody was there to vouch for him. He asked for an operator who can set things on staging, for verification to be off there, for the fund balances in the admin, and for fake people who live in staging so that Unicorn can be tested. His answers are in docs/11 (2026-12-20). Everything below exists only where staging's `.env` says `UNICORN_STAGING=on`, except the balances page (T12), which only shows numbers.*

### - [x] P15.T11 — The staging switch, the operator, verification off, verifying by hand

**Read:** docs/01 HF-13 and HF-16; docs/11 (2026-12-20); `apps/core/middleware.py` (`AdminGateMiddleware`); `apps/members/services.py` (`try_verify`).
**Files:** `unicorn/settings.py`, `apps/operators/` (new: `StagingState`, services, views, templates, `make_operator` command), `apps/members/services.py`, `apps/core/middleware.py`, `apps/core/launch.py`, tests in `apps/operators/tests/`

**Do:**
1. **`UNICORN_STAGING`** in the environment (default off) sets `settings.STAGING`. Every staging power checks it; without it the pages answer "not found" and the services refuse.
2. **`make_operator --email`** (staging only) makes an existing account staff, so the owner's own account becomes the operator.
3. **On staging, operators open the admin pages with the email login code;** production still needs a passkey.
4. **Verification switch** (`StagingState.verification_off`, starts on "off"): while it is off, a person becomes a verified member the moment they sign the membership contract. Switching it off verifies everyone who has signed and waits. A hook list in `members.services` (`VERIFICATION_WAIVERS`) keeps the members app free of staging code.
5. **Verify by hand:** the operator page lists the applicants and verifies one with a button, recorded as an `AuditEvent` with the operator's number.
6. **`launch_check`** fails when `UNICORN_STAGING` is on, so production cannot launch with it.

**Tests:** `test_hf13_waiver_does_nothing_outside_staging`; signing the contract verifies at once on staging with the switch off, and not with it on; switching off verifies the waiting ones; verifying by hand; the operator gets in without a passkey on staging and not in production; `make_operator` refuses outside staging; `launch_check` fails with the switch on.

---

### - [x] P15.T12 — Settings on staging; every fund's balance for operators

**Read:** docs/01 section 2; `apps/rules/services.py`; `apps/ledger/services.py`; `apps/tradefund/books.py`, `public.py`.
**Files:** `apps/operators/` (settings page, balances page), `templates/admin/index.html`, tests

**Do:**
1. **Settings page** (staging only): every default with its help, value, bounds and tier, grouped and searchable. A change needs a reason and goes through `rules.services.set_param()`, recorded as decided by "staging operator M-…". The hard bounds still hold.
2. **Balances page** (operators, everywhere): Fund 1, Fund 2, the UNIQ outstanding, members' and retirement accounts, held UNIQ, the period and its tax; the trade fund by currency and in euros, the loss reserve, each holder's holding, reserve and free part (not the cap: only the trade fund reads the trust rating, HF-11), open payment requests and purchases, donations and set-asides.
3. The admin's front page links to both.

**Tests:** `test_hf16_operator_settings_only_on_staging`; a change is recorded with its reason and refused beyond the bounds; the balances page shows the numbers of a small world and is closed to non-staff.

---

### - [x] P15.T13 — The test world: people, joining, the button and the log

**Read:** docs/11 (2026-12-20); P01 (joining); `apps/members/forms.py`.
**Files:** `apps/testworld/` (new: `World`, `Person`, `Step`; `people.py`, `texts.py`, `engine.py`, `joining.py`, views, templates, `testworld_step` command), `apps/core/mail.py`, settings, tests

**Do:**
1. **Fake people** are generated from a seed: name, age (18 or older), place (mostly Berlin, some elsewhere, a few abroad), kind (35% workers, 20% buyers, 25% who vanish, 15% ticket people, 5% holders), lazy or not (30% lazy), trade (90% services, 10% products for those who offer something), and a mood that changes (active, busy, away).
2. **They join through the same forms and services as people:** an account (email at the reserved `.invalid` domain), "about you" (through `AboutYouForm`, so typos meet the same checks), the contract, skills and hours a week. Lazy people leave fields empty, mistype, give a wrong postcode, give up half-way; a few sign up a second time with another email (the duplicate check should find them).
3. **No mail ever goes to an address at an `.invalid` domain** (an email backend that drops them, on every site).
4. **One step = 12 hours.** New people arrive (more as Unicorn grows, up to the target size), everyone active takes a turn: duties first (things waiting for them), then what their kind does. Each action runs in its own transaction; what the app refuses is logged in its own words, and unexpected errors are logged too. A step stops starting new turns after 35 seconds. At the end the queued background jobs run.
5. **The test world page** (staging, operators): start the world (applies the staging settings it needs, each with a reason: new members can be drawn at once), the button "Run one step", the last steps with counts and their log, and the list of fake people. `manage.py testworld_step` does the same from the command line.
6. **The "test person" mark** next to fake people's names on profiles, comments, units and offers (only on staging).

**Tests:** a small world runs steps without unexpected errors; people join and become members with verification off; a lazy person's bad form input is refused and logged; a twin sign-up is found as a duplicate; mail to `.invalid` addresses is dropped; nothing runs outside staging; the same seed gives the same first people.

---

### - [x] P15.T14 — The test world: work, services, products, hours

**Read:** P03, P04, P05; `apps/market/tests/conftest.py` (the service and product worlds).
**Files:** `apps/testworld/work.py`, `apps/testworld/trades.py`, tests

**Do:**
1. **Workers open a unit** for their trade (lazy ones with thin descriptions and wrong places), or ask to join someone's unit; units with two or more workers have a council (HF-20).
2. **Offers:** services with sessions of the right length, capacity and travel; products with batches, cycle days and bought inputs. The same item is reused when it exists; lazy people sometimes create a misspelled twin of an item.
3. **Services:** providers keep a few sessions open in the coming days; members with UNIQ book them; after the session's time has really passed, the provider marks it performed and the customer confirms. Lazy people cancel, do not show up, mark a session performed that was not, or dispute.
4. **Products:** members order; makers start and complete batches, record production hours and hand over; buyers confirm. Makers make a little ahead (the advance share).
5. **Hours:** workers record preparation or learning time now and then; lazy ones forget, record days later, on the wrong day, or far too many. Councils approve, and reject what is absurd (lazy council members sometimes let it through).
6. **Councils** vote on their decisions and decide join requests.

**Tests:** a few steps with the clock moved forward (freezegun) bring a booked and performed session, a paid hours entry, an order handed over, and a rejected absurd entry in a two-person unit.

---

### - [x] P15.T15 — The test world: tickets, confirmers, discussions, votes

**Read:** P06, P07; `apps/tickets/confirm.py`, `apps/tickets/services.py`, `apps/votes/services.py`.
**Files:** `apps/testworld/civic.py`, `apps/testworld/texts.py`, tests

**Do:**
1. **Drawn confirmers answer** the check question (careful people right, lazy people at random, some never) and vote yes or no with a reason from the prepared sentences. People who vanished never answer, so seats get replaced.
2. **Ticket people open tickets** (questions, ideas, complaints, plan proposals, polls), comment, answer, mark comments helpful, sign petitions and vote in referendums.
3. Now and then someone reports content (a flag), and customers in a dispute ask for mediation.

**Tests:** a ticket that needs confirmers is decided by fake people within a few steps; comments appear; a fake person never answers a seat once vanished.

---

### - [x] P15.T16 — The test world: euros

**Read:** P08, P10; `apps/tradefund/services.py`, `payments.py`, `purchases.py`; `apps/outside/services.py`.
**Files:** `apps/testworld/euros.py`, tests

**Do:**
1. **Holders** sign the holder agreement (with a made-up IBAN) and confirm the payment requests addressed to them; lazy ones confirm late or with a wrong amount.
2. **Product makers who are holders sell outside:** they activate selling, put an offer in the outside shop, and outside customers (made-up names at `.invalid` addresses) order; the seller confirms the customer's payment, so the set-aside reaches the trade fund, then delivers.
3. **Purchases:** units with a need bought from outside ask the fund; holders volunteer, record the receipt, and the unit confirms delivery.
4. Now and then a holder records their own donation.

**Tests:** within a few steps an outside order is paid, a set-aside is in the trade fund and the balances page shows it.

---

### - [x] P15.T17 — The owner's steps for staging

**Files:** `deploy/Step-by-Step-setup.md`, `docs/deploy_log.md`

**Do:** a new step for the owner: release the version on staging, add `UNICORN_STAGING=on` to staging's `.env` and restart, run `make_operator` with his email, open the operator page, start the test world and press the button. And how to start over: the books can never be changed (HF-7), so a fresh test world means an emptied staging database (step 8's undo, then step 8 again).

---

## Units, offers, services by the hour, hours by hand (owner's request, 2026-12-20)

The owner tried staging and found: insurance had to be ticked; units and hours were missing from the menu; his IT unit never reached the market (no page let a unit add an offer); a service's inputs were hard to find; a service could not take a chosen number of hours; and anyone could type in hours that nobody ordered. His decisions are in docs/11 (2026-12-20). Do the tasks in this order.

### - [x] P15.T18 — Insurance is asked, never required (HF-17 changed by the owner)

**Read:** docs/01 HF-17; docs/11 (2026-12-20); `units.services.open_unit`, `catalogue.services.publish_offer`.
**Files:** `docs/01_hard_frame_and_defaults.md`, `apps/rules/hard_frame.py`, `apps/units/` (form, services, a profile page), `apps/catalogue/services.py`, the offer page and card, `apps/testworld/work.py`, docs/05, docs/06, docs/07, tests

**Do:**
1. HF-17 loses "services need insurance". Opening a unit and publishing an offer never ask for it.
2. The forms ask "Is the work insured?" as an optional box. Every offer (its page and its card in the market) shows "insured" or "not insured", from its unit.
3. **The unit's profile page** (`/units/<slug>/edit/`): the responsible or a council member changes the name, description, town, postcode, country and the insurance answer. Recorded as an `AuditEvent`.

**Tests:** `test_hf17_insurance_is_optional_and_shown` (a service unit opens and its offer publishes without insurance; the offer shows "not insured"); the licence tests still pass; only the responsible or the council edits the profile.

---

### - [x] P15.T19 — The menu in groups, with Units and My hours

**Read:** `templates/partials/nav.html`; every page without parameters in the apps' `urls.py`.
**Files:** `templates/partials/nav.html`, `apps/units/views.py` and `list.html`, `templates/core/home.html`, `apps/core/views.py`, tests

**Do:**
1. A few drop-down menus instead of one long row: **Market** (browse, needs board, my orders and bookings, sell in person), **Work** (my units, open a unit, my hours, tasks, my work portfolio, selling to outside customers), **Decide** (tickets, votes, the plan, unions and councils), **Euros** (the trade fund and its pages), **Open books** (open books, are we on track, the input-output table, rules), **Me** (my account, my UNIQ, notifications, helping, log out). It folds into one button at phone width.
2. The units page shows "My units" first, each with its Work page.
3. The home page gets a "My units" card that says when a unit has nothing in the market yet.

**Tests:** the menu links to the units page and to my hours; logged-out visitors see no member links; the units page lists my units first.

---

### - [x] P15.T20 — A unit shows what it offers; adding a service or product from the unit page

**Read:** docs/04 sections 2–5; docs/06 sections 2 and 6; `catalogue.views.offer_new`, the recipe editor.
**Files:** `apps/units/templates/units/unit.html`, `apps/catalogue/` (views, forms, templates), `apps/units/views.py` (open unit, `?item=`), tests

**Do:**
1. The unit page lists its offers with their status. A draft says "Not in the market yet: finish what it needs and publish it". Workers who may edit get **"Add a service or product"**. A unit without a published offer says why it is not in the market.
2. **"Add a service or product"** works without an item from the needs board: the member names what the unit offers (choosing an existing item if one matches), says product or service, how it is counted, and describes it; then the cycle form; then the recipe.
3. **The recipe page becomes "What does it need?":** it explains the three sources in plain words ("made by another unit", "I provide it free", "buy it from outside") and the tools, then shows the price and the button to publish.
4. "I can make this" on the needs board, for a member without a unit, opens the unit form; after opening, it goes on to "Add a service or product" with the item filled in (docs/12, P05.T11/T12).

**Tests:** a worker adds a new service from the unit page, adds an input bought outside and one made by another unit, publishes it, and finds it in the market search; a draft is listed as not in the market; non-workers see no button and are refused; the unit form's `?item=` carries through.

---

### - [x] P15.T21 — Hours typed in by hand: social units and plan projects only; who confirms them

**Read:** docs/06 section 3; docs/11 (2026-11-22 and 2026-12-20); `units.services` (hours), `tickets.draw`, `tickets.briefs.one_person_check`.
**Files:** `apps/units/` (services, views, `hours.html`, models: the activity `social`, the member served), `apps/tickets/` (type `hours_check`, brief, actions, draw by area), `apps/testworld/work.py`, docs/06, tests

**Do:**
1. **`units.services.record_hours_by_hand()`** (and the timer) accept hours only:
   - in a `social` unit (activity "public service work");
   - in a **plan project**: a unit that the running plan's investments name, with activity `project`, up to the hours the plan gives it.

   Elsewhere a plain message says where the unit's hours come from: booked services, ordered products, inputs asked for, deliveries, governance work. The hours created by those flows do not change.
2. "My hours" shows the hand form only for those units; for the others it explains where their hours come from and links to the unit's Work page.
3. **One person working alone** (one-person unit): the worker may name the member who was served. That member is asked to confirm; a yes approves and pays the hours. If nobody was named, the hours are over the weekly limit, or there is no answer within `economy.services.customer_confirm_hours`, an `hours_check` ticket draws **2 random members** whose postcode starts like the unit's (the area); with fewer than 2 there, or when a seat times out, from anywhere. Their yes approves (two approvals with reasons) and pays; a no goes to a panel as usual, and a final no rejects the hours with the reasons. Each checker is paid `governance.one_person_units.check_minutes`.
4. With two or more workers, the council approves as before (HF-20).

**Tests:** `test_hf20_hand_hours_refused_outside_social_and_projects`; hand hours in a social unit; a plan project beyond its hours is refused; the person served confirms and the hours are paid; no answer → an `hours_check` with 2 seats from the area; nobody in the area → from anywhere; a timed-out seat is replaced from anywhere; two yes pay, a final no rejects; the test world records hand hours only where allowed.

---

### - [x] P15.T22 — Services by the hour: job offers with fixed or minimum–maximum hours

**Read:** docs/04 sections 3 and 6; docs/06 section 4; docs/11 (2026-12-20); `catalogue.engine`, `catalogue.services.recompute_values`.
**Files:** `apps/catalogue/` (Offer: `booking_mode`, `job_min_minutes`, `job_max_minutes`, `value_per_job`, `euro_per_job`; OfferInput: `per_job`; engine, forms, templates), `apps/market/templates/market/_offer_card.html`, docs/04, tests

**Do:**
1. A service offer is booked in one of three ways (`booking_mode`): `sessions` (as before), `ask` (the customer asks for a job), `free_time` (the customer picks a start in the provider's free times).
2. A job offer is counted **per hour**: one hour of work for one customer (`duration_minutes` 60, `capacity` 1). It takes a fixed number of hours (minimum = maximum) or between a minimum and a maximum.
3. Its recipe rows are "for each hour of work" or "once per job" (`per_job`). The engine puts the hourly rows into the table as usual; after solving it computes **`value_per_job`** = travel hours (at the customer's place) + the hours inside the once-per-job inputs, and `euro_per_job` likewise. A job of h hours costs `h × value_total + value_per_job` (HF-3: computed, never set by hand).
4. The market card and the offer page say "1.00 UNIQ an hour · 2 to 4 hours a job · plus 0.25 UNIQ per job".

**Tests:** the price of a job of 3 hours with hourly and once-per-job inputs; minimum above maximum is refused; travel only at the customer's place; a once-per-job input bought outside adds euros, not hours; the session offers are unchanged.

---

### - [x] P15.T23 — Jobs: asking, accepting, doing, confirming

**Read:** docs/06 section 4; docs/11 (2026-12-20, real hours); `market.services` (bookings), `ledger.services` (holds).
**Files:** `apps/market/` (model `Job`; services; views; the order box; my orders; the unit's Work page; jobs), `apps/ledger/services.py` (`capture_hold` with an amount), reviews, privacy export, admin, the permission matrix, tests

**Do:**
1. **Asking** (`ask` offers): the customer chooses the hours (within the offer's), a wished day and time of day, and may write a message. The price per hour and per job is fixed now (HF-3), and the UNIQ are held (not for social units, whose services are free).
2. **The provider** (a worker of the unit) accepts with a start time, proposes other hours or another start (the customer accepts or declines; the hold follows the hours), or declines. The customer may cancel for free before the start.
3. **Done:** after the start, the provider reports the real hours. Fewer than agreed: the customer confirms and pays only those; the rest is released. More: the customer accepts the extra (if they have the UNIQ) or refuses, and then the agreed hours are paid. No answer within `economy.services.customer_confirm_hours`: confirmed, without the extra. The customer may dispute instead, as for bookings. The provider may report that the customer did not come.
4. On confirmation the held UNIQ go to Fund 1 and the provider's hours (the hours paid + travel) are created as `booking` hours, approved as for bookings.
5. Pages: the order box of an `ask` offer; jobs in "My orders and bookings" with their actions; jobs on the unit's Work page with accept, propose, decline, done; reviews of jobs.

**Tests:** the whole path pays Fund 1 the real hours' price and the provider the hours; fewer hours release the rest; extra accepted and refused; silence pays the agreed hours; proposals change the hold; cancel and decline release it; a social job holds nothing; `test_hf05_job_moves_no_uniq_between_members`.

---

### - [x] P15.T24 — Jobs in free times

**Read:** P15.T23; `market.services.create_slot`.
**Files:** `apps/market/` (model `FreeTime`; services; the Work page; the order box), tests

**Do:**
1. The provider marks free times for a `free_time` offer (a day, from, to; every week for some weeks).
2. The customer picks a start and the hours inside a free time; the job is agreed at once and the UNIQ are held. Jobs of the same provider never overlap, and never overlap the provider's sessions.
3. From there the job goes on as in P15.T23.

**Tests:** a booking inside a free time; outside it, overlapping another job, or longer than the free time is refused; the rest of the path as in T23.

---

### - [x] P15.T25 — Messages between a customer and a unit; a contact on offers

**Read:** docs/08 (privacy); docs/11 (2026-12-20, contact); `members.MemberPrivate`, `privacy` (export, deletion).
**Files:** `apps/market/` (`Conversation`, `Message`; views; templates), `apps/members/` (the contact to show, inside the encrypted private data; the switch on the member), `apps/privacy/`, the menu, the permission matrix, tests

**Do:**
1. **"Ask the provider"** on every offer page starts or continues a conversation between the member and the unit. The unit's workers answer from the Work page; members see their conversations under Me. Only the member and the unit's workers can read it. Each new message is a notification.
2. **A contact on offers:** in My account, a member may write a phone number or email "to show on my offers" (stored encrypted with the other personal data, HF-14) and switch it on. Offer pages show it, to logged-in members only, for the workers who switched it on.
3. Messages are in the data export; deleting the account removes their text.

**Tests:** only the two sides read a conversation; others get "not found"; the contact is shown only when switched on and only to members; the export contains the messages and the contact; deletion removes them.

---

### - [x] P15.T26 — A service's inputs are ordered when a job or a session is agreed

**Read:** docs/04 section 8; `market.services.explode`, `_request_input`, `PurchaseNeed`.
**Files:** `apps/market/` (`InputRequest`: `job` and `slot` beside the production order; services; the Work page), tests

**Do:**
1. When a job is agreed, its inputs are requested: the hourly rows × the hours, plus the once-per-job rows. When a session gets its first booking, the session's inputs are requested.
2. As for products: an input made by another unit becomes an input request to that unit (for a product, a batch there; for a service, a job for that unit with no UNIQ, HF-5, whose worker records the hours when it is handed over); an input bought outside goes on the unit's purchase list for the trade fund; a free input asks the member who provides it.
3. Cancelling the job, or the session losing its last booking, cancels the requests not yet delivered.

**Tests:** a job with an outside input puts it on the purchase list; one with an input of another unit makes a request there; cancelling gives them back; a session's inputs are requested once.

---

## Easier for everyone (owner's request, 2026-12-25)

The owner asked for pages that people with little computer experience can use: they sign up, enter their work and enter their hours without help, see only what they need, and every harder field has a hint in simple words with an example. No feature may be lost. His decisions are in docs/11 (2026-12-25); the everyday words are in docs/10. **The first pages (T31 to T34) are shown to the owner before T35 starts.**

### - [x] P15.T27 — A random checker's "no" to hand-typed hours is final

**Read:** docs/06 section 3; docs/11 (2026-12-20 and 2026-12-25); `tickets.confirm`, `units.services` (hand hours), `votes.services.finish`.
**Files:** `apps/tickets/confirm.py`, `apps/tickets/briefs.py`, `apps/units/services.py`, docs/05, docs/06, tests

**Do:**
1. When one of the two checkers of an `hours_check` says no, the hours are not paid and no panel is drawn. The petition right stays.
2. A checker who did not answer has not said no: when only silence is counted, a panel looks at the hours, as before.
3. The worker is told why, that they may send the hours again with a better description, and until when a petition may be started.
4. If a petition leads to a vote of all members and they say yes, the hours are paid (in the open month, when their own is closed).

**Tests:** one no rejects without a panel and starts the petition time; two silent seats still go to a panel; a won vote pays the rejected hours once.

---

### - [x] P15.T28 — Mediators read the messages of the disagreement

**Read:** docs/08; docs/privacy/data_map.md; `market.conversations`, `tickets.mediation`.
**Files:** `apps/market/conversations.py`, `apps/tickets/mediation.py`, `apps/tickets/views.py`, the mediation page, the conversation pages, `apps/market/templates/market/my_orders.html`, docs/08, the data map, the privacy notice, tests

**Do:**
1. While a mediation runs, its mediators may read (never write) the messages between the two sides: the conversation about the offer the disagreement names, or, if it names none, every conversation between the two sides. When the mediation ends, they can no longer read them.
2. Both sides are told: on every conversation page, and on the mediation page.
3. An order, booking or job with a problem has a link "Ask for help with this disagreement" that fills in the other side and the offer.

**Tests:** a mediator reads the conversation and cannot write in it; a member who is no mediator, a replaced mediator and a mediator of a finished mediation cannot read it; a conversation with a third unit stays closed.

---

### - [x] P15.T29 — Needed things that last, and things needed every month or year

**Read:** docs/04 sections 5, 6 and 8; docs/11 (2026-12-25); `catalogue.services` (add_input, recompute, preview), `market.services` (explode, request_service_inputs, _make_request).
**Files:** `apps/catalogue/` (OfferInput: `rhythm`, `lasts_for`; services, engine data, open data), `apps/market/` (model `RunningSupply`; `InputRequest.supply`; `supplies.py`; the Work page), docs/04, docs/06, the data map, tests

**Do:**
1. A needed thing is needed **every time** (each hour, session or batch, or once per job, as before), **lasts for several** jobs until it is finished, or is needed **once a month** or **once a year**.
2. **Its share is in the price:** the thing divided by the work it is for. For a lasting thing that is the number of jobs (or hours, sessions, batches) one lasts; for a monthly or yearly thing the work the provider expects in that time. The share does not move with demand (HF-3). Things bought outside stay with the trade fund: their share is shown in euros and never becomes UNIQ (HF-4).
3. **Asking for it:** a lasting thing is asked for with the first work that needs it, and again after "It is finished"; a monthly thing with the first work of a calendar month; a yearly thing with the first work, and again twelve months later. One thing serves all offers of the unit that need it.
4. **"It is finished"** on the unit's Work page: a new one is asked for (at once when agreed work needs it), and the number is corrected from the real use. "It broke or was lost" asks for a new one without correcting.
5. When the real work of the last months is very different from what was expected (`governance.plausibility.deviation`, for `governance.plausibility.months` months), the unit's contact person is told and can take the real number with one press.
6. When all the work that needed a thing is cancelled before it was handed over, the request is cancelled too.

**Tests:** the shares in the price of a job, a session and a batch; the price does not change when fewer people order (`test_hf03_a_monthly_thing_does_not_move_with_demand`); a second job does not ask again; finished asks again and corrects; two offers share one monthly thing; a job in the next month asks anew; cancelling the only job cancels the request; a notice after two months far from the estimate.

---

### - [x] P15.T30 — Units look for people; a second unit needs a reason

**Read:** docs/06 section 2; docs/11 (2026-12-25); `units.services` (open_unit, request_to_join), `logistics.geo`.
**Files:** `apps/units/` (model `PeopleWanted`; `finding.py`; services, views, forms, pages), `apps/market/needs.py` and `needs.html`, `apps/testworld/work.py`, docs/06, the permission matrix, tests

**Do:**
1. A unit's responsible or council can say **"We are looking for people"**: for what, how many, hours a week, a few words. It is shown on the unit's page, on the list of units and on the needs board, and it ends by itself when enough people were taken in. It only informs (HF-10); who joins is decided as before (HF-20).
2. **Suggestions** for a person who wants to offer something: units that look for people for the same work, near first; and for something physical, units nearby that already make it.
3. **A second unit needs a reason:** a member who already works in a unit says why the work cannot be done there (another town, other people, free for everyone, the others there do not want it, or their own words). It is written in the audit record. Then it opens as before.
4. Whoever asked to join is told the answer.

**Tests:** only the unit's editors post; a post closes when enough people joined; the suggestions put units looking for the same work first and leave out units far away for physical things; a second unit without a reason is refused and with one opens; the answer to a join request is a notification.

---

### - [x] P15.T31 — The warm look, five places, the home page that asks

**Read:** docs/10 (the everyday words); docs/11 (2026-12-25); `templates/base.html`, `static/css/unicorn.css`.
**Files:** `templates/base.html`, `templates/partials/`, `static/css/unicorn.css`, `static/js/unicorn.js`, `static/fonts/`, `static/icons/`, `apps/core/` (ui tags, `waiting.py`, views, home, the place pages, "Everything in Unicorn"), THIRD_PARTY.md, docs/09, docs/10, tests

**Do:**
1. Warm and friendly: cream background, warm green for the one thing to press, orange as an accent, round cards, small pictures, large letters. Contrast at least 4.5:1, the keyboard focus always visible, everything still works at phone width and without JavaScript.
2. **Five places:** Home, Market, My work, Decide, Me; at the bottom on a phone, at the top on a computer. Every other page is one step behind one of them, with a line that explains it, and on one page "Everything in Unicorn" with a search field.
3. **The home page** first shows what waits for the member (jobs, hours, votes, payments, messages, one list from every app), then four big buttons, then the coming days. The rest is under "Show more".
4. The home page shows the account balance in one short line, "Account balance: 3.25 UNIQ". No circles or clocks for hours, and no sentence around it (owner, 2026-12-25).
5. One way to draw a field: a large label, a hint in simple words, an example, the error next to the field.

**Tests:** the five places on every page; visitors see no member links; every page of the old menu is on "Everything in Unicorn"; the home page lists what waits; the accessibility tests.

---

### - [x] P15.T32 — Joining in small steps

**Read:** P01.T01, P01.T03, P01.T05; `members.views.join_about`, allauth's sign-up pages.
**Files:** `templates/account/`, `templates/mfa/`, `apps/members/` (forms, views, pages), `apps/core/countries.py`, `apps/testworld/joining.py`, tests

**Do:**
1. Joining shows its steps: email, code, how others see you, about you (private), the contract, what happens next. The email is confirmed with a code typed on the same page.
2. Countries are chosen from a list; the currency follows the country and can be changed. Each question says why it is asked.
3. The contract shows one line in simple words above each part; the full text counts and every part is still ticked.
4. "What happens next" shows what is done and what is missing, the member number to give to others, and "Prepare your work now".

**Tests:** the whole way from the email to the contract; a wrong country is refused; under 18 is refused; the test world still joins.

---

### - [x] P15.T33 — "Offer my work": one guided path

**Read:** P15.T20, T22, T29, T30; docs/11 (2026-12-25).
**Files:** `apps/catalogue/` (model `WorkDraft`; `offering.py`; forms, views, pages), `apps/privacy/exporters.py`, the data map, the permission matrix, tests

**Do:**
1. Small steps, one question at a time, each with hints and examples: what is it; where will you do it (a unit you have, one that looks for people, or a new one); how do people get it; how long does it take; what do you need; look and publish. The answers are kept, so a person can stop and go on later.
2. A person who works alone gets the unit made by itself, named after them, when they publish. A new unit is offered last, and with the reason of T30 when they already have one.
3. **Before they are verified** people may fill in everything. Nobody else sees it, and nothing is opened or published (HF-13). When they are verified they are told, and press "Publish".
4. The recipe page of an existing offer uses the same form for needed things.

**Tests:** a new person walks the path and has an offer in the market; an unverified one cannot publish and can after verification (`test_hf13_a_draft_before_verification_publishes_nothing`); the existing unit is used by default; the price on the last step is the price after publishing; a problem on publishing leaves nothing half-made.

---

### - [x] P15.T34 — My work, and entering hours

**Read:** docs/06 sections 3 and 4; P15.T21, T23; `units.views.my_hours`, `market.views.unit_work`.
**Files:** `apps/units/` and `apps/market/` (the place "My work", my hours, the Work page), tests

**Do:**
1. **My work** lists what to do now and next in all the member's units, each with its one button.
2. **Enter my hours** shows the work that is waiting for its hours (jobs, sessions, batches, work for other units, social work, the timer) and asks "How long did it take?" with hours and quarter hours to choose.
3. The unit's Work page shows only parts that have something in them; the rest is under "Show more".
4. Hours are written "2 h 30 min" and days "Fri 25 Dec", never as minutes and numbers.

**Tests:** a job, a session and a batch get their hours from the same page and the member comes back to it; empty parts are not shown; the hours rules of T21 still hold.

---

### - [x] P15.T35 — All other pages: everyday words, less at once, hints

*The owner has seen T31 to T34 and agreed (2026-12-25). The pages for running the platform (the admin, the operator's pages, the test world) stay as they are.* Every other page gets the everyday words of docs/10, the main thing first with the rest under "Show more", and hints with examples for the harder fields. That includes the pages of the login library: logging in with a face or a finger, recovery codes, email addresses, logging out. A test looks for the book's words on the pages (`apps/core/tests/test_everyday_words.py`).

---

### - [x] P15.T36 — Change an offer, or take it out of the market

**Read:** P15.T33; docs/06 section 4; docs/11 (2026-12-25).
**Files:** `apps/catalogue/` (services, `offering.py`, forms, views, pages), `apps/market/` (what is agreed already), `apps/units/` (the page of a workplace), the permission matrix, tests

**Do:**
1. **Change it.** Who may edit an offer sees its answers as in the last step of "Offer my work", each with "Change": the words, how people get it, how long it takes, what is needed. The name and what it is counted in belong to the item and stay.
2. The price is worked out again by the value engine (HF-3). What is ordered, booked or agreed keeps its price and its times: the length, the number of people and the place of sessions can only be changed when no booked date is open; dates that nobody booked follow the change.
3. **Take it out of the market.** Nobody can order it any more; what is agreed is done and paid. Members with a standing order for it and workplaces that need it are told. "Put it back" checks everything again, like publishing.
4. A workplace that makes things can change when it works (when somebody orders, all the time, in some months, once).

**Tests:** a change of the time gives a new price for new orders and keeps the old one for agreed jobs (`test_hf03_a_changed_offer_keeps_the_price_of_what_is_agreed`); booked sessions keep their length; an offer out of the market cannot be ordered and can be put back; only editors reach the pages.

---

### - [x] P15.T37 — A login counts for 15 minutes

**Read:** docs/08 section 3; P01.T09; docs/11 (2026-12-25).
**Files:** `apps/core/decorators.py`, `apps/members/tests/test_sensitive.py`

**Do:** `sensitive_action` lets somebody pass who logged in, or answered the extra check, within the last 15 minutes. The pages of the login library (face or finger, recovery codes, email address) still ask for the extra check itself.

**Tests:** a fresh login opens a sensitive page for 15 minutes, then the extra check comes; the extra check counts for another 15 minutes; adding a passkey still asks for it.

---

### - [x] P15.T38 — Who helps with a disagreement lands on the right page

*Found while the pages under "Decide" were rewritten for P15.T35.*

**Read:** P06.T09; P15.T28; docs/05 section 9.
**Files:** `apps/tickets/` (mediation, confirm, draw, briefs, views, the page of a mediation), tests

**Do:**
1. A member who is drawn as a mediator got a message that led to the page with "Yes" and "No". One "no" there ended the mediation at once and passed it on to a panel. The message now leads to the page of the two sides, and nobody can say yes or no in a mediation.
2. A mediator can say "I cannot help here" on that page. Somebody else is drawn for the time that is left, and can read and write like the others (before, the new member was not let in). When nobody helps any more, a panel decides.
3. The check question about a problem with an order offers the words of the market as answers, so that only one of them is right.

**Tests:** the message leads to the two sides and a vote changes nothing; the member drawn instead can open the page and write the agreement; after the last mediator stepped back the matter goes on; the question about a problem has three different answers.

---

### - [x] P15.T39 — Looking at "Leave Unicorn" changes nothing

*Found while the pictures of all pages were taken (P15.T35).*

**Read:** P01.T08; P03.T05; P08.T11; P13.T03.
**Files:** `apps/members/services.py`; what leaving does in `apps/units/`, `apps/bodies/` and `apps/tradefund/`; a migration in `apps/units/`; `apps/core/tests/test_every_page.py`; tests

**Do:**
1. "Leave Unicorn" and "Delete my account" ask every app what has to be finished first (`LEAVE_CHECKS`). Three of these checks did not only answer: they ended the member's places in all workplaces, passed on their turns, and ended their keeping of euros. So whoever only opened one of the two pages lost their workplaces, and nothing was written down about it. A check now only answers. What happens when somebody leaves is in a list of its own (`LEAVE_STEPS`), and only `leave()` goes through it.
2. A migration gives back what was lost this way: a place that ended without "unit.worker_left" in the records, of a member who has not left Unicorn, with the turn as contact person and in a union when nobody took it over.
3. The list of topics shows the newest first again, and two other lists that also count something keep their order. (Counting switched the usual order off; P15.T34, P15.T35.)

**Tests:** opening the two pages changes nothing, and leaving still does all of it; no plain page writes into the database when somebody opens it, apart from rows that are made when they are first needed; the migration gives back what was lost and brings nobody back who wanted to go; a list that is cut into pages without a fixed order fails the tests.

---

## Acceptance check for phase 15

1. Staging and production run over HTTPS on the Virtualmin box, with static files, cron, email and backups.
2. A release goes to staging, passes the tests on MariaDB, and then goes to production. A failed release rolls back by itself.
3. The uptime check emails the operators when `/healthz` fails.
4. `launch_check` shows no FAIL.
5. `scripts/hf_coverage.py` shows no MISSING, and `make check` runs it.
6. Add a line to PLAN.md "Progress".

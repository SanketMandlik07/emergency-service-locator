# Emergency Service Locator 2.0

A Flask application for finding nearby emergency facilities using browser geolocation, Leaflet/OpenStreetMap, and live OpenStreetMap Overpass data. It includes account registration, a private emergency-contact list, an admin-managed local service directory, and a clearly labelled SOS simulation.

> **Safety notice:** This is an academic demonstration, not an emergency dispatch system. The SOS feature only records a “simulated, not sent” event in the signed-in account. It does not notify police, ambulance, fire services, contacts, or any third party. Call the local emergency number directly in a real emergency.

## Project layout

- `app.py` contains the existing SQLAlchemy models, Flask routes, app factory, and the module-level `app` used by `gunicorn app:app`.
- `templates/` contains the shared layout, login, registration, dashboard, profile, and admin pages.
- `static/` contains the responsive styles and the Leaflet/map and SOS browser interactions.
- `tests/test_app.py` exercises registration, login, authentication, contacts, nearby-service results, SOS simulations, and admin access.
- `Procfile` declares the same Gunicorn entry point used for deployment.

## Features

- Email and password registration/login with Werkzeug password hashing and Flask sessions.
- Server-side field validation, CSRF protection on form and JSON POST requests, and per-IP rate limits for login, registration, nearby search, and SOS simulation.
- SQLite persistence through SQLAlchemy for users, emergency services, emergency contacts, and SOS simulation records.
- Browser geolocation is requested only after the user selects it. Permission denial, unsupported browsers, timeout, and API error states are shown.
- Leaflet map with OSM tiles, distinct category markers, distance-sorted Overpass results, address/phone when mapped, and navigation-ready marker popups.
- Search for hospitals/clinics, police, fire, and ambulance facilities within a selected radius. Distances use the Haversine formula. Data provenance and possible OSM incompleteness are shown.
- Add, edit, delete, and call saved emergency contacts.
- Profile updates, private activity history, and an admin-only user/service directory dashboard.
- SOS confirmation and history; the stored coordinates and clear not-sent status are visible only to the user and authorized admins.

## Requirements and local setup

Python 3.10+ is recommended. In VS Code, open this folder, create a terminal, and run in PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Configure a persistent secret for sessions and an admin account before starting:

```powershell
$env:SECRET_KEY = python -c "import secrets; print(secrets.token_hex(32))"
$env:ADMIN_EMAIL = "admin@example.com"
$env:ADMIN_PASSWORD = "replace-with-a-unique-password-of-at-least-12-characters"
python app.py
```

Open <http://127.0.0.1:5002>. To run without an admin account, leave `ADMIN_EMAIL` and `ADMIN_PASSWORD` unset. If provisioning an admin, set both variables; the app fails explicitly if only one is set or the password is too short. These example values are instructions, not credentials—do not put real passwords in source control.

For browsers requiring a secure origin to grant geolocation, use `localhost` during development. Production uses HTTPS.

## Database

The default database is `instance/emergency_locator.db`, created automatically on startup. It is excluded from Git. Set `DATABASE_URL` to use another SQLAlchemy database. For example, on a platform with PostgreSQL:

```text
DATABASE_URL=postgresql://user:password@host:5432/database
```

The app supports Render's `postgres://` URL form by normalizing it to `postgresql://`. `db.create_all()` creates missing tables; schema changes for a long-lived deployment should use a migration tool such as Flask-Migrate/Alembic before evolving the models.

## Tests

```powershell
python -m unittest discover -s tests -v
```

The suite covers registration/password hashing, login/logout, validation, contact CRUD, SOS persistence and saved-contact association, coordinate validation, nearby search behavior with the external Overpass response mocked, admin authorization, and CSRF rejection. Real browser geolocation, external CDN rendering, and public Overpass availability require manual/integration checks and are not represented as automated test coverage.

## External data and location privacy

- Map tiles: OpenStreetMap tile service; comply with its tile usage policy and attribution requirements.
- POI lookup: the public Overpass API at `https://overpass-api.de/api/interpreter`; it may throttle requests or be unavailable. Override `OVERPASS_URL` to use another compatible instance. No API key is required.
- Browser coordinates are used for search in the current page and are not stored by the search route. They are sent to the app only when a user confirms SOS simulation, and then stored with the simulation record. The public Overpass endpoint necessarily receives the search query coordinates.
- OSM data may be incomplete or stale. Verify facilities and phone numbers independently; no facility is invented to fill gaps.
- Leaflet, Bootstrap, and Font Awesome load from CDNs. An internet connection is needed for these resources and live map/search functionality.
- There is no OTP flow in this version. Do not enable phone verification until a real SMS provider, delivery/error handling, abuse controls, and provider credentials have been configured using environment variables.

## Security and production configuration

Set a long random `SECRET_KEY` and keep it outside Git. Set `COOKIE_SECURE=true` behind HTTPS so session cookies are marked Secure. The app enables HTTP-only and SameSite=Lax session cookies by default and enforces a 1 MiB request-body limit.

The built-in rate limiter uses in-memory storage, suitable only for a single-process demo. Configure a shared Redis-backed storage before running multiple production workers. Do not expose debug mode. The code does not claim emergency service dispatch or real alert delivery.

## GitHub

GitHub hosts the source code; it does not run the Flask server. From this folder, after reviewing the files and confirming no `.env`, private database, passwords, or personal data are staged:

```powershell
git init
git add .
git status
git commit -m "Build Emergency Service Locator 2.0"
git branch -M main
git remote add origin https://github.com/YOUR-USERNAME/YOUR-REPOSITORY.git
git push -u origin main
```

Create an empty repository on GitHub first and replace the example remote with your own. Never commit your local database, session secret, admin password, virtual environment, or real user/contact data. `.gitignore` covers common private/generated files.

## Render deployment

1. Push the reviewed source to GitHub.
2. In Render, choose **New → Web Service** and connect the repository.
3. Use **Build Command** `pip install -r requirements.txt` and **Start Command** `gunicorn app:app`.
4. Configure `SECRET_KEY` with a random value, `COOKIE_SECURE=true`, and `ADMIN_EMAIL`/`ADMIN_PASSWORD` as Render environment variables (not in the repository).
5. Add a persistent disk if using SQLite, mount it at a persistent path, and set `DATABASE_URL=sqlite:////mounted/path/emergency_locator.db`. Render's ephemeral filesystem loses SQLite changes on restart/redeploy.
6. For a multi-instance deployment or durable production data, attach managed PostgreSQL and set `DATABASE_URL` to its internal connection string. Configure Redis/shared limiter storage before scaling to multiple workers.
7. Deploy, open the HTTPS URL, create a normal user, test admin access, and check nearby search and the displayed SOS wording.

`Procfile` is included for platforms that use it, but explicitly set the Render start command as above. Render hosts the running service; GitHub remains the source-code host. No API credentials are required for public Overpass, and no credentials are included in this repository.

## Screenshots

Add your own screenshots here after running the application. Avoid including real location, contact, or account details.

## Suggested roadmap

1. Add database migrations and PostgreSQL CI coverage.
2. Add verified service data quality/admin review workflows and automated stale-entry checks.
3. Add a tested, opt-in SMS provider integration with explicit user consent, delivery status, and no hard-coded OTP.
4. Add stronger account lifecycle controls (password reset, email verification, audit retention policy).
5. Add browser-based responsive/keyboard accessibility testing and API integration checks against a controlled Overpass-compatible fixture.

## Interview explanation

The app uses Flask route handlers and SQLAlchemy models, stores password hashes rather than passwords, and protects POST routes with CSRF tokens and rate limits. The browser asks for geolocation only after a user action. The backend validates coordinates and queries Overpass for real OSM amenities; it calculates distances with Haversine and returns provenance instead of presenting placeholder distances. SOS is intentionally modeled as a persisted simulation with an explicit `simulated_not_sent` state. Admin-only routes use role checks, while contact queries and mutations are constrained to the authenticated user. External services can fail, so search reports an unavailable state rather than inventing results.

## Author

Student project by Sanket Mandlik. Add your portfolio and contact links here when ready.

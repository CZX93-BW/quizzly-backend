# Quizzly Backend

Local Django REST Framework backend for quizzes generated from YouTube videos.
The project is under development. It provides configuration, a custom user,
the Django admin, public registration, login with JWT cookies and token refresh.
Logout and quiz generation are not implemented yet.

## Requirements

- Python 3.11 (local setup uses 3.11.9)
- FFmpeg and ffprobe available on PATH
- Node.js 24 for the planned yt-dlp YouTube integration
- A Gemini API key will be needed for quiz generation, not for the current tests

The frontend is provided separately and must remain unchanged. There is no Docker
or public deployment setup. The application is intended to run locally.

## Windows CMD setup

Run these commands from the backend directory:

```cmd
py -3.11 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install torch==2.15.0+cpu --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements.txt
python -m pip check
```

`requirements.txt` records the packages installed in the Windows development
virtual environment. The pinned CPU build of PyTorch comes from its separate
package index and must be installed first. These pins include test and lint tools.
Imports and dependency resolution have been checked; full audio transcription
and quiz generation will be verified when those features are implemented.

Install FFmpeg if it is missing:

```cmd
winget install --name "FFmpeg (Essentials Build)" --exact --source winget
```

Restart VS Code after installation, then verify:

```cmd
ffmpeg -version
ffprobe -version
node --version
```

## Local configuration

Create `.env` with a randomly generated Django secret. The command deliberately
fails if `.env` already exists so that it cannot overwrite local configuration.
The secret is written directly to the file without being displayed:

```cmd
python -c "from pathlib import Path; import secrets; text = Path('.env.example').read_text(encoding='utf-8'); Path('.env').open('x', encoding='utf-8').write(text.replace('DJANGO_SECRET_KEY=', 'DJANGO_SECRET_KEY=' + secrets.token_urlsafe(64), 1))"
```

The example configuration uses `http://127.0.0.1:5500` as a prospective frontend
origin. Set `CORS_ALLOWED_ORIGINS` to the exact local origin when connecting the
frontend. Use `127.0.0.1` consistently for both applications; do not mix it with
`localhost`. Multiple allowed origins can be separated by commas.

State-changing `/api/` requests must provide an `Origin` matching this list
exactly, or a matching `Referer` when `Origin` is absent. Missing, foreign and
`null` origins return HTTP 403 before the view runs. This also applies to login
and registration. Browsers supply these headers automatically; direct clients
such as Postman must send `Origin: http://127.0.0.1:5500` (or your configured
origin). The unchanged frontend does not need a CSRF token header. This origin
check complements CORS; CORS alone does not prevent state-changing requests.
Django admin retains Django's session authentication and CSRF protection.

Leave `GEMINI_API_KEY` and `GEMINI_MODEL` empty for now. Never commit `.env`,
database files, model weights or downloaded audio. No Gemini client is created
by the current application startup or tests.

## Database and admin

The custom user is configured before the first database migration.

```cmd
python manage.py check
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 127.0.0.1:8000
```

Open http://127.0.0.1:8000/admin/ and sign in using the locally created account.
The root URL currently returns 404; no homepage is implemented by this backend.
Stop the development server with Ctrl+C.

## Checks

```cmd
python manage.py test
python manage.py makemigrations --check --dry-run
python -m ruff check .
python -m ruff format --check .
```

Tests use a separate test database and make no YouTube or Gemini requests. The
tests cover account persistence, admin access, registration, login cookies,
invalid tokens, account changes and API origin checks. Protected test routes
exist only in the test URL configuration, not in the application API.

The frontend integration, media pipeline and remaining API will be documented
as they become available. No saved game progress endpoint is part of the backend scope.

## Registration

`POST /api/register/` accepts a JSON object with `username`, `email`, `password`
and `confirmed_password`. Success returns HTTP 201 with:

```json
{"detail": "User created successfully!"}
```

The username must contain at least three characters and pass Django's username
validation. Email addresses are normalized to lowercase; existing addresses are
checked without case sensitivity. Passwords must match their confirmation and
contain at least six characters, an ASCII uppercase letter, an ASCII lowercase
letter and an ASCII digit. Line breaks are not accepted. Passwords are hashed;
they are not trimmed, returned or stored as plain text.

These password requirements match the provided frontend. They also apply to
Django's password-validation interfaces, including admin password forms and
`createsuperuser`. Existing account passwords are not changed. This local
project does not add the separate default eight-character or common-password
checks. Invalid registration data returns HTTP 400 with field errors. An
insert-time uniqueness conflict returns a general validation error.

Registration neither sets auth cookies nor logs the user in. There are no
outbound API calls in this endpoint or its tests.

## Login and cookie authentication

`POST /api/login/` accepts JSON containing `username` and `password`. Success
returns HTTP 200:

```json
{
  "detail": "Login successfully!",
  "user": {"id": 1, "username": "sample_user", "email": "sample@example.test"}
}
```

Invalid credentials and inactive accounts return the same HTTP 401 message.
Missing or empty required fields and malformed JSON return HTTP 400. Existing
invalid cookies do not prevent a new login. Tokens are never returned in JSON.

The `access_token` cookie lasts 15 minutes; `refresh_token` lasts one day.
Both are host-only, HttpOnly, SameSite=Lax cookies with path `/api/`. Secure is
disabled because this application runs over local HTTP. Login responses use
`Cache-Control: no-store`. These settings are intended for local use only.

Protected API views use the access cookie. Authorization headers and Django
admin sessions do not authenticate these views. Tokens are rejected after
expiration, account deactivation, password changes or an `auth_version`
increment. The refresh token is recorded for the upcoming logout blacklist.
Full frontend authentication remains to be verified once logout is available.

## Token refresh

`POST /api/token/refresh/` uses the `refresh_token` cookie and accepts an empty
request body or `{}`. Success returns HTTP 200 with `{"detail": "Token refreshed"}`
and replaces only the access cookie. The refresh token and its original expiry
remain unchanged. No token is returned in JSON.

A missing, invalid or expired access cookie does not prevent refresh. The
refresh token must be valid, unexpired and absent from the blacklist. Account
activity, password state and `auth_version` are checked again. Invalid or
missing refresh credentials return HTTP 401. Tokens supplied in a JSON body or
Authorization header do not replace the required cookie. The origin requirement
also applies to this endpoint, including requests without a body.

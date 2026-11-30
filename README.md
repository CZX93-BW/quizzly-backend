# Quizzly Backend

Local Django REST Framework backend for quizzes generated from YouTube videos.
The project is under development. This initial version provides configuration,
a custom user model and the Django admin. Authentication API endpoints and quiz
generation are not implemented yet.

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
frontend. CORS configuration does not itself implement cookie authentication or
CSRF protection for the future API. Django admin uses Django's session and CSRF
protection. API routes are currently empty and default permissions are closed.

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
initial tests cover password hashing, email uniqueness, the initial token
revocation counter and admin access. `auth_version` only stores the counter at
this stage; token issuance and revocation will be implemented with the auth API.

The frontend, media pipeline and complete API will be documented as they become
available. No saved game progress endpoint is part of the backend scope.

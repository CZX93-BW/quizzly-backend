# Quizzly Backend

Local Django REST Framework backend for quizzes generated from YouTube videos.
The backend provides JWT cookie authentication, owned quiz management and
quiz editing in the Django admin. Quiz creation combines yt-dlp, FFmpeg,
local Whisper transcription and Gemini generation.

## Requirements

- Python 3.11 (local setup uses 3.11.9)
- FFmpeg and ffprobe available on PATH
- Node.js 24 for the yt-dlp YouTube integration
- A Gemini API key and a supported model for quiz generation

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
The complete generation flow has been checked with a short real video through
the unchanged frontend. Quiz creation, retrieval, playing, editing and deletion
were verified manually. Edited titles and descriptions remained after reload.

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

The example configuration uses `http://127.0.0.1:5500` as the frontend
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

Set `GEMINI_API_KEY` and `GEMINI_MODEL` in `.env` before creating quizzes.
They may remain empty for the offline test suite. Never commit `.env`, database
files, model weights or downloaded audio. Startup makes no Gemini requests.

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

## Provided frontend

Keep the backend server running. In a separate CMD terminal, change to the
parent directory containing `quizzly-backend` and clone the provided frontend
once:

```cmd
git clone https://github.com/Developer-Akademie-Backendkurs/project.Quizly.git quizzly-frontend
py -3.11 -m http.server 5500 --bind 127.0.0.1 --directory quizzly-frontend
```

For later starts, run only the server command from that same parent directory.
Open http://127.0.0.1:5500/pages/login.html and register or sign in. Both server
terminals must remain open. The frontend source is not modified.

The provided frontend can request `/api/quizzes/null/` when using
"Back to overview". This returns 404, followed by a successful quiz-list request;
the overview remains accessible. No backend alias is provided for `null`.

## Checks

```cmd
python manage.py test
python manage.py makemigrations --check --dry-run
python -m ruff check .
python -m ruff format --check .
```

Tests use a separate test database and make no YouTube or Gemini requests.
They cover authentication, ownership, admin editing, quiz CRUD, media errors,
generated content validation and transaction rollback. External processing
uses controlled test doubles; SDK tests use an in-memory HTTP transport.

No saved game progress endpoint is part of the backend scope.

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
increment. Refresh tokens are recorded for logout revocation. Login, automatic
access-token refresh and logout have been checked with the provided frontend.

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

## Logout

`POST /api/logout/` accepts an empty body or `{}`. Success returns HTTP 200:

```json
{"detail": "Log-Out successfully! All Tokens will be deleted. Refresh token is now invalid."}
```

Logout authenticates with the access cookie. If access is missing or invalid,
a valid refresh cookie can authenticate this endpoint instead. This fallback
supports the provided frontend, which does not refresh before logging out.
It is limited to logout; other protected API views still require access.
Without either valid credential, logout returns HTTP 401.

The account's `auth_version` is incremented atomically and all its recorded
refresh tokens are blacklisted in the same database transaction. This signs
out every existing session of that account. Old access tokens fail the version
check immediately; old refresh tokens cannot issue replacements. Other accounts
are unaffected. A fresh login creates a valid session with the current version.

Both cookies are expired on their original `/api/` paths. The response is marked
`Cache-Control: no-store`. The documented wording about deleting tokens refers
to invalidating them; blacklist records remain in the database until cleanup.
Expired outstanding and blacklist records can be removed locally with:

```cmd
python manage.py flushexpiredtokens
```


## Quiz data

Each quiz belongs to one account and stores its title, description, source
video URL and timestamps. Quizzes are ordered newest first; questions are
ordered by their position. Deleting a quiz removes its questions. Deleting
an account removes its quizzes and their questions.

Question positions are unique per quiz and restricted to 1 through 10.
Answer options are stored as JSON and validated as four distinct, nonempty
strings. Direct ORM saves do not automatically run model validation.
The models alone do not enforce exactly ten questions or require the answer
to match an option. Admin forms validate that the answer matches an option.
The generation workflow validates the complete set of ten questions.

## Quiz creation

`POST /api/quizzes/` accepts a JSON object with a YouTube URL:

```json
{"url": "https://www.youtube.com/watch?v=aB_12-cD345"}
```

A valid access cookie and a trusted Origin are required. The request runs
synchronously: the backend validates the URL and provider configuration,
prepares audio, transcribes it locally and requests a quiz from Gemini.
Processing can take several minutes. Keep both local servers running.

Success returns `201` with the saved quiz: `id`, `title`, `description`,
`created_at`, `updated_at`, `video_url` and `questions`. Each of the ten
questions includes `id`, `question_title`, `question_options`, `answer`,
`created_at` and `updated_at`. Existing GET and PATCH responses retain their
previous question fields without question timestamps.

Ownership comes from the authenticated account. Additional submitted fields
cannot override ownership or generated content. Download and inference finish
before the database write transaction begins. The quiz and all questions are
saved together; a failed write leaves no partially created quiz.

Malformed input, rejected video metadata and absent speech return `400`.
Authentication failures return `401`; an untrusted origin returns `403`.
Processing, configuration, local budget, provider and database failures return
`500` with `{"detail": "Quiz creation failed. Please try again later."}`.
Internal provider messages and filesystem paths are not returned to clients.
Handled failures write a diagnostic to the backend terminal. Only fixed
messages, processing categories and sanitized provider status codes are logged;
raw exceptions, transcripts and credentials are excluded.
A provider failure creates no quiz and does not trigger an automatic retry.
The local request budget described below still counts failed provider calls.

## Quiz reads

`GET /api/quizzes/` returns a plain array of the authenticated account's
quizzes, including their ordered questions and correct answers. The newest
quizzes appear first. An account without quizzes receives an empty array.

`GET /api/quizzes/{id}/` returns one owned quiz. Both routes require a valid
access-token cookie and return `401` if authentication fails. Detail requests
return `403` for another account's quiz and `404` for an unknown quiz ID.
Staff and superusers follow the same ownership rules in the API.

## Quiz updates and deletion

`PATCH /api/quizzes/{id}/` accepts a JSON object with `title`, `description`
or both. It returns the complete updated quiz with status `200`. The title
must not be blank; the description may be empty. Invalid values return `400`.
Omitted fields keep their current values.

The frontend may submit the complete quiz object. Only title and description
are writable; IDs, ownership, video URLs, timestamps and nested questions
cannot be changed through this endpoint. Successful updates refresh the
quiz's `updated_at` timestamp while preserving its creation time.

`DELETE /api/quizzes/{id}/` permanently removes the owned quiz and all its
questions. Success returns `204` with an empty body. Other quizzes and user
accounts remain unchanged.

Both endpoints require a valid access cookie and a trusted Origin header
(or the configured Referer fallback). With a trusted origin, missing or
invalid authentication returns `401`. Foreign quizzes return `403`, and
unknown quiz IDs return `404`. An untrusted request origin returns `403`.

`PUT` is not supported. `POST` is available only on the quiz collection;
`POST /api/quizzes/{id}/` is not supported.

## Quiz admin

Existing quizzes and individual questions can be edited in the Django admin.
Quiz titles and descriptions are editable. Questions can be edited inline
within a quiz or through their own editing screen.

Ownership, source URLs, question positions and timestamps are read-only.
Adding or deleting quizzes and questions through the admin is disabled to
preserve the existing quiz structure.


## YouTube URL validation

The generation input validator accepts individual YouTube watch URLs,
`youtu.be` share links, mobile URLs, Shorts, embed URLs and `/live/` video
pages. It normalizes each supported input to an HTTPS watch URL containing
one video ID. Playlist context, tracking parameters and playback offsets
are removed. A standalone playlist or channel URL is rejected.

Only the exact hosts `youtube.com`, `www.youtube.com`, `m.youtube.com` and
`youtu.be` are accepted. URLs with credentials, explicit ports, ambiguous
video IDs or unsupported schemes are rejected. Input is limited to 2048
characters. This is format validation; it does not prove that a video exists
or is available for download.

The validator is used by the creation endpoint, audio workflow and storage
service. Only the normalized URL is stored in the database.


## Temporary audio processing

The audio service normalizes the YouTube URL and reads metadata with yt-dlp
before downloading an audio-only HTTPS format. It explicitly enables Node.js
and uses the installed `yt-dlp-ejs` package. User yt-dlp configuration files
and additional plugins are not loaded, and remote EJS downloads are disabled.

`QUIZ_MAX_VIDEO_SECONDS` defaults to `300` (5 minutes), the current limit for
local use and submission. Set this value to `300` in an existing `.env` file
that still contains the previous limit. Videos lasting exactly 300 seconds
are accepted; longer videos are rejected before audio download, transcription
and Gemini generation. Retrieving YouTube metadata is still necessary to
check the duration. The setting accepts positive integers.
Unknown, invalid or excessive durations are rejected before audio download.
Running, scheduled and still-processing live streams are rejected. Completed
live recordings can be processed when a supported audio format is available.
Videos are never shortened to fit the limit.

The selected format must fit within 100 MiB when its size is known. The
same limit is passed to yt-dlp and checked again on the resulting file.
FFmpeg converts the complete audio into mono, 16 kHz, 16-bit PCM WAV. The
converted format and duration are checked again before transcription.

The primary subprocess timeouts are 60 seconds for metadata, 180 seconds for
download and 60 seconds for conversion. yt-dlp socket operations have a
15-second timeout; download, fragment and extractor retries are disabled.
Commands run without a shell. Tool errors are wrapped in a controlled
exception rather than returned as raw command output.

`prepare_audio(url)` is a context manager. Its yielded path remains valid
inside the `with` block. Temporary metadata, downloaded audio and the WAV
file are removed when that block exits, including when an error is raised.
No media files are stored in the repository or database.

Normal tests mock external process calls and use small local fixtures.
A real YouTube download is a separate manual check; these tests do not
establish that every public video is available to yt-dlp. Audio preparation
is connected to local transcription in the quiz-creation workflow.


## Local Whisper transcription

`transcribe_video(url)` prepares the audio, runs local Whisper transcription
and returns the complete recognized text. Audio and temporary JSON results
are removed after processing, including when transcription fails.
`transcribe_audio(path)` can process an existing local audio file without
deleting the caller's input file.

The default model is multilingual `base`, running on the CPU with four
threads and FP32. Whisper detects the language automatically and transcribes
the original speech; it does not translate it. German quiz generation is
handled separately by Gemini.

Optional `.env` settings are `WHISPER_MODEL` (`tiny`, `base` or `small`) and
`WHISPER_TIMEOUT_SECONDS` (a positive integer, default `900`). No `.env` edit
is needed for the defaults. Processing speed and recognition quality depend
on the model, recording and hardware. A timeout is a processing limit, not a
guarantee that every allowed video finishes within that time.

Whisper downloads the selected model weights when they are first needed and
keeps them in its user cache outside this repository. Prepare the configured
model before the first full run:

```cmd
python manage.py shell -c "from django.conf import settings; import whisper; whisper.load_model(settings.WHISPER_MODEL, device='cpu')"
```

This initial model download needs internet access. Speech recognition itself
runs locally and requires no OpenAI API key. Model weights remain cached;
temporary audio and transcripts do not.

Missing, malformed or empty transcription results are rejected. Recognized
text is not shortened before it is returned. Normal tests replace the external
Whisper process, so they neither download models nor run real inference.
A real transcription check is separate from those tests.


## Generated quiz validation and storage

Generated content must contain a title, description and exactly ten questions.
Each question requires nonempty text, four distinct nonempty answer options
and an answer matching one of those options. Surrounding whitespace is trimmed
consistently. Missing fields, additional fields and incorrect value types are
rejected; generated IDs, ownership and positions are not accepted.

A dedicated JSON schema describes the expected provider response. Local
validation remains mandatory: the schema alone cannot verify correct-answer
membership or factual accuracy. Review generated questions and answers against
the source video; structural validation does not establish factual accuracy.

`parse_generated_quiz(text)` accepts plain JSON and returns validated content.
`save_generated_quiz(owner, video_url, payload)` validates again and saves the
quiz with all ten questions in one transaction. Ownership comes from the caller,
question positions are assigned in order, and the video URL is normalized.
If a database write fails, all new records in that operation are rolled back.

Validation and storage can run independently of Gemini and its credentials.
Their tests use synthetic data.

## Local Gemini request budget

`GEMINI_DAILY_REQUEST_LIMIT` defaults to `2` during development. A reservation
is stored in `.local/gemini_usage.sqlite3` before a request is sent. Failed
requests also consume their reservation. Restarting Django or rolling back
quiz creation does not reset this counter. The allowance is shared across
local accounts and models and resets on the next Europe/Berlin calendar day.
Concurrent reservations cannot exceed the configured limit.

For additional manual checks, set `GEMINI_DAILY_REQUEST_LIMIT=10` in `.env`.
The example retains the conservative limit of two attempts per day. Raising
the limit preserves already counted attempts.

The ledger contains only dates and attempt counts and is ignored by Git.
Keep it between runs. If it cannot be read or written, requests are blocked.
Automated tests use temporary ledgers and do not consume the live allowance.

Set `GEMINI_DAILY_REQUEST_LIMIT=0` explicitly to disable this local development
limit for normal use. Google's own project quotas still apply. This setting
controls a local request budget, not the Google billing tier. The Gemini
adapter applies this guard before every generation request.

## Gemini quiz generation

Set `GEMINI_API_KEY` and `GEMINI_MODEL` in your local `.env` file. The adapter
uses the Gemini Developer API through the pinned `google-genai` SDK. Its
example configuration selects `gemini-3.5-flash-lite`, with structured JSON output and a
low thinking level. No Google account subscription is required for a model
available in your project's free API tier; check access and quotas in AI Studio.
Never commit a real key. Changing `.env.example` does not change `.env`.

The adapter receives the Whisper transcript and requests German quiz content.
The system instruction treats the transcript as source material and asks the
model to preserve uncertainty in claims or rumors. Local validation still
checks the complete response before it can be saved. Factual accuracy and
language quality require review; JSON validation cannot guarantee them.

`GEMINI_TIMEOUT_SECONDS` is set to `120` in `.env.example`, matching the
manually checked local setup. The settings fallback is `60` when the variable
is absent. This limit applies to the Gemini request, not the complete video
processing workflow. Transcripts exceeding
`GEMINI_MAX_TRANSCRIPT_CHARS` (default `100000`) are rejected, not shortened.
The output budget is 8192 tokens. Only a single, completed candidate is
accepted. Empty, blocked, incomplete or invalid responses fail without a
second generation attempt. SDK retries, automatic continuation and automatic
function calling are disabled. The client is closed after each attempt.

Automated tests run the real SDK against an in-memory HTTP transport. They
make no Google requests and use synthetic credentials and temporary ledgers.
No live smoke test runs as part of the test suite. The creation endpoint
calls this adapter after transcription and stores only validated results.

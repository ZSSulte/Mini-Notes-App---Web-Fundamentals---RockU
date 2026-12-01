# Mini Notes App

A full-stack note-taking web application built with **React (Vite)**, **Python (Flask)**, and **PostgreSQL**. It combines a session-cookie web UI (Phase 1) with a stateless, JWT-authenticated JSON REST API, a frontend `fetch` API Explorer, and a SOAP XML endpoint (Phase 2).

## Features

### Phase 1 (Session-Based Web UI)
- **Session-Based Authentication:** User registration, login, and logout powered by Flask `HttpOnly` session cookies (`SameSite=Lax`) and `werkzeug.security` password hashing.
- **Notes Management (CRUD):** Create, view, search, edit, and delete personal notes scoped strictly to the authenticated user via `/api/web/notes`.
- **Database Security:** All PostgreSQL queries use `psycopg2` parameterized placeholders (`%s`), and database/session secrets are isolated in `DBcredentials.env` (excluded via `.gitignore`).

### Phase 2 (Token-Authenticated REST API, Fetch Client & SOAP)
- **JWT Bearer Authentication:** Stateless HS256 JWT issuance via `POST /api/auth/token` (and `/api/login`) validated through the `Authorization: Bearer <token>` header.
- **RESTful Notes & Contact API:** Full JSON CRUD endpoints (`/api/notes`, `/api/notes/<id>`) and contact submission (`POST /api/contact`) sharing the same PostgreSQL data layer.
- **Token-Protected Account & Admin Feedback Management:** Account profile/password updates (`PUT /api/users/<id>`) and admin-only Feedback Inbox viewing and deletion (`GET /api/feedback`, `DELETE /api/feedback/<id>`).
- **Admin REST API Explorer (`fetch`):** Dedicated frontend client (`ApiExplorer.jsx`, accessible to admin accounts from the sidebar) that exchanges credentials for a JWT and fetches notes via JavaScript `fetch()`.
- **SOAP Comparison Endpoint:** `POST /soap` accepts an XML SOAP envelope (`<GetNote>`) with a Bearer token and returns the matching note formatted as XML (`<GetNoteResponse>`).

## Tech Stack

- **Frontend:** React, React Router, Vite, CSS (`fetch` API)
- **Backend:** Python, Flask, Flask-CORS, PyJWT, `python-dotenv`, `psycopg2`, `xml.etree.ElementTree`
- **Database:** PostgreSQL

## Project Structure

```text
├── app.py                  # Flask hybrid backend (Session Web UI, JWT REST API & SOAP)
├── .gitignore              # Excludes DBcredentials.env, venv, and node_modules
├── README.md               # Setup guide & Phase 2 API documentation
└── MiniNotesApp/           # React + Vite frontend
    ├── src/
    │   ├── main.jsx
    │   ├── Login.jsx
    │   ├── CreateAccount.jsx
    │   ├── Dashboard.jsx
    │   └── ApiExplorer.jsx
    └── package.json
```

## Setup & Installation

### 1. Prerequisites
- Python 3.10+
- Node.js 18+
- PostgreSQL

### 2. Environment Variables
Create a `DBcredentials.env` file in the root directory (next to `app.py`) with your local configuration:

```env
SECRET_KEY=your_flask_secret_key
DB_HOST=localhost
DB_PORT=5432
DB_NAME=your_database_name
DB_USER=your_postgres_user
DB_PASSWORD=your_postgres_password
```

### 3. Database Tables
Ensure your PostgreSQL database includes the `users`, `notes`, and `contact_messages` tables:

```sql
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    first_name VARCHAR(100) NOT NULL,
    last_name VARCHAR(100) NOT NULL,
    email VARCHAR(255) UNIQUE NOT NULL,
    password TEXT NOT NULL,
    is_admin BOOLEAN DEFAULT FALSE
);

CREATE TABLE notes (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    title VARCHAR(255) NOT NULL,
    content TEXT NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE contact_messages (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    sender_name VARCHAR(150) NOT NULL,
    email VARCHAR(255) NOT NULL,
    subject VARCHAR(255) NOT NULL,
    rating INTEGER DEFAULT 5,
    message TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### 4. Run the Backend (Flask)
From the root directory:

```bash
python -m venv venv
# Activate virtual environment (Windows PowerShell):
.\venv\Scripts\Activate.ps1
pip install flask flask-cors psycopg2-binary python-dotenv werkzeug PyJWT
python app.py
```
The Flask server runs on `http://127.0.0.1:5000`.

### 5. Run the Frontend (React + Vite)
Open a second terminal inside `MiniNotesApp/`:

```bash
cd MiniNotesApp
npm install
npm run dev -- --host 127.0.0.1
```
Open `http://127.0.0.1:5173/` in your browser.

## REST API Documentation (Phase 2)

The application exposes a stateless, token-authenticated REST API under `/api/*` alongside the session-based web UI routes (`/api/web/*`).

### 1. Authentication (`POST /api/auth/token`)

All `/api/notes`, `/api/contact`, `/api/users/<id>`, `/api/feedback`, and `/soap` endpoints require a valid JWT passed in the `Authorization: Bearer <token>` header.

**Request (PowerShell):**
```powershell
'{"email":"admin@example.com","password":"YOUR_PASSWORD"}' | curl.exe -i -X POST http://127.0.0.1:5000/api/auth/token -H "Content-Type: application/json" --data-binary "@-"
```

**Save Token to Variable (PowerShell):**
```powershell
$TOKEN = (Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:5000/api/auth/token" -ContentType "application/json" -Body '{"email":"admin@example.com","password":"YOUR_PASSWORD"}').token
```

**Response (`200 OK`):**
```json
{
  "message": "Login successful!",
  "token": "<jwt_token>",
  "token_type": "Bearer",
  "expires_in": 7200,
  "user": {
    "id": 1,
    "firstName": "Steven",
    "lastName": "Sulte",
    "email": "admin@example.com",
    "isAdmin": true
  }
}
```

---

### 2. Notes, Contact & Admin Feedback Endpoints

#### List All Notes (`GET /api/notes`)
```powershell
curl.exe -i -H "Authorization: Bearer $TOKEN" http://127.0.0.1:5000/api/notes
```
* **Status:** `200 OK`
* **Response:** JSON array of note objects belonging to the authenticated user.

#### Create a Note (`POST /api/notes`)
```powershell
'{"title":"Curl Test Note","content":"Created via REST API"}' | curl.exe -i -X POST http://127.0.0.1:5000/api/notes -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" --data-binary "@-"
```
* **Status:** `201 Created`
* **Response:**
```json
{
  "id": 9,
  "title": "Curl Test Note",
  "content": "Created via REST API",
  "date": "Dec 01, 2026 • 6:25 PM"
}
```

#### Get a Single Note (`GET /api/notes/<id>`)
```powershell
curl.exe -i -H "Authorization: Bearer $TOKEN" http://127.0.0.1:5000/api/notes/9
```
* **Status:** `200 OK`
* **Response:** JSON object for the requested note.

#### Update a Note (`PUT /api/notes/<id>`)
```powershell
'{"title":"Updated Curl Note","content":"Updated via PUT"}' | curl.exe -i -X PUT http://127.0.0.1:5000/api/notes/9 -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" --data-binary "@-"
```
* **Status:** `200 OK`
* **Response:** Updated JSON note object.

#### Delete a Note (`DELETE /api/notes/<id>`)
```powershell
curl.exe -i -X DELETE http://127.0.0.1:5000/api/notes/9 -H "Authorization: Bearer $TOKEN"
```
* **Status:** `204 No Content` (empty response body).

#### Submit Contact Message (`POST /api/contact`)
```powershell
'{"name":"Steven","email":"admin@example.com","subject":"Curl Verification","rating":5,"message":"Verified contact endpoint"}' | curl.exe -i -X POST http://127.0.0.1:5000/api/contact -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" --data-binary "@-"
```
* **Status:** `201 Created`
* **Response:** JSON object containing the saved contact submission.

#### Admin Feedback Inbox (`GET /api/feedback` & `DELETE /api/feedback/<id>`)
```powershell
# List all feedback messages (Admin token required -> 200 OK)
curl.exe -i -H "Authorization: Bearer $TOKEN" http://127.0.0.1:5000/api/feedback

# Delete a feedback message by ID (Admin token required -> 204 No Content)
curl.exe -i -X DELETE http://127.0.0.1:5000/api/feedback/1 -H "Authorization: Bearer $TOKEN"
```

---

### 3. Error Handling

All API errors return structured JSON payloads with appropriate HTTP status codes:

| Status Code | Scenario | Example Command | Sample Response |
| :--- | :--- | :--- | :--- |
| **`400 Bad Request`** | Missing/empty required fields | `'{"title":"Empty","content":""}' \| curl.exe -i -X POST http://127.0.0.1:5000/api/notes -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" --data-binary "@-"` | `{"error": "Note content cannot be empty."}` |
| **`401 Unauthorized`** | Missing or invalid JWT | `curl.exe -i http://127.0.0.1:5000/api/notes` | `{"error": "Missing or invalid Authorization header. Expected: Bearer <token>"}` |
| **`403 Forbidden`** | Non-admin token on admin route | `curl.exe -i -H "Authorization: Bearer $USER_TOKEN" http://127.0.0.1:5000/api/feedback` | `{"error": "Admin access required."}` |
| **`404 Not Found`** | Missing or another user's note | `curl.exe -i -H "Authorization: Bearer $TOKEN" http://127.0.0.1:5000/api/notes/99999` | `{"error": "Note not found."}` |
| **`405 Method Not Allowed`** | Unsupported HTTP verb | `curl.exe -i -X DELETE http://127.0.0.1:5000/api/notes -H "Authorization: Bearer $TOKEN"` | `{"error": "Method not allowed."}` |

---

### 4. Stretch Goal: REST vs. SOAP Comparison

Fetching the same resource (`id: 8`) illustrates the structural difference between REST (resource-oriented URLs + JSON) and SOAP (RPC-style XML envelopes over `POST`):

| Aspect | REST (`GET /api/notes/8`) | SOAP (`POST /soap` -> `GetNote`) |
| :--- | :--- | :--- |
| **HTTP Method & URL** | `GET /api/notes/8` | `POST /soap` |
| **Content-Type** | `application/json` | `text/xml; charset=utf-8` |
| **Request Payload** | *(None — ID is in the URL path)* | `<soap:Envelope>...<GetNote><id>8</id></GetNote>...</soap:Envelope>` |

**REST Request & Response (`200 OK`):**
```powershell
curl.exe -i -H "Authorization: Bearer $TOKEN" http://127.0.0.1:5000/api/notes/8
```
```json
{
  "id": 8,
  "title": "Sample Note",
  "content": "Note content",
  "date": "Dec 01, 2026 • 6:25 PM"
}
```

**SOAP Request & Response (`200 OK`):**
```powershell
'<?xml version="1.0" encoding="utf-8"?><soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body><GetNote xmlns="http://mininotes.local/soap"><id>8</id></GetNote></soap:Body></soap:Envelope>' | curl.exe -i -X POST http://127.0.0.1:5000/soap -H "Authorization: Bearer $TOKEN" -H "Content-Type: text/xml; charset=utf-8" --data-binary "@-"
```
```xml
<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <GetNoteResponse xmlns="http://mininotes.local/soap">
      <note>
        <id>8</id>
        <title>Sample Note</title>
        <content>Note content</content>
        <date>Dec 01, 2026 • 6:25 PM</date>
      </note>
    </GetNoteResponse>
  </soap:Body>
</soap:Envelope>
```
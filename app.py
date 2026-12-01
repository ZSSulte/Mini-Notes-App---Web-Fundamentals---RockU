import os
import re
import psycopg2
from flask import Flask, request, jsonify, session
from flask_cors import CORS
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta, timezone
from functools import wraps
import jwt
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

load_dotenv("DBcredentials.env")

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

# Allow React frontend to send both session cookies and Bearer token requests to Flask
CORS(
    app,
    supports_credentials=True,
    origins=["http://localhost:5173", "http://127.0.0.1:5173"],
)

def get_db_connection():
    return psycopg2.connect(
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT", "5432"),
        database=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
    )

def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        parts = auth_header.split()

        if len(parts) != 2 or parts[0].lower() != "bearer":
            return jsonify({
                "error": "Missing or invalid Authorization header. Expected: Bearer <token>"
            }), 401

        token = parts[1]
        try:
            payload = jwt.decode(token, app.secret_key, algorithms=["HS256"])
            current_user_id = payload.get("user_id")
            if not current_user_id:
                return jsonify({"error": "Invalid token payload."}), 401
        except jwt.ExpiredSignatureError:
            return jsonify({"error": "Token has expired."}), 401
        except jwt.InvalidTokenError:
            return jsonify({"error": "Invalid token."}), 401

        return f(current_user_id, *args, **kwargs)

    return decorated

# <--- REGISTER ROUTE (Creates Account & Issues JWT) --->
@app.route("/api/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}
    first_name = data.get("firstName", "").strip()
    last_name = data.get("lastName", "").strip()
    email = data.get("email", "").strip().lower()
    password = data.get("password", "").strip()

    if not first_name or not last_name or not email or not password:
        return jsonify({"error": "All fields are required."}), 400

    # Hash the password before saving to PostgreSQL
    hashed_password = generate_password_hash(password)

    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        # Check if the email already exists
        cur.execute("SELECT id FROM users WHERE LOWER(email) = %s", (email,))
        if cur.fetchone():
            return jsonify({"error": "An account with this email already exists."}), 409

        # Insert the new user and return their profile
        cur.execute(
            """
            INSERT INTO users (first_name, last_name, email, password)
            VALUES (%s, %s, %s, %s)
            RETURNING id, first_name, last_name, email, is_admin
            """,
            (first_name, last_name, email, hashed_password),
        )
        new_user = cur.fetchone()
        conn.commit()

        # Generate a signed JWT valid for 2 hours
        expires_in = 7200
        payload = {
            "user_id": new_user[0],
            "email": new_user[3],
            "exp": datetime.now(timezone.utc) + timedelta(seconds=expires_in),
        }
        token = jwt.encode(payload, app.secret_key, algorithm="HS256")

        return jsonify({
            "message": "Account created successfully!",
            "token": token,
            "token_type": "Bearer",
            "expires_in": expires_in,
            "user": {
                "id": new_user[0],
                "firstName": new_user[1],
                "lastName": new_user[2],
                "email": new_user[3],
                "isAdmin": bool(new_user[4]),
            },
        }), 201

    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 500

    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

# <--- AUTH TOKEN ROUTE (JWT Login: Exchanges Credentials for a Signed JWT) --->
# It exchange a user's email and password for a signed JWT (200 on success, 400 on missing fields, 401 on bad credentials)
@app.route("/api/auth/token", methods=["POST"])
def create_auth_token():
    data = request.get_json(silent=True) or {}
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        cur.execute(
            "SELECT id, first_name, last_name, email, password, is_admin FROM users WHERE LOWER(email) = %s",
            (email,),
        )
        user = cur.fetchone()

        if not user or not check_password_hash(user[4], password):
            return jsonify({"error": "Invalid email or password."}), 401

        # Generate a signed JWT valid for 2 hours
        expires_in = 7200
        payload = {
            "user_id": user[0],
            "email": user[3],
            "exp": datetime.now(timezone.utc) + timedelta(seconds=expires_in),
        }
        token = jwt.encode(payload, app.secret_key, algorithm="HS256")

        return jsonify({
            "message": "Login successful!",
            "token": token,
            "token_type": "Bearer",
            "expires_in": expires_in,
            "user": {
                "id": user[0],
                "firstName": user[1],
                "lastName": user[2],
                "email": user[3],
                "isAdmin": bool(user[5]),
            },
        }), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

# <--- PHASE 1 WEB UI LOGIN (Sets Session Cookie + Returns JWT for Token Routes) --->
@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    email = data.get("email", "").strip().lower()
    password = data.get("password", "").strip()

    if not email or not password:
        return jsonify({"error": "All fields are required. Please fill in every box."}), 400

    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        cur.execute(
            "SELECT id, first_name, last_name, email, password, is_admin FROM users WHERE LOWER(email) = %s",
            (email,),
        )
        user = cur.fetchone()

        if not user or not check_password_hash(user[4], password):
            return jsonify({"error": "Invalid email address or password."}), 401

        # 1. Store user ID in Flask's signed session cookie (for Phase 1 Web UI)
        session.clear()
        session["user_id"] = user[0]
        session["is_admin"] = bool(user[5])

        # 2. Also generate a JWT Bearer token (for Account Update & Feedback routes)
        expires_in = 7200
        payload = {
            "user_id": user[0],
            "email": user[3],
            "exp": datetime.now(timezone.utc) + timedelta(seconds=expires_in),
        }
        token = jwt.encode(payload, app.secret_key, algorithm="HS256")

        return jsonify({
            "message": "Login successful!",
            "token": token,
            "user": {
                "id": user[0],
                "firstName": user[1],
                "lastName": user[2],
                "email": user[3],
                "isAdmin": bool(user[5]),
            },
        }), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()


# <--- PHASE 1 LOGOUT (Clears Session Cookie) --->
@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"message": "Logged out successfully."}), 200


# <--- PHASE 1 CHECK ACTIVE SESSION COOKIE --->
@app.route("/api/session", methods=["GET"])
def check_session():
    user_id = session.get("user_id")
    if not user_id:
        return jsonify({"authenticated": False}), 401
    return jsonify({
        "authenticated": True,
        "user_id": user_id,
        "is_admin": session.get("is_admin", False),
    }), 200

# <--- Format Note Date helper --->
def format_note_date(dt):
    if not dt:
        return "Today"
    return f"{dt.strftime('%b %d, %Y')} • {dt.strftime('%I:%M %p').lstrip('0')}"

# <--- PHASE 2: GET (List) & POST (Create) /api/notes --->
@app.route("/api/notes", methods=["GET", "POST"])
@token_required
def handle_notes(current_user_id):
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        if request.method == "GET":
            cur.execute(
                """
                SELECT id, title, content, updated_at
                FROM notes
                WHERE user_id = %s
                ORDER BY updated_at DESC, id DESC
                """,
                (current_user_id,),
            )
            rows = cur.fetchall()
            notes_list = [
                {
                    "id": row[0],
                    "title": row[1],
                    "content": row[2],
                    "date": format_note_date(row[3]),
                }
                for row in rows
            ]
            return jsonify(notes_list), 200

        # POST /api/notes -> Create a note (201)
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "Request body must be valid JSON."}), 400

        title = str(data.get("title", "")).strip() or "Untitled"
        content = str(data.get("content", "")).strip()

        if not content:
            return jsonify({"error": "Note content cannot be empty."}), 400

        cur.execute(
            """
            INSERT INTO notes (user_id, title, content)
            VALUES (%s, %s, %s)
            RETURNING id, title, content, updated_at
            """,
            (current_user_id, title, content),
        )
        new_row = cur.fetchone()
        conn.commit()

        return jsonify({
            "id": new_row[0],
            "title": new_row[1],
            "content": new_row[2],
            "date": format_note_date(new_row[3]),
        }), 201

    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 500

    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

# <--- PHASE 2: GET (One), PUT (Update), & DELETE /api/notes/<id> --->
@app.route("/api/notes/<int:note_id>", methods=["GET", "PUT", "DELETE"])
@token_required
def handle_single_note(current_user_id, note_id):
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        if request.method == "GET":
            cur.execute(
                """
                SELECT id, title, content, updated_at
                FROM notes
                WHERE id = %s AND user_id = %s
                """,
                (note_id, current_user_id),
            )
            row = cur.fetchone()
            if not row:
                return jsonify({"error": "Note not found."}), 404

            return jsonify({
                "id": row[0],
                "title": row[1],
                "content": row[2],
                "date": format_note_date(row[3]),
            }), 200

        if request.method == "PUT":
            data = request.get_json(silent=True)
            if not isinstance(data, dict):
                return jsonify({"error": "Request body must be valid JSON."}), 400

            title = str(data.get("title", "")).strip() or "Untitled"
            content = str(data.get("content", "")).strip()

            if not content:
                return jsonify({"error": "Note content cannot be empty."}), 400

            cur.execute(
                """
                UPDATE notes
                SET title = %s,
                    content = %s,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = %s AND user_id = %s
                RETURNING id, title, content, updated_at
                """,
                (title, content, note_id, current_user_id),
            )
            updated_row = cur.fetchone()
            conn.commit()

            if not updated_row:
                return jsonify({"error": "Note not found."}), 404

            return jsonify({
                "id": updated_row[0],
                "title": updated_row[1],
                "content": updated_row[2],
                "date": format_note_date(updated_row[3]),
            }), 200

# DELETE /api/notes/<id> -> Delete a note (204)
        cur.execute(
            "DELETE FROM notes WHERE id = %s AND user_id = %s RETURNING id",
            (note_id, current_user_id),
        )
        deleted_row = cur.fetchone()
        conn.commit()

        if not deleted_row:
            return jsonify({"error": "Note not found."}), 404

        return "", 204

    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 500

    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

# <--- ACCOUNT UPDATE ROUTE (Token-Authenticated) --->
@app.route("/api/users/<int:user_id>", methods=["PUT"])
@token_required
def update_user_account(current_user_id, user_id):
    # Ensure the token owner can only update their own account
    if int(current_user_id) != user_id:
        return jsonify({"error": "Unauthorized access."}), 403

    data = request.get_json(silent=True) or {}
    first_name = data.get("firstName", "").strip()
    last_name = data.get("lastName", "").strip()
    new_password = data.get("password", "")

    if not first_name or not last_name:
        return jsonify({"error": "First name and last name are required."}), 400

    if len(new_password) > 0:
        password_pattern = r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[@$!%*?&])[A-Za-z\d@$!%*?&]{8,}$"
        if not re.match(password_pattern, new_password):
            return jsonify({
                "error": "Password must be at least 8 characters long and include: 1 Uppercase, 1 Lowercase, 1 Number, and 1 Symbol (@$!%*?&)."
            }), 400

    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        if len(new_password) > 0:
            cur.execute("SELECT password FROM users WHERE id = %s", (current_user_id,))
            existing_user = cur.fetchone()

            if not existing_user:
                return jsonify({"error": "User not found."}), 404

            if check_password_hash(existing_user[0], new_password):
                return jsonify({
                    "error": "New password cannot be the same as your current password."
                }), 400

            hashed_pw = generate_password_hash(new_password)
            cur.execute(
                """
                UPDATE users
                SET first_name = %s, last_name = %s, password = %s
                WHERE id = %s
                RETURNING id, first_name, last_name, email, is_admin
                """,
                (first_name, last_name, hashed_pw, current_user_id),
            )
        else:
            cur.execute(
                """
                UPDATE users
                SET first_name = %s, last_name = %s
                WHERE id = %s
                RETURNING id, first_name, last_name, email, is_admin
                """,
                (first_name, last_name, current_user_id),
            )

        updated_user = cur.fetchone()
        conn.commit()

        if not updated_user:
            return jsonify({"error": "User not found."}), 404

        return jsonify({
            "message": "Account updated successfully!",
            "user": {
                "id": updated_user[0],
                "firstName": updated_user[1],
                "lastName": updated_user[2],
                "email": updated_user[3],
                "isAdmin": bool(updated_user[4]),
            },
        }), 200

    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 500

    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

# <--- FEEDBACK INBOX ROUTE (Admin Only, Token-Authenticated) --->
@app.route("/api/feedback", methods=["GET"])
@token_required
def get_feedback(current_user_id):
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        # Verify the token owner has admin privileges
        cur.execute("SELECT is_admin FROM users WHERE id = %s", (current_user_id,))
        user = cur.fetchone()

        if not user or not user[0]:
            return jsonify({"error": "Admin access required."}), 403

        cur.execute(
            """
            SELECT id, sender_name, email, subject, rating, message, created_at
            FROM contact_messages
            ORDER BY created_at DESC, id DESC
            """
        )
        rows = cur.fetchall()

        feedback_list = [
            {
                "id": row[0],
                "name": row[1],
                "email": row[2],
                "subject": row[3],
                "rating": row[4],
                "message": row[5],
                "date": format_note_date(row[6]),
            }
            for row in rows
        ]

        return jsonify(feedback_list), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

# <--- DELETE FEEDBACK ROUTE (Admin Only, Token-Authenticated) --->
@app.route("/api/feedback/<int:feedback_id>", methods=["DELETE"])
@token_required
def delete_feedback(current_user_id, feedback_id):
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        # Verify the token owner has admin privileges
        cur.execute("SELECT is_admin FROM users WHERE id = %s", (current_user_id,))
        user = cur.fetchone()

        if not user or not user[0]:
            return jsonify({"error": "Admin access required."}), 403

        cur.execute(
            "DELETE FROM contact_messages WHERE id = %s RETURNING id",
            (feedback_id,),
        )
        deleted_row = cur.fetchone()
        conn.commit()

        if not deleted_row:
            return jsonify({"error": "Feedback message not found."}), 404

        return "", 204

    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 500

    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

# <--- CONTACT / FEEDBACK SUBMISSION ROUTE (Token-Authenticated) --->
@app.route("/api/contact", methods=["POST"])
@token_required
def submit_contact_api(current_user_id):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be valid JSON."}), 400

    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip()
    subject = str(data.get("subject", "")).strip()
    message = str(data.get("message", "")).strip()
    rating = data.get("rating", 5)

    if not name or not email or not subject or not message:
        return jsonify({"error": "Name, email, subject, and message are required."}), 400

    try:
        rating = int(rating)
        if rating < 1 or rating > 5:
            return jsonify({"error": "Rating must be between 1 and 5."}), 400
    except (ValueError, TypeError):
        return jsonify({"error": "Rating must be a number between 1 and 5."}), 400

    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        cur.execute(
            """
            INSERT INTO contact_messages (user_id, sender_name, email, subject, rating, message)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id, sender_name, email, subject, rating, message, created_at
            """,
            (current_user_id, name, email, subject, rating, message),
        )
        row = cur.fetchone()
        conn.commit()

        return jsonify({
            "id": row[0],
            "name": row[1],
            "email": row[2],
            "subject": row[3],
            "rating": row[4],
            "message": row[5],
            "date": format_note_date(row[6]),
        }), 201

    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 500

    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()


# <--- JSON Error Handlers for 404 and 405 --->
@app.errorhandler(404)
def handle_not_found(e):
    return jsonify({"error": "Resource not found."}), 404


@app.errorhandler(405)
def handle_method_not_allowed(e):
    return jsonify({"error": "Method not allowed."}), 405

# <--- PHASE 1 WEB UI ROUTES (Session-Cookie Authenticated for Dashboard.jsx) --->
@app.route("/api/web/notes", methods=["GET", "POST"])
def web_notes():
    session_user_id = session.get("user_id")
    if not session_user_id:
        return jsonify({"error": "Unauthorized access."}), 401

    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        if request.method == "GET":
            cur.execute(
                """
                SELECT id, title, content, updated_at
                FROM notes
                WHERE user_id = %s
                ORDER BY updated_at DESC, id DESC
                """,
                (session_user_id,),
            )
            rows = cur.fetchall()
            return jsonify([
                {
                    "id": row[0],
                    "title": row[1],
                    "content": row[2],
                    "date": format_note_date(row[3]),
                }
                for row in rows
            ]), 200

        data = request.get_json(silent=True) or {}
        title = str(data.get("title", "")).strip() or "Untitled"
        content = str(data.get("content", "")).strip()

        if not content:
            return jsonify({"error": "Note content cannot be empty."}), 400

        cur.execute(
            """
            INSERT INTO notes (user_id, title, content)
            VALUES (%s, %s, %s)
            RETURNING id, title, content, updated_at
            """,
            (session_user_id, title, content),
        )
        new_row = cur.fetchone()
        conn.commit()

        return jsonify({
            "id": new_row[0],
            "title": new_row[1],
            "content": new_row[2],
            "date": format_note_date(new_row[3]),
        }), 201

    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 500

    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

# Editing and Deletion of Notes API
@app.route("/api/web/notes/<int:note_id>", methods=["PUT", "DELETE"])
def web_single_note(note_id):
    session_user_id = session.get("user_id")
    if not session_user_id:
        return jsonify({"error": "Unauthorized access."}), 401

    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        if request.method == "PUT":
            data = request.get_json(silent=True) or {}
            title = str(data.get("title", "")).strip() or "Untitled"
            content = str(data.get("content", "")).strip()

            if not content:
                return jsonify({"error": "Note content cannot be empty."}), 400

            cur.execute(
                """
                UPDATE notes
                SET title = %s,
                    content = %s,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = %s AND user_id = %s
                RETURNING id, title, content, updated_at
                """,
                (title, content, note_id, session_user_id),
            )
            updated_row = cur.fetchone()
            conn.commit()

            if not updated_row:
                return jsonify({"error": "Note not found."}), 404

            return jsonify({
                "id": updated_row[0],
                "title": updated_row[1],
                "content": updated_row[2],
                "date": format_note_date(updated_row[3]),
            }), 200

        cur.execute(
            "DELETE FROM notes WHERE id = %s AND user_id = %s RETURNING id",
            (note_id, session_user_id),
        )
        deleted_row = cur.fetchone()
        conn.commit()

        if not deleted_row:
            return jsonify({"error": "Note not found."}), 404

        return jsonify({"message": "Note deleted successfully.", "id": deleted_row[0]}), 200

    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 500

    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

# Soap Route
@app.route("/soap", methods=["POST"])
@token_required
def soap_service(current_user_id):
    def soap_fault(code, message, status=400):
        fault_xml = f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <soap:Fault>
      <faultcode>{escape(code)}</faultcode>
      <faultstring>{escape(message)}</faultstring>
    </soap:Fault>
  </soap:Body>
</soap:Envelope>"""
        return app.response_class(fault_xml, status=status, mimetype="text/xml")

    try:
        root = ET.fromstring(request.data)
    except ET.ParseError:
        return soap_fault("soap:Client", "Malformed XML in SOAP request.", 400)

    has_get_note = any(el.tag.split("}")[-1] == "GetNote" for el in root.iter())
    if not has_get_note:
        return soap_fault("soap:Client", "Unsupported SOAP operation. Expected <GetNote>.", 400)

    note_id = None
    for el in root.iter():
        if el.tag.split("}")[-1] == "id" and el.text:
            try:
                note_id = int(el.text.strip())
            except ValueError:
                return soap_fault("soap:Client", "Note <id> must be an integer.", 400)
            break

    if note_id is None:
        return soap_fault("soap:Client", "Missing <id> element inside <GetNote>.", 400)

    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
         """
         SELECT id, title, content, updated_at
         FROM notes
         WHERE id = %s AND user_id = %s
         """,
         (note_id, current_user_id),
        )
        row = cur.fetchone()

        if not row:
            return soap_fault("soap:Client", f"Note with id {note_id} not found.", 404)

        response_xml = f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <GetNoteResponse xmlns="http://mininotes.local/soap">
      <note>
        <id>{row[0]}</id>
        <title>{escape(str(row[1]))}</title>
        <content>{escape(str(row[2]))}</content>
        <date>{escape(str(format_note_date(row[3])))}</date>
      </note>
    </GetNoteResponse>
  </soap:Body>
</soap:Envelope>"""
        return app.response_class(response_xml, status=200, mimetype="text/xml")

    except Exception as e:
        return soap_fault("soap:Server", str(e), 500)

    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

if __name__ == "__main__":
    app.run(debug=True, port=5000)
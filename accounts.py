"""Local accounts with revocable, database-backed sessions."""
import hashlib
import json
import re
import secrets
import time
from flask import g, jsonify, request
from werkzeug.security import generate_password_hash, check_password_hash
from database.db import get_connection


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def register_accounts(app):
    path = app.config["DATABASE"]
    cookie = "autoinsight_session"
    public_reads = {"list_cars", "get_car", "photo", "dashboard", "monthly_sales_report",
                    "health", "api_index", "catalogue_summary", "identity"}
    setup_token = app.config.get("ADMIN_SETUP_TOKEN") or secrets.token_urlsafe(24)
    app.extensions["admin_setup_token"] = setup_token

    @app.before_request
    def authorize():
        g.account = None
        if request.cookies.get(cookie):
            with get_connection(path) as db:
                row = db.execute("""SELECT a.id,a.email,a.name,a.role,a.customer_id,
                        a.is_active,a.must_change_password FROM accounts a
                    JOIN login_sessions s ON s.account_id=a.id WHERE s.token=? AND s.expires>?
                        AND a.is_active=1""",
                    (digest(request.cookies[cookie]), int(time.time()))).fetchone()
                if row:
                    g.account = dict(row)
        if not request.path.startswith("/api") or not request.endpoint:
            return
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("Origin")
            if origin and origin != request.host_url.rstrip("/"):
                return jsonify(error="Cross-origin writes are disabled."), 403
        if request.endpoint in {"authenticate", "logout", "identity", "change_password"}:
            return
        if not g.account:
            if request.method in {"GET", "HEAD"} and request.endpoint in public_reads:
                return
            return jsonify(error="Please sign in."), 401
        if g.account.get("must_change_password"):
            return jsonify(error="Change your temporary password before continuing."), 403
        if request.method in {"GET", "HEAD"} and request.endpoint in public_reads:
            return
        if request.endpoint in {"create_feedback", "create_sale", "create_booking"} or g.account["role"] == "admin":
            return
        return jsonify(error="Administrator access required."), 403

    @app.get("/api/account")
    def identity():
        with get_connection(path) as db:
            needs_admin = not db.execute("SELECT 1 FROM accounts WHERE role='admin' AND is_active=1").fetchone()
        return jsonify(account=g.account, needs_admin=needs_admin)

    @app.get("/api/admin/accounts")
    def list_admin_accounts():
        with get_connection(path) as db:
            accounts = db.execute(
                "SELECT id,name,email,role,is_active FROM accounts WHERE role='admin' ORDER BY name COLLATE NOCASE"
            ).fetchall()
        return jsonify(items=[dict(row) for row in accounts])

    @app.post("/api/admin/accounts")
    def create_admin_account():
        if not request.is_json:
            return jsonify(error="Request body must use application/json."), 400
        data = request.get_json()
        if not isinstance(data, dict):
            return jsonify(error="Expected an account form."), 400
        name = str(data.get("name", "")).strip()
        email = str(data.get("email", "")).strip().lower()
        password = data.get("password")
        if not name or len(name) > 120:
            return jsonify(error="Enter a name of up to 120 characters."), 400
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 254:
            return jsonify(error="Enter a valid email address."), 400
        if not isinstance(password, str) or len(password) < 10 or len(password) > 256:
            return jsonify(error="Password must be at least 10 characters."), 400
        with get_connection(path) as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM accounts WHERE email=?", (email,)).fetchone():
                return jsonify(error="An account already uses this email."), 409
            customer_id = db.execute("INSERT INTO customers(name) VALUES(?)", (name,)).lastrowid
            account_id = db.execute(
                "INSERT INTO accounts(email,name,password_hash,role,customer_id) VALUES(?,?,?,?,?)",
                (email, name, generate_password_hash(password), "admin", customer_id),
            ).lastrowid
        return jsonify(account={"id": account_id, "name": name, "email": email, "role": "admin"}), 201

    @app.post("/api/admin/accounts/<int:account_id>/status")
    def set_admin_account_status(account_id):
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get("is_active"), bool):
            return jsonify(error="Provide is_active as true or false."), 400
        is_active = data["is_active"]
        if not is_active and g.account["id"] == account_id:
            return jsonify(error="You cannot disable your own administrator account."), 409
        with get_connection(path) as db:
            db.execute("BEGIN IMMEDIATE")
            target = db.execute("SELECT role,is_active FROM accounts WHERE id=?", (account_id,)).fetchone()
            if not target or target["role"] != "admin":
                return jsonify(error="Administrator account not found."), 404
            if not is_active and target["is_active"] and db.execute(
                "SELECT COUNT(*) FROM accounts WHERE role='admin' AND is_active=1"
            ).fetchone()[0] <= 1:
                return jsonify(error="The last active administrator cannot be disabled."), 409
            db.execute("UPDATE accounts SET is_active=? WHERE id=?", (int(is_active), account_id))
            if not is_active:
                db.execute("DELETE FROM login_sessions WHERE account_id=?", (account_id,))
        return jsonify(ok=True, account_id=account_id, is_active=is_active)

    @app.post("/api/admin/accounts/<int:account_id>/reset-password")
    def reset_admin_password(account_id):
        if g.account["id"] == account_id:
            return jsonify(error="Use Change password for your own account."), 409
        temporary_password = secrets.token_urlsafe(18)
        with get_connection(path) as db:
            db.execute("BEGIN IMMEDIATE")
            target = db.execute("SELECT role,is_active FROM accounts WHERE id=?", (account_id,)).fetchone()
            if not target or target["role"] != "admin":
                return jsonify(error="Administrator account not found."), 404
            if not target["is_active"]:
                return jsonify(error="Reactivate this administrator before resetting its password."), 409
            db.execute(
                "UPDATE accounts SET password_hash=?,must_change_password=1 WHERE id=?",
                (generate_password_hash(temporary_password), account_id),
            )
            db.execute("DELETE FROM login_sessions WHERE account_id=?", (account_id,))
        return jsonify(ok=True, temporary_password=temporary_password)

    @app.get("/api/admin/audit")
    def admin_audit():
        try:
            limit = max(1, min(200, int(request.args.get("limit", 100))))
            offset = max(0, int(request.args.get("offset", 0)))
        except ValueError:
            return jsonify(error="limit and offset must be whole numbers."), 400
        with get_connection(path) as db:
            items = db.execute(
                """SELECT l.id,l.action,l.path,l.status_code,l.details,l.created_at,
                          a.name AS actor_name,a.email AS actor_email
                   FROM admin_audit_log l LEFT JOIN accounts a ON a.id=l.actor_id
                   ORDER BY l.id DESC LIMIT ? OFFSET ?""",
                (limit, offset),
            ).fetchall()
            total = db.execute("SELECT COUNT(*) FROM admin_audit_log").fetchone()[0]
        return jsonify(items=[{**dict(row), "details": json.loads(row["details"] or "{}")} for row in items], pagination={"limit":limit,"offset":offset,"total":total})

    @app.post("/api/account/<action>")
    def authenticate(action):
        if action not in {"login", "register", "setup"}:
            return jsonify(error="Unknown account action."), 404
        data = request.get_json()
        if not isinstance(data, dict):
            return jsonify(error="Expected an account form."), 400
        email = str(data.get("email","")).strip().lower()
        password = data.get("password")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email)>254 or not isinstance(password,str) or len(password)>256:
            return jsonify(error="Enter a valid email and password."), 400
        with get_connection(path) as db:
            db.execute("BEGIN IMMEDIATE")
            if action == "login":
                row = db.execute("SELECT * FROM accounts WHERE email=?", (email,)).fetchone()
                if not row or not check_password_hash(row["password_hash"],password):
                    return jsonify(error="Email or password is incorrect."), 401
                if not row["is_active"]:
                    return jsonify(error="This account is disabled. Contact an administrator."), 403
                account_id = row["id"]
            else:
                name = str(data.get("name","")).strip()
                if not name or len(name)>120 or len(password)<10:
                    return jsonify(error="Enter a name and a password of at least 10 characters."), 400
                admin = action == "setup"
                if admin and (db.execute("SELECT 1 FROM accounts WHERE role='admin'").fetchone() or
                              not secrets.compare_digest(digest(str(data.get("token",""))),digest(setup_token))):
                    return jsonify(error="Admin setup is closed or the setup code is invalid."), 403
                if db.execute("SELECT 1 FROM accounts WHERE email=?", (email,)).fetchone():
                    return jsonify(error="This email already has an account."), 409
                # Link feedback to a new customer identity. Never claim a pre-existing customer by email.
                customer_id = db.execute("INSERT INTO customers(name) VALUES(?)",(name,)).lastrowid
                account_id = db.execute("""INSERT INTO accounts(email,name,password_hash,role,customer_id)
                    VALUES(?,?,?,?,?)""",(email,name,generate_password_hash(password),"admin" if admin else "user",customer_id)).lastrowid
            token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM login_sessions WHERE expires<=? OR token=?",(int(time.time()),digest(request.cookies.get(cookie,""))))
            db.execute("INSERT INTO login_sessions VALUES(?,?,?)",(digest(token),account_id,int(time.time())+86400))
        response = jsonify(ok=True, must_change_password=bool(row["must_change_password"]) if action == "login" else False)
        response.set_cookie(cookie,token,max_age=86400,httponly=True,samesite="Strict",secure=request.is_secure)
        return response

    @app.post("/api/account/password")
    def change_password():
        if not g.account:
            return jsonify(error="Please sign in."), 401
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Expected a password form."), 400
        current = data.get("current_password")
        new_password = data.get("new_password")
        if not isinstance(current, str) or not isinstance(new_password, str) or len(new_password) < 10 or len(new_password) > 256:
            return jsonify(error="Enter the current password and a new password of at least 10 characters."), 400
        with get_connection(path) as db:
            row = db.execute("SELECT password_hash FROM accounts WHERE id=? AND is_active=1", (g.account["id"],)).fetchone()
            if not row or not check_password_hash(row["password_hash"], current):
                return jsonify(error="Current password is incorrect."), 401
            db.execute("UPDATE accounts SET password_hash=?,must_change_password=0 WHERE id=?", (generate_password_hash(new_password),g.account["id"]))
            db.execute("DELETE FROM login_sessions WHERE account_id=? AND token<>?", (g.account["id"], digest(request.cookies.get(cookie,""))))
        return jsonify(ok=True)

    @app.post("/api/account/logout")
    def logout():
        with get_connection(path) as db:
            db.execute("DELETE FROM login_sessions WHERE token=?",(digest(request.cookies.get(cookie,"")),))
        response = jsonify(ok=True)
        response.delete_cookie(cookie)
        return response

    @app.after_request
    def log_admin_changes(response):
        if (g.get("account") and g.account.get("role") == "admin"
                and request.path.startswith("/api/")
                and request.method in {"POST", "PUT", "PATCH", "DELETE"}
                and response.status_code < 400):
            safe_fields = {
                "brand", "model", "variant", "manufacturing_year", "fuel_type", "transmission",
                "engine_capacity_cc", "max_power_ps", "mileage_kmpl", "seating_capacity", "price",
                "quantity_change", "reorder_level", "quantity", "unit_price", "total_amount",
                "sale_date", "status", "payment_status", "rating", "is_active", "force", "horizon",
            }
            submitted = request.get_json(silent=True)
            details = {key: value for key, value in submitted.items() if key in safe_fields} if isinstance(submitted, dict) else {}
            if request.endpoint == "import_cars_csv":
                summary = response.get_json(silent=True) or {}
                details = {key: summary[key] for key in ("inserted", "duplicates", "rows_read") if key in summary}
            details = {key: value[:160] if isinstance(value, str) else value for key, value in details.items()}
            with get_connection(path) as db:
                db.execute(
                    "INSERT INTO admin_audit_log(actor_id,action,path,status_code,details) VALUES(?,?,?,?,?)",
                    (g.account["id"], request.endpoint or request.method, request.path, response.status_code, json.dumps(details, ensure_ascii=False)),
                )
        return response

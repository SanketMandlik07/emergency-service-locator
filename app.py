import math
import os
import re
import secrets
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from flask import (
    Flask, abort, flash, jsonify, redirect, render_template, request, url_for
)
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()
csrf = CSRFProtect()
limiter = Limiter(key_func=get_remote_address, default_limits=[])

SERVICE_TYPES = {
    "hospital": {"label": "Hospitals & clinics", "amenities": ["hospital", "clinic"]},
    "police": {"label": "Police stations", "amenities": ["police"]},
    "fire": {"label": "Fire stations", "amenities": ["fire_station"]},
    "ambulance": {"label": "Ambulance services", "amenities": ["ambulance_station"]},
}
INDIA_EMERGENCY_NUMBERS = [
    ("Police", "112"), ("Ambulance", "108"), ("Fire", "101"),
    ("Women helpline", "181"), ("Disaster management", "1077"),
]


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(254), unique=True, nullable=False, index=True)
    mobile = db.Column(db.String(20), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="user")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    contacts = db.relationship("EmergencyContact", backref="user", cascade="all, delete-orphan")
    alerts = db.relationship("EmergencyAlert", backref="user", cascade="all, delete-orphan")


class EmergencyService(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(160), nullable=False)
    category = db.Column(db.String(20), nullable=False)
    address = db.Column(db.String(300), nullable=False, default="")
    phone = db.Column(db.String(30), nullable=False, default="")
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)


class EmergencyContact(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    relationship = db.Column(db.String(60), nullable=False, default="")
    phone = db.Column(db.String(30), nullable=False)


class EmergencyAlert(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    contact_id = db.Column(db.Integer, db.ForeignKey("emergency_contact.id"), nullable=True)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(40), nullable=False, default="simulated")
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    contact = db.relationship("EmergencyContact")


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
        SQLALCHEMY_DATABASE_URI=os.environ.get("DATABASE_URL", "sqlite:///emergency_locator.db"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "false").lower() == "true",
        PERMANENT_SESSION_LIFETIME=60 * 60 * 8,
        MAX_CONTENT_LENGTH=1 * 1024 * 1024,
        WTF_CSRF_TIME_LIMIT=3600,
    )
    if test_config:
        app.config.update(test_config)
    if app.config["SQLALCHEMY_DATABASE_URI"].startswith("postgres://"):
        app.config["SQLALCHEMY_DATABASE_URI"] = app.config["SQLALCHEMY_DATABASE_URI"].replace(
            "postgres://", "postgresql://", 1
        )
    db.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)

    @app.context_processor
    def inject_template_helpers():
        return {"current_user": current_user}

    with app.app_context():
        db.create_all()
        _provision_admin_from_environment()

    @app.errorhandler(CSRFError)
    def handle_csrf_error(error):
        if request.path.startswith("/api/"):
            return jsonify(error="Your form security token expired. Refresh and try again."), 400
        flash("Your form expired. Please try again.", "error")
        return redirect(url_for("dashboard") if current_user() else url_for("login"))

    @app.route("/")
    def home():
        if not current_user():
            return redirect(url_for("login"))
        return redirect(url_for("dashboard"))

    @app.route("/register", methods=["GET", "POST"])
    @limiter.limit("5 per minute", methods=["POST"])
    def register():
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            mobile = request.form.get("mobile", "").strip()
            password = request.form.get("password", "")
            if (not name or len(name) > 100 or len(email) > 254
                    or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)):
                flash("Enter a valid name and email address.", "error")
            elif not mobile or len(mobile) > 20 or not any(c.isdigit() for c in mobile):
                flash("Enter a valid mobile number.", "error")
            elif len(password) < 10:
                flash("Use a password with at least 10 characters.", "error")
            elif User.query.filter_by(email=email).first():
                flash("An account with that email already exists.", "error")
            else:
                user = User(name=name, email=email, mobile=mobile,
                            password_hash=generate_password_hash(password))
                db.session.add(user)
                db.session.commit()
                _login_user(user)
                flash("Your account is ready.", "success")
                return redirect(url_for("dashboard"))
        return render_template("register.html")

    @app.route("/login", methods=["GET", "POST"])
    @limiter.limit("10 per minute", methods=["POST"])
    def login():
        if current_user():
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            user = User.query.filter_by(email=email).first()
            if user and user.is_active and check_password_hash(user.password_hash, password):
                _login_user(user)
                return redirect(url_for("admin_dashboard" if user.role == "admin" else "dashboard"))
            flash("Email or password is incorrect, or the account is inactive.", "error")
        return render_template("login.html")

    @app.route("/logout", methods=["POST"])
    def logout():
        from flask import session
        session.clear()
        flash("You have been logged out.", "success")
        return redirect(url_for("login"))

    @app.route("/dashboard")
    @login_required
    def dashboard():
        user = current_user()
        contacts = EmergencyContact.query.filter_by(user_id=user.id).order_by(EmergencyContact.name).all()
        alerts = EmergencyAlert.query.filter_by(user_id=user.id).order_by(EmergencyAlert.created_at.desc()).limit(5).all()
        return render_template("index.html", user=user, contacts=contacts, alerts=alerts,
                               emergency_numbers=INDIA_EMERGENCY_NUMBERS)

    @app.route("/profile", methods=["GET", "POST"])
    @login_required
    def profile():
        user = current_user()
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            mobile = request.form.get("mobile", "").strip()
            if not name or len(name) > 100 or not mobile or len(mobile) > 20:
                flash("Enter a name and a valid mobile number.", "error")
            else:
                user.name, user.mobile = name, mobile
                db.session.commit()
                flash("Profile updated.", "success")
                return redirect(url_for("profile"))
        return render_template("profile.html", user=user)

    @app.route("/contacts", methods=["POST"])
    @login_required
    def save_contact():
        user = current_user()
        contact_id = request.form.get("contact_id", type=int)
        name = request.form.get("name", "").strip()
        relation = request.form.get("relationship", "").strip()
        phone = request.form.get("phone", "").strip()
        contact = db.session.get(EmergencyContact, contact_id) if contact_id else None
        if contact_id and (not contact or contact.user_id != user.id):
            abort(404)
        if not name or len(name) > 100 or not phone or len(phone) > 30 or len(relation) > 60:
            flash("Enter a contact name and valid phone number.", "error")
        else:
            if not contact:
                contact = EmergencyContact(user_id=user.id)
                db.session.add(contact)
            contact.name, contact.relationship, contact.phone = name, relation, phone
            db.session.commit()
            flash("Emergency contact saved.", "success")
        return redirect(url_for("dashboard") + "#contacts")

    @app.route("/contacts/<int:contact_id>/delete", methods=["POST"])
    @login_required
    def delete_contact(contact_id):
        contact = db.session.get(EmergencyContact, contact_id)
        if not contact or contact.user_id != current_user().id:
            abort(404)
        db.session.delete(contact)
        db.session.commit()
        flash("Emergency contact deleted.", "success")
        return redirect(url_for("dashboard") + "#contacts")

    @app.route("/api/services")
    @login_required
    @limiter.limit("10 per minute")
    def nearby_services():
        try:
            latitude = float(request.args.get("lat", ""))
            longitude = float(request.args.get("lon", ""))
            radius = int(request.args.get("radius", 5000))
        except (TypeError, ValueError):
            return jsonify(error="Provide valid latitude and longitude coordinates."), 400
        category = request.args.get("category", "all")
        if not _valid_coordinates(latitude, longitude) or not 250 <= radius <= 20000:
            return jsonify(error="Coordinates or search radius are outside the allowed range."), 400
        if category != "all" and category not in SERVICE_TYPES:
            return jsonify(error="Unknown service category."), 400
        amenities = (sum((item["amenities"] for item in SERVICE_TYPES.values()), [])
                     if category == "all" else SERVICE_TYPES[category]["amenities"])
        try:
            results = _query_overpass(latitude, longitude, radius, amenities)
        except (HTTPError, URLError, TimeoutError, ValueError) as error:
            app.logger.warning("Overpass search failed: %s", error)
            return jsonify(error="Nearby service data is temporarily unavailable. Please try again shortly."), 503
        local_services = EmergencyService.query.filter(
            EmergencyService.category.in_(list(SERVICE_TYPES) if category == "all" else [category])
        ).all()
        for service in local_services:
            distance = _distance_km(latitude, longitude, service.latitude, service.longitude)
            if distance <= radius / 1000:
                results.append({
                    "id": f"local-{service.id}", "name": service.name, "category": service.category,
                    "address": service.address or "Address not provided",
                    "phone": service.phone, "latitude": service.latitude, "longitude": service.longitude,
                    "distance_km": round(distance, 2), "source": "Community directory",
                })
        results.sort(key=lambda result: result["distance_km"])
        return jsonify(services=results, source="OpenStreetMap contributors and community directory",
                       completeness_note="OpenStreetMap data may be incomplete or out of date.")

    @app.route("/api/sos", methods=["POST"])
    @login_required
    @limiter.limit("3 per minute")
    def simulate_sos():
        data = request.get_json(silent=True) or {}
        try:
            latitude, longitude = float(data.get("latitude")), float(data.get("longitude"))
        except (TypeError, ValueError):
            return jsonify(error="A valid current location is required to record this simulation."), 400
        if not _valid_coordinates(latitude, longitude):
            return jsonify(error="The location coordinates are invalid."), 400
        contact_id = data.get("contact_id")
        contact = db.session.get(EmergencyContact, contact_id) if contact_id else None
        if contact_id and (not contact or contact.user_id != current_user().id):
            return jsonify(error="Select one of your saved emergency contacts."), 400
        alert = EmergencyAlert(user_id=current_user().id,
                              contact_id=contact.id if contact else None,
                              latitude=latitude, longitude=longitude,
                              status="simulated_not_sent")
        db.session.add(alert)
        db.session.commit()
        return jsonify(status=alert.status, alert_id=alert.id,
                       message="Simulation recorded only. No police, ambulance, fire service, or contact was notified."), 201

    @app.route("/admin")
    @admin_required
    def admin_dashboard():
        users = User.query.order_by(User.created_at.desc()).all()
        services = EmergencyService.query.order_by(EmergencyService.name).all()
        alerts = EmergencyAlert.query.order_by(EmergencyAlert.created_at.desc()).limit(100).all()
        return render_template("admin.html", users=users, services=services, alerts=alerts,
                               user_count=User.query.count(), alert_count=EmergencyAlert.query.count())

    @app.route("/admin/users/<int:user_id>/toggle", methods=["POST"])
    @admin_required
    def toggle_user(user_id):
        user = db.session.get(User, user_id)
        if not user or user.id == current_user().id:
            abort(404)
        user.is_active = not user.is_active
        db.session.commit()
        flash("User account status updated.", "success")
        return redirect(url_for("admin_dashboard") + "#users")

    @app.route("/admin/services", methods=["POST"])
    @admin_required
    def manage_service():
        service_id = request.form.get("service_id", type=int)
        service = db.session.get(EmergencyService, service_id) if service_id else None
        if service_id and not service:
            abort(404)
        if request.form.get("action") == "delete":
            db.session.delete(service)
            db.session.commit()
            flash("Service entry deleted.", "success")
            return redirect(url_for("admin_dashboard") + "#services")
        name = request.form.get("name", "").strip()
        category = request.form.get("category", "")
        address = request.form.get("address", "").strip()
        phone = request.form.get("phone", "").strip()
        try:
            latitude, longitude = float(request.form.get("latitude", "")), float(request.form.get("longitude", ""))
        except (TypeError, ValueError):
            latitude, longitude = math.nan, math.nan
        if (not name or len(name) > 160 or category not in SERVICE_TYPES
                or not _valid_coordinates(latitude, longitude) or len(address) > 300 or len(phone) > 30):
            flash("Enter valid service details and geographic coordinates.", "error")
        else:
            if not service:
                service = EmergencyService()
                db.session.add(service)
            service.name, service.category, service.address, service.phone = name, category, address, phone
            service.latitude, service.longitude = latitude, longitude
            db.session.commit()
            flash("Service directory entry saved.", "success")
        return redirect(url_for("admin_dashboard") + "#services")

    return app


def _provision_admin_from_environment():
    email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
    password = os.environ.get("ADMIN_PASSWORD", "")
    if not email and not password:
        return
    if not email or not password or len(password) < 12:
        raise RuntimeError("Set both ADMIN_EMAIL and an ADMIN_PASSWORD of at least 12 characters.")
    user = User.query.filter_by(email=email).first()
    if not user:
        user = User(name="Administrator", email=email, mobile="Not provided",
                    password_hash=generate_password_hash(password), role="admin")
        db.session.add(user)
    else:
        user.role = "admin"
    db.session.commit()


def current_user():
    from flask import session
    user_id = session.get("user_id")
    return db.session.get(User, user_id) if user_id else None


def _login_user(user):
    from flask import session
    session.clear()
    session.permanent = True
    session["user_id"] = user.id


def login_required(view):
    from functools import wraps

    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user():
            return redirect(url_for("login", next=request.path))
        if not current_user().is_active:
            from flask import session
            session.clear()
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    from functools import wraps

    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user:
            return redirect(url_for("login"))
        if not user.is_active:
            abort(403)
        if user.role != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def _valid_coordinates(latitude, longitude):
    return (math.isfinite(latitude) and math.isfinite(longitude)
            and -90 <= latitude <= 90 and -180 <= longitude <= 180)


def _distance_km(lat1, lon1, lat2, lon2):
    radius = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    delta_phi, delta_lambda = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    value = math.sin(delta_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    return radius * 2 * math.atan2(math.sqrt(value), math.sqrt(1 - value))


def _query_overpass(latitude, longitude, radius, amenities):
    filters = "|".join(amenities)
    query = (f'[out:json][timeout:20];(node(around:{radius},{latitude},{longitude})'
             f'[amenity~"^({filters})$"];way(around:{radius},{latitude},{longitude})'
             f'[amenity~"^({filters})$"];relation(around:{radius},{latitude},{longitude})'
             f'[amenity~"^({filters})$"];);out center tags;')
    url = os.environ.get("OVERPASS_URL", "https://overpass-api.de/api/interpreter")
    request_data = urlencode({"data": query}).encode("utf-8")
    req = Request(url, data=request_data, headers={
        "User-Agent": "EmergencyServiceLocator/2.0 (student project; contact via project repository)",
        "Content-Type": "application/x-www-form-urlencoded",
    })
    with urlopen(req, timeout=25) as response:
        import json
        payload = json.loads(response.read().decode("utf-8"))
    results = []
    for element in payload.get("elements", []):
        tags = element.get("tags", {})
        center = element.get("center", {})
        lat = element.get("lat", center.get("lat"))
        lon = element.get("lon", center.get("lon"))
        if lat is None or lon is None:
            continue
        amenity = tags.get("amenity", "")
        category = next((key for key, value in SERVICE_TYPES.items() if amenity in value["amenities"]), "hospital")
        address = ", ".join(filter(None, [
            tags.get("addr:housenumber"), tags.get("addr:street"),
            tags.get("addr:city") or tags.get("addr:suburb"),
        ])) or "Address not provided by OpenStreetMap"
        results.append({
            "id": f"osm-{element.get('type')}-{element.get('id')}",
            "name": tags.get("name") or f"Unnamed {SERVICE_TYPES[category]['label'].lower()}",
            "category": category, "address": address, "phone": tags.get("phone", ""),
            "latitude": float(lat), "longitude": float(lon),
            "distance_km": round(_distance_km(latitude, longitude, float(lat), float(lon)), 2),
            "source": "OpenStreetMap",
        })
    return results


app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "5002")), debug=False)

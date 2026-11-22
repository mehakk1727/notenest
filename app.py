import os
from pathlib import Path
from datetime import datetime, timezone

from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, jsonify, abort
)
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user,
    login_required, logout_user, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash

# --------------------------------------------------
# APPLICATION CONFIGURATION
# --------------------------------------------------

app = Flask(__name__)

Path(app.instance_path).mkdir(parents=True, exist_ok=True)

app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY", "dev-secret-change-before-deployment"
)
app.config["SQLALCHEMY_DATABASE_URI"] = (
    "sqlite:///" + str(Path(app.instance_path) / "notenest.db")
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

db = SQLAlchemy(app)

login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message = "Please log in to continue."


# --------------------------------------------------
# DATABASE MODELS
# --------------------------------------------------

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)

    notes = db.relationship(
        "Note",
        backref="author",
        lazy=True,
        cascade="all, delete-orphan"
    )

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Note(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    content = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(50), default="Personal")
    is_pinned = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False
    )


# --------------------------------------------------
# LOGIN MANAGEMENT
# --------------------------------------------------

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# --------------------------------------------------
# HOME PAGE
# --------------------------------------------------

@app.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


# --------------------------------------------------
# USER REGISTRATION
# --------------------------------------------------

@app.route("/register", methods=["GET", "POST"])
def register():

    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not username or not email or not password:
            flash("Please fill in all fields.", "danger")
            return render_template("register.html")

        if len(password) < 6:
            flash("Password must contain at least 6 characters.", "danger")
            return render_template("register.html")

        if User.query.filter_by(username=username).first():
            flash("Username already exists.", "danger")
            return render_template("register.html")

        if User.query.filter_by(email=email).first():
            flash("Email already registered.", "danger")
            return render_template("register.html")

        user = User(username=username, email=email)
        user.set_password(password)

        db.session.add(user)
        db.session.commit()

        flash("Account created successfully! Please log in.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


# --------------------------------------------------
# USER LOGIN
# --------------------------------------------------

@app.route("/login", methods=["GET", "POST"])
def login():

    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter_by(email=email).first()

        if user and user.check_password(password):
            login_user(user)
            flash("Welcome back to NoteNest!", "success")
            return redirect(url_for("dashboard"))

        flash("Invalid email or password.", "danger")

    return render_template("login.html")


# --------------------------------------------------
# USER LOGOUT
# --------------------------------------------------

@app.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


# --------------------------------------------------
# DASHBOARD AND SEARCH
# --------------------------------------------------

@app.route("/dashboard")
@login_required
def dashboard():

    search = request.args.get("search", "").strip()
    category = request.args.get("category", "").strip()

    query = Note.query.filter_by(user_id=current_user.id)

    if search:
        query = query.filter(
            db.or_(
                Note.title.ilike(f"%{search}%"),
                Note.content.ilike(f"%{search}%")
            )
        )

    if category:
        query = query.filter_by(category=category)

    notes = query.order_by(
        Note.is_pinned.desc(),
        Note.updated_at.desc()
    ).all()

    total_notes = Note.query.filter_by(
        user_id=current_user.id
    ).count()

    pinned_notes = Note.query.filter_by(
        user_id=current_user.id,
        is_pinned=True
    ).count()

    categories = [
        "Personal", "Work", "Study", "Ideas", "Other"
    ]

    return render_template(
        "dashboard.html",
        notes=notes,
        search=search,
        selected_category=category,
        categories=categories,
        total_notes=total_notes,
        pinned_notes=pinned_notes
    )


# --------------------------------------------------
# CREATE NOTE
# --------------------------------------------------

@app.route("/notes/new", methods=["POST"])
@login_required
def create_note():

    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()
    category = request.form.get("category", "Personal")

    allowed_categories = [
        "Personal", "Work", "Study", "Ideas", "Other"
    ]

    if not title or not content:
        flash("Title and content are required.", "danger")
        return redirect(url_for("dashboard"))

    if category not in allowed_categories:
        category = "Other"

    note = Note(
        title=title,
        content=content,
        category=category,
        user_id=current_user.id
    )

    db.session.add(note)
    db.session.commit()

    flash("Your note has been created!", "success")
    return redirect(url_for("dashboard"))


# --------------------------------------------------
# EDIT NOTE
# --------------------------------------------------

@app.route("/notes/<int:note_id>/edit", methods=["POST"])
@login_required
def edit_note(note_id):

    note = Note.query.filter_by(
        id=note_id,
        user_id=current_user.id
    ).first_or_404()

    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()
    category = request.form.get("category", "Personal")

    allowed_categories = [
        "Personal", "Work", "Study", "Ideas", "Other"
    ]

    if not title or not content:
        flash("Title and content cannot be empty.", "danger")
        return redirect(url_for("dashboard"))

    note.title = title
    note.content = content
    note.category = (
        category if category in allowed_categories else "Other"
    )

    db.session.commit()

    flash("Note updated successfully!", "success")
    return redirect(url_for("dashboard"))


# --------------------------------------------------
# DELETE NOTE
# --------------------------------------------------

@app.route("/notes/<int:note_id>/delete", methods=["POST"])
@login_required
def delete_note(note_id):

    note = Note.query.filter_by(
        id=note_id,
        user_id=current_user.id
    ).first_or_404()

    db.session.delete(note)
    db.session.commit()

    flash("Note deleted successfully.", "info")
    return redirect(url_for("dashboard"))


# --------------------------------------------------
# PIN / UNPIN NOTE
# --------------------------------------------------

@app.route("/notes/<int:note_id>/pin", methods=["POST"])
@login_required
def toggle_pin(note_id):

    note = Note.query.filter_by(
        id=note_id,
        user_id=current_user.id
    ).first_or_404()

    note.is_pinned = not note.is_pinned
    db.session.commit()

    flash(
        "Note pinned!" if note.is_pinned else "Note unpinned.",
        "success"
    )

    return redirect(url_for("dashboard"))


# --------------------------------------------------
# REST API: GET AND CREATE NOTES
# --------------------------------------------------

@app.route("/api/notes", methods=["GET", "POST"])
@login_required
def notes_api():

    if request.method == "GET":

        notes = Note.query.filter_by(
            user_id=current_user.id
        ).order_by(Note.updated_at.desc()).all()

        return jsonify([
            {
                "id": note.id,
                "title": note.title,
                "content": note.content,
                "category": note.category,
                "is_pinned": note.is_pinned,
                "created_at": note.created_at.isoformat()
            }
            for note in notes
        ])

    data = request.get_json(silent=True) or {}

    title = str(data.get("title", "")).strip()
    content = str(data.get("content", "")).strip()
    category = data.get("category", "Personal")

    if not title or not content:
        return jsonify({"error": "Title and content are required"}), 400

    allowed_categories = [
        "Personal", "Work", "Study", "Ideas", "Other"
    ]

    if category not in allowed_categories:
        category = "Other"

    note = Note(
        title=title,
        content=content,
        category=category,
        user_id=current_user.id
    )

    db.session.add(note)
    db.session.commit()

    return jsonify({
        "message": "Note created successfully",
        "id": note.id
    }), 201


# --------------------------------------------------
# REST API: GET, UPDATE AND DELETE SINGLE NOTE
# --------------------------------------------------

@app.route("/api/notes/<int:note_id>", methods=["GET", "PUT", "DELETE"])
@login_required
def single_note_api(note_id):

    note = Note.query.filter_by(
        id=note_id,
        user_id=current_user.id
    ).first_or_404()

    if request.method == "GET":
        return jsonify({
            "id": note.id,
            "title": note.title,
            "content": note.content,
            "category": note.category,
            "is_pinned": note.is_pinned
        })

    if request.method == "PUT":

        data = request.get_json(silent=True) or {}

        title = str(data.get("title", note.title)).strip()
        content = str(data.get("content", note.content)).strip()
        category = data.get("category", note.category)

        if not title or not content:
            return jsonify({"error": "Title and content are required"}), 400

        allowed_categories = [
            "Personal", "Work", "Study", "Ideas", "Other"
        ]

        if category not in allowed_categories:
            category = "Other"

        note.title = title
        note.content = content
        note.category = category

        db.session.commit()

        return jsonify({"message": "Note updated successfully"})

    db.session.delete(note)
    db.session.commit()

    return jsonify({"message": "Note deleted successfully"})


# --------------------------------------------------
# ERROR HANDLING
# --------------------------------------------------

@app.errorhandler(404)
def page_not_found(error):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Resource not found"}), 404
    return "Page not found", 404


@app.errorhandler(500)
def internal_server_error(error):
    db.session.rollback()
    if request.path.startswith("/api/"):
        return jsonify({"error": "Internal server error"}), 500
    return "Something went wrong. Please try again.", 500


# --------------------------------------------------
# INITIALIZE DATABASE AND RUN APPLICATION
# --------------------------------------------------

with app.app_context():
    db.create_all()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
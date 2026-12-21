import os
import bcrypt
import pymysql
from dotenv import load_dotenv
from flask import Flask, render_template, request, redirect, session, url_for, flash, abort
from werkzeug.utils import secure_filename
from uuid import uuid4

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-secret-key")
UPLOAD_FOLDER = os.path.join(app.root_path, "static", "images")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
MAX_IMAGE_SIZE = 5 * 1024 * 1024
app.config["MAX_CONTENT_LENGTH"] = MAX_IMAGE_SIZE


def get_db(database):
    return pymysql.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASS", ""),
        database=database,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
    )


def users_db():
    return get_db(os.getenv("DB_NAME_USERS", "registration"))


def library_db():
    return get_db(os.getenv("DB_NAME_LIBRARY", "library"))


def is_admin():
    admin_emails = {
        email.strip().lower()
        for email in os.getenv("ADMIN_EMAILS", "").split(",")
        if email.strip()
    }
    email = (session.get("email") or "").strip().lower()
    return bool(email and email in admin_emails)


@app.context_processor
def inject_user():
    """Every page gets is_admin, so the menu can show the Admin link."""
    return {"is_admin": is_admin()}


def admin_gate():
    """Returns a redirect / 403 for people who are not administrators, else None."""
    if "user_id" not in session:
        return redirect(url_for("login"))
    if not is_admin():
        abort(403)
    return None


def login_required():
    if "user_id" not in session:
        return redirect(url_for("login"))
    return None


def save_image(field_name):
    image = request.files.get(field_name)
    if not image or image.filename == "":
        return None, None

    filename = secure_filename(image.filename)
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension not in ALLOWED_EXTENSIONS:
        return None, "Image must be PNG, JPG, JPEG, or WEBP"

    unique_name = f"{uuid4().hex}.{extension}"
    image.save(os.path.join(UPLOAD_FOLDER, unique_name))
    return unique_name, None


@app.route("/")
def index():
    if "user_id" in session:
        return redirect(url_for("books"))
    return redirect(url_for("login"))


# ---------- Register ----------
@app.route("/register", methods=["GET", "POST"])
def register():
    errors = []
    name = ""
    email = ""

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        if not name:
            errors.append("Name is required")
        if not email:
            errors.append("Email is required")
        if not password:
            errors.append("Password is required")
        if not confirm:
            errors.append("Confirm password is required")
        if password and confirm and password != confirm:
            errors.append("Passwords do not match")

        if not errors:
            hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
            conn = users_db()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO users (email, name, password_hash) VALUES (%s, %s, %s)",
                        (email, name, hashed),
                    )
                    new_id = cur.lastrowid
                conn.commit()
                session.clear()
                session["user_id"] = new_id
                session["name"] = name
                session["email"] = email
                return redirect(url_for("books"))
            except pymysql.err.IntegrityError as exc:
                conn.rollback()
                if exc.args and exc.args[0] == 1062:
                    errors.append("Email Already Exists")
                else:
                    errors.append("Something went wrong. Please try again.")
            finally:
                conn.close()

    return render_template("register.html", errors=errors, name=name, email=email)


# ---------- Login ----------
@app.route("/login", methods=["GET", "POST"])
def login():
    errors = []
    email = ""

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email:
            errors.append("Email is required")
        if not password:
            errors.append("Password is required")

        if not errors:
            conn = users_db()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT user_id, name, email, password_hash FROM users WHERE email = %s",
                        (email,),
                    )
                    user = cur.fetchone()
            finally:
                conn.close()

            if user and bcrypt.checkpw(
                password.encode("utf-8"), user["password_hash"].encode("utf-8")
            ):
                session.clear()
                session["user_id"] = user["user_id"]
                session["name"] = user["name"]
                session["email"] = user["email"]
                return redirect(url_for("books"))
            errors.append("Invalid email or password")

    return render_template("login.html", errors=errors, email=email)


# ---------- Logout ----------
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------- Library helpers ----------
def author_errors(name, country):
    errors = []
    if not name:
        errors.append("Name is required")
    elif len(name) > 100:
        errors.append("Name is too long (100 characters at most)")
    if len(country) > 50:
        errors.append("Country is too long (50 characters at most)")
    return errors


def book_errors(title, price, author_id, publisher_id=1, category_id=1, publish_year=""):
    errors = []
    if not title:
        errors.append("Title is required")
    elif len(title) > 200:
        errors.append("Title is too long (200 characters at most)")
    try:
        value = float(price)
        if value < 0:
            errors.append("Price must not be negative")
    except (ValueError, TypeError):
        errors.append("Price must be a number")
    if not author_id or author_id < 1:
        errors.append("Author is required")
    if not publisher_id or publisher_id < 1:
        errors.append("Publisher is required")
    if not category_id or category_id < 1:
        errors.append("Category is required")
    if publish_year:
        if not publish_year.isdigit() or not 1901 <= int(publish_year) <= 2155:
            errors.append("Publish year must be between 1901 and 2155")
    return errors


def handle_library_post(form):
    """Run one action (add / edit / delete / favorite / featured) and return a list of errors."""
    errors = []
    kind = form.get("kind", "")
    conn = library_db()
    try:
        with conn.cursor() as cur:
            if kind == "author":
                name = form.get("name", "").strip()
                country = form.get("country", "").strip()
                errors = author_errors(name, country)
                photo = None
                if not errors:
                    photo, image_error = save_image("photo")
                    if image_error:
                        errors.append(image_error)
                if not errors:
                    cur.execute(
                        "INSERT INTO author (name, country, photo) VALUES (%s, %s, %s)",
                        (name, country or None, photo),
                    )

            elif kind == "edit_author":
                aid = form.get("author_id", type=int, default=0)
                name = form.get("name", "").strip()
                country = form.get("country", "").strip()
                errors = author_errors(name, country)
                if not errors and aid:
                    cur.execute(
                        "UPDATE author SET name = %s, country = %s WHERE author_id = %s",
                        (name, country or None, aid),
                    )

            elif kind == "edit_book":
                bid = form.get("book_id", type=int, default=0)
                title = form.get("title", "").strip()
                price = form.get("price", "").strip()
                author_id = form.get("author_id", type=int, default=0)
                publisher_id = form.get("publisher_id", type=int, default=0)
                category_id = form.get("category_id", type=int, default=0)
                publish_year = form.get("publish_year", "").strip()
                errors = book_errors(title, price, author_id, publisher_id, category_id, publish_year)
                if not errors:
                    try:
                        cur.execute(
                            "UPDATE book SET title = %s, price = %s, publish_year = %s, "
                            "author_id = %s, publisher_id = %s, category_id = %s "
                            "WHERE book_id = %s",
                            (title, float(price), publish_year or None,
                             author_id, publisher_id, category_id, bid),
                        )
                    except pymysql.err.IntegrityError:
                        errors.append("This author, publisher or category does not exist")

            elif kind == "delete_book":
                bid = form.get("book_id", type=int, default=0)
                if bid:
                    cur.execute("DELETE FROM favorites WHERE book_id = %s", (bid,))
                    cur.execute(
                        "UPDATE library_settings SET setting_value = NULL "
                        "WHERE setting_key = 'featured_book_id' AND setting_value = %s",
                        (str(bid),),
                    )
                    cur.execute("DELETE FROM book WHERE book_id = %s", (bid,))

            elif kind == "delete_author":
                aid = form.get("author_id", type=int, default=0)
                if aid:
                    cur.execute(
                        "SELECT book_id FROM book WHERE author_id = %s", (aid,)
                    )
                    linked_books = cur.fetchall()
                    for item in linked_books:
                        cur.execute(
                            "DELETE FROM favorites WHERE book_id = %s",
                            (item["book_id"],),
                        )
                        cur.execute(
                            "UPDATE library_settings SET setting_value = NULL "
                            "WHERE setting_key = 'featured_book_id' AND setting_value = %s",
                            (str(item["book_id"]),),
                        )
                    cur.execute("DELETE FROM book WHERE author_id = %s", (aid,))
                    cur.execute("DELETE FROM author WHERE author_id = %s", (aid,))

            elif kind == "book":
                title = form.get("title", "").strip()
                price = form.get("price", "").strip()
                author_id = form.get("author_id", type=int, default=0)
                publisher_id = form.get("publisher_id", type=int, default=0)
                category_id = form.get("category_id", type=int, default=0)
                publish_year = form.get("publish_year", "").strip()
                errors = book_errors(title, price, author_id, publisher_id, category_id, publish_year)
                cover = None
                if not errors:
                    cover, image_error = save_image("cover")
                    if image_error:
                        errors.append(image_error)
                if not errors:
                    try:
                        cur.execute(
                            "INSERT INTO book (title, price, publish_year, author_id, "
                            "publisher_id, category_id, cover) "
                            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                            (title, float(price), publish_year or None, author_id,
                             publisher_id, category_id, cover),
                        )
                    except pymysql.err.IntegrityError:
                        errors.append("This author, publisher or category does not exist")

            elif kind == "set_featured":
                bid = form.get("book_id", type=int, default=0)
                cur.execute("SELECT book_id FROM book WHERE book_id = %s", (bid,))
                if not cur.fetchone():
                    errors.append("Book not found")
                else:
                    cur.execute(
                        "INSERT INTO library_settings (setting_key, setting_value) "
                        "VALUES ('featured_book_id', %s) "
                        "ON DUPLICATE KEY UPDATE setting_value = VALUES(setting_value)",
                        (str(bid),),
                    )

            elif kind == "lend":
                # the administrator marks a book as lent to a member (a new open loan)
                bid = form.get("book_id", type=int, default=0)
                mid = form.get("member_id", type=int, default=0)
                cur.execute("SELECT book_id FROM book WHERE book_id = %s", (bid,))
                book_found = cur.fetchone()
                cur.execute("SELECT member_id FROM member WHERE member_id = %s", (mid,))
                member_found = cur.fetchone()
                cur.execute(
                    "SELECT loan_id FROM loan WHERE book_id = %s AND return_date IS NULL", (bid,)
                )
                already_out = cur.fetchone()
                if not book_found:
                    errors.append("Book not found")
                elif not member_found:
                    errors.append("Choose the member who borrows the book")
                elif already_out:
                    errors.append("This book is already on loan")
                else:
                    cur.execute(
                        "INSERT INTO loan (book_id, member_id, loan_date, return_date) "
                        "VALUES (%s, %s, CURDATE(), NULL)",
                        (bid, mid),
                    )

            elif kind == "return":
                # the book is back: close its open loan
                bid = form.get("book_id", type=int, default=0)
                cur.execute(
                    "UPDATE loan SET return_date = GREATEST(CURDATE(), loan_date) "
                    "WHERE book_id = %s AND return_date IS NULL",
                    (bid,),
                )
                if cur.rowcount == 0:
                    errors.append("This book is not on loan")

            elif kind == "toggle_favorite":
                bid = form.get("book_id", type=int, default=0)
                cur.execute("SELECT book_id FROM book WHERE book_id = %s", (bid,))
                if not cur.fetchone():
                    errors.append("Book not found")
                else:
                    cur.execute(
                        "SELECT favorite_id FROM favorites WHERE user_id = %s AND book_id = %s",
                        (session["user_id"], bid),
                    )
                    existing = cur.fetchone()
                    if existing:
                        cur.execute("DELETE FROM favorites WHERE favorite_id = %s", (existing["favorite_id"],))
                    else:
                        cur.execute(
                            "INSERT INTO favorites (user_id, book_id) VALUES (%s, %s)",
                            (session["user_id"], bid),
                        )
            else:
                errors.append("Unknown action")

        if errors:
            conn.rollback()
        else:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return errors


# ---------- Books, dashboard stats, search and filters ----------
@app.route("/books", methods=["GET", "POST"])
def books():
    if "user_id" not in session:
        return redirect(url_for("login"))

    errors = []
    form = {}

    if request.method == "POST":
        form = request.form
        kind = form.get("kind", "")
        # Only admins can create/edit/delete library records or change the featured book.
        # Any signed-in user may manage their own favorites.
        if kind != "toggle_favorite" and not is_admin():
            abort(403)

        errors = handle_library_post(form)

        if not errors:
            return redirect(request.referrer if request.referrer and request.referrer.startswith(request.host_url) else url_for("books"))

    search = request.args.get("search", "").strip()
    selected_author = request.args.get("author_id", "").strip()
    min_price = request.args.get("min_price", "").strip()
    max_price = request.args.get("max_price", "").strip()
    favorites_only = request.args.get("favorites") == "1"
    selected_category = request.args.get("category_id", "").strip()
    sort = request.args.get("sort", "").strip()
    sort_options = {
        "": ("Library order", "b.book_id"),
        "title": ("Title A to Z", "b.title"),
        "price_asc": ("Price: low to high", "b.price ASC, b.title"),
        "price_desc": ("Price: high to low", "b.price DESC, b.title"),
        "rating": ("Best rated", "avg_rating IS NULL, avg_rating DESC, review_count DESC, b.title"),
        "newest": ("Newest first", "b.publish_year IS NULL, b.publish_year DESC, b.title"),
    }
    if sort not in sort_options:
        sort = ""

    conditions = []
    params = []
    if selected_category:
        try:
            category_value = int(selected_category)
            conditions.append("b.category_id = %s")
            params.append(category_value)
        except ValueError:
            selected_category = ""

    if search:
        conditions.append("b.title LIKE %s")
        params.append(f"%{search}%")

    if selected_author:
        try:
            author_value = int(selected_author)
            conditions.append("b.author_id = %s")
            params.append(author_value)
        except ValueError:
            selected_author = ""

    if min_price:
        try:
            value = float(min_price)
            if value >= 0:
                conditions.append("b.price >= %s")
                params.append(value)
            else:
                min_price = ""
        except ValueError:
            min_price = ""

    if max_price:
        try:
            value = float(max_price)
            if value >= 0:
                conditions.append("b.price <= %s")
                params.append(value)
            else:
                max_price = ""
        except ValueError:
            max_price = ""

    if favorites_only:
        conditions.append(
            "EXISTS (SELECT 1 FROM favorites f WHERE f.book_id = b.book_id AND f.user_id = %s)"
        )
        params.append(session["user_id"])

    where_sql = (" WHERE " + " AND ".join(conditions)) if conditions else ""

    conn = library_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) AS total_books, COALESCE(AVG(price), 0) AS average_price, "
                "COALESCE(MAX(price), 0) AS highest_price FROM book"
            )
            stats = cur.fetchone()
            cur.execute("SELECT COUNT(*) AS total_authors FROM author")
            stats["total_authors"] = cur.fetchone()["total_authors"]

            cur.execute(
                "SELECT b.book_id, b.title, b.price, b.cover, a.name AS author_name "
                "FROM book b LEFT JOIN author a ON a.author_id = b.author_id "
                "ORDER BY b.price DESC, b.book_id LIMIT 1"
            )
            stats["most_expensive_book"] = cur.fetchone()

            cur.execute(
                "SELECT author_id, name, country, photo FROM author ORDER BY name"
            )
            author_rows = cur.fetchall()

            cur.execute("SELECT publisher_id, name FROM publisher ORDER BY name")
            publisher_rows = cur.fetchall()
            cur.execute("SELECT category_id, name FROM category ORDER BY name")
            category_rows = cur.fetchall()

            cur.execute(
                "SELECT b.book_id, b.title, b.price, b.author_id, b.cover, "
                "b.publisher_id, b.category_id, b.publish_year, "
                "a.name AS author_name, c.name AS category_name, "
                "(SELECT COUNT(*) FROM review r WHERE r.book_id = b.book_id) AS review_count, "
                "(SELECT ROUND(AVG(r.rating), 1) FROM review r WHERE r.book_id = b.book_id) AS avg_rating, "
                "EXISTS (SELECT 1 FROM loan l WHERE l.book_id = b.book_id "
                "AND l.return_date IS NULL) AS on_loan, "
                "EXISTS (SELECT 1 FROM favorites f WHERE f.book_id = b.book_id "
                "AND f.user_id = %s) AS is_favorite, "
                "EXISTS (SELECT 1 FROM library_settings s WHERE s.setting_key = 'featured_book_id' "
                "AND s.setting_value = CAST(b.book_id AS CHAR)) AS is_featured "
                "FROM book b LEFT JOIN author a ON a.author_id = b.author_id "
                "LEFT JOIN category c ON c.category_id = b.category_id"
                + where_sql
                + " ORDER BY " + sort_options[sort][1],
                [session["user_id"]] + params,
            )
            book_rows = cur.fetchall()

            cur.execute(
                "SELECT b.book_id, b.title, b.price, b.cover, a.name AS author_name "
                "FROM library_settings s JOIN book b "
                "ON s.setting_value = CAST(b.book_id AS CHAR) "
                "LEFT JOIN author a ON a.author_id = b.author_id "
                "WHERE s.setting_key = 'featured_book_id' LIMIT 1"
            )
            featured_book = cur.fetchone()
    finally:
        conn.close()

    return render_template(
        "books.html",
        books=book_rows,
        authors=author_rows,
        publishers=publisher_rows,
        categories=category_rows,
        errors=errors,
        form=form,
        stats=stats,
        search=search,
        selected_author=selected_author,
        min_price=min_price,
        max_price=max_price,
        favorites_only=favorites_only,
        selected_category=selected_category,
        sort=sort,
        sort_options=sort_options,
        featured_book=featured_book,
        is_admin=is_admin(),
    )


# ---------- Book detail ----------
@app.route("/book/<int:book_id>")
def book_detail(book_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = library_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT b.book_id, b.title, b.price, b.author_id, b.cover, b.publish_year, "
                "c.name AS category_name, p.name AS publisher_name, "
                "EXISTS (SELECT 1 FROM loan l WHERE l.book_id = b.book_id "
                "AND l.return_date IS NULL) AS on_loan, "
                "a.name AS author_name, a.country AS author_country, a.photo AS author_photo, "
                "EXISTS (SELECT 1 FROM favorites f WHERE f.book_id = b.book_id "
                "AND f.user_id = %s) AS is_favorite, "
                "EXISTS (SELECT 1 FROM library_settings s WHERE s.setting_key = 'featured_book_id' "
                "AND s.setting_value = CAST(b.book_id AS CHAR)) AS is_featured "
                "FROM book b LEFT JOIN author a ON a.author_id = b.author_id "
                "LEFT JOIN category c ON c.category_id = b.category_id "
                "LEFT JOIN publisher p ON p.publisher_id = b.publisher_id "
                "WHERE b.book_id = %s",
                (session["user_id"], book_id),
            )
            book = cur.fetchone()

            summary = None
            review_rows = []
            my_rating = None
            if book:
                cur.execute(
                    "SELECT COUNT(*) AS reviews, COALESCE(ROUND(AVG(rating), 2), 0) AS average_rating "
                    "FROM review WHERE book_id = %s",
                    (book_id,),
                )
                summary = cur.fetchone()
                cur.execute(
                    "SELECT m.name, r.rating, r.review_date "
                    "FROM review r JOIN member m ON m.member_id = r.member_id "
                    "WHERE r.book_id = %s ORDER BY r.review_date DESC, r.review_id DESC",
                    (book_id,),
                )
                review_rows = cur.fetchall()
                cur.execute(
                    "SELECT r.rating FROM review r JOIN member m ON m.member_id = r.member_id "
                    "WHERE r.book_id = %s AND m.email = %s",
                    (book_id, (session.get("email") or "").lower()),
                )
                mine = cur.fetchone()
                my_rating = mine["rating"] if mine else None
    finally:
        conn.close()

    if not book:
        abort(404)
    return render_template(
        "book_detail.html",
        book=book,
        summary=summary,
        review_rows=review_rows,
        my_rating=my_rating,
        is_admin=is_admin(),
    )


# ---------- Rate a book (Lab 5): one rating per member and book ----------
@app.route("/book/<int:book_id>/review", methods=["POST"])
def rate_book(book_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    action = request.form.get("action", "save")
    email = (session.get("email") or "").strip().lower()
    rating = request.form.get("rating", type=int)

    if action != "delete" and (rating is None or not 1 <= rating <= 5):
        flash("Choose a rating from 1 to 5.", "danger")
        return redirect(url_for("book_detail", book_id=book_id))

    conn = library_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT book_id FROM book WHERE book_id = %s", (book_id,))
            if not cur.fetchone():
                abort(404)

            # the website user is matched to a library member by email
            cur.execute("SELECT member_id FROM member WHERE email = %s", (email,))
            member = cur.fetchone()

            if action == "delete":
                if member:
                    cur.execute(
                        "DELETE FROM review WHERE book_id = %s AND member_id = %s",
                        (book_id, member["member_id"]),
                    )
                flash("Your review was removed.", "success")
            else:
                if not member:
                    cur.execute(
                        "INSERT INTO member (name, email, join_date) VALUES (%s, %s, CURDATE())",
                        (session.get("name") or email, email),
                    )
                    member_id = cur.lastrowid
                else:
                    member_id = member["member_id"]
                # UNIQUE (book_id, member_id): a second rating replaces the first one
                cur.execute(
                    "INSERT INTO review (book_id, member_id, rating, review_date) "
                    "VALUES (%s, %s, %s, CURDATE()) "
                    "ON DUPLICATE KEY UPDATE rating = VALUES(rating), review_date = CURDATE()",
                    (book_id, member_id, rating),
                )
                flash("Thank you! Your rating was saved.", "success")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return redirect(url_for("book_detail", book_id=book_id))



# ---------- Admin: one page to add, edit and delete everything ----------
ADMIN_MESSAGES = {
    "book": "Book added.",
    "author": "Author added.",
    "edit_book": "Book updated.",
    "edit_author": "Author updated.",
    "delete_book": "Book deleted (its loans and reviews too).",
    "delete_author": "Author deleted, with all of their books.",
    "set_featured": "Featured book changed.",
    "lend": "The book is now marked as on loan.",
    "return": "The book is back: it is available again.",
}


@app.route("/admin", methods=["GET", "POST"])
def admin_dashboard():
    gate = admin_gate()
    if gate:
        return gate

    errors = []
    form = {}
    if request.method == "POST":
        form = request.form
        errors = handle_library_post(form)
        if not errors:
            flash(ADMIN_MESSAGES.get(form.get("kind", ""), "Saved."), "success")
            return redirect(url_for("admin_dashboard"))

    conn = library_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT (SELECT COUNT(*) FROM book) AS total_books, "
                "(SELECT COUNT(*) FROM author) AS total_authors, "
                "(SELECT COUNT(*) FROM member) AS total_members, "
                "(SELECT COUNT(*) FROM loan) AS total_loans, "
                "(SELECT COUNT(*) FROM review) AS total_reviews, "
                "(SELECT COALESCE(AVG(price), 0) FROM book) AS average_price"
            )
            stats = cur.fetchone()

            cur.execute(
                "SELECT b.book_id, b.title, b.price, b.publish_year, b.cover, "
                "b.author_id, b.publisher_id, b.category_id, "
                "a.name AS author_name, c.name AS category_name, "
                "(SELECT COUNT(*) FROM review r WHERE r.book_id = b.book_id) AS review_count, "
                "(SELECT m.name FROM loan l JOIN member m ON m.member_id = l.member_id "
                "WHERE l.book_id = b.book_id AND l.return_date IS NULL "
                "ORDER BY l.loan_date DESC LIMIT 1) AS borrower, "
                "EXISTS (SELECT 1 FROM loan l WHERE l.book_id = b.book_id "
                "AND l.return_date IS NULL) AS on_loan, "
                "EXISTS (SELECT 1 FROM library_settings s WHERE s.setting_key = 'featured_book_id' "
                "AND s.setting_value = CAST(b.book_id AS CHAR)) AS is_featured "
                "FROM book b LEFT JOIN author a ON a.author_id = b.author_id "
                "LEFT JOIN category c ON c.category_id = b.category_id "
                "ORDER BY b.book_id"
            )
            book_rows = cur.fetchall()

            cur.execute(
                "SELECT a.author_id, a.name, a.country, a.photo, "
                "(SELECT COUNT(*) FROM book b WHERE b.author_id = a.author_id) AS book_count "
                "FROM author a ORDER BY a.name"
            )
            author_rows = cur.fetchall()
            cur.execute("SELECT publisher_id, name FROM publisher ORDER BY name")
            publisher_rows = cur.fetchall()
            cur.execute("SELECT category_id, name FROM category ORDER BY name")
            category_rows = cur.fetchall()
            cur.execute("SELECT member_id, name FROM member ORDER BY name")
            member_rows = cur.fetchall()
    finally:
        conn.close()

    return render_template(
        "admin.html",
        members=member_rows,
        stats=stats,
        books=book_rows,
        authors=author_rows,
        publishers=publisher_rows,
        categories=category_rows,
        errors=errors,
        form=form,
        is_admin=True,
    )


# =====================================================================
# Lab 4 - Part II: search pages (F2.1 - F2.6)
# Every page is one simple SELECT per table; the same SQL is in problem2_Queries.sql.
# =====================================================================
def run_select(sql, params=()):
    """Run a SELECT with placeholders (%s) and return (column names, rows)."""
    conn = library_db()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            columns = [col[0] for col in cur.description]
            return columns, cur.fetchall()
    finally:
        conn.close()


def report(title, sql, note="", params=()):
    columns, rows = run_select(sql, params)
    return {"title": title, "note": note, "columns": columns, "rows": rows}


def report_page(page_title, subtitle, sections):
    return render_template(
        "report.html",
        page_title=page_title,
        subtitle=subtitle,
        sections=sections,
        is_admin=is_admin(),
    )


# ---------- F2.1 Search books (WHERE, LIKE, BETWEEN) ----------
@app.route("/search")
def search_books():
    if "user_id" not in session:
        return redirect(url_for("login"))

    keyword = request.args.get("keyword", "").strip()
    min_price = request.args.get("min_price", "").strip()
    max_price = request.args.get("max_price", "").strip()
    category_id = request.args.get("category_id", "").strip()
    errors = []

    low, high = 0.0, 99999999.99
    try:
        if min_price:
            low = float(min_price)
        if max_price:
            high = float(max_price)
    except ValueError:
        errors.append("Prices must be numbers")
    if low < 0 or high < 0:
        errors.append("Prices must not be negative")
    if low > high:
        errors.append("The minimum price must not be larger than the maximum price")

    sql = (
        "SELECT b.book_id, b.title, a.name AS author, c.name AS category, b.price "
        "FROM book b "
        "JOIN author a ON b.author_id = a.author_id "
        "JOIN category c ON b.category_id = c.category_id "
        "WHERE b.title LIKE %s AND b.price BETWEEN %s AND %s"
    )
    params = [f"%{keyword}%", low, high]
    if category_id.isdigit():
        sql += " AND b.category_id = %s"
        params.append(int(category_id))
    else:
        category_id = ""
    sql += " ORDER BY b.price ASC"

    rows = []
    if not errors:
        # placeholders: the text typed by the user is sent as data, never pasted into the SQL
        _, rows = run_select(sql, params)
    _, categories = run_select("SELECT category_id, name FROM category ORDER BY name")

    return render_template(
        "search.html",
        rows=rows,
        errors=errors,
        categories=categories,
        keyword=keyword,
        min_price=min_price,
        max_price=max_price,
        category_id=category_id,
        is_admin=is_admin(),
    )


# ---------- F2.2 Catalogue (JOIN) ----------
@app.route("/catalogue")
def catalogue():
    gate = admin_gate()
    if gate:
        return gate
    sections = [report(
        "All books",
        "SELECT b.book_id AS id, b.title, a.name AS author, p.name AS publisher, "
        "c.name AS category, b.publish_year AS year, b.price "
        "FROM book b "
        "JOIN author a ON b.author_id = a.author_id "
        "JOIN publisher p ON b.publisher_id = p.publisher_id "
        "JOIN category c ON b.category_id = c.category_id "
        "ORDER BY b.book_id",
    )]
    return report_page("Catalogue", "Every book with the names of its author, publisher and category.", sections)


# ---------- F2.3 Reports (GROUP BY, HAVING) ----------
@app.route("/reports")
def reports():
    gate = admin_gate()
    if gate:
        return gate
    sections = [
        report(
            "Books and average price of each category",
            "SELECT c.name AS category, COUNT(b.book_id) AS books, ROUND(AVG(b.price), 2) AS average_price "
            "FROM category c LEFT JOIN book b ON b.category_id = c.category_id "
            "GROUP BY c.category_id, c.name ORDER BY c.name",
        ),
        report(
            "Authors who wrote at least 2 books",
            "SELECT a.name AS author, COUNT(*) AS books "
            "FROM author a JOIN book b ON b.author_id = a.author_id "
            "GROUP BY a.author_id, a.name HAVING COUNT(*) >= 2 "
            "ORDER BY books DESC, a.name",
        ),
        report(
            "The whole library: total, smallest and largest price",
            "SELECT SUM(price) AS total_price, MIN(price) AS smallest_price, "
            "MAX(price) AS largest_price FROM book",
        ),
    ]
    return report_page("Reports", "Numbers about the books of the library.", sections)


# ---------- F2.4 Loans (JOIN, LEFT JOIN) ----------
@app.route("/loans")
def loans():
    gate = admin_gate()
    if gate:
        return gate
    sections = [
        report(
            "Loans not returned yet",
            "SELECT l.loan_id, b.title AS book, m.name AS member, l.loan_date "
            "FROM loan l "
            "JOIN book b ON l.book_id = b.book_id "
            "JOIN member m ON l.member_id = m.member_id "
            "WHERE l.return_date IS NULL ORDER BY l.loan_date",
        ),
        report(
            "Members who never borrowed a book",
            "SELECT m.member_id, m.name, m.email "
            "FROM member m LEFT JOIN loan l ON l.member_id = m.member_id "
            "WHERE l.loan_id IS NULL",
        ),
        report(
            "Books that were never borrowed",
            "SELECT b.book_id, b.title "
            "FROM book b LEFT JOIN loan l ON l.book_id = b.book_id "
            "WHERE l.loan_id IS NULL",
        ),
    ]
    return report_page("Loans", "Who has a book, who has never borrowed, and which books stay on the shelf.", sections)


# ---------- F2.5 Most borrowed (GROUP BY, ORDER BY, LIMIT) ----------
@app.route("/most-borrowed")
def most_borrowed():
    gate = admin_gate()
    if gate:
        return gate
    sections = [
        report(
            "The 3 most borrowed books",
            "SELECT b.title, COUNT(*) AS loans "
            "FROM loan l JOIN book b ON l.book_id = b.book_id "
            "GROUP BY b.book_id, b.title ORDER BY loans DESC, b.title LIMIT 3",
        ),
        report(
            "The member with the most loans",
            "SELECT m.name, COUNT(*) AS loans "
            "FROM loan l JOIN member m ON l.member_id = m.member_id "
            "GROUP BY m.member_id, m.name ORDER BY loans DESC, m.name LIMIT 1",
        ),
    ]
    return report_page("Most borrowed", "The books and the member with the most loans.", sections)


# ---------- F2.6 Authors and books (LEFT JOIN, JOIN) ----------
@app.route("/authors-books")
def authors_books():
    gate = admin_gate()
    if gate:
        return gate
    sections = [
        report(
            "Every author with the number of books",
            "SELECT a.name AS author, COUNT(b.book_id) AS books "
            "FROM author a LEFT JOIN book b ON b.author_id = a.author_id "
            "GROUP BY a.author_id, a.name ORDER BY books DESC, a.name",
            note="Authors with 0 books are included.",
        ),
        report(
            "Books whose author and publisher come from the same country",
            "SELECT b.title, a.name AS author, p.name AS publisher, a.country "
            "FROM book b "
            "JOIN author a ON b.author_id = a.author_id "
            "JOIN publisher p ON b.publisher_id = p.publisher_id "
            "WHERE a.country = p.country ORDER BY b.title",
        ),
    ]
    return report_page("Authors and books", "Authors with their number of books, and local publishing.", sections)


# =====================================================================
# Lab 5 - Part II: new pages (F2.1 - F2.6 of Lab 5)
# The same SQL is in problem2_Queries.sql. F2.1 and F2.3 use the view book_details.
# =====================================================================

# ---------- Lab 5 F2.1 Above the average (scalar subquery) ----------
@app.route("/above-average")
def above_average():
    gate = admin_gate()
    if gate:
        return gate
    sections = [report(
        "Books that cost more than the average price of the library",
        "SELECT bd.title, bd.author_name AS author, bd.price, "
        "(SELECT ROUND(AVG(price), 2) FROM book) AS average_price "
        "FROM book_details bd "
        "WHERE bd.price > (SELECT AVG(price) FROM book) "
        "ORDER BY bd.price DESC",
        note="Scalar subquery: the average price is computed once and compared with every book.",
    )]
    return report_page("Above the average", "The books dearer than the average book, most expensive first.", sections)


# ---------- Lab 5 F2.2 Never borrowed (NOT EXISTS) ----------
@app.route("/never-borrowed")
def never_borrowed():
    gate = admin_gate()
    if gate:
        return gate
    sections = [
        report(
            "Books that were never borrowed",
            "SELECT b.book_id, b.title FROM book b "
            "WHERE NOT EXISTS (SELECT * FROM loan l WHERE l.book_id = b.book_id) "
            "ORDER BY b.book_id",
        ),
        report(
            "Members who never borrowed a book",
            "SELECT m.member_id, m.name, m.email FROM member m "
            "WHERE NOT EXISTS (SELECT * FROM loan l WHERE l.member_id = m.member_id) "
            "ORDER BY m.member_id",
        ),
    ]
    return report_page("Never borrowed", "Same rows as the LEFT JOIN pages of Lab 4, written with NOT EXISTS.", sections)


# ---------- Lab 5 F2.3 Best of the category (correlated subquery) ----------
@app.route("/best-of-category")
def best_of_category():
    gate = admin_gate()
    if gate:
        return gate
    sections = [
        report(
            "The most expensive book of each category",
            "SELECT bd.category_name, bd.title, bd.price FROM book_details bd "
            "WHERE bd.price = (SELECT MAX(x.price) FROM book x WHERE x.category_id = bd.category_id) "
            "ORDER BY bd.category_name",
        ),
        report(
            "Books that cost more than the average price of their own category",
            "SELECT bd.category_name, bd.title, bd.price, "
            "(SELECT ROUND(AVG(x.price), 2) FROM book x WHERE x.category_id = bd.category_id) AS category_average "
            "FROM book_details bd "
            "WHERE bd.price > (SELECT AVG(x.price) FROM book x WHERE x.category_id = bd.category_id) "
            "ORDER BY bd.category_name, bd.price DESC",
            note="Correlated subquery: it runs again for every book, with the category of that book.",
        ),
    ]
    return report_page("Best of the category", "Compare every book with the books of its own category.", sections)


# ---------- Lab 5 F2.4 Active members (derived table, EXISTS) ----------
@app.route("/active-members")
def active_members():
    gate = admin_gate()
    if gate:
        return gate
    sections = [
        report(
            "Average number of loans per member",
            "SELECT ROUND(AVG(t.loans), 2) AS average_loans "
            "FROM (SELECT m.member_id, COUNT(l.loan_id) AS loans "
            "FROM member m LEFT JOIN loan l ON l.member_id = m.member_id "
            "GROUP BY m.member_id) t",
            note="Members with 0 loans count too.",
        ),
        report(
            "Members who have more loans than the average",
            "SELECT m.member_id, m.name, t.loans, ROUND(av.average_loans, 2) AS average_loans "
            "FROM (SELECT m1.member_id, COUNT(l.loan_id) AS loans "
            "FROM member m1 LEFT JOIN loan l ON l.member_id = m1.member_id "
            "GROUP BY m1.member_id) t "
            "JOIN member m ON m.member_id = t.member_id "
            "JOIN (SELECT AVG(c.loans) AS average_loans "
            "FROM (SELECT COUNT(l.loan_id) AS loans "
            "FROM member m2 LEFT JOIN loan l ON l.member_id = m2.member_id "
            "GROUP BY m2.member_id) c) av "
            "WHERE t.loans > av.average_loans "
            "ORDER BY t.loans DESC, m.name",
        ),
        report(
            "Authors who have at least one book that was borrowed",
            "SELECT a.author_id, a.name AS author FROM author a "
            "WHERE EXISTS (SELECT * FROM book b JOIN loan l ON l.book_id = b.book_id "
            "WHERE b.author_id = a.author_id) ORDER BY a.name",
        ),
    ]
    return report_page("Active members", "Who borrows more than the average member, and whose books are read.", sections)


# ---------- Lab 5 F2.5 Reviews (LEFT JOIN, CASE, COALESCE, HAVING) ----------
@app.route("/reviews")
def reviews():
    gate = admin_gate()
    if gate:
        return gate
    sections = [
        report(
            "Every book with its number of reviews, average rating and label",
            "SELECT b.book_id, b.title, COUNT(r.review_id) AS reviews, "
            "COALESCE(ROUND(AVG(r.rating), 2), 0) AS average_rating, "
            "CASE WHEN COUNT(r.review_id) = 0 THEN 'No review' "
            "WHEN AVG(r.rating) >= 4.5 THEN 'Excellent' "
            "WHEN AVG(r.rating) >= 3.5 THEN 'Good' "
            "ELSE 'Fair' END AS label "
            "FROM book b LEFT JOIN review r ON r.book_id = b.book_id "
            "GROUP BY b.book_id, b.title ORDER BY average_rating DESC, b.title",
            note="Excellent: 4.5 or more. Good: 3.5 or more. Fair: less. Books without review show 0.",
        ),
        report(
            "Books whose average rating is higher than the average of all the ratings",
            "SELECT b.book_id, b.title, COUNT(r.review_id) AS reviews, "
            "ROUND(AVG(r.rating), 2) AS average_rating, "
            "(SELECT ROUND(AVG(rating), 2) FROM review) AS all_ratings_average "
            "FROM book b JOIN review r ON r.book_id = b.book_id "
            "GROUP BY b.book_id, b.title "
            "HAVING AVG(r.rating) > (SELECT AVG(rating) FROM review) "
            "ORDER BY average_rating DESC, b.title",
        ),
    ]
    return report_page("Reviews", "What the members think of the books.", sections)


# ---------- Lab 5 F2.6 Countries and people (UNION, INTERSECT, EXCEPT) ----------
@app.route("/countries-people")
def countries_people():
    gate = admin_gate()
    if gate:
        return gate
    sections = [
        report(
            "Countries of the authors and of the publishers (each once)",
            "SELECT country FROM author WHERE country IS NOT NULL "
            "UNION SELECT country FROM publisher WHERE country IS NOT NULL "
            "ORDER BY country",
        ),
        report(
            "Countries that have both an author and a publisher",
            "SELECT country FROM author WHERE country IS NOT NULL "
            "INTERSECT SELECT country FROM publisher WHERE country IS NOT NULL "
            "ORDER BY country",
            note="INTERSECT needs MySQL 8.0.31 or later.",
        ),
        report(
            "Countries that have an author but no publisher",
            "SELECT country FROM author WHERE country IS NOT NULL "
            "EXCEPT SELECT country FROM publisher WHERE country IS NOT NULL "
            "ORDER BY country",
            note="EXCEPT needs MySQL 8.0.31 or later.",
        ),
        report(
            "Authors and members in one list",
            "SELECT name, 'Author' AS type FROM author "
            "UNION SELECT name, 'Member' AS type FROM member "
            "ORDER BY name",
        ),
    ]
    return report_page("Countries and people", "Set operators: UNION, INTERSECT and EXCEPT.", sections)


@app.errorhandler(403)
def forbidden(_error):
    return render_template("forbidden.html"), 403


if __name__ == "__main__":
    app.run(debug=True)

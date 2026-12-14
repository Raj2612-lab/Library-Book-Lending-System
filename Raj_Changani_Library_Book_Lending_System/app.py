from flask import Flask, render_template, request, redirect, url_for, flash
import sqlite3, re, os
from datetime import datetime, date
from pathlib import Path
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "library.db"
DATA_PATH = BASE_DIR / "data" / "library_loans.csv"
CHART_DIR = BASE_DIR / "static" / "charts"
CHART_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.secret_key = "change-this-development-key"

GENRES = ("Fiction", "Science", "Technology", "History", "Biography", "Literature")
LOAN_STATUSES = ("Issued", "Returned", "Overdue")
ISBN_PATTERN = re.compile(r"^(978|979)\d{10}$")
MEMBER_PATTERN = re.compile(r"^LIB-\d{4}-\d{3}$")

class BorrowLimitExceededError(Exception):
    """Raised when a member tries to hold more than three active loans."""

def validate_isbn(isbn):
    return bool(ISBN_PATTERN.fullmatch(isbn.strip()))

def validate_member_id(member_id):
    return bool(MEMBER_PATTERN.fullmatch(member_id.strip().upper()))

def calculate_loan_duration(issue_date, return_date):
    start = datetime.strptime(issue_date, "%Y-%m-%d").date()
    end = datetime.strptime(return_date, "%Y-%m-%d").date()
    if end < start:
        raise ValueError("Return date cannot be earlier than issue date.")
    return (end - start).days

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    conn = get_db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS members (
        member_id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL,
        joined_on TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS books (
        book_id INTEGER PRIMARY KEY AUTOINCREMENT, isbn TEXT UNIQUE NOT NULL,
        title TEXT NOT NULL, author TEXT NOT NULL, genre TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS loans (
        loan_id INTEGER PRIMARY KEY AUTOINCREMENT,
        book_id INTEGER NOT NULL REFERENCES books(book_id),
        member_id TEXT NOT NULL REFERENCES members(member_id),
        issue_date TEXT NOT NULL, due_date TEXT NOT NULL, return_date TEXT,
        status TEXT NOT NULL DEFAULT 'Issued'
    );
    """)
    conn.commit()
    conn.close()

def seed_database():
    conn = get_db()
    count = conn.execute("SELECT COUNT(*) FROM loans").fetchone()[0]
    if count == 0:
        if conn.execute("SELECT COUNT(*) FROM members").fetchone()[0] == 0:
            for i in range(1, 31):
                mid = f"LIB-2026-{i:03d}"
                conn.execute("INSERT INTO members VALUES (?,?,?,?)",
                    (mid, f"Member {i:02d}", f"member{i}@example.com", "2026-01-01"))
        if conn.execute("SELECT COUNT(*) FROM books").fetchone()[0] == 0:
            for i in range(1, 41):
                isbn = f"978{(1000000000+i):010d}"
                genre = GENRES[(i-1) % len(GENRES)]
                conn.execute("INSERT INTO books(isbn,title,author,genre) VALUES (?,?,?,?)",
                    (isbn, f"Library Book {i:02d}", f"Author {i:02d}", genre))
        book_rows = conn.execute("SELECT book_id FROM books ORDER BY book_id").fetchall()
        member_rows = conn.execute("SELECT member_id FROM members ORDER BY member_id").fetchall()
        rng = random.Random(42)
        start = date(2025, 1, 1)
        for i in range(200):
            issued = start + timedelta(days=rng.randint(0, 680))
            returned = issued + timedelta(days=rng.randint(3, 28))
            due = issued + timedelta(days=14)
            status = "Returned" if i % 5 != 0 else "Issued"
            ret = returned.isoformat() if status == "Returned" else None
            conn.execute("""INSERT INTO loans(book_id,member_id,issue_date,due_date,return_date,status)
                         VALUES (?,?,?,?,?,?)""",
                (book_rows[i % len(book_rows)]["book_id"],
                 member_rows[i % len(member_rows)]["member_id"],
                 issued.isoformat(), due.isoformat(), ret, status))
        conn.commit()
    conn.close()
    export_csv()

def export_csv():
    conn = get_db()
    rows = conn.execute("""SELECT l.loan_id, b.isbn, b.title, b.author, b.genre,
                           l.member_id, l.issue_date, l.due_date, l.return_date, l.status
                           FROM loans l JOIN books b ON b.book_id=l.book_id
                           ORDER BY l.loan_id""").fetchall()
    conn.close()
    import csv
    with open(DATA_PATH, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["loan_id","isbn","title","author","genre","member_id",
                         "issue_date","due_date","return_date","status"])
        writer.writerows([tuple(row) for row in rows])

def active_loan_count(member_id, exclude_loan_id=None):
    conn = get_db()
    sql = "SELECT COUNT(*) FROM loans WHERE member_id=? AND status='Issued'"
    args = [member_id]
    if exclude_loan_id is not None:
        sql += " AND loan_id<>?"
        args.append(exclude_loan_id)
    count = conn.execute(sql, args).fetchone()[0]
    conn.close()
    return count

def load_analysis():
    export_csv()
    df = pd.read_csv(DATA_PATH)
    df["issue_date"] = pd.to_datetime(df["issue_date"], errors="coerce")
    df["return_date"] = pd.to_datetime(df["return_date"], errors="coerce")
    df["loan_days"] = (df["return_date"] - df["issue_date"]).dt.days
    df["month"] = df["issue_date"].dt.to_period("M").astype(str)
    df = df.dropna(subset=["genre", "member_id", "issue_date"])
    # Required Python structures: list of dictionaries, dictionary index, tuple and set.
    loan_records = df.to_dict(orient="records")
    member_index = {record["member_id"]: record for record in loan_records}
    unique_genres = set(df["genre"].dropna().tolist())
    fixed_statuses = LOAN_STATUSES
    genre_counts = df.groupby("genre")["loan_id"].count().sort_values(ascending=False)
    # The structures above support record-level access and unique/fixed category handling.
    _structure_summary = (len(loan_records), len(member_index), len(unique_genres), len(fixed_statuses))
    duration = df["loan_days"].dropna()
    mean_duration = float(np.mean(duration)) if len(duration) else 0.0
    top_borrowers = df.groupby("member_id")["loan_id"].count().sort_values(ascending=False).head(5)
    monthly = df.groupby("month")["loan_id"].count().sort_index()
    if len(genre_counts):
        plt.figure(figsize=(6,4))
        plt.pie(genre_counts.values, labels=genre_counts.index, autopct="%1.1f%%", startangle=90)
        plt.title("Loans by Genre")
        plt.tight_layout()
        plt.savefig(CHART_DIR/"loans_by_genre.png", dpi=140)
        plt.close()
    if len(monthly):
        plt.figure(figsize=(8,4))
        plt.bar(monthly.index, monthly.values, label="Books issued")
        plt.title("Monthly Book Issues")
        plt.xlabel("Month")
        plt.ylabel("Number of issues")
        plt.xticks(rotation=60, ha="right")
        plt.legend()
        plt.tight_layout()
        plt.savefig(CHART_DIR/"monthly_issues.png", dpi=140)
        plt.close()
    return {
        "total": int(len(df)),
        "genres": [(str(k), int(v)) for k,v in genre_counts.items()],
        "mean_duration": round(mean_duration, 2),
        "top_borrowers": [(str(k), int(v)) for k,v in top_borrowers.items()],
        "monthly": [(str(k), int(v)) for k,v in monthly.items()],
    }

@app.route("/")
def index():
    conn = get_db()
    stats = {
        "books": conn.execute("SELECT COUNT(*) FROM books").fetchone()[0],
        "members": conn.execute("SELECT COUNT(*) FROM members").fetchone()[0],
        "loans": conn.execute("SELECT COUNT(*) FROM loans").fetchone()[0],
        "active": conn.execute("SELECT COUNT(*) FROM loans WHERE status='Issued'").fetchone()[0],
    }
    recent = conn.execute("""SELECT l.loan_id,b.title,l.member_id,l.issue_date,l.due_date,l.status
                            FROM loans l JOIN books b ON b.book_id=l.book_id
                            ORDER BY l.loan_id DESC LIMIT 8""").fetchall()
    conn.close()
    return render_template("index.html", stats=stats, recent=recent)

@app.route("/books", methods=["GET","POST"])
def books():
    conn = get_db()
    if request.method == "POST":
        try:
            isbn=request.form["isbn"].strip()
            title=request.form["title"].strip()
            author=request.form["author"].strip()
            genre=request.form["genre"]
            if not validate_isbn(isbn):
                raise ValueError("ISBN must contain 13 digits and start with 978 or 979.")
            if not title or not author or genre not in GENRES:
                raise ValueError("Please complete all book fields.")
            conn.execute("INSERT INTO books(isbn,title,author,genre) VALUES (?,?,?,?)",
                         (isbn,title,author,genre))
            conn.commit()
            flash("Book added successfully.","success")
        except (ValueError, sqlite3.IntegrityError) as e:
            flash(str(e),"error")
        finally:
            conn.close()
        return redirect(url_for("books"))
    q=request.args.get("q","").strip()
    rows=conn.execute("""SELECT * FROM books WHERE title LIKE ? OR author LIKE ? OR isbn LIKE ?
                         ORDER BY title""",(f"%{q}%",f"%{q}%",f"%{q}%")).fetchall()
    conn.close()
    return render_template("books.html", books=rows, genres=GENRES, q=q)

@app.route("/members", methods=["GET","POST"])
def members():
    conn=get_db()
    if request.method=="POST":
        try:
            mid=request.form["member_id"].strip().upper()
            name=request.form["name"].strip()
            email=request.form["email"].strip()
            if not validate_member_id(mid):
                raise ValueError("Member ID must follow LIB-YYYY-###, for example LIB-2026-001.")
            if not name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                raise ValueError("Enter a name and a valid email address.")
            conn.execute("INSERT INTO members VALUES (?,?,?,?)",
                         (mid,name,email,date.today().isoformat()))
            conn.commit()
            flash("Member registered successfully.","success")
        except (ValueError, sqlite3.IntegrityError) as e:
            flash(str(e),"error")
        finally:
            conn.close()
        return redirect(url_for("members"))
    q=request.args.get("q","").strip()
    rows=conn.execute("SELECT * FROM members WHERE member_id LIKE ? OR name LIKE ? ORDER BY name",
                      (f"%{q}%",f"%{q}%")).fetchall()
    conn.close()
    return render_template("members.html", members=rows, q=q)

@app.route("/loans", methods=["GET","POST"])
def loans():
    conn=get_db()
    if request.method=="POST":
        try:
            member_id=request.form["member_id"].strip().upper()
            isbn=request.form["isbn"].strip()
            issue=request.form["issue_date"]
            due=request.form["due_date"]
            if not validate_member_id(member_id):
                raise ValueError("Member ID format is invalid.")
            if not validate_isbn(isbn):
                raise ValueError("ISBN must be a valid 13-digit ISBN beginning 978 or 979.")
            issue_dt=datetime.strptime(issue,"%Y-%m-%d").date()
            due_dt=datetime.strptime(due,"%Y-%m-%d").date()
            if due_dt < issue_dt:
                raise ValueError("Due date cannot be earlier than issue date.")
            member=conn.execute("SELECT member_id FROM members WHERE member_id=?",(member_id,)).fetchone()
            book=conn.execute("SELECT book_id FROM books WHERE isbn=?",(isbn,)).fetchone()
            if not member or not book:
                raise ValueError("Member or book was not found.")
            if active_loan_count(member_id) >= 3:
                raise BorrowLimitExceededError("Borrow limit reached: a member can hold only 3 active books.")
            already=conn.execute("SELECT 1 FROM loans WHERE book_id=? AND status='Issued'",(book["book_id"],)).fetchone()
            if already:
                raise ValueError("This book is already issued and has not been returned.")
            conn.execute("""INSERT INTO loans(book_id,member_id,issue_date,due_date,status)
                            VALUES (?,?,?,?, 'Issued')""",(book["book_id"],member_id,issue,due))
            conn.commit()
            flash("Book issue recorded successfully.","success")
        except BorrowLimitExceededError as e:
            flash(str(e),"error")
        except (ValueError, KeyError, sqlite3.Error) as e:
            flash(str(e),"error")
        else:
            pass
        finally:
            conn.close()
        return redirect(url_for("loans"))
    q=request.args.get("q","").strip()
    rows=conn.execute("""SELECT l.*,b.title,b.isbn,m.name FROM loans l
                         JOIN books b ON b.book_id=l.book_id JOIN members m ON m.member_id=l.member_id
                         WHERE b.title LIKE ? OR l.member_id LIKE ? OR b.isbn LIKE ?
                         ORDER BY l.loan_id DESC""",(f"%{q}%",f"%{q}%",f"%{q}%")).fetchall()
    books_list=conn.execute("SELECT book_id,isbn,title FROM books ORDER BY title").fetchall()
    members_list=conn.execute("SELECT member_id,name FROM members ORDER BY name").fetchall()
    conn.close()
    return render_template("loans.html", loans=rows, books=books_list, members=members_list, q=q)

@app.route("/loans/<int:loan_id>/return", methods=["POST"])
def return_book(loan_id):
    conn=get_db()
    try:
        row=conn.execute("SELECT * FROM loans WHERE loan_id=?",(loan_id,)).fetchone()
        if not row:
            raise ValueError("Loan record not found.")
        if row["status"]=="Returned":
            raise ValueError("This book has already been returned.")
        returned=request.form.get("return_date") or date.today().isoformat()
        days=calculate_loan_duration(row["issue_date"],returned)
        conn.execute("UPDATE loans SET return_date=?,status='Returned' WHERE loan_id=?",
                     (returned,loan_id))
        conn.commit()
        flash(f"Return saved. Loan duration: {days} days.","success")
    except (ValueError, sqlite3.Error) as e:
        flash(str(e),"error")
    else:
        pass
    finally:
        conn.close()
    return redirect(url_for("loans"))

@app.route("/loans/<int:loan_id>/edit", methods=["GET","POST"])
def edit_loan(loan_id):
    conn=get_db()
    if request.method=="POST":
        try:
            issue=request.form["issue_date"]; due=request.form["due_date"]
            datetime.strptime(issue,"%Y-%m-%d"); datetime.strptime(due,"%Y-%m-%d")
            if due < issue: raise ValueError("Due date cannot be earlier than issue date.")
            conn.execute("UPDATE loans SET issue_date=?,due_date=? WHERE loan_id=?",(issue,due,loan_id))
            conn.commit(); flash("Loan record updated.","success")
            return redirect(url_for("loans"))
        except (ValueError,sqlite3.Error) as e:
            flash(str(e),"error")
    row=conn.execute("SELECT * FROM loans WHERE loan_id=?",(loan_id,)).fetchone()
    conn.close()
    if not row: flash("Loan record not found.","error"); return redirect(url_for("loans"))
    return render_template("edit_loan.html", loan=row)

@app.route("/loans/<int:loan_id>/delete", methods=["POST"])
def delete_loan(loan_id):
    conn=get_db()
    try:
        conn.execute("DELETE FROM loans WHERE loan_id=?",(loan_id,))
        conn.commit(); flash("Loan record deleted.","success")
    except sqlite3.Error as e: flash(str(e),"error")
    finally: conn.close()
    return redirect(url_for("loans"))

@app.route("/analysis")
def analysis():
    try:
        results=load_analysis()
        return render_template("analysis.html", results=results)
    except (FileNotFoundError, ValueError, KeyError) as e:
        flash(f"Could not prepare analysis: {e}","error")
        return redirect(url_for("index"))

@app.route("/loans/<int:loan_id>/delete-book", methods=["POST"])
def delete_book(loan_id):
    conn=get_db()
    try:
        conn.execute("DELETE FROM books WHERE book_id=?",(loan_id,))
        conn.commit(); flash("Book deleted.","success")
    except sqlite3.Error as e: flash(f"Book could not be deleted: {e}","error")
    finally: conn.close()
    return redirect(url_for("books"))

@app.route("/health")
def health():
    return {"status":"ok"}

if __name__ == "__main__":
    init_db()
    seed_database()
    app.run(debug=True)

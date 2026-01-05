from flask import Flask, render_template, url_for, redirect, request, flash, Response
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, date
from sqlalchemy import func
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///expense.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = 'my-secret-key'

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login' # Where to redirect if not logged in

# --- MODELS ---
class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    # Relationship to link expenses to a user
    expenses = db.relationship('Expense', backref='owner', lazy=True)

class Expense(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    description = db.Column(db.String(120), nullable=False)
    category = db.Column(db.String(50), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    date = db.Column(db.Date, nullable=False, default=date.today)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

CATEGORIES = ['Food', 'Utilities', 'Groceries', 'Health']

def parse_date_or_none(s: str):
    if not s: return None
    try: return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError: return None

# --- AUTH ROUTES ---

@app.route("/register", methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        user_exists = User.query.filter_by(username=username).first()
        if user_exists:
            flash("Username already exists", "error")
            return redirect(url_for('register'))
        
        hashed_pw = generate_password_hash(password, method='pbkdf2:sha256')
        new_user = User(username=username, password=hashed_pw)
        db.session.add(new_user)
        db.session.commit()
        flash("Registration successful! Please login.", "success")
        return redirect(url_for('login'))
    
    return render_template("register.html")

@app.route("/login", methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        
        if user and check_password_hash(user.password, password):
            login_user(user)
            return redirect(url_for('index'))
        
        flash("Invalid username or password", "error")
    return render_template("login.html")

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

# --- APP ROUTES (Updated with @login_required and user filtering) ---

@app.route("/")
@login_required
def index():
    start_str = (request.args.get("start") or "").strip()
    end_str = (request.args.get("end") or "").strip()
    selected_category = (request.args.get("category") or "").strip()

    start_date = parse_date_or_none(start_str)
    end_date = parse_date_or_none(end_str)

    # Filter by current_user.id
    q = Expense.query.filter_by(user_id=current_user.id)

    if start_date: q = q.filter(Expense.date >= start_date)
    if end_date: q = q.filter(Expense.date <= end_date)
    if selected_category: q = q.filter(Expense.category == selected_category)

    expenses = q.order_by(Expense.date.desc(), Expense.id.desc()).all()
    total = round(sum(e.amount for e in expenses), 2)

    # Pie Chart Data
    cat_q = db.session.query(Expense.category, func.sum(Expense.amount)).filter(Expense.user_id == current_user.id)
    if start_date: cat_q = cat_q.filter(Expense.date >= start_date)
    if end_date: cat_q = cat_q.filter(Expense.date <= end_date)
    cat_rows = cat_q.group_by(Expense.category).all()
    
    cat_labels = [c for c,_ in cat_rows]
    cat_values = [round(float(s or 0),2) for _,s in cat_rows]

    # Day Chart Data
    day_q = db.session.query(Expense.date, func.sum(Expense.amount)).filter(Expense.user_id == current_user.id)
    if start_date: day_q = day_q.filter(Expense.date >= start_date)
    if end_date: day_q = day_q.filter(Expense.date <= end_date)
    day_rows = day_q.group_by(Expense.date).order_by(Expense.date).all()
    
    day_labels = [d.isoformat() for d,_ in day_rows]
    day_values = [round(float(s or 0),2) for _,s in day_rows]

    return render_template(
        "index.html", 
        categories=CATEGORIES,
        expenses=expenses,
        total=total,
        start_str=start_str,
        end_str=end_str,
        selected_category=selected_category,
        cat_labels=cat_labels, cat_values=cat_values,
        day_labels=day_labels, day_values=day_values,
        today=date.today().isoformat()
    )

@app.route("/add", methods=['POST'])
@login_required
def add():
    description = request.form.get("description").strip()
    amount_str = request.form.get("amount").strip()
    category = request.form.get("category").strip()
    date_str = request.form.get("date").strip()

    try:
        amount = float(amount_str)
        d = datetime.strptime(date_str, "%Y-%m-%d").date() if date_str else date.today()
        e = Expense(description=description, amount=amount, category=category, date=d, user_id=current_user.id)
        db.session.add(e)
        db.session.commit()
        flash("Expense added", "success")
    except Exception:
        flash("Error adding expense", "error")

    return redirect(url_for("index"))

@app.route("/delete/<int:expense_id>", methods=['POST'])
@login_required
def delete(expense_id):
    e = Expense.query.filter_by(id=expense_id, user_id=current_user.id).first_or_404()
    db.session.delete(e)
    db.session.commit()
    flash("Expense deleted", "success")
    return redirect(url_for("index"))

@app.route("/edit/<int:expense_id>")
@login_required
def edit(expense_id):
    e = Expense.query.filter_by(id=expense_id, user_id=current_user.id).first_or_404()
    return render_template("edit.html", expense=e, categories=CATEGORIES, today=date.today().isoformat())

@app.route("/edit_post/<int:expense_id>", methods=['POST'])
@login_required
def edit_post(expense_id):
    # This line ensures the user can only edit THEIR own expense
    e = Expense.query.filter_by(id=expense_id, user_id=current_user.id).first_or_404()

    try:
        # Update the fields
        e.description = (request.form.get("description") or "").strip()
        e.amount = float(request.form.get("amount") or 0)
        e.category = (request.form.get("category") or "").strip()
        
        date_str = request.form.get("date")
        if date_str:
            e.date = datetime.strptime(date_str, "%Y-%m-%d").date()

        db.session.commit()
        flash("Expense updated successfully!", "success")
        return redirect(url_for('index'))
        
    except Exception as err:
        db.session.rollback()
        flash(f"Error updating expense: {str(err)}", "error")
        return redirect(url_for('edit', expense_id=expense_id))

@app.route("/export.csv")
@login_required
def export_csv():
    # Similar logic to index, but filter by current_user.id
    q = Expense.query.filter_by(user_id=current_user.id)
    # ... (rest of your export logic remains the same)
    expenses = q.order_by(Expense.date).all()
    lines = ["date,description,category,amount"]
    for e in expenses:
        lines.append(f"{e.date.isoformat()},{e.description},{e.category},{e.amount:.2f}")
    
    return Response("\n".join(lines), mimetype="text/csv", 
                    headers={"Content-Disposition": "attachment; filename=expenses.csv"})

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True)
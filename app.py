from flask import Flask, render_template, request, redirect, session, url_for, flash
import sqlite3
import bcrypt
import re
from functools import wraps
import os

# ------------------------
# Decorators
# ------------------------

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'username' not in session:
            flash("Please log in to access this page.")
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def role_required(role):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if session.get('role') != role:
                flash("You do not have permission to access this page.")
                return redirect(url_for('home'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# ------------------------
# Helpers
# ------------------------

def validate_password(password):
    pattern = r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z0-9]).{8,}$"
    return bool(re.match(pattern, password))

def get_db():
    conn = sqlite3.connect('database.db', timeout=5)
    conn.row_factory = sqlite3.Row
    return conn

# ------------------------
# App setup
# ------------------------

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev_key")

# ------------------------
# Routes
# ------------------------

@app.route('/')
def home():
    return render_template('index.html')

# ------------------------
# Auth
# ------------------------

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']

        if not username or not password:
            flash("Username and Password cannot be empty.")
            return redirect(url_for('login'))

        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE username = ?", (username,))
            user = cursor.fetchone()

        if not user:
            flash("User not found.")
            return redirect(url_for('login'))

        stored_pw = user['password']
        role = user['role']

        if isinstance(stored_pw, str):
            stored_pw = stored_pw.encode('utf-8')

        if bcrypt.checkpw(password.encode('utf-8'), stored_pw):
            session['username'] = username
            session['role'] = role
            flash("Login successful!", "success")
            return redirect(url_for('producer') if role == 'producer' else url_for('shop'))
        else:
            flash("Invalid username or password", "error")
            return redirect(url_for('login'))

    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']
        role = request.form['role']

        if not username or not password:
            flash("Username and Password cannot be empty.")
            return redirect(url_for('register'))

        if not validate_password(password):
            flash("Password must meet complexity requirements.")
            return redirect(url_for('register'))

        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE username = ?", (username,))
            if cursor.fetchone():
                flash("Username already exists.")
                return redirect(url_for('register'))

            hashed_pw = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

            cursor.execute(
                "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
                (username, hashed_pw, role)
            )
            conn.commit()

        flash("Registration successful! Please log in.")
        return redirect(url_for('login'))

    return render_template('register.html')

# ------------------------
# Producer
# ------------------------

@app.route('/producer')
@login_required
@role_required('producer')
def producer():
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM products")
        products = cursor.fetchall()

    total_products = len(products)
    low_stock = len([p for p in products if p['stock'] < 10])

    return render_template(
        'producer.html',
        products=products,
        total_products=total_products,
        low_stock=low_stock
    )

@app.route('/add-product', methods=['GET', 'POST'])
@login_required
@role_required('producer')
def add_product():
    if request.method == 'POST':
        name = request.form['name'].strip()
        category = request.form['category'].strip()

        try:
            price = float(request.form['price'])
            stock = int(request.form['stock'])
        except ValueError:
            flash("Invalid price or stock value.")
            return redirect(url_for('add_product'))

        img = request.form['img'].strip()

        owner = session.get('username')  # important fix

        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO products (name, category, price, stock, img, owner)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (name, category, price, stock, img, owner)
            )
            conn.commit()

        flash("Product added successfully!", "success")
        return redirect(url_for('producer'))

    return render_template('add_product.html')

@app.route('/edit-product/<int:id>', methods=['GET', 'POST'])
@login_required
@role_required('producer')
def edit_product(id):
    with get_db() as conn:
        cursor = conn.cursor()

        if request.method == 'POST':
            name = request.form['name'].strip()

            try:
                price = float(request.form['price'])
                stock = int(request.form['stock'])
            except ValueError:
                flash("Invalid input.")
                return redirect(url_for('edit_product', id=id))

            cursor.execute(
                "UPDATE products SET name = ?, price = ?, stock = ? WHERE id = ?",
                (name, price, stock, id)
            )
            conn.commit()
            return redirect(url_for('producer'))

        cursor.execute("SELECT * FROM products WHERE id = ?", (id,))
        product = cursor.fetchone()

    return render_template('edit_product.html', product=product)

@app.route('/delete-product/<int:id>', methods=['POST'])
@login_required
@role_required('producer')
def delete_product(id):
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM products WHERE id = ?", (id,))
        conn.commit()

    flash("Product deleted.", "success")
    return redirect(url_for('producer'))

@app.route('/update-status/<int:id>', methods=['POST'])
@login_required
@role_required('producer')
def update_status(id):
    status = request.form['status']

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE orders SET status = ? WHERE id = ?",
            (status, id)
        )
        conn.commit()

    return redirect(url_for('manage_orders'))

# ------------------------
# Shop
# ------------------------

@app.route('/shop', methods=['GET', 'POST'])
@login_required
def shop():
    if 'cart' not in session:
        session['cart'] = {}

    if request.method == 'POST':
        product_id = str(request.form.get('product_id'))
        quantity = int(request.form.get('quantity', 1))

        if product_id:
            cart = session['cart']
            cart[str(product_id)] = cart.get(str(product_id), 0) + quantity
            session['cart'] = cart
            flash("Product added to cart!", "success")

        return redirect(url_for('shop'))

    search_query = request.args.get('search', '').strip()
    current_category = request.args.get('category', 'All Products')

    query = "SELECT * FROM products WHERE 1=1"
    params = []

    if current_category != 'All Products':
        query += " AND category = ?"
        params.append(current_category)

    if search_query:
        query += " AND name LIKE ?"
        params.append(f"%{search_query}%")

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        products = cursor.fetchall()

    categories = ['All Products', 'Vegetables', 'Fruit', 'Dairy']

    return render_template(
        'shop.html',
        products=products,
        search_query=search_query,
        current_category=current_category,
        cart=session['cart'],
        categories=categories
    )

@app.route('/cart')
@login_required
def cart():
    cart = session.get('cart', {})

    if not cart:
        return render_template('cart.html', items=[], total=0)

    product_ids = list(map(int, cart.keys()))

    query = f"SELECT * FROM products WHERE id IN ({','.join(['?']*len(product_ids))})"

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(query, product_ids)
        products = cursor.fetchall()

    total = 0
    cart_items = []

    for product in products:
        pid = str(product['id'])
        quantity = cart.get(pid, 0)

        subtotal = product['price'] * quantity
        total += subtotal

        cart_items.append({
            "product": product,
            "quantity": quantity,
            "subtotal": subtotal
        })

    return render_template('cart.html', items=cart_items, total=total)

@app.route('/checkout', methods=['GET', 'POST'])
@login_required
def checkout():
    cart = session.get('cart', {})

    if not cart:
        flash("Cart is empty.")
        return redirect(url_for('shop'))

    product_ids = list(map(int, cart.keys()))

    with get_db() as conn:
        cursor = conn.cursor()

        cursor.execute(
            f"SELECT * FROM products WHERE id IN ({','.join(['?']*len(product_ids))})",
            product_ids
        )
        products = cursor.fetchall()

        total = 0
        items = []

        for p in products:
            qty = cart[str(p['id'])]
            subtotal = p['price'] * qty
            total += subtotal

            items.append((p['id'], qty, p['price']))

        # 1. create order
        cursor.execute(
            "SELECT user_id FROM users WHERE username = ?",
            (session['username'],)
        )
        user = cursor.fetchone()

        if not user:
            flash("User not found.")
            return redirect(url_for('shop'))

        user_id = user['user_id']

        cursor.execute(
            "INSERT INTO orders (user_id, total) VALUES (?, ?)",
            (user_id, total)
        )


        conn.commit()

    session['cart'] = {}
    flash("Order placed successfully!")
    return redirect(url_for('orders'))

@app.route('/orders')
@login_required
def orders():
    with get_db() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT o.id, o.total, o.created_at
            FROM orders o
            JOIN users u ON o.user_id = u.user_id
            WHERE u.username = ?
            ORDER BY o.created_at DESC
        """, (session['username'],))
        
        orders = cursor.fetchall()
    
    return render_template('orders.html', orders=orders)

@app.route('/manage-orders')
@login_required
@role_required('producer')
def manage_orders():
    search = request.args.get('search', '').strip()
    status = request.args.get('status', '').strip()

    query = """
        SELECT o.id, o.total, o.created_at, o.status, u.username
        FROM orders o
        JOIN users u ON o.user_id = u.user_id
        WHERE 1=1
    """

    params = []

    if search:
        query += " AND (u.username LIKE ? OR o.id LIKE ?)"
        params.extend([f"%{search}%", f"%{search}%"])

    if status:
        query += " AND o.status = ?"
        params.append(status)

    query += " ORDER BY o.created_at DESC"

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        orders = cursor.fetchall()

    return render_template("manage_orders.html", orders=orders)
# ------------------------
# Other
# ------------------------

@app.route('/about')
def about():
    return render_template('about.html')

@app.route('/account')
@login_required
def account():
    with get_db() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT COUNT(*) as total_orders,
                   COALESCE(SUM(total),0) as total_spent
            FROM orders o
            JOIN users u ON o.user_id = u.user_id
            WHERE u.username = ?
        """, (session['username'],))
        
        data = cursor.fetchone()

        # Get loyalty points (if column exists)
        cursor.execute("SELECT points FROM users WHERE username = ?", (session['username'],))
        user = cursor.fetchone()

    return render_template(
        'account.html',
        total_orders=data['total_orders'],
        total_spent=data['total_spent'],
        points=user['points'] if user and 'points' in user.keys() else 0
    )

@app.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    with get_db() as conn:
        cursor = conn.cursor()

        if request.method == 'POST':
            dark_mode = 1 if request.form.get('dark_mode') else 0
            text_size = request.form.get('text_size')

            cursor.execute("""
                UPDATE users
                SET dark_mode = ?, text_size = ?
                WHERE username = ?
            """, (dark_mode, text_size, session['username']))
            conn.commit()

            flash("Settings updated!")
            return redirect(url_for('settings'))

        cursor.execute(
            "SELECT dark_mode, text_size FROM users WHERE username = ?",
            (session['username'],)
        )
        user = cursor.fetchone()

    return render_template('settings.html', user=user)

@app.context_processor
def inject_user_settings():
    if 'username' not in session:
        return {}

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT dark_mode, text_size FROM users WHERE username = ?",
            (session['username'],)
        )
        user = cursor.fetchone()

    return dict(
        dark_mode=user['dark_mode'] if user else 0,
        text_size=user['text_size'] if user else 'medium'
    )

@app.route('/logout')
@login_required
def logout():
    session.clear()
    return redirect(url_for('home'))

@app.route('/order/<int:id>')
@login_required
@role_required('producer')
def view_order(id):
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM orders WHERE id = ?", (id,))
        order = cursor.fetchone()

    return render_template("view_order.html", order=order)

# ------------------------
# Run
# ------------------------

if __name__ == '__main__':
    app.run(debug=True)
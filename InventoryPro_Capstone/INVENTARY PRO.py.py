import csv
import datetime
import hashlib
import hmac
import os
import secrets
import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


# ==============================================================================
# CONFIGURATION
# ==============================================================================
APP_TITLE = "InventoryPro — Inventory & Stock Management System"
DB_FILENAME = "inventorypro.db"
WINDOW_SIZE = "1180x740"
MIN_WINDOW_SIZE = (980, 620)

ROLE_ADMIN = "admin"
ROLE_STAFF = "staff"


# ==============================================================================
# PASSWORD SECURITY (PBKDF2-HMAC-SHA256 + PER-USER SALT)
# ==============================================================================
class PasswordSecurity:
    """Handles salted PBKDF2 password hashing, verification, and validation."""

    ITERATIONS = 120_000
    SALT_BYTES = 16
    HASH_ALGORITHM = "sha256"

    @classmethod
    def validate_password(cls, password: str) -> tuple[bool, str]:
        if not password or len(password) < 6:
            return False, "Password must be at least 6 characters long."
        has_letter = any(ch.isalpha() for ch in password)
        has_digit = any(ch.isdigit() for ch in password)
        if not (has_letter and has_digit):
            return False, "Password must include at least one letter and one number."
        return True, ""

    @classmethod
    def hash_password(cls, password: str) -> str:
        salt = secrets.token_hex(cls.SALT_BYTES)
        derived = hashlib.pbkdf2_hmac(
            cls.HASH_ALGORITHM,
            password.encode("utf-8"),
            salt.encode("utf-8"),
            cls.ITERATIONS,
        ).hex()
        return f"{cls.ITERATIONS}${salt}${derived}"

    @classmethod
    def verify_password(cls, password: str, stored_hash: str) -> bool:
        try:
            parts = stored_hash.split("$")
            if len(parts) != 3:
                return False
            iterations = int(parts[0])
            salt = parts[1]
            expected_hex = parts[2]
            computed_hex = hashlib.pbkdf2_hmac(
                cls.HASH_ALGORITHM,
                password.encode("utf-8"),
                salt.encode("utf-8"),
                iterations,
            ).hex()
            return hmac.compare_digest(computed_hex, expected_hex)
        except Exception:
            return False


# ==============================================================================
# DATABASE LAYER (SQLITE3)
# ==============================================================================
class DatabaseManager:
    """Manages SQLite schema, seeding, and CRUD/reporting/stock operations."""

    def __init__(self, db_path: str = DB_FILENAME):
        self.db_path = db_path
        self._initialize_database()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _initialize_database(self) -> None:
        with self.connect() as conn:
            cursor = conn.cursor()

            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    full_name TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('admin', 'staff')),
                    password_hash TEXT NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );
                """
            )

            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS suppliers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    contact_person TEXT NOT NULL DEFAULT '',
                    phone TEXT NOT NULL DEFAULT '',
                    email TEXT NOT NULL DEFAULT '',
                    address TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                """
            )

            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sku TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'General',
                    supplier_id INTEGER,
                    unit_price REAL NOT NULL DEFAULT 0.0 CHECK (unit_price >= 0),
                    quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
                    reorder_level INTEGER NOT NULL DEFAULT 10 CHECK (reorder_level >= 0),
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (supplier_id) REFERENCES suppliers(id) ON DELETE SET NULL
                );
                """
            )

            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS stock_movements (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id INTEGER NOT NULL,
                    movement_type TEXT NOT NULL CHECK (movement_type IN ('IN', 'OUT')),
                    quantity INTEGER NOT NULL CHECK (quantity > 0),
                    unit_price REAL NOT NULL DEFAULT 0.0,
                    reference_note TEXT NOT NULL DEFAULT '',
                    performed_by TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
                );
                """
            )

            conn.commit()
            self._seed_initial_data(conn)

    def _now(self) -> str:
        return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _seed_initial_data(self, conn: sqlite3.Connection) -> None:
        cursor = conn.cursor()
        now = self._now()

        # Seed default users if table is empty
        user_count = cursor.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if user_count == 0:
            users = [
                (
                    "admin",
                    "System Administrator",
                    ROLE_ADMIN,
                    PasswordSecurity.hash_password("Admin@123"),
                    1,
                    now,
                ),
                (
                    "staff",
                    "Warehouse Staff",
                    ROLE_STAFF,
                    PasswordSecurity.hash_password("Staff@123"),
                    1,
                    now,
                ),
            ]
            cursor.executemany(
                """
                INSERT INTO users (username, full_name, role, password_hash, is_active, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                users,
            )

        # Seed sample suppliers & products only when database has no products yet
        product_count = cursor.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        if product_count == 0:
            suppliers = [
                (
                    "Apex Office Supplies",
                    "Rohan Mehta",
                    "+91-98250-11223",
                    "orders@apexsupplies.example",
                    "Plot 14, GIDC Estate, Rajkot",
                    now,
                ),
                (
                    "PrimeTech Electronics",
                    "Ananya Patel",
                    "+91-98980-44556",
                    "sales@primetech.example",
                    "Tech Park Road, Ahmedabad",
                    now,
                ),
                (
                    "GreenLeaf Packaging",
                    "Vikram Desai",
                    "+91-97270-77889",
                    "info@greenleafpkg.example",
                    "Industrial Area Phase II, Surat",
                    now,
                ),
            ]
            cursor.executemany(
                """
                INSERT OR IGNORE INTO suppliers (name, contact_person, phone, email, address, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                suppliers,
            )

            sup_rows = {
                row["name"]: row["id"]
                for row in cursor.execute("SELECT id, name FROM suppliers").fetchall()
            }

            sample_products = [
                (
                    "SKU-1001",
                    "Wireless Optical Mouse",
                    "Electronics",
                    sup_rows.get("PrimeTech Electronics"),
                    550.00,
                    42,
                    12,
                    now,
                ),
                (
                    "SKU-1002",
                    "Mechanical Keyboard",
                    "Electronics",
                    sup_rows.get("PrimeTech Electronics"),
                    2450.00,
                    7,
                    10,
                    now,
                ),
                (
                    "SKU-1003",
                    "A4 Copier Paper (500 Sheets)",
                    "Stationery",
                    sup_rows.get("Apex Office Supplies"),
                    290.00,
                    65,
                    20,
                    now,
                ),
                (
                    "SKU-1004",
                    "Corrugated Shipping Box (Large)",
                    "Packaging",
                    sup_rows.get("GreenLeaf Packaging"),
                    45.00,
                    6,
                    25,
                    now,
                ),
                (
                    "SKU-1005",
                    "Thermal Barcode Labels (Roll)",
                    "Packaging",
                    sup_rows.get("GreenLeaf Packaging"),
                    180.00,
                    30,
                    10,
                    now,
                ),
            ]
            cursor.executemany(
                """
                INSERT OR IGNORE INTO products
                    (sku, name, category, supplier_id, unit_price, quantity, reorder_level, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                sample_products,
            )

            prod_rows = {
                row["sku"]: (row["id"], row["unit_price"])
                for row in cursor.execute("SELECT id, sku, unit_price FROM products").fetchall()
            }
            if "SKU-1001" in prod_rows and "SKU-1002" in prod_rows:
                pid1, price1 = prod_rows["SKU-1001"]
                pid2, price2 = prod_rows["SKU-1002"]
                cursor.executemany(
                    """
                    INSERT INTO stock_movements
                        (product_id, movement_type, quantity, unit_price, reference_note, performed_by, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (pid1, "IN", 50, price1, "Initial Opening Stock", "admin", now),
                        (pid1, "OUT", 8, price1, "Order #INV-201", "staff", now),
                        (pid2, "IN", 15, price2, "Initial Opening Stock", "admin", now),
                        (pid2, "OUT", 8, price2, "Order #INV-202", "staff", now),
                    ],
                )

        conn.commit()

    # --- User & Auth Operations ---
    def authenticate_user(self, username: str, password: str) -> tuple[bool, str, dict | None]:
        clean_user = username.strip().lower()
        if not clean_user or not password:
            return False, "Please enter both username and password.", None

        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE LOWER(username) = ?", (clean_user,)
            ).fetchone()

        if not row:
            return False, "Invalid username or password.", None
        if not row["is_active"]:
            return False, "This account is deactivated. Contact an administrator.", None
        if not PasswordSecurity.verify_password(password, row["password_hash"]):
            return False, "Invalid username or password.", None

        user_info = {
            "id": row["id"],
            "username": row["username"],
            "full_name": row["full_name"],
            "role": row["role"],
        }
        return True, f"Welcome back, {row['full_name']}!", user_info

    def register_user(
        self,
        username: str,
        full_name: str,
        password: str,
        role: str = ROLE_STAFF,
    ) -> tuple[bool, str]:
        clean_user = username.strip().lower()
        clean_name = full_name.strip()
        role = role.strip().lower()

        if len(clean_user) < 3:
            return False, "Username must be at least 3 characters."
        if not clean_name:
            return False, "Full name is required."
        if role not in (ROLE_ADMIN, ROLE_STAFF):
            return False, "Role must be either 'admin' or 'staff'."

        valid_pw, pw_msg = PasswordSecurity.validate_password(password)
        if not valid_pw:
            return False, pw_msg

        pw_hash = PasswordSecurity.hash_password(password)
        try:
            with self.connect() as conn:
                conn.execute(
                    """
                    INSERT INTO users (username, full_name, role, password_hash, is_active, created_at)
                    VALUES (?, ?, ?, ?, 1, ?)
                    """,
                    (clean_user, clean_name, role, pw_hash, self._now()),
                )
                conn.commit()
            return True, f"Account created for '{clean_user}' ({role})."
        except sqlite3.IntegrityError:
            return False, f"Username '{clean_user}' already exists."

    def list_users(self) -> list[sqlite3.Row]:
        with self.connect() as conn:
            return conn.execute(
                "SELECT id, username, full_name, role, is_active, created_at FROM users ORDER BY id ASC"
            ).fetchall()

    def update_user_role_status(self, user_id: int, role: str, is_active: int) -> tuple[bool, str]:
        if role not in (ROLE_ADMIN, ROLE_STAFF):
            return False, "Invalid role selected."
        with self.connect() as conn:
            target = conn.execute("SELECT id, username, role FROM users WHERE id = ?", (user_id,)).fetchone()
            if not target:
                return False, "User not found."
            if target["username"] == "admin" and (role != ROLE_ADMIN or is_active == 0):
                return False, "Primary 'admin' account cannot be demoted or deactivated."
            conn.execute(
                "UPDATE users SET role = ?, is_active = ? WHERE id = ?",
                (role, is_active, user_id),
            )
            conn.commit()
        return True, f"Updated user '{target['username']}'."

    # --- Supplier Operations ---
    def list_suppliers(self, search: str = "") -> list[sqlite3.Row]:
        query = """
            SELECT s.*, COUNT(p.id) AS product_count
            FROM suppliers s
            LEFT JOIN products p ON p.supplier_id = s.id
        """
        params: list = []
        if search.strip():
            term = f"%{search.strip()}%"
            query += """
                WHERE s.name LIKE ? OR s.contact_person LIKE ? OR s.phone LIKE ? OR s.email LIKE ?
            """
            params.extend([term, term, term, term])
        query += " GROUP BY s.id ORDER BY s.name ASC"
        with self.connect() as conn:
            return conn.execute(query, params).fetchall()

    def add_supplier(
        self, name: str, contact_person: str, phone: str, email: str, address: str
    ) -> tuple[bool, str]:
        clean_name = name.strip()
        if not clean_name:
            return False, "Supplier name is required."
        try:
            with self.connect() as conn:
                conn.execute(
                    """
                    INSERT INTO suppliers (name, contact_person, phone, email, address, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        clean_name,
                        contact_person.strip(),
                        phone.strip(),
                        email.strip(),
                        address.strip(),
                        self._now(),
                    ),
                )
                conn.commit()
            return True, f"Supplier '{clean_name}' added."
        except sqlite3.IntegrityError:
            return False, f"A supplier named '{clean_name}' already exists."

    def update_supplier(
        self,
        supplier_id: int,
        name: str,
        contact_person: str,
        phone: str,
        email: str,
        address: str,
    ) -> tuple[bool, str]:
        clean_name = name.strip()
        if not clean_name:
            return False, "Supplier name is required."
        try:
            with self.connect() as conn:
                conn.execute(
                    """
                    UPDATE suppliers
                    SET name = ?, contact_person = ?, phone = ?, email = ?, address = ?
                    WHERE id = ?
                    """,
                    (
                        clean_name,
                        contact_person.strip(),
                        phone.strip(),
                        email.strip(),
                        address.strip(),
                        supplier_id,
                    ),
                )
                conn.commit()
            return True, f"Supplier '{clean_name}' updated."
        except sqlite3.IntegrityError:
            return False, f"Another supplier already uses name '{clean_name}'."

    def delete_supplier(self, supplier_id: int) -> tuple[bool, str]:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM suppliers WHERE id = ?", (supplier_id,))
            conn.commit()
            if cur.rowcount == 0:
                return False, "Supplier not found."
        return True, "Supplier deleted (linked products were unlinked)."

    # --- Product Operations ---
    def list_products(self, search: str = "", low_stock_only: bool = False) -> list[sqlite3.Row]:
        query = """
            SELECT p.*, s.name AS supplier_name, (p.quantity * p.unit_price) AS stock_value
            FROM products p
            LEFT JOIN suppliers s ON p.supplier_id = s.id
            WHERE 1=1
        """
        params: list = []
        if search.strip():
            term = f"%{search.strip()}%"
            query += " AND (p.sku LIKE ? OR p.name LIKE ? OR p.category LIKE ? OR COALESCE(s.name, '') LIKE ?)"
            params.extend([term, term, term, term])
        if low_stock_only:
            query += " AND p.quantity <= p.reorder_level"
        query += " ORDER BY p.name ASC"

        with self.connect() as conn:
            return conn.execute(query, params).fetchall()

    def add_product(
        self,
        sku: str,
        name: str,
        category: str,
        supplier_id: int | None,
        unit_price: float,
        quantity: int,
        reorder_level: int,
        performed_by: str,
    ) -> tuple[bool, str]:
        clean_sku = sku.strip().upper()
        clean_name = name.strip()
        clean_cat = category.strip() or "General"

        if not clean_sku or not clean_name:
            return False, "SKU and Product Name are required."
        if unit_price < 0 or quantity < 0 or reorder_level < 0:
            return False, "Price, quantity, and reorder level cannot be negative."

        now = self._now()
        try:
            with self.connect() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO products
                        (sku, name, category, supplier_id, unit_price, quantity, reorder_level, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        clean_sku,
                        clean_name,
                        clean_cat,
                        supplier_id,
                        unit_price,
                        quantity,
                        reorder_level,
                        now,
                    ),
                )
                product_id = cur.lastrowid
                if quantity > 0:
                    conn.execute(
                        """
                        INSERT INTO stock_movements
                            (product_id, movement_type, quantity, unit_price, reference_note, performed_by, created_at)
                        VALUES (?, 'IN', ?, ?, 'Opening Stock on Product Creation', ?, ?)
                        """,
                        (product_id, quantity, unit_price, performed_by, now),
                    )
                conn.commit()
            return True, f"Product '{clean_name}' ({clean_sku}) added."
        except sqlite3.IntegrityError:
            return False, f"SKU '{clean_sku}' already exists."

    def update_product(
        self,
        product_id: int,
        sku: str,
        name: str,
        category: str,
        supplier_id: int | None,
        unit_price: float,
        reorder_level: int,
    ) -> tuple[bool, str]:
        clean_sku = sku.strip().upper()
        clean_name = name.strip()
        clean_cat = category.strip() or "General"

        if not clean_sku or not clean_name:
            return False, "SKU and Product Name are required."
        if unit_price < 0 or reorder_level < 0:
            return False, "Price and reorder level cannot be negative."

        try:
            with self.connect() as conn:
                conn.execute(
                    """
                    UPDATE products
                    SET sku = ?, name = ?, category = ?, supplier_id = ?,
                        unit_price = ?, reorder_level = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        clean_sku,
                        clean_name,
                        clean_cat,
                        supplier_id,
                        unit_price,
                        reorder_level,
                        self._now(),
                        product_id,
                    ),
                )
                conn.commit()
            return True, f"Product '{clean_name}' updated."
        except sqlite3.IntegrityError:
            return False, f"SKU '{clean_sku}' is already used by another product."

    def delete_product(self, product_id: int) -> tuple[bool, str]:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
            conn.commit()
            if cur.rowcount == 0:
                return False, "Product not found."
        return True, "Product deleted."

    # --- Stock-In & Stock-Out Operations ---
    def record_stock_movement(
        self,
        product_id: int,
        movement_type: str,
        quantity: int,
        reference_note: str,
        performed_by: str,
    ) -> tuple[bool, str]:
        m_type = movement_type.strip().upper()
        if m_type not in ("IN", "OUT"):
            return False, "Movement type must be IN or OUT."
        if quantity <= 0:
            return False, "Quantity must be greater than zero."

        now = self._now()
        try:
            with self.connect() as conn:
                prod = conn.execute(
                    "SELECT id, name, sku, quantity, unit_price FROM products WHERE id = ?",
                    (product_id,),
                ).fetchone()
                if not prod:
                    return False, "Selected product not found."

                current_qty = prod["quantity"]
                if m_type == "IN":
                    new_qty = current_qty + quantity
                else:
                    if quantity > current_qty:
                        return (
                            False,
                            f"Insufficient stock for '{prod['name']}'. Available: {current_qty}, Requested OUT: {quantity}.",
                        )
                    new_qty = current_qty - quantity

                conn.execute(
                    "UPDATE products SET quantity = ?, updated_at = ? WHERE id = ?",
                    (new_qty, now, product_id),
                )
                conn.execute(
                    """
                    INSERT INTO stock_movements
                        (product_id, movement_type, quantity, unit_price, reference_note, performed_by, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        product_id,
                        m_type,
                        quantity,
                        prod["unit_price"],
                        reference_note.strip(),
                        performed_by,
                        now,
                    ),
                )
                conn.commit()
            return (
                True,
                f"Stock {m_type} recorded: {quantity} x '{prod['name']}' (New Balance: {new_qty}).",
            )
        except Exception as exc:
            return False, f"Error recording movement: {exc}"

    def list_movements(self, movement_filter: str = "ALL", search: str = "") -> list[sqlite3.Row]:
        query = """
            SELECT m.*, p.sku, p.name AS product_name, (m.quantity * m.unit_price) AS movement_value
            FROM stock_movements m
            JOIN products p ON p.id = m.product_id
            WHERE 1=1
        """
        params: list = []
        if movement_filter in ("IN", "OUT"):
            query += " AND m.movement_type = ?"
            params.append(movement_filter)
        if search.strip():
            term = f"%{search.strip()}%"
            query += " AND (p.sku LIKE ? OR p.name LIKE ? OR m.reference_note LIKE ? OR m.performed_by LIKE ?)"
            params.extend([term, term, term, term])
        query += " ORDER BY m.id DESC"

        with self.connect() as conn:
            return conn.execute(query, params).fetchall()

    # --- Dashboard & Reporting Metrics ---
    def get_dashboard_metrics(self) -> dict:
        with self.connect() as conn:
            total_products = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
            total_units = conn.execute("SELECT COALESCE(SUM(quantity), 0) FROM products").fetchone()[0]
            total_value = conn.execute(
                "SELECT COALESCE(SUM(quantity * unit_price), 0.0) FROM products"
            ).fetchone()[0]
            low_stock_count = conn.execute(
                "SELECT COUNT(*) FROM products WHERE quantity <= reorder_level"
            ).fetchone()[0]
            total_suppliers = conn.execute("SELECT COUNT(*) FROM suppliers").fetchone()[0]
            stock_in_total = conn.execute(
                "SELECT COALESCE(SUM(quantity), 0) FROM stock_movements WHERE movement_type = 'IN'"
            ).fetchone()[0]
            stock_out_total = conn.execute(
                "SELECT COALESCE(SUM(quantity), 0) FROM stock_movements WHERE movement_type = 'OUT'"
            ).fetchone()[0]

        return {
            "total_products": total_products,
            "total_units": total_units,
            "total_value": total_value,
            "low_stock_count": low_stock_count,
            "total_suppliers": total_suppliers,
            "stock_in_total": stock_in_total,
            "stock_out_total": stock_out_total,
        }


# ==============================================================================
# AUTHENTICATION SCREENS (LOGIN & REGISTRATION)
# ==============================================================================
class AuthWindow(tk.Frame):
    """Handles Login and Account Registration screens."""

    def __init__(self, parent: tk.Misc, db: DatabaseManager, on_login_success):
        super().__init__(parent, bg="#f1f5f9")
        self.db = db
        self.on_login_success = on_login_success
        self.pack(fill="both", expand=True)
        self.show_login_screen()

    def _clear(self) -> None:
        for child in self.winfo_children():
            child.destroy()

    def show_login_screen(self) -> None:
        self._clear()

        card = tk.Frame(self, bg="#ffffff", bd=1, relief="solid", padx=36, pady=32)
        card.place(relx=0.5, rely=0.5, anchor="center", width=430)

        tk.Label(
            card,
            text="InventoryPro",
            font=("Segoe UI", 22, "bold"),
            fg="#0f172a",
            bg="#ffffff",
        ).pack(anchor="w")
        tk.Label(
            card,
            text="Sign in to manage inventory, stock & suppliers",
            font=("Segoe UI", 10),
            fg="#64748b",
            bg="#ffffff",
        ).pack(anchor="w", pady=(2, 20))

        tk.Label(card, text="Username", font=("Segoe UI", 10, "bold"), fg="#334155", bg="#ffffff").pack(
            anchor="w"
        )
        username_entry = ttk.Entry(card, font=("Segoe UI", 10))
        username_entry.pack(fill="x", pady=(4, 14), ipady=4)
        username_entry.focus_set()

        tk.Label(card, text="Password", font=("Segoe UI", 10, "bold"), fg="#334155", bg="#ffffff").pack(
            anchor="w"
        )
        password_entry = ttk.Entry(card, font=("Segoe UI", 10), show="*")
        password_entry.pack(fill="x", pady=(4, 6), ipady=4)

        show_pw_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            card,
            text="Show password",
            variable=show_pw_var,
            command=lambda: password_entry.configure(show="" if show_pw_var.get() else "*"),
        ).pack(anchor="w", pady=(0, 16))

        def do_login(_event=None):
            ok, msg, user = self.db.authenticate_user(username_entry.get(), password_entry.get())
            if not ok or not user:
                messagebox.showerror("Login Failed", msg, parent=self)
                return
            self.on_login_success(user)

        password_entry.bind("<Return>", do_login)

        ttk.Button(card, text="Login", command=do_login).pack(fill="x", ipady=5)

        ttk.Separator(card, orient="horizontal").pack(fill="x", pady=18)

        footer = tk.Frame(card, bg="#ffffff")
        footer.pack(fill="x")
        tk.Label(
            footer,
            text="New to InventoryPro?",
            font=("Segoe UI", 9),
            fg="#475569",
            bg="#ffffff",
        ).pack(side="left")
        ttk.Button(footer, text="Create Account", command=self.show_register_screen).pack(side="right")

        tk.Label(
            card,
            text="Demo accounts: admin / Admin@123  |  staff / Staff@123",
            font=("Segoe UI", 8),
            fg="#94a3b8",
            bg="#ffffff",
        ).pack(anchor="w", pady=(14, 0))

    def show_register_screen(self) -> None:
        self._clear()

        card = tk.Frame(self, bg="#ffffff", bd=1, relief="solid", padx=36, pady=28)
        card.place(relx=0.5, rely=0.5, anchor="center", width=450)

        tk.Label(
            card,
            text="Register Account",
            font=("Segoe UI", 20, "bold"),
            fg="#0f172a",
            bg="#ffffff",
        ).pack(anchor="w")
        tk.Label(
            card,
            text="Create a new staff or administrator account",
            font=("Segoe UI", 10),
            fg="#64748b",
            bg="#ffffff",
        ).pack(anchor="w", pady=(2, 16))

        def add_field(label_text: str, show_char: str = "") -> ttk.Entry:
            tk.Label(
                card, text=label_text, font=("Segoe UI", 10, "bold"), fg="#334155", bg="#ffffff"
            ).pack(anchor="w")
            ent = ttk.Entry(card, font=("Segoe UI", 10), show=show_char)
            ent.pack(fill="x", pady=(3, 10), ipady=3)
            return ent

        full_name_entry = add_field("Full Name")
        username_entry = add_field("Username")

        tk.Label(card, text="Role", font=("Segoe UI", 10, "bold"), fg="#334155", bg="#ffffff").pack(
            anchor="w"
        )
        role_var = tk.StringVar(value=ROLE_STAFF)
        role_combo = ttk.Combobox(
            card,
            textvariable=role_var,
            values=[ROLE_STAFF, ROLE_ADMIN],
            state="readonly",
            font=("Segoe UI", 10),
        )
        role_combo.pack(fill="x", pady=(3, 10), ipady=3)

        password_entry = add_field("Password (min 6 chars, letter + number)", "*")
        confirm_entry = add_field("Confirm Password", "*")

        def do_register():
            if password_entry.get() != confirm_entry.get():
                messagebox.showwarning("Mismatch", "Passwords do not match.", parent=self)
                return
            ok, msg = self.db.register_user(
                username=username_entry.get(),
                full_name=full_name_entry.get(),
                password=password_entry.get(),
                role=role_var.get(),
            )
            if not ok:
                messagebox.showerror("Registration Failed", msg, parent=self)
                return
            messagebox.showinfo("Success", f"{msg}\nYou can now sign in.", parent=self)
            self.show_login_screen()

        ttk.Button(card, text="Register", command=do_register).pack(fill="x", pady=(6, 8), ipady=5)
        ttk.Button(card, text="Back to Login", command=self.show_login_screen).pack(fill="x", ipady=3)


# ==============================================================================
# MAIN WORKSPACE & ALL OPERATIONAL GUI SCREENS
# ==============================================================================
class MainWorkspace(tk.Frame):
    """Contains top bar, navigation screens (Dashboard, Products, Suppliers,
    Stock Movements, Reports & Export, and Admin Users), and logout flow."""

    def __init__(self, parent: tk.Misc, db: DatabaseManager, user: dict, on_logout):
        super().__init__(parent, bg="#f1f5f9")
        self.db = db
        self.user = user
        self.on_logout = on_logout
        self.is_admin = user.get("role") == ROLE_ADMIN

        self.pack(fill="both", expand=True)
        self._build_layout()
        self.show_screen("dashboard")

    def _build_layout(self) -> None:
        # Top Header Bar
        header = tk.Frame(self, bg="#0f172a", padx=18, pady=10)
        header.pack(fill="x")

        tk.Label(
            header,
            text="InventoryPro",
            font=("Segoe UI", 16, "bold"),
            fg="#ffffff",
            bg="#0f172a",
        ).pack(side="left")

        role_badge = f"{self.user['full_name']}  [{self.user['role'].upper()}]"
        tk.Label(
            header,
            text=role_badge,
            font=("Segoe UI", 10, "bold"),
            fg="#93c5fd",
            bg="#0f172a",
        ).pack(side="left", padx=18)

        ttk.Button(header, text="Logout", command=self.on_logout).pack(side="right")

        # Main Body: Left Sidebar + Right Content Area
        body = tk.Frame(self, bg="#f1f5f9")
        body.pack(fill="both", expand=True)

        sidebar = tk.Frame(body, bg="#1e293b", width=210, padx=10, pady=14)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        self.content_area = tk.Frame(body, bg="#f1f5f9", padx=18, pady=16)
        self.content_area.pack(side="left", fill="both", expand=True)

        nav_items = [
            ("dashboard", "Dashboard"),
            ("products", "Products"),
            ("suppliers", "Suppliers"),
            ("movements", "Stock In / Stock Out"),
            ("reports", "Reports & CSV Export"),
        ]
        if self.is_admin:
            nav_items.append(("users", "User Management"))

        self.nav_buttons: dict[str, tk.Button] = {}
        for key, label in nav_items:
            btn = tk.Button(
                sidebar,
                text=label,
                font=("Segoe UI", 10, "bold"),
                fg="#e2e8f0",
                bg="#1e293b",
                activebackground="#334155",
                activeforeground="#ffffff",
                bd=0,
                anchor="w",
                padx=12,
                pady=9,
                cursor="hand2",
                command=lambda k=key: self.show_screen(k),
            )
            btn.pack(fill="x", pady=2)
            self.nav_buttons[key] = btn

    def _set_active_nav(self, active_key: str) -> None:
        for key, btn in self.nav_buttons.items():
            if key == active_key:
                btn.configure(bg="#2563eb", fg="#ffffff")
            else:
                btn.configure(bg="#1e293b", fg="#e2e8f0")

    def _clear_content(self) -> None:
        for child in self.content_area.winfo_children():
            child.destroy()

    def show_screen(self, screen_name: str) -> None:
        self._set_active_nav(screen_name)
        self._clear_content()

        dispatch = {
            "dashboard": self._render_dashboard,
            "products": self._render_products,
            "suppliers": self._render_suppliers,
            "movements": self._render_movements,
            "reports": self._render_reports,
            "users": self._render_users,
        }
        renderer = dispatch.get(screen_name, self._render_dashboard)
        renderer()

    # --------------------------------------------------------------------------
    # 1. DASHBOARD SCREEN
    # --------------------------------------------------------------------------
    def _render_dashboard(self) -> None:
        tk.Label(
            self.content_area,
            text="Dashboard Overview",
            font=("Segoe UI", 18, "bold"),
            fg="#0f172a",
            bg="#f1f5f9",
        ).pack(anchor="w", pady=(0, 12))

        metrics = self.db.get_dashboard_metrics()

        cards_frame = tk.Frame(self.content_area, bg="#f1f5f9")
        cards_frame.pack(fill="x", pady=(0, 16))

        cards = [
            ("Total Products", str(metrics["total_products"]), "#2563eb"),
            ("Total Stock Units", str(metrics["total_units"]), "#0f766e"),
            ("Inventory Value", f"{metrics['total_value']:,.2f}", "#1d4ed8"),
            ("Low Stock Alerts", str(metrics["low_stock_count"]), "#dc2626"),
            ("Suppliers", str(metrics["total_suppliers"]), "#4f46e5"),
            ("Stock-In / Out Qty", f"{metrics['stock_in_total']} / {metrics['stock_out_total']}", "#334155"),
        ]

        for idx, (title, val, accent) in enumerate(cards):
            card = tk.Frame(cards_frame, bg="#ffffff", bd=1, relief="solid", padx=14, pady=12)
            card.grid(row=idx // 3, column=idx % 3, sticky="nsew", padx=6, pady=6)
            cards_frame.columnconfigure(idx % 3, weight=1)

            tk.Label(card, text=title, font=("Segoe UI", 9, "bold"), fg="#64748b", bg="#ffffff").pack(
                anchor="w"
            )
            tk.Label(card, text=val, font=("Segoe UI", 16, "bold"), fg=accent, bg="#ffffff").pack(
                anchor="w", pady=(4, 0)
            )

        # Low-stock products table
        tk.Label(
            self.content_area,
            text="Low Stock & Reorder Alert Items",
            font=("Segoe UI", 13, "bold"),
            fg="#0f172a",
            bg="#f1f5f9",
        ).pack(anchor="w", pady=(4, 8))

        cols = ("sku", "name", "category", "supplier", "qty", "reorder", "status")
        tree = ttk.Treeview(self.content_area, columns=cols, show="headings", height=11)
        headings = {
            "sku": ("SKU", 100),
            "name": ("Product Name", 240),
            "category": ("Category", 130),
            "supplier": ("Supplier", 180),
            "qty": ("In Stock", 90),
            "reorder": ("Reorder Level", 105),
            "status": ("Status", 110),
        }
        for col, (text, width) in headings.items():
            tree.heading(col, text=text)
            tree.column(col, width=width, anchor="center" if col in ("sku", "qty", "reorder", "status") else "w")

        low_items = self.db.list_products(low_stock_only=True)
        for p in low_items:
            status = "OUT OF STOCK" if p["quantity"] == 0 else "LOW STOCK"
            tree.insert(
                "",
                "end",
                values=(
                    p["sku"],
                    p["name"],
                    p["category"],
                    p["supplier_name"] or "—",
                    p["quantity"],
                    p["reorder_level"],
                    status,
                ),
            )

        if not low_items:
            tree.insert("", "end", values=("—", "All products are above reorder level", "—", "—", "—", "—", "OK"))

        tree.pack(fill="both", expand=True)

    # --------------------------------------------------------------------------
    # 2. PRODUCT MANAGEMENT SCREEN
    # --------------------------------------------------------------------------
    def _render_products(self) -> None:
        tk.Label(
            self.content_area,
            text="Product Management",
            font=("Segoe UI", 18, "bold"),
            fg="#0f172a",
            bg="#f1f5f9",
        ).pack(anchor="w", pady=(0, 10))

        # Search & Filter bar
        top_bar = tk.Frame(self.content_area, bg="#f1f5f9")
        top_bar.pack(fill="x", pady=(0, 10))

        tk.Label(top_bar, text="Search:", font=("Segoe UI", 10), bg="#f1f5f9").pack(side="left")
        search_var = tk.StringVar()
        search_entry = ttk.Entry(top_bar, textvariable=search_var, width=28)
        search_entry.pack(side="left", padx=6)

        low_only_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(top_bar, text="Low stock only", variable=low_only_var).pack(side="left", padx=6)

        # Split layout: Form on left, Table on right
        main_split = tk.Frame(self.content_area, bg="#f1f5f9")
        main_split.pack(fill="both", expand=True)

        form_card = tk.Frame(main_split, bg="#ffffff", bd=1, relief="solid", padx=14, pady=14, width=310)
        form_card.pack(side="left", fill="y", padx=(0, 12))
        form_card.pack_propagate(False)

        tk.Label(form_card, text="Product Details", font=("Segoe UI", 12, "bold"), bg="#ffffff", fg="#0f172a").pack(
            anchor="w", pady=(0, 10)
        )

        selected_id_var = tk.StringVar(value="")

        def make_input(label_text: str) -> ttk.Entry:
            tk.Label(form_card, text=label_text, font=("Segoe UI", 9, "bold"), bg="#ffffff", fg="#334155").pack(
                anchor="w"
            )
            e = ttk.Entry(form_card, font=("Segoe UI", 9))
            e.pack(fill="x", pady=(2, 8))
            return e

        sku_entry = make_input("SKU Code *")
        name_entry = make_input("Product Name *")
        cat_entry = make_input("Category")

        suppliers = self.db.list_suppliers()
        supplier_map = {"None": None}
        supplier_labels = ["None"]
        for s in suppliers:
            label = f"{s['id']}: {s['name']}"
            supplier_labels.append(label)
            supplier_map[label] = s["id"]

        tk.Label(form_card, text="Supplier", font=("Segoe UI", 9, "bold"), bg="#ffffff", fg="#334155").pack(
            anchor="w"
        )
        sup_var = tk.StringVar(value="None")
        sup_combo = ttk.Combobox(
            form_card, textvariable=sup_var, values=supplier_labels, state="readonly", font=("Segoe UI", 9)
        )
        sup_combo.pack(fill="x", pady=(2, 8))

        price_entry = make_input("Unit Price *")
        qty_entry = make_input("Opening Quantity (New Item)")
        reorder_entry = make_input("Reorder Level")
        reorder_entry.insert(0, "10")

        # Table on right
        table_frame = tk.Frame(main_split, bg="#f1f5f9")
        table_frame.pack(side="left", fill="both", expand=True)

        cols = ("id", "sku", "name", "category", "supplier", "price", "qty", "reorder", "value")
        tree = ttk.Treeview(table_frame, columns=cols, show="headings", height=18)
        col_cfg = {
            "id": ("ID", 45),
            "sku": ("SKU", 85),
            "name": ("Name", 170),
            "category": ("Category", 100),
            "supplier": ("Supplier", 130),
            "price": ("Price", 80),
            "qty": ("Qty", 65),
            "reorder": ("Reorder", 70),
            "value": ("Stock Value", 95),
        }
        for c, (h, w) in col_cfg.items():
            tree.heading(c, text=h)
            tree.column(c, width=w, anchor="center" if c in ("id", "sku", "qty", "reorder") else "w")
        tree.pack(fill="both", expand=True)

        def refresh_products(*_args):
            for row in tree.get_children():
                tree.delete(row)
            for p in self.db.list_products(search_var.get(), low_only_var.get()):
                tree.insert(
                    "",
                    "end",
                    values=(
                        p["id"],
                        p["sku"],
                        p["name"],
                        p["category"],
                        p["supplier_name"] or "None",
                        f"{p['unit_price']:.2f}",
                        p["quantity"],
                        p["reorder_level"],
                        f"{p['stock_value']:.2f}",
                    ),
                )

        search_var.trace_add("write", refresh_products)
        low_only_var.trace_add("write", refresh_products)
        ttk.Button(top_bar, text="Refresh", command=refresh_products).pack(side="left", padx=4)

        def clear_form():
            selected_id_var.set("")
            for ent in (sku_entry, name_entry, cat_entry, price_entry, qty_entry):
                ent.delete(0, "end")
            reorder_entry.delete(0, "end")
            reorder_entry.insert(0, "10")
            qty_entry.configure(state="normal")
            sup_var.set("None")
            tree.selection_remove(tree.selection())

        def on_row_select(_event):
            sel = tree.selection()
            if not sel:
                return
            vals = tree.item(sel[0], "values")
            selected_id_var.set(str(vals[0]))
            sku_entry.delete(0, "end")
            sku_entry.insert(0, vals[1])
            name_entry.delete(0, "end")
            name_entry.insert(0, vals[2])
            cat_entry.delete(0, "end")
            cat_entry.insert(0, vals[3])

            matched_sup = "None"
            for lbl in supplier_labels:
                if lbl.endswith(f": {vals[4]}"):
                    matched_sup = lbl
                    break
            sup_var.set(matched_sup)

            price_entry.delete(0, "end")
            price_entry.insert(0, vals[5])

            qty_entry.configure(state="normal")
            qty_entry.delete(0, "end")
            qty_entry.insert(0, vals[6])
            qty_entry.configure(state="disabled")

            reorder_entry.delete(0, "end")
            reorder_entry.insert(0, vals[7])

        tree.bind("<<TreeviewSelect>>", on_row_select)

        def save_product():
            try:
                price = float(price_entry.get().strip() or "0")
                reorder = int(reorder_entry.get().strip() or "10")
            except ValueError:
                messagebox.showerror("Invalid Input", "Price must be a number; Reorder Level must be an integer.", parent=self)
                return

            sup_id = supplier_map.get(sup_var.get())
            prod_id_str = selected_id_var.get()

            if prod_id_str:
                ok, msg = self.db.update_product(
                    int(prod_id_str),
                    sku_entry.get(),
                    name_entry.get(),
                    cat_entry.get(),
                    sup_id,
                    price,
                    reorder,
                )
            else:
                try:
                    qty = int(qty_entry.get().strip() or "0")
                except ValueError:
                    messagebox.showerror("Invalid Input", "Opening Quantity must be a whole number.", parent=self)
                    return
                ok, msg = self.db.add_product(
                    sku_entry.get(),
                    name_entry.get(),
                    cat_entry.get(),
                    sup_id,
                    price,
                    qty,
                    reorder,
                    self.user["username"],
                )

            if not ok:
                messagebox.showerror("Error", msg, parent=self)
                return
            messagebox.showinfo("Success", msg, parent=self)
            clear_form()
            refresh_products()

        def delete_selected():
            prod_id_str = selected_id_var.get()
            if not prod_id_str:
                messagebox.showwarning("No Selection", "Select a product to delete.", parent=self)
                return
            if not messagebox.askyesno("Confirm Delete", "Delete the selected product and its movement history?", parent=self):
                return
            ok, msg = self.db.delete_product(int(prod_id_str))
            if not ok:
                messagebox.showerror("Error", msg, parent=self)
                return
            messagebox.showinfo("Deleted", msg, parent=self)
            clear_form()
            refresh_products()

        btn_row = tk.Frame(form_card, bg="#ffffff")
        btn_row.pack(fill="x", pady=(6, 0))
        ttk.Button(btn_row, text="Save Product", command=save_product).pack(fill="x", pady=2)
        ttk.Button(btn_row, text="Clear Form", command=clear_form).pack(fill="x", pady=2)
        if self.is_admin:
            ttk.Button(btn_row, text="Delete Selected", command=delete_selected).pack(fill="x", pady=2)

        refresh_products()

    # --------------------------------------------------------------------------
    # 3. SUPPLIER MANAGEMENT SCREEN
    # --------------------------------------------------------------------------
    def _render_suppliers(self) -> None:
        tk.Label(
            self.content_area,
            text="Supplier Management",
            font=("Segoe UI", 18, "bold"),
            fg="#0f172a",
            bg="#f1f5f9",
        ).pack(anchor="w", pady=(0, 10))

        top_bar = tk.Frame(self.content_area, bg="#f1f5f9")
        top_bar.pack(fill="x", pady=(0, 10))
        tk.Label(top_bar, text="Search Suppliers:", font=("Segoe UI", 10), bg="#f1f5f9").pack(side="left")
        search_var = tk.StringVar()
        ttk.Entry(top_bar, textvariable=search_var, width=30).pack(side="left", padx=6)

        split = tk.Frame(self.content_area, bg="#f1f5f9")
        split.pack(fill="both", expand=True)

        form_card = tk.Frame(split, bg="#ffffff", bd=1, relief="solid", padx=14, pady=14, width=310)
        form_card.pack(side="left", fill="y", padx=(0, 12))
        form_card.pack_propagate(False)

        tk.Label(form_card, text="Supplier Details", font=("Segoe UI", 12, "bold"), bg="#ffffff", fg="#0f172a").pack(
            anchor="w", pady=(0, 10)
        )

        sup_id_var = tk.StringVar(value="")

        def make_sup_field(lbl: str) -> ttk.Entry:
            tk.Label(form_card, text=lbl, font=("Segoe UI", 9, "bold"), bg="#ffffff", fg="#334155").pack(anchor="w")
            ent = ttk.Entry(form_card, font=("Segoe UI", 9))
            ent.pack(fill="x", pady=(2, 8))
            return ent

        name_e = make_sup_field("Supplier Name *")
        contact_e = make_sup_field("Contact Person")
        phone_e = make_sup_field("Phone")
        email_e = make_sup_field("Email")
        addr_e = make_sup_field("Address")

        cols = ("id", "name", "contact", "phone", "email", "address", "products")
        tree = ttk.Treeview(split, columns=cols, show="headings", height=18)
        headers = {
            "id": ("ID", 45),
            "name": ("Supplier Name", 170),
            "contact": ("Contact Person", 130),
            "phone": ("Phone", 120),
            "email": ("Email", 160),
            "address": ("Address", 180),
            "products": ("Products", 75),
        }
        for c, (h, w) in headers.items():
            tree.heading(c, text=h)
            tree.column(c, width=w, anchor="center" if c in ("id", "products") else "w")
        tree.pack(side="left", fill="both", expand=True)

        def refresh_suppliers(*_args):
            for row in tree.get_children():
                tree.delete(row)
            for s in self.db.list_suppliers(search_var.get()):
                tree.insert(
                    "",
                    "end",
                    values=(
                        s["id"],
                        s["name"],
                        s["contact_person"],
                        s["phone"],
                        s["email"],
                        s["address"],
                        s["product_count"],
                    ),
                )

        search_var.trace_add("write", refresh_suppliers)

        def clear_sup_form():
            sup_id_var.set("")
            for e in (name_e, contact_e, phone_e, email_e, addr_e):
                e.delete(0, "end")
            tree.selection_remove(tree.selection())

        def on_sup_select(_event):
            sel = tree.selection()
            if not sel:
                return
            vals = tree.item(sel[0], "values")
            sup_id_var.set(str(vals[0]))
            for widget, val in zip((name_e, contact_e, phone_e, email_e, addr_e), vals[1:6]):
                widget.delete(0, "end")
                widget.insert(0, val)

        tree.bind("<<TreeviewSelect>>", on_sup_select)

        def save_supplier():
            sid = sup_id_var.get()
            if sid:
                ok, msg = self.db.update_supplier(
                    int(sid), name_e.get(), contact_e.get(), phone_e.get(), email_e.get(), addr_e.get()
                )
            else:
                ok, msg = self.db.add_supplier(
                    name_e.get(), contact_e.get(), phone_e.get(), email_e.get(), addr_e.get()
                )
            if not ok:
                messagebox.showerror("Error", msg, parent=self)
                return
            messagebox.showinfo("Success", msg, parent=self)
            clear_sup_form()
            refresh_suppliers()

        def delete_supplier():
            sid = sup_id_var.get()
            if not sid:
                messagebox.showwarning("No Selection", "Select a supplier first.", parent=self)
                return
            if not messagebox.askyesno("Confirm", "Delete this supplier?", parent=self):
                return
            ok, msg = self.db.delete_supplier(int(sid))
            if not ok:
                messagebox.showerror("Error", msg, parent=self)
                return
            messagebox.showinfo("Deleted", msg, parent=self)
            clear_sup_form()
            refresh_suppliers()

        ttk.Button(form_card, text="Save Supplier", command=save_supplier).pack(fill="x", pady=2)
        ttk.Button(form_card, text="Clear Form", command=clear_sup_form).pack(fill="x", pady=2)
        if self.is_admin:
            ttk.Button(form_card, text="Delete Supplier", command=delete_supplier).pack(fill="x", pady=2)

        refresh_suppliers()

    # --------------------------------------------------------------------------
    # 4. STOCK-IN & STOCK-OUT SCREEN
    # --------------------------------------------------------------------------
    def _render_movements(self) -> None:
        tk.Label(
            self.content_area,
            text="Stock-In & Stock-Out Transactions",
            font=("Segoe UI", 18, "bold"),
            fg="#0f172a",
            bg="#f1f5f9",
        ).pack(anchor="w", pady=(0, 10))

        # Entry Card
        entry_card = tk.Frame(self.content_area, bg="#ffffff", bd=1, relief="solid", padx=14, pady=12)
        entry_card.pack(fill="x", pady=(0, 12))

        products = self.db.list_products()
        prod_map = {}
        prod_labels = []
        for p in products:
            lbl = f"{p['id']}: [{p['sku']}] {p['name']} (Avail: {p['quantity']})"
            prod_labels.append(lbl)
            prod_map[lbl] = p["id"]

        tk.Label(entry_card, text="Product:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=0, column=0, sticky="w", padx=4)
        prod_var = tk.StringVar(value=prod_labels[0] if prod_labels else "")
        prod_combo = ttk.Combobox(entry_card, textvariable=prod_var, values=prod_labels, state="readonly", width=36)
        prod_combo.grid(row=1, column=0, padx=4, pady=4)

        tk.Label(entry_card, text="Type:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=0, column=1, sticky="w", padx=4)
        type_var = tk.StringVar(value="IN")
        ttk.Combobox(entry_card, textvariable=type_var, values=["IN", "OUT"], state="readonly", width=10).grid(
            row=1, column=1, padx=4, pady=4
        )

        tk.Label(entry_card, text="Quantity:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=0, column=2, sticky="w", padx=4)
        qty_entry = ttk.Entry(entry_card, width=12)
        qty_entry.grid(row=1, column=2, padx=4, pady=4)

        tk.Label(entry_card, text="Reference / Note:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(
            row=0, column=3, sticky="w", padx=4
        )
        note_entry = ttk.Entry(entry_card, width=26)
        note_entry.grid(row=1, column=3, padx=4, pady=4)

        # Filter + History Table
        filter_bar = tk.Frame(self.content_area, bg="#f1f5f9")
        filter_bar.pack(fill="x", pady=(0, 6))
        tk.Label(filter_bar, text="Filter Type:", font=("Segoe UI", 9, "bold"), bg="#f1f5f9").pack(side="left")
        filter_var = tk.StringVar(value="ALL")
        filter_combo = ttk.Combobox(
            filter_bar, textvariable=filter_var, values=["ALL", "IN", "OUT"], state="readonly", width=10
        )
        filter_combo.pack(side="left", padx=6)

        tk.Label(filter_bar, text="Search:", font=("Segoe UI", 9, "bold"), bg="#f1f5f9").pack(side="left", padx=(10, 0))
        m_search_var = tk.StringVar()
        ttk.Entry(filter_bar, textvariable=m_search_var, width=24).pack(side="left", padx=6)

        cols = ("id", "date", "type", "sku", "product", "qty", "price", "value", "note", "user")
        tree = ttk.Treeview(self.content_area, columns=cols, show="headings", height=15)
        col_defs = {
            "id": ("ID", 45),
            "date": ("Timestamp", 135),
            "type": ("Type", 65),
            "sku": ("SKU", 85),
            "product": ("Product", 180),
            "qty": ("Qty", 65),
            "price": ("Unit Price", 85),
            "value": ("Total Value", 95),
            "note": ("Reference / Note", 180),
            "user": ("User", 95),
        }
        for c, (h, w) in col_defs.items():
            tree.heading(c, text=h)
            tree.column(c, width=w, anchor="center" if c in ("id", "type", "sku", "qty") else "w")
        tree.pack(fill="both", expand=True)

        def refresh_movements(*_args):
            for row in tree.get_children():
                tree.delete(row)
            for m in self.db.list_movements(filter_var.get(), m_search_var.get()):
                tree.insert(
                    "",
                    "end",
                    values=(
                        m["id"],
                        m["created_at"],
                        m["movement_type"],
                        m["sku"],
                        m["product_name"],
                        m["quantity"],
                        f"{m['unit_price']:.2f}",
                        f"{m['movement_value']:.2f}",
                        m["reference_note"],
                        m["performed_by"],
                    ),
                )

        filter_combo.bind("<<ComboboxSelected>>", refresh_movements)
        m_search_var.trace_add("write", refresh_movements)

        def submit_movement():
            sel_label = prod_var.get()
            if sel_label not in prod_map:
                messagebox.showwarning("Missing Product", "Please select a valid product.", parent=self)
                return
            try:
                qty = int(qty_entry.get().strip())
            except ValueError:
                messagebox.showerror("Invalid Quantity", "Enter a valid whole number for quantity.", parent=self)
                return

            ok, msg = self.db.record_stock_movement(
                product_id=prod_map[sel_label],
                movement_type=type_var.get(),
                quantity=qty,
                reference_note=note_entry.get(),
                performed_by=self.user["username"],
            )
            if not ok:
                messagebox.showerror("Stock Movement Failed", msg, parent=self)
                return
            messagebox.showinfo("Recorded", msg, parent=self)
            qty_entry.delete(0, "end")
            note_entry.delete(0, "end")
            # Re-render screen so dropdown displays updated stock balances
            self.show_screen("movements")

        ttk.Button(entry_card, text="Record Movement", command=submit_movement).grid(row=1, column=4, padx=8)
        refresh_movements()

    # --------------------------------------------------------------------------
    # 5. REPORTS & CSV EXPORT SCREEN
    # --------------------------------------------------------------------------
    def _render_reports(self) -> None:
        tk.Label(
            self.content_area,
            text="Reports & CSV Export",
            font=("Segoe UI", 18, "bold"),
            fg="#0f172a",
            bg="#f1f5f9",
        ).pack(anchor="w", pady=(0, 10))

        ctrl_bar = tk.Frame(self.content_area, bg="#f1f5f9")
        ctrl_bar.pack(fill="x", pady=(0, 10))

        tk.Label(ctrl_bar, text="Report Type:", font=("Segoe UI", 10, "bold"), bg="#f1f5f9").pack(side="left")
        report_var = tk.StringVar(value="Inventory Valuation Report")
        report_types = [
            "Inventory Valuation Report",
            "Low Stock Report",
            "Stock Movements Log",
            "Supplier Directory Report",
        ]
        report_combo = ttk.Combobox(
            ctrl_bar, textvariable=report_var, values=report_types, state="readonly", width=28
        )
        report_combo.pack(side="left", padx=8)

        tree = ttk.Treeview(self.content_area, show="headings", height=18)
        tree.pack(fill="both", expand=True, pady=(0, 10))

        current_headers: list[str] = []
        current_rows: list[list] = []

        def load_report(*_args):
            nonlocal current_headers, current_rows
            for row in tree.get_children():
                tree.delete(row)

            rtype = report_var.get()
            if rtype == "Inventory Valuation Report":
                current_headers = ["SKU", "Product Name", "Category", "Supplier", "Unit Price", "Qty", "Reorder", "Total Value"]
                rows = self.db.list_products()
                current_rows = [
                    [
                        r["sku"],
                        r["name"],
                        r["category"],
                        r["supplier_name"] or "None",
                        f"{r['unit_price']:.2f}",
                        r["quantity"],
                        r["reorder_level"],
                        f"{r['stock_value']:.2f}",
                    ]
                    for r in rows
                ]
            elif rtype == "Low Stock Report":
                current_headers = ["SKU", "Product Name", "Category", "Supplier", "Current Qty", "Reorder Level", "Shortage"]
                rows = self.db.list_products(low_stock_only=True)
                current_rows = [
                    [
                        r["sku"],
                        r["name"],
                        r["category"],
                        r["supplier_name"] or "None",
                        r["quantity"],
                        r["reorder_level"],
                        max(0, r["reorder_level"] - r["quantity"]),
                    ]
                    for r in rows
                ]
            elif rtype == "Stock Movements Log":
                current_headers = ["ID", "Date", "Type", "SKU", "Product", "Qty", "Unit Price", "Value", "Reference", "User"]
                rows = self.db.list_movements("ALL")
                current_rows = [
                    [
                        r["id"],
                        r["created_at"],
                        r["movement_type"],
                        r["sku"],
                        r["product_name"],
                        r["quantity"],
                        f"{r['unit_price']:.2f}",
                        f"{r['movement_value']:.2f}",
                        r["reference_note"],
                        r["performed_by"],
                    ]
                    for r in rows
                ]
            else:
                current_headers = ["ID", "Supplier Name", "Contact Person", "Phone", "Email", "Address", "Products"]
                rows = self.db.list_suppliers()
                current_rows = [
                    [
                        r["id"],
                        r["name"],
                        r["contact_person"],
                        r["phone"],
                        r["email"],
                        r["address"],
                        r["product_count"],
                    ]
                    for r in rows
                ]

            tree["columns"] = current_headers
            for h in current_headers:
                tree.heading(h, text=h)
                tree.column(h, width=125, anchor="w")

            for r in current_rows:
                tree.insert("", "end", values=r)

        def export_csv():
            if not current_headers:
                messagebox.showwarning("Empty Report", "Nothing to export.", parent=self)
                return
            slug = report_var.get().lower().replace(" ", "_")
            default_name = f"{slug}_{datetime.date.today().isoformat()}.csv"
            filepath = filedialog.asksaveasfilename(
                parent=self,
                title="Export Report as CSV",
                initialfile=default_name,
                defaultextension=".csv",
                filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
            )
            if not filepath:
                return
            try:
                with open(filepath, mode="w", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerow(current_headers)
                    writer.writerows(current_rows)
                messagebox.showinfo("Export Complete", f"Saved report to:\n{filepath}", parent=self)
            except Exception as exc:
                messagebox.showerror("Export Failed", f"Could not write CSV file:\n{exc}", parent=self)

        report_combo.bind("<<ComboboxSelected>>", load_report)
        ttk.Button(ctrl_bar, text="Refresh Report", command=load_report).pack(side="left", padx=4)
        ttk.Button(ctrl_bar, text="Export to CSV", command=export_csv).pack(side="right")

        load_report()

    # --------------------------------------------------------------------------
    # 6. ADMIN USER MANAGEMENT SCREEN
    # --------------------------------------------------------------------------
    def _render_users(self) -> None:
        if not self.is_admin:
            messagebox.showerror("Access Denied", "Administrator privileges required.", parent=self)
            self.show_screen("dashboard")
            return

        tk.Label(
            self.content_area,
            text="User & Role Management (Admin)",
            font=("Segoe UI", 18, "bold"),
            fg="#0f172a",
            bg="#f1f5f9",
        ).pack(anchor="w", pady=(0, 10))

        cols = ("id", "username", "full_name", "role", "status", "created_at")
        tree = ttk.Treeview(self.content_area, columns=cols, show="headings", height=12)
        for c, h, w in [
            ("id", "ID", 50),
            ("username", "Username", 140),
            ("full_name", "Full Name", 200),
            ("role", "Role", 100),
            ("status", "Status", 100),
            ("created_at", "Created At", 160),
        ]:
            tree.heading(c, text=h)
            tree.column(c, width=w, anchor="center" if c in ("id", "role", "status") else "w")
        tree.pack(fill="both", expand=True, pady=(0, 12))

        action_box = tk.Frame(self.content_area, bg="#ffffff", bd=1, relief="solid", padx=14, pady=12)
        action_box.pack(fill="x")

        tk.Label(action_box, text="Role:", font=("Segoe UI", 9, "bold"), bg="#ffffff").pack(side="left")
        role_var = tk.StringVar(value=ROLE_STAFF)
        ttk.Combobox(
            action_box, textvariable=role_var, values=[ROLE_STAFF, ROLE_ADMIN], state="readonly", width=12
        ).pack(side="left", padx=6)

        tk.Label(action_box, text="Status:", font=("Segoe UI", 9, "bold"), bg="#ffffff").pack(side="left", padx=(8, 0))
        status_var = tk.StringVar(value="Active")
        ttk.Combobox(
            action_box, textvariable=status_var, values=["Active", "Inactive"], state="readonly", width=12
        ).pack(side="left", padx=6)

        def refresh_users():
            for row in tree.get_children():
                tree.delete(row)
            for u in self.db.list_users():
                tree.insert(
                    "",
                    "end",
                    values=(
                        u["id"],
                        u["username"],
                        u["full_name"],
                        u["role"],
                        "Active" if u["is_active"] else "Inactive",
                        u["created_at"],
                    ),
                )

        def on_user_select(_event):
            sel = tree.selection()
            if not sel:
                return
            vals = tree.item(sel[0], "values")
            role_var.set(vals[3])
            status_var.set(vals[4])

        tree.bind("<<TreeviewSelect>>", on_user_select)

        def apply_user_update():
            sel = tree.selection()
            if not sel:
                messagebox.showwarning("No Selection", "Select a user first.", parent=self)
                return
            uid = int(tree.item(sel[0], "values")[0])
            active_flag = 1 if status_var.get() == "Active" else 0
            ok, msg = self.db.update_user_role_status(uid, role_var.get(), active_flag)
            if not ok:
                messagebox.showerror("Update Failed", msg, parent=self)
                return
            messagebox.showinfo("Updated", msg, parent=self)
            refresh_users()

        ttk.Button(action_box, text="Update Selected User", command=apply_user_update).pack(side="left", padx=10)
        refresh_users()


# ==============================================================================
# APPLICATION ROOT CONTROLLER
# ==============================================================================
class InventoryProApp(tk.Tk):
    """Top-level window coordinating authentication and workspace screens."""

    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry(WINDOW_SIZE)
        self.minsize(*MIN_WINDOW_SIZE)

        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")

        self.db = DatabaseManager(DB_FILENAME)
        self.current_container: tk.Frame | None = None
        self.show_auth()

    def _swap_container(self, new_frame: tk.Frame) -> None:
        if self.current_container is not None:
            self.current_container.destroy()
        self.current_container = new_frame

    def show_auth(self) -> None:
        self._swap_container(AuthWindow(self, self.db, self.show_workspace))

    def show_workspace(self, user: dict) -> None:
        self._swap_container(MainWorkspace(self, self.db, user, self.show_auth))


if __name__ == "__main__":
    app = InventoryProApp()
    app.mainloop()
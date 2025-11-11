# cars_rentals.py
# Data layer + schema + helpers for the Car Rentals app

import os
import getpass
import datetime as dt
from tkinter import messagebox

import mysql.connector as mysql

# -----------------------------
# DB CONFIG
# -----------------------------
DB = dict(
    host="localhost",
    user="root",
    password=os.getenv("MYSQL_ROOT_PW", ""),  # leave blank to be prompted
    database="CAR",
    port=3306,
)

cn = None  # global connection


def is_connected():
    global cn
    try:
        return cn is not None and cn.is_connected()
    except Exception:
        return False


def connect_db():
    """Connect to MySQL; create DB if needed."""
    global cn, DB
    # Prompt once if no password set
    if DB.get("password", "") == "":
        try:
            from tkinter import simpledialog, Tk
            ghost = Tk(); ghost.withdraw()
            pw = simpledialog.askstring("MySQL Login", "Enter MySQL root password:", show="*")
            ghost.destroy()
            if pw is None:
                raise SystemExit
            DB["password"] = pw
        except Exception:
            DB["password"] = getpass.getpass("MySQL root password: ")

    # First connect to server (no DB) to ensure schema exists
    server = mysql.connect(
        host=DB["host"], user=DB["user"], password=DB["password"], port=DB["port"]
    )
    cur = server.cursor(buffered=True)
    cur.execute("CREATE DATABASE IF NOT EXISTS CAR CHARACTER SET utf8mb4")
    server.commit()
    cur.close()
    server.close()

    # Now connect to the CAR DB
    cn = mysql.connect(
        host=DB["host"],
        user=DB["user"],
        password=DB["password"],
        database=DB["database"],
        port=DB["port"],
        autocommit=False,
    )


# -----------------------------
# SAFE EXEC (buffered cursor)
# -----------------------------
def exec_sql(sql, params=None, many=False, return_last_id=False, as_dict=True):
    """
    Run SQL and always consume results to avoid 'Unread result found'.
    """
    global cn
    if not is_connected():
        connect_db()

    cur = cn.cursor(dictionary=as_dict, buffered=True)
    try:
        if many:
            cur.executemany(sql, params or [])
        else:
            cur.execute(sql, params or ())

        last_id = cur.lastrowid
        # with_rows indicates SELECT (or any resultset)
        rows = cur.fetchall() if cur.with_rows else None
        cn.commit()
        cur.close()
        if return_last_id:
            return last_id
        return rows
    except mysql.Error as e:
        try:
            cur.close()
        except Exception:
            pass
        cn.rollback()
        messagebox.showerror("DB Error", f"{e}")
        raise


# -----------------------------
# SCHEMA + SEED
# -----------------------------
SCHEMA_SQL = [
    """
    CREATE TABLE IF NOT EXISTS admins (
        username VARCHAR(40) PRIMARY KEY,
        password VARCHAR(100) NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS customers (
        cust_id INT AUTO_INCREMENT PRIMARY KEY,
        name VARCHAR(120) NOT NULL,
        phone VARCHAR(20) UNIQUE,
        preferred_class VARCHAR(20),
        dob DATE NULL,
        purpose VARCHAR(40),
        bio TEXT,
        notes TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cars (
        car_no INT PRIMARY KEY,
        class VARCHAR(20),
        model VARCHAR(40),
        color VARCHAR(20),
        seats INT,
        daily_rent DECIMAL(10,2),
        status ENUM('AVAILABLE','RENTED') DEFAULT 'AVAILABLE'
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS rentals (
        rent_id INT AUTO_INCREMENT PRIMARY KEY,
        car_no INT NOT NULL,
        cust_id INT NULL,
        start_date DATE NOT NULL,
        end_date DATE NULL,
        active TINYINT(1) DEFAULT 1,
        FOREIGN KEY (car_no) REFERENCES cars(car_no),
        FOREIGN KEY (cust_id) REFERENCES customers(cust_id)
    )
    """,
]


SEED_ADMINS = [("admin", "admin")]  # default; you can change later

SEED_CARS = [
    # car_no, class, model, color, seats, daily_rent, status
    (101, "ECONOMY", "CIVIC", "BLUE", 5, 40, "AVAILABLE"),
    (105, "ECONOMY", "COROLLA", "RED", 5, 38, "RENTED"),       # rented
    (120, "ECONOMY", "FIT", "SILVER", 5, 35, "AVAILABLE"),
    (109, "HATCH", "GOLF", "BLUE", 5, 45, "AVAILABLE"),
    (103, "LUXURY", "A6", "BLACK", 5, 120, "AVAILABLE"),
    (111, "LUXURY", "E-CLASS", "BLACK", 5, 140, "AVAILABLE"),
    (106, "SEDAN", "CAMRY", "GRAY", 5, 55, "RENTED"),          # rented
    (102, "SUV", "RAV4", "WHITE", 5, 65, "AVAILABLE"),
    (104, "SUV", "CR-V", "SILVER", 5, 70, "AVAILABLE"),
    (107, "SUV", "HIGHLANDER", "BLACK", 7, 85, "RENTED"),      # rented
    (112, "TRUCK", "F-150", "RED", 5, 95, "AVAILABLE"),
    (108, "VAN", "ODYSSEY", "WHITE", 8, 90, "RENTED"),         # rented
]


def ensure_schema_and_seed():
    for stmt in SCHEMA_SQL:
        exec_sql(stmt)

    # admins
    rows = exec_sql("SELECT COUNT(*) AS n FROM admins")
    if rows and rows[0]["n"] == 0:
        exec_sql("INSERT INTO admins(username, password) VALUES (%s, %s)", SEED_ADMINS, many=True)

    # cars
    rows = exec_sql("SELECT COUNT(*) AS n FROM cars")
    if rows and rows[0]["n"] == 0:
        exec_sql(
            "INSERT INTO cars(car_no, class, model, color, seats, daily_rent, status) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s)",
            SEED_CARS,
            many=True,
        )

    # create one demo customer for quick testing
    rows = exec_sql("SELECT COUNT(*) AS n FROM customers")
    if rows and rows[0]["n"] == 0:
        exec_sql(
            "INSERT INTO customers(name, phone, preferred_class, purpose) "
            "VALUES (%s,%s,%s,%s)",
            [("Anna Sali", "610-555-5555", "SUV", "Family")],
            many=True,
        )

    # rentals for Camry, Odyssey, Highlander if not present
    active = exec_sql("SELECT car_no FROM rentals WHERE active=1")
    active_set = {r["car_no"] for r in active or []}
    today = dt.date.today()

    want_rented_models = {"CAMRY", "ODYSSEY", "HIGHLANDER"}
    cars = exec_sql("SELECT car_no, model FROM cars")
    for c in cars or []:
        if c["model"] in want_rented_models and c["car_no"] not in active_set:
            exec_sql(
                "INSERT INTO rentals(car_no, cust_id, start_date, active) VALUES (%s,%s,%s,1)",
                (c["car_no"], 1, today),
            )
            exec_sql("UPDATE cars SET status='RENTED' WHERE car_no=%s", (c["car_no"],))


# -----------------------------
# QUERIES USED BY UI
# -----------------------------
def list_cars():
    return exec_sql(
        "SELECT car_no, class, model, color, seats, daily_rent, status "
        "FROM cars ORDER BY class, model"
    )


def list_customers(limit=100):
    return exec_sql(
        "SELECT cust_id, name, phone, preferred_class, dob, purpose, bio, notes "
        "FROM customers ORDER BY name LIMIT %s",
        (limit,),
    )


def find_admin(u, p):
    rows = exec_sql("SELECT * FROM admins WHERE username=%s AND password=%s", (u, p))
    return rows[0] if rows else None


def find_customer_by_phone_or_name(s):
    like = f"%{s}%"
    rows = exec_sql(
        "SELECT * FROM customers WHERE phone LIKE %s OR name LIKE %s LIMIT 1",
        (like, like),
    )
    return rows[0] if rows else None


def add_customer(name, phone, pref_class, purpose):
    return exec_sql(
        "INSERT INTO customers(name, phone, preferred_class, purpose) VALUES (%s,%s,%s,%s)",
        (name, phone, pref_class, purpose),
        return_last_id=True,
    )


def rent_car_by_no(car_no, cust_id):
    # only if available
    rows = exec_sql("SELECT status FROM cars WHERE car_no=%s", (car_no,))
    if not rows:
        raise ValueError("Car not found.")
    if rows[0]["status"] != "AVAILABLE":
        raise ValueError("Car is already rented.")
    exec_sql("INSERT INTO rentals(car_no, cust_id, start_date, active) VALUES (%s,%s,%s,1)",
             (car_no, cust_id, dt.date.today()))
    exec_sql("UPDATE cars SET status='RENTED' WHERE car_no=%s", (car_no,))


def return_car_by_model(model_text):
    """Return the active rental for a car by its model name (case-insensitive)."""
    mdl = model_text.strip().upper()
    rows = exec_sql(
        "SELECT c.car_no FROM cars c JOIN rentals r ON c.car_no=r.car_no "
        "WHERE UPPER(c.model)=%s AND r.active=1 LIMIT 1",
        (mdl,),
    )
    if not rows:
        raise ValueError("No active rental for that model.")
    car_no = rows[0]["car_no"]
    exec_sql("UPDATE rentals SET active=0, end_date=%s WHERE car_no=%s AND active=1",
             (dt.date.today(), car_no))
    exec_sql("UPDATE cars SET status='AVAILABLE' WHERE car_no=%s", (car_no,))
    return car_no
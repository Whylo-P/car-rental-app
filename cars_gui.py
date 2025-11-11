# cars_gui.py
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import mysql.connector as mc
from datetime import datetime, timedelta
import random

# --- Optional map widget (admin only) ---
try:
    import tkintermapview as tkmap
    HAS_MAP = True
except Exception:
    HAS_MAP = False

# ---------- DB config ----------
DB = dict(host="localhost", user="root", passwd="", database="CAR", port=3306)
cn = None

# Session (role: 'admin' or 'customer'; cust tuple: (cust_id, name, phone, preferred_class))
current_user = {"role": None, "cust": None}

# Cache of table columns
_table_columns_cache = {}

# ---------- DB helpers ----------
def connect_db():
    global cn
    if cn and cn.is_connected():
        return cn
    if not DB["passwd"]:
        tmp = tk.Tk(); tmp.withdraw()
        pw = simpledialog.askstring("MySQL Login", "Enter your MySQL root password:", show="*", parent=tmp)
        tmp.destroy()
        if pw is None:
            raise SystemExit
        DB["passwd"] = pw
    cn = mc.connect(**DB)
    return cn

def fetch_all(query, params=None):
    c = connect_db().cursor()
    c.execute(query, params or ())
    return c.fetchall()

def exec_sql(query, params=None):
    c = connect_db().cursor()
    c.execute(query, params or ())
    connect_db().commit()

def table_columns(table_name):
    """Return a set of column names for `table_name` (cached)."""
    if table_name in _table_columns_cache:
        return _table_columns_cache[table_name]
    rows = fetch_all("""
        SELECT COLUMN_NAME
          FROM INFORMATION_SCHEMA.COLUMNS
         WHERE TABLE_SCHEMA = DATABASE()
           AND TABLE_NAME = %s
    """, (table_name,))
    cols = {r[0] for r in rows}
    _table_columns_cache[table_name] = cols
    return cols

# ---------- GPS helper ----------
def random_gps_near_philly():
    base_lat, base_lng = 39.9526, -75.1652
    lat = base_lat + random.uniform(-0.15, 0.15)
    lng = base_lng + random.uniform(-0.15, 0.15)
    return (round(lat, 6), round(lng, 6))

# ---------- Schema + seed ----------
def ensure_schema_and_seed():
    exec_sql("""
        CREATE TABLE IF NOT EXISTS cars (
          car_no INT PRIMARY KEY,
          car_class VARCHAR(20) NOT NULL,
          model_name VARCHAR(40) NOT NULL,
          car_color VARCHAR(20) NOT NULL,
          capacity INT NOT NULL,
          daily_rent INT NOT NULL,
          car_status VARCHAR(12) NOT NULL DEFAULT 'AVAILABLE',
          rent_id INT NULL
        )
    """)
    for coldef in ["ADD COLUMN latitude DOUBLE NULL",
                   "ADD COLUMN longitude DOUBLE NULL",
                   "ADD COLUMN last_location_at DATETIME NULL"]:
        try:
            exec_sql(f"ALTER TABLE cars {coldef}")
        except Exception:
            pass

    exec_sql("""
        CREATE TABLE IF NOT EXISTS rentings (
          rent_id INT NOT NULL,
          cust_name VARCHAR(80) NOT NULL,
          Cust_Phone_no VARCHAR(32) NOT NULL,
          car_no INT NOT NULL,
          date_rented VARCHAR(16) NOT NULL,
          return_date VARCHAR(16) NOT NULL,
          driver CHAR(1) NOT NULL,
          total_rent INT NOT NULL
        )
    """)

    exec_sql("""
        CREATE TABLE IF NOT EXISTS sales (
          rent_id INT NOT NULL,
          car_no INT NOT NULL,
          cust_name VARCHAR(80) NOT NULL,
          phone_number VARCHAR(32) NOT NULL,
          return_date VARCHAR(16) NOT NULL,
          sales INT NOT NULL
        )
    """)

    exec_sql("CREATE TABLE IF NOT EXISTS admins (password VARCHAR(128) NOT NULL)")
    exec_sql("""
        INSERT INTO admins (password)
        SELECT 'admin'
        WHERE NOT EXISTS (SELECT 1 FROM admins)
    """)

    exec_sql("""
        CREATE TABLE IF NOT EXISTS customers (
          cust_id INT AUTO_INCREMENT PRIMARY KEY,
          name VARCHAR(100) NOT NULL,
          phone VARCHAR(32) UNIQUE NOT NULL,
          preferred_class VARCHAR(20),
          notes VARCHAR(255),
          dob DATE,
          age INT,
          purpose VARCHAR(30),
          bio VARCHAR(255)
        )
    """)

    n = fetch_all("SELECT COUNT(*) FROM cars")[0][0]
    if n == 0:
        cars = [
            (101, "ECONOMY", "CIVIC",       "BLUE",   5, 40, "AVAILABLE", None),
            (105, "ECONOMY", "COROLLA",     "RED",    5, 38, "AVAILABLE", None),
            (110, "ECONOMY", "FIT",         "SILVER", 5, 35, "AVAILABLE", None),
            (109, "HATCH",   "GOLF",        "BLUE",   5, 45, "AVAILABLE", None),
            (103, "LUXURY",  "A6",          "BLACK",  5,120, "AVAILABLE", None),
            (111, "LUXURY",  "E-CLASS",     "BLACK",  5,140, "AVAILABLE", None),
            (106, "SEDAN",   "CAMRY",       "GRAY",   5, 55, "AVAILABLE", None),
            (102, "SUV",     "RAV4",        "WHITE",  5, 65, "AVAILABLE", None),
            (104, "SUV",     "CR-V",        "SILVER", 5, 70, "AVAILABLE", None),
            (107, "SUV",     "HIGHLANDER",  "BLACK",  7, 85, "AVAILABLE", None),
            (112, "TRUCK",   "F-150",       "RED",    5, 95, "AVAILABLE", None),
            (108, "VAN",     "ODYSSEY",     "WHITE",  8, 90, "AVAILABLE", None),
        ]
        for row in cars:
            exec_sql("INSERT INTO cars VALUES (%s,%s,%s,%s,%s,%s,%s,%s)", row)

    exec_sql("""
        UPDATE cars
        SET latitude = COALESCE(latitude, 40.000000),
            longitude = COALESCE(longitude, -75.000000),
            last_location_at = COALESCE(last_location_at, NOW())
        WHERE rent_id IS NOT NULL
    """)

# ---------- Role & sign-in ----------
def _find_customer_by_input(s):
    s = (s or "").strip()
    if not s:
        return None
    # Try exact phone first
    rows = fetch_all(
        "SELECT cust_id, name, phone, preferred_class FROM customers WHERE phone=%s LIMIT 1",
        (s,)
    )
    if rows:
        return rows[0]
    # Then fuzzy name search
    rows = fetch_all(
        "SELECT cust_id, name, phone, preferred_class FROM customers WHERE name LIKE %s LIMIT 1",
        (f"%{s}%",)
    )
    return rows[0] if rows else None

def _admin_login():
    try:
        pw = simpledialog.askstring("Admin Sign-in", "Enter admin password:", show="*")
        if pw is None:
            return False
        ok = fetch_all("SELECT 1 FROM admins WHERE password=%s LIMIT 1", (pw,))
        if ok:
            _ui_set_role("admin")
            return True
        messagebox.showerror("Login failed", "Invalid admin password.")
        return False
    except Exception as e:
        messagebox.showerror("DB Error", str(e))
        return False

def _customer_login():
    ident = simpledialog.askstring("Customer Sign-in", "Enter your phone number or name:")
    if ident is None:
        return False
    cust = _find_customer_by_input(ident)
    if not cust:
        if messagebox.askyesno("Not found", "Customer not found. Create a new profile?"):
            name = simpledialog.askstring("New Customer", "Full name:")
            phone = simpledialog.askstring("New Customer", "Phone (unique):")
            if not name or not phone:
                messagebox.showerror("Error", "Name and phone are required.")
                return False
            try:
                exec_sql("INSERT INTO customers(name, phone) VALUES(%s,%s)", (name.strip(), phone.strip()))
                cust = _find_customer_by_input(phone.strip())
            except Exception as e:
                messagebox.showerror("DB Error", str(e))
                return False
        else:
            return False
    current_user["cust"] = cust
    _ui_set_role("customer")
    return True

def sign_in_flow():
    while True:
        choice = simpledialog.askstring(
            "Sign in",
            "Type 'admin' to sign in as admin,\n'or' type 'customer' to sign in as a customer:",
            parent=root
        )
        if choice is None:
            return
        choice = choice.strip().lower()
        if choice == "admin":
            if _admin_login():
                return
        elif choice == "customer":
            if _customer_login():
                return
        else:
            messagebox.showinfo("Hint", "Please type exactly 'admin' or 'customer'.")

def switch_user():
    current_user["role"] = None
    current_user["cust"] = None
    _ui_set_role(None)
    sign_in_flow()

# ---------- GUI helpers ----------
def open_table_window(title, columns, rows, width=1000, height=520):
    win = tk.Toplevel(root)
    win.title(title)
    win.geometry(f"{width}x{height}")
    win.configure(bg="white")

    style_tv = ttk.Style(win)
    style_tv.configure("White.Treeview",
                       background="white", fieldbackground="white",
                       foreground="black", rowheight=26)
    style_tv.configure("White.Treeview.Heading",
                       background="white", foreground="black")
    style_tv.map("White.Treeview", background=[("selected", "#CCE5FF")], foreground=[("selected", "black")])

    tree = ttk.Treeview(win, columns=columns, show="headings", style="White.Treeview")
    for col in columns:
        tree.heading(col, text=col)
        tree.column(col, width=int((width-40)/len(columns)))
    vsb = ttk.Scrollbar(win, orient="vertical", command=tree.yview)
    tree.configure(yscroll=vsb.set)

    tree.pack(side="left", fill="both", expand=True)
    vsb.pack(side="right", fill="y")

    for r in rows:
        tree.insert("", tk.END, values=[str(x) if x is not None else "" for x in r])

    return win, tree

# ---------- Screens ----------
def view_cars():
    rows = fetch_all("""
        SELECT car_no, car_class, model_name, car_color, capacity, daily_rent, car_status, COALESCE(rent_id,'')
        FROM cars ORDER BY car_class, car_no
    """)
    cols = ("CAR_NO","CLASS","MODEL","COLOR","SEATS","DAILY_RENT","STATUS","RENT_ID")
    open_table_window("Cars", cols, rows, width=1050)

def view_gps_table():
    rows = fetch_all("""
        SELECT car_no, model_name, car_status, latitude, longitude, last_location_at
        FROM cars ORDER BY car_no
    """)
    fixed = []
    for car_no, model, status, lat, lng, seen in rows:
        lat = "" if lat is None else f"{float(lat):.6f}"
        lng = "" if lng is None else f"{float(lng):.6f}"
        seen = "" if seen is None else str(seen)
        fixed.append((car_no, model, status, lat, lng, seen))
    cols = ("CAR_NO","MODEL","STATUS","LAT","LNG","LAST_SEEN")
    open_table_window("GPS (Table)", cols, fixed, width=1000)

def view_gps_map():
    if current_user.get("role") != "admin":
        messagebox.showinfo("Restricted", "GPS Map is for admins only.")
        return
    if not HAS_MAP:
        messagebox.showinfo("Map", "Install map support first:\n\npip install tkintermapview")
        return

    win = tk.Toplevel(root)
    win.title("GPS Map (Admin)")
    win.geometry("900x600")

    mapw = tkmap.TkinterMapView(win, width=900, height=600, corner_radius=0)
    mapw.pack(fill="both", expand=True)
    mapw.set_address("Philadelphia, PA")
    mapw.set_zoom(8)

    rows = fetch_all("""
        SELECT car_no, model_name, car_status, latitude, longitude
        FROM cars
        WHERE latitude IS NOT NULL AND longitude IS NOT NULL
    """)
    for car_no, model, status, lat, lng in rows:
        try:
            mapw.set_marker(float(lat), float(lng),
                            text=f"#{car_no} {model} ({status})")
        except Exception:
            pass

def view_customers():
    try:
        # include live list of cars currently rented by that phone, comma-separated
        rows = fetch_all("""
            SELECT
              c.cust_id,
              c.name,
              c.phone,
              COALESCE(c.preferred_class, ''),
              COALESCE(DATE_FORMAT(c.dob,'%Y-%m-%d'), ''),
              COALESCE(c.age, ''),
              COALESCE(c.purpose, ''),
              COALESCE(c.bio, ''),
              COALESCE(c.notes, ''),
              COALESCE((
                   SELECT GROUP_CONCAT(r.car_no ORDER BY r.car_no SEPARATOR ',')
                   FROM rentings r
                   WHERE r.Cust_Phone_no = c.phone
              ), '') AS current_cars
            FROM customers c
            ORDER BY c.name
        """)
        cols = ("CUST_ID","NAME","PHONE","PREF_CLASS","DOB","AGE","PURPOSE","BIO","NOTES","CURRENT_CARS")
        open_table_window("Customers", cols, rows, width=1250)
    except Exception as e:
        messagebox.showerror("DB Error", str(e))

def add_customer_form():
    if current_user.get("role") != "admin":
        messagebox.showinfo("Restricted", "Only admins can add customers.")
        return
    win = tk.Toplevel(root); win.title("Add Customer"); win.geometry("460x380"); win.configure(bg="white")
    frm = ttk.Frame(win, padding=12); frm.pack(fill="both", expand=True)

    name_var  = tk.StringVar()
    phone_var = tk.StringVar()
    pref_var  = tk.StringVar()
    dob_var   = tk.StringVar()
    age_var   = tk.StringVar()
    purpose_var = tk.StringVar()
    bio_var   = tk.StringVar()
    notes_var = tk.StringVar()

    labels = [
        ("Full Name", name_var), ("Phone (unique)", phone_var), ("Preferred Class", pref_var),
        ("DOB (YYYY-MM-DD)", dob_var), ("Age (number)", age_var), ("Purpose", purpose_var),
        ("Bio", bio_var), ("Notes", notes_var)
    ]
    for i,(lab,var) in enumerate(labels):
        ttk.Label(frm, text=lab).grid(row=i, column=0, sticky="w", pady=5)
        ttk.Entry(frm, textvariable=var).grid(row=i, column=1, sticky="ew")
    frm.columnconfigure(1, weight=1)

    def do_add():
        try:
            name  = (name_var.get() or "").strip()
            phone = (phone_var.get() or "").strip()
            pref  = (pref_var.get() or "").strip() or None
            dob   = (dob_var.get() or "").strip() or None
            age   = int(age_var.get().strip()) if age_var.get().strip() else None
            purpose = (purpose_var.get() or "").strip() or None
            bio   = (bio_var.get() or "").strip() or None
            notes = (notes_var.get() or "").strip() or None
            if not name or not phone:
                messagebox.showerror("Error", "Name and phone are required.")
                return
            exec_sql("""
                INSERT INTO customers (name, phone, preferred_class, notes, dob, age, purpose, bio)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """, (name, phone, pref, notes, dob, age, purpose, bio))
            messagebox.showinfo("Added", f"Customer {name} created.")
            win.destroy()
        except Exception as e:
            messagebox.showerror("DB Error", str(e))

    ttk.Button(frm, text="Add", command=do_add).grid(row=len(labels), column=0, pady=12)
    ttk.Button(frm, text="Cancel", command=win.destroy).grid(row=len(labels), column=1, pady=12, sticky="e")

def customer_recs_form():
    ident = None
    if current_user.get("role") == "customer" and current_user.get("cust"):
        ident = current_user["cust"][2]
    else:
        ident = simpledialog.askstring("Customer Lookup", "Enter customer phone or name:")
        if ident is None:
            return

    cust = _find_customer_by_input(ident)
    if not cust:
        messagebox.showinfo("Not found", "No matching customer.")
        return

    cust_id, cust_name, cust_phone, pref_class = cust

    hist = fetch_all("""
        SELECT c.car_class, c.model_name, COUNT(*) AS n
        FROM sales s
        JOIN cars c ON s.car_no = c.car_no
        WHERE s.phone_number = %s
        GROUP BY c.car_class, c.model_name
        ORDER BY n DESC
        LIMIT 5
    """, (cust_phone,))

    top_class = hist[0][0] if hist else (pref_class or None)

    if top_class:
        avail = fetch_all("""
            SELECT car_no, model_name, car_class, daily_rent
            FROM cars
            WHERE car_status='AVAILABLE' AND car_class=%s
            ORDER BY daily_rent ASC
            LIMIT 5
        """, (top_class,))
    else:
        avail = fetch_all("""
            SELECT car_no, model_name, car_class, daily_rent
            FROM cars
            WHERE car_status='AVAILABLE'
            ORDER BY daily_rent ASC
            LIMIT 5
        """)

    msg = f"Customer: {cust_name} ({cust_phone})\n"
    if hist:
        top_list = ", ".join([f"{h[1]} ({h[0]})" for h in hist])
        msg += f"Top picks from history: {top_list}\n"
    elif top_class:
        msg += f"Prefers class: {top_class}\n"
    else:
        msg += "No history/preference found; showing cheapest available.\n"
    messagebox.showinfo("Recommendations", msg)

    cols = ("CAR_NO", "MODEL", "CLASS", "DAILY_RENT")
    open_table_window("Recommended Cars", cols, avail, width=650)

# ---------- Helper: insert into sales regardless of schema ----------
def insert_sale_row(rent_id, car_no, cust_name, phone, return_date_str, line_total):
    cols = table_columns("sales")
    # Build the column list dynamically
    base_cols = ["rent_id", "car_no", "cust_name", "return_date", "sales"]
    params = [rent_id, car_no, cust_name, return_date_str, line_total]
    # insert phone fields if they exist
    phone_cols = []
    if "phone" in cols:
        phone_cols.append("phone")
    if "phone_number" in cols:
        phone_cols.append("phone_number")

    if phone_cols:
        col_list = ["rent_id", "car_no", "cust_name"] + phone_cols + ["return_date", "sales"]
        placeholders = ", ".join(["%s"] * len(col_list))
        params = [rent_id, car_no, cust_name] + [phone for _ in phone_cols] + [return_date_str, line_total]
        exec_sql(f"INSERT INTO sales ({', '.join(col_list)}) VALUES ({placeholders})", tuple(params))
    else:
        exec_sql("INSERT INTO sales (rent_id, car_no, cust_name, return_date, sales) VALUES (%s,%s,%s,%s,%s)",
                 (rent_id, car_no, cust_name, return_date_str, line_total))

# ---------- Rent / Return ----------
def rent_car_form():
    win = tk.Toplevel(root); win.title("Rent Cars"); win.geometry("460x360"); win.configure(bg="white")
    frm = ttk.Frame(win, padding=12); frm.pack(fill="both", expand=True)

    fields = {
        "Full Name": tk.StringVar(),
        "Phone": tk.StringVar(),
        "Car Nos (comma, no spaces)": tk.StringVar(),
        "Days (1-15)": tk.StringVar(),
        "Driver? (y/n)": tk.StringVar(value="n"),
    }
    if current_user.get("role") == "customer" and current_user.get("cust"):
        fields["Full Name"].set(current_user["cust"][1])
        fields["Phone"].set(current_user["cust"][2])

    row = 0
    for label, var in fields.items():
        ttk.Label(frm, text=label).grid(row=row, column=0, sticky="w", pady=6)
        ttk.Entry(frm, textvariable=var).grid(row=row, column=1, sticky="ew")
        row += 1
    frm.columnconfigure(1, weight=1)

    def do_rent():
        try:
            cust_name = fields["Full Name"].get().strip()
            cust_phone = fields["Phone"].get().strip()
            cars = fields["Car Nos (comma, no spaces)"].get().strip()
            car_list = [int(x) for x in cars.split(",") if x.strip()]
            days = int(fields["Days (1-15)"].get().strip())
            driver_ans = fields["Driver? (y/n)"].get().strip().lower()

            if not cust_name or not cust_phone or not car_list or days not in range(1,16) or driver_ans not in ("y","n"):
                messagebox.showerror("Error", "Please fill all fields correctly.")
                return

            # Auto-add customer if new
            exists = fetch_all("SELECT cust_id FROM customers WHERE phone=%s", (cust_phone,))
            if not exists:
                exec_sql("INSERT INTO customers (name, phone) VALUES (%s,%s)", (cust_name, cust_phone))

            avail_set = {r[0] for r in fetch_all("SELECT car_no FROM cars WHERE car_status='AVAILABLE'")}
            for n in car_list:
                if n not in avail_set:
                    messagebox.showerror("Error", f"Car {n} is not available.")
                    return

            rent_id = random.randint(1000, 9999)
            existing_rid = {r[0] for r in fetch_all("SELECT rent_id FROM rentings")}
            while rent_id in existing_rid:
                rent_id = random.randint(1000, 9999)

            rent_date = datetime.now()
            return_date = rent_date + timedelta(days=days)
            rent_date_s = rent_date.strftime("%d-%m-%y")
            return_date_s = return_date.strftime("%d-%m-%y")

            total = 0
            for car_no in car_list:
                daily = fetch_all("SELECT daily_rent FROM cars WHERE car_no=%s", (car_no,))[0][0]
                line_total = daily * days + (days*500 if driver_ans=="y" else 0)
                total += line_total

                exec_sql(
                    "INSERT INTO rentings VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (rent_id, cust_name.upper(), cust_phone, car_no, rent_date_s, return_date_s, driver_ans, line_total)
                )

                lat, lng = random_gps_near_philly()
                exec_sql("""
                    UPDATE cars
                       SET rent_id=%s,
                           car_status='RENTED',
                           latitude=%s,
                           longitude=%s,
                           last_location_at=NOW()
                     WHERE car_no=%s
                """, (rent_id, lat, lng, car_no))

            messagebox.showinfo("Success", f"Cars rented.\nRENT_ID: {rent_id}\nTotal: Rs.{total}")
            win.destroy()
        except Exception as e:
            messagebox.showerror("Error", str(e))

    ttk.Button(frm, text="Rent", command=do_rent).grid(row=row, column=0, pady=12)
    ttk.Button(frm, text="Cancel", command=win.destroy).grid(row=row, column=1, pady=12, sticky="e")

def return_car_form():
    # Return BY CAR NUMBER(S)
    win = tk.Toplevel(root); win.title("Return Cars (by Car No)"); win.geometry("420x200"); win.configure(bg="white")
    frm = ttk.Frame(win, padding=12); frm.pack(fill="both", expand=True)
    carnos = tk.StringVar()
    ttk.Label(frm, text="Car Nos (comma, no spaces)").grid(row=0, column=0, sticky="w")
    ttk.Entry(frm, textvariable=carnos).grid(row=0, column=1, sticky="ew")
    frm.columnconfigure(1, weight=1)

    def do_return():
        try:
            raw = carnos.get().strip()
            nums = [int(x) for x in raw.split(",") if x.strip()]
            if not nums:
                messagebox.showerror("Error", "Enter at least one car number.")
                return

            hub_lat, hub_lng = 39.9526, -75.1652
            any_returned = False
            messages = []

            for car_no in nums:
                row = fetch_all("""
                    SELECT rent_id, cust_name, Cust_Phone_no, date_rented, driver
                      FROM rentings
                     WHERE car_no=%s
                     LIMIT 1
                """, (car_no,))
                if not row:
                    messages.append(f"Car {car_no}: not currently rented.")
                    continue

                rid, cust_name, phone, date_rented_s, driver = row[0]

                rent_date = datetime.strptime(date_rented_s, "%d-%m-%y")
                now = datetime.now()
                days = (now - rent_date).days + 1
                daily = fetch_all("SELECT daily_rent FROM cars WHERE car_no=%s", (car_no,))[0][0]
                line_total = daily * days + (days*500 if driver == "y" else 0)

                insert_sale_row(rid, car_no, cust_name, phone, now.strftime("%d-%m-%y"), line_total)

                exec_sql("DELETE FROM rentings WHERE car_no=%s", (car_no,))
                exec_sql("""
                    UPDATE cars
                       SET car_status='AVAILABLE',
                           rent_id=NULL,
                           latitude=%s,
                           longitude=%s,
                           last_location_at=NOW()
                     WHERE car_no=%s
                """, (hub_lat, hub_lng, car_no))

                any_returned = True
                messages.append(f"Car {car_no}: returned. Days={days}, Total=Rs.{line_total}")

            if any_returned:
                messagebox.showinfo("Returned", "\n".join(messages))
                win.destroy()
            else:
                messagebox.showinfo("Nothing returned", "\n".join(messages) if messages else "No matching rentals.")
        except Exception as e:
            messagebox.showerror("Error", str(e))

    ttk.Button(frm, text="Return", command=do_return).grid(row=1, column=0, pady=12)
    ttk.Button(frm, text="Cancel", command=win.destroy).grid(row=1, column=1, pady=12, sticky="e")

# ---------- Simple chat assistant ----------
def open_chat():
    win = tk.Toplevel(root); win.title("Rental Assistant (Chat)")
    win.geometry("640x420"); win.configure(bg="white")

    txt = tk.Text(win, height=16, bg="white", fg="black", insertbackground="black")
    txt.pack(fill="both", expand=True, padx=8, pady=(8,4))
    ent = ttk.Entry(win); ent.pack(fill="x", padx=8, pady=4)

    bar = ttk.Frame(win); bar.pack(fill="x", padx=8, pady=(0,8))
    for label in ["Family", "Work", "City", "Roadtrip"]:
        ttk.Button(bar, text=label, command=lambda l=label: ent.insert("end", l)).pack(side="left", padx=4)
    ttk.Button(bar, text="Clear", command=lambda: txt.delete("1.0","end")).pack(side="right")

    state = {"people": None, "budget": None, "purpose": None}

    def start():
        txt.insert("end",
            "Assistant: Hi! I’m your rental assistant. Tell me how many people, your budget/day, "
            "and what you’ll use the car for. (Type 'reset' to start over.)\n"
        )

    def classify(msg):
        low = msg.lower()
        if "family" in low: return "family"
        if "work" in low or "commute" in low: return "work"
        if "city" in low: return "city"
        if "trip" in low or "road" in low or "vacation" in low: return "trip"
        return None

    def recommend():
        p = state["people"] or 1
        b = state["budget"] or 9999
        purp = state["purpose"]

        wanted = []
        if p >= 6:
            wanted.extend(["SUV", "VAN"])
        elif p >= 4:
            wanted.extend(["SEDAN", "SUV"])
        else:
            wanted.extend(["ECONOMY", "HATCH"])

        rows = fetch_all("""
            SELECT car_no, model_name, car_class, daily_rent
            FROM cars
            WHERE car_status='AVAILABLE' AND daily_rent <= %s
            ORDER BY FIELD(car_class,%s,%s,%s,%s), daily_rent ASC
            LIMIT 5
        """, (b, wanted[0], wanted[-1], "SEDAN", "ECONOMY"))

        txt.insert("end", f"Assistant: Based on {p} people, budget {b}, purpose={purp or 'general'}, try:\n")
        for r in rows:
            txt.insert("end", f"  • #{r[0]} {r[1]} ({r[2]}) — ${r[3]}/day\n")

    def on_send():
        msg = ent.get().strip()
        if not msg: return
        txt.insert("end", f"You: {msg}\n")
        ent.delete(0, "end")

        if msg.lower() == "reset":
            state.update(dict(people=None, budget=None, purpose=None))
            txt.insert("end", "Assistant: Reset. How many people will ride?\n")
            return

        if state["people"] is None:
            try:
                n = int("".join([ch for ch in msg if ch.isdigit()]))
                state["people"] = max(1, min(8, n))
                txt.insert("end", "Assistant: Got it. What's your max budget per day (number only)?\n")
            except Exception:
                txt.insert("end", "Assistant: How many people will ride?\n")
            return

        if state["budget"] is None:
            try:
                n = int("".join([ch for ch in msg if ch.isdigit()]))
                state["budget"] = max(20, min(500, n))
                txt.insert("end", "Assistant: What's the main purpose? (family / work / city / roadtrip)\n")
            except Exception:
                txt.insert("end", "Assistant: Please enter a number for your budget (e.g., 80)\n")
            return

        if state["purpose"] is None:
            found = classify(msg)
            state["purpose"] = found or "general"
            recommend()
            txt.insert("end", "Assistant: Type 'reset' to try again, or adjust entries.\n")
            return

        recommend()

    ttk.Button(win, text="Send", command=on_send).pack(pady=(0,8))
    start()

# ---------- Dashboards (separate UIs) ----------
def clear_dashboard():
    for w in root.pack_slaves():
        w.destroy()

def make_title(text):
    return ttk.Label(root, text=text, font=("Helvetica", 16, "bold"))

def add_button(parent, text, cmd):
    btn = ttk.Button(parent, text=text, width=22, command=cmd)
    return btn

def build_admin_dashboard():
    clear_dashboard()
    make_title("CAR RENTALS — Admin").pack(pady=12)

    grid = ttk.Frame(root); grid.pack(pady=6)

    add_button(grid, "View Cars",         view_cars).grid(row=0, column=0, padx=6, pady=6)
    add_button(grid, "Rent Car",          rent_car_form).grid(row=0, column=1, padx=6, pady=6)
    add_button(grid, "Return Car",        return_car_form).grid(row=1, column=0, padx=6, pady=6)
    add_button(grid, "View GPS (Table)",  view_gps_table).grid(row=1, column=1, padx=6, pady=6)
    add_button(grid, "GPS Map (Admin)",   view_gps_map).grid(row=2, column=0, padx=6, pady=6)
    add_button(grid, "View Customers",    view_customers).grid(row=2, column=1, padx=6, pady=6)
    add_button(grid, "Add Customer",      add_customer_form).grid(row=3, column=0, padx=6, pady=6)
    add_button(grid, "Customer Recs",     customer_recs_form).grid(row=3, column=1, padx=6, pady=6)
    add_button(grid, "Chat Assistant",    open_chat).grid(row=4, column=0, padx=6, pady=6)

    ttk.Label(root, text="Tip: sign in first. Admin sees all; customers see renting + recs.").pack(pady=8)
    ttk.Button(root, text="Sign in / Switch User", command=switch_user).pack(pady=6)

def build_customer_dashboard():
    clear_dashboard()
    cust_display = current_user['cust'][1] if current_user['cust'] else "Customer"
    make_title(f"CAR RENTALS — Customer: {cust_display}").pack(pady=12)

    grid = ttk.Frame(root); grid.pack(pady=6)

    add_button(grid, "View Cars",      view_cars).grid(row=0, column=0, padx=6, pady=6)
    add_button(grid, "Rent Car",       rent_car_form).grid(row=0, column=1, padx=6, pady=6)
    add_button(grid, "Customer Recs",  customer_recs_form).grid(row=1, column=0, padx=6, pady=6)
    add_button(grid, "Chat Assistant", open_chat).grid(row=1, column=1, padx=6, pady=6)

    ttk.Label(root, text="Tip: customers can browse, get recs, and rent.").pack(pady=8)
    ttk.Button(root, text="Sign in / Switch User", command=switch_user).pack(pady=6)

def _ui_set_role(role):
    current_user["role"] = role
    if role == "admin":
        build_admin_dashboard()
    elif role == "customer":
        build_customer_dashboard()
    else:
        # pre-sign-in landing panel (minimal)
        clear_dashboard()
        make_title("CAR RENTALS").pack(pady=12)
        ttk.Label(root, text="Please sign in to continue.").pack(pady=8)
        ttk.Button(root, text="Sign in / Switch User", command=switch_user).pack(pady=6)

# ---------- Main window ----------
root = tk.Tk()
root.title("CAR RENTALS")
root.geometry("520x420")
root.configure(bg="white")

style = ttk.Style()
try:
    style.theme_use("clam")
except Exception:
    pass
style.configure(".", background="white", foreground="black")
style.configure("TLabel", background="white", foreground="black")
style.configure("TButton", background="white", foreground="black")
style.map("TButton",
          foreground=[("active", "black")],
          background=[("active", "#E6E6E6")])

# Connect + setup
try:
    connect_db()
    ensure_schema_and_seed()
except Exception as e:
    messagebox.showerror("DB Error", f"Could not connect: {e}")
    root.destroy()
    raise SystemExit

# Start hidden until sign-in
_ui_set_role(None)
sign_in_flow()
root.mainloop()
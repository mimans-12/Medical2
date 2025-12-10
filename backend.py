import json
import os
import sqlite3
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse

DB_PATH = "nightcare.db"


def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Render + Local दोनों पर DB create होगा"""
    conn = get_db_connection()
    cur = conn.cursor()

    # Users table
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phone TEXT UNIQUE NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Doctors table
    cur.execute("""
        CREATE TABLE IF NOT EXISTS doctors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            speciality TEXT NOT NULL,
            rating REAL,
            distance_km REAL
        )
    """)

    # Ambulance bookings
    cur.execute("""
        CREATE TABLE IF NOT EXISTS ambulance_bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_phone TEXT,
            pickup_location TEXT,
            destination TEXT,
            status TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Blood banks
    cur.execute("""
        CREATE TABLE IF NOT EXISTS blood_banks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            blood_group TEXT NOT NULL,
            units_available INTEGER NOT NULL,
            distance_km REAL
        )
    """)

    # Seed doctors
    cur.execute("SELECT COUNT(*) AS c FROM doctors")
    if cur.fetchone()["c"] == 0:
        doctors = [
            ("Dr. Aditi Rao", "emergency", 4.9, 1.2),
            ("Dr. Karan Mehta", "cardio", 4.8, 2.1),
            ("Dr. Sana Ali", "pediatrics", 4.7, 0.9),
        ]
        cur.executemany(
            "INSERT INTO doctors(name, speciality, rating, distance_km) VALUES (?,?,?,?)",
            doctors
        )

    # Seed blood banks
    cur.execute("SELECT COUNT(*) AS c FROM blood_banks")
    if cur.fetchone()["c"] == 0:
        blood_rows = [
            ("City Blood Center", "A+", 6, 2.1),
            ("City Blood Center", "O+", 4, 2.1),
            ("Metro Blood Bank", "A+", 3, 3.4),
            ("Metro Blood Bank", "O+", 2, 3.4),
            ("Govt. Blood Bank", "A+", 0, 4.1),
        ]
        cur.executemany(
            "INSERT INTO blood_banks(name, blood_group, units_available, distance_km) VALUES (?,?,?,?)",
            blood_rows
        )

    conn.commit()
    conn.close()


class ApiHandler(BaseHTTPRequestHandler):

    def _set_cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

    def send_json(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self._set_cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        raw = self.rfile.read(length).decode()
        try:
            return json.loads(raw)
        except:
            return {}

    def do_OPTIONS(self):
        self.send_response(200)
        self._set_cors()
        self.end_headers()

    def do_POST(self):
        path = urlparse(self.path).path

        if path == "/api/login":
            return self.login()
        elif path == "/api/symptom-checker":
            return self.symptom_checker()
        elif path == "/api/ambulance/book":
            return self.book_ambulance()
        elif path == "/api/blood/check":
            return self.blood_check()
        else:
            return self.send_json({"error": "Not found"}, 404)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/doctors":
            return self.doctors()
        else:
            return self.send_json({"error": "Not found"}, 404)

    # ========== API HANDLERS ==========

    def login(self):
        data = self.read_json()
        phone = data.get("phone", "")
        otp = data.get("otp", "")

        if len(otp) != 6:
            return self.send_json({"error": "OTP must be 6 digits"}, 400)

        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("INSERT OR IGNORE INTO users(phone) VALUES (?)", (phone,))
        conn.commit()

        cur.execute("SELECT * FROM users WHERE phone=?", (phone,))
        user = dict(cur.fetchone())
        conn.close()

        return self.send_json({"status": "ok", "user": user})

    def symptom_checker(self):
        data = self.read_json()
        text = data.get("description", "").lower()

        if not text:
            return self.send_json({"error": "No symptoms provided"}, 400)

        if "chest" in text or "stroke" in text:
            return self.send_json({
                "possible_problem": "Possible cardiac emergency",
                "severity": "critical",
                "urgency": "emergency",
                "recommendation": "Call ambulance immediately"
            })

        return self.send_json({
            "possible_problem": "Mild viral symptoms",
            "severity": "low",
            "urgency": "normal",
            "recommendation": "Monitor at home"
        })

    def doctors(self):
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT * FROM doctors ORDER BY distance_km ASC")
        rows = [dict(r) for r in cur.fetchall()]
        conn.close()

        return self.send_json({"doctors": rows})

    def book_ambulance(self):
        data = self.read_json()
        pickup = data.get("pickup_location", "")

        if not pickup:
            return self.send_json({"error": "Pickup required"}, 400)

        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO ambulance_bookings(user_phone, pickup_location, destination, status)
            VALUES (?, ?, ?, ?)
        """, (data.get("phone"), pickup, data.get("destination"), "BOOKED"))

        booking_id = cur.lastrowid
        conn.commit()
        conn.close()

        return self.send_json({
            "status": "ok",
            "booking_id": booking_id,
            "eta_minutes": 5
        })

    def blood_check(self):
        data = self.read_json()
        group = data.get("blood_group", "")

        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT * FROM blood_banks WHERE blood_group=?", (group,))
        banks = [dict(r) for r in cur.fetchall()]
        conn.close()

        return self.send_json({"banks": banks})


def run():
    init_db()
    port = int(os.environ.get("PORT", 8000))
    print("Running on port:", port)
    server = HTTPServer(("0.0.0.0", port), ApiHandler)
    server.serve_forever()


if __name__ == "__main__":
    run()

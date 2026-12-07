import os, sqlite3, uuid, math, base64, io
from datetime import datetime, timedelta
from flask import Flask, render_template, request, jsonify, send_file, session, redirect
import pandas as pd
import face_recognition
import numpy as np
from PIL import Image
import qrcode

app = Flask(__name__)
app.secret_key = 'attendance-secret-123'
TEACHER_PASSWORD = 'teacher123'  # Viva me badal dena
DB = 'database.db'
EXCEL = 'attendance.xlsx'
os.makedirs('known_faces', exist_ok=True)
os.makedirs('static', exist_ok=True)

# TESTING KE LIYE - GHAR KA LOCATION + BADA RADIUS (College me 18.6298, 73.7997 aur 100 kar dena)
CLASSROOM_LAT = 18.7427632
CLASSROOM_LON = 73.6848096
CLASSROOM_RADIUS = 200

def init_db():
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("CREATE TABLE IF NOT EXISTS students (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, roll TEXT UNIQUE, branch TEXT, year TEXT, email TEXT, face_path TEXT, encoding BLOB)")
    c.execute("CREATE TABLE IF NOT EXISTS attendance (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, roll TEXT, date TEXT, time TEXT, face_score REAL, distance REAL, status TEXT, session_id TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS sessions (session_id TEXT PRIMARY KEY, created_at TEXT, expires_at TEXT)")
    conn.commit(); conn.close()
init_db()

def haversine(lat1, lon1, lat2, lon2):
    R = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2-lat1)
    dl = math.radians(lon2-lon1)
    a = math.sin(dphi/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*R*math.asin(math.sqrt(a))

def base64_to_image(b64):
    if ',' in b64: b64 = b64.split(',')[1]
    img_data = base64.b64decode(b64)
    img = Image.open(io.BytesIO(img_data)).convert('RGB')
    return np.array(img)

def get_current_session():
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT session_id, expires_at FROM sessions ORDER BY rowid DESC LIMIT 1")
    row = c.fetchone(); conn.close()
    if not row: return None
    if datetime.fromisoformat(row[1]) < datetime.now(): return None
    return row[0]

@app.route('/')
def home(): return render_template('index.html')

@app.route('/register', methods=['GET','POST'])
def register():
    if request.method=='POST':
        data = request.json
        name=data['name']; roll=data['roll']; branch=data.get('branch',''); year=data.get('year',''); email=data.get('email','')
        img = base64_to_image(data['photo'])
        encs = face_recognition.face_encodings(img)
        if not encs:
            return jsonify({"success":False, "msg":"Face nahi mila! Light me aake dobara photo lo."})
        enc = encs[0]
        path = f"known_faces/{roll}_{name}.jpg"
        Image.fromarray(img).save(path)
        conn=sqlite3.connect(DB); c=conn.cursor()
        try:
            c.execute("INSERT INTO students (name,roll,branch,year,email,face_path,encoding) VALUES (?,?,?,?,?,?,?)",(name,roll,branch,year,email,path,enc.tobytes()))
            conn.commit(); msg="Registration Successful!"
            ok=True
        except:
            msg="Tu pehle se Register hai! Dobara mat kar, seedha Mark Attendance kar."; ok=False
        conn.close()
        return jsonify({"success":ok, "msg":msg})
    return render_template('register.html')

@app.route('/teacher')
def teacher():
    if not session.get('teacher'): return redirect('/teacher-login')
    return render_template('dashboard.html', lat=CLASSROOM_LAT, lon=CLASSROOM_LON, radius=CLASSROOM_RADIUS)

@app.route('/teacher-login', methods=['GET','POST'])
def teacher_login():
    if request.method=='POST':
        data=request.json
        if data.get('password')==TEACHER_PASSWORD:
            session['teacher']=True
            return jsonify({"success":True})
        return jsonify({"success":False})
    return render_template('teacher_login.html')

@app.route('/teacher-logout')
def teacher_logout():
    session.pop('teacher', None)
    return redirect('/')

@app.route('/check-student/<roll>')
def check_student(roll):
    conn=sqlite3.connect(DB); c=conn.cursor()
    c.execute("SELECT name FROM students WHERE roll=?", (roll,))
    row=c.fetchone(); conn.close()
    if row:
        return jsonify({"exists": True, "name": row[0]})
    return jsonify({"exists": False})

@app.route('/generate-qr')
def generate_qr():
    if not session.get('teacher'): return jsonify({"error":"Teacher login chahiye"})
    sid = str(uuid.uuid4())[:8]
    now=datetime.now(); exp=now+timedelta(minutes=30)
    conn=sqlite3.connect(DB); c=conn.cursor()
    c.execute("INSERT INTO sessions VALUES (?,?,?)",(sid, now.isoformat(), exp.isoformat())); conn.commit(); conn.close()
    qr=qrcode.make(f"{request.host_url}mark-attendance?session={sid}")
    qr.save("static/qr.png")
    return jsonify({"session_id":sid, "qr_url":"/static/qr.png"})

@app.route('/mark-attendance')
def mark_page():
    sid = request.args.get('session','')
    if not sid:
        sid = get_current_session() or ''
    return render_template('scan.html', session_id=sid)

@app.route('/verify', methods=['POST'])
def verify():
    data=request.json
    roll=data.get('roll')
    session_id = data.get('session_id') or get_current_session()
    lat=float(data.get('lat',0)); lon=float(data.get('lon',0))
    if not session_id:
        return jsonify({"success":False, "reason":"Pehle Teacher Dashboard me jaake Generate QR dabao, fir yahan aao."})
    if get_current_session()!=session_id:
        return jsonify({"success":False, "reason":"QR Expired. Teacher Dashboard me jaake NAYA QR banao (30 min valid hai ab)."})
    conn=sqlite3.connect(DB); c=conn.cursor()
    c.execute("SELECT name, encoding FROM students WHERE roll=?", (roll,)); row=c.fetchone()
    if not row:
        conn.close(); return jsonify({"success":False, "reason":"Roll Number registered nahi hai! Pehle Register karo."})
    name=row[0]; known_enc=np.frombuffer(row[1], dtype=np.float64)
    try:
        live_img = base64_to_image(data['photo'])
        live_encs = face_recognition.face_encodings(live_img)
        if not live_encs:
            conn.close(); return jsonify({"success":False, "reason":"Face nahi mila! Light me aake dobara try karo."})
        dist = face_recognition.face_distance([known_enc], live_encs[0])[0]
        face_score = round((1-dist)*100, 1)
    except Exception as e:
        conn.close(); return jsonify({"success":False, "reason":f"Face Error: {e}"})
    if face_score < 75:
        conn.close(); return jsonify({"success":False, "reason":f"Face Not Matched - Score {face_score}% (Need 75%+)"})
    dist_m = haversine(lat, lon, CLASSROOM_LAT, CLASSROOM_LON)
    if dist_m > CLASSROOM_RADIUS:
        conn.close(); return jsonify({"success":False, "reason":f"Tu {int(dist_m)}m door hai classroom se. Andar aake try kar."})
    c.execute("SELECT * FROM attendance WHERE roll=? AND session_id=?", (roll, session_id))
    if c.fetchone():
        conn.close(); return jsonify({"success":False, "reason":"Attendance pehle se marked hai is session me!"})
    now=datetime.now()
    c.execute("INSERT INTO attendance (name,roll,date,time,face_score,distance,status,session_id) VALUES (?,?,?,?,?,?,?,?)",(name,roll,now.strftime("%Y-%m-%d"), now.strftime("%H:%M:%S"), face_score, round(dist_m,2), "Present", session_id))
    conn.commit(); conn.close()
    conn=sqlite3.connect(DB); df=pd.read_sql_query("SELECT * FROM attendance", conn); conn.close()
    df.to_excel(EXCEL, index=False)
    return jsonify({"success":True, "name":name, "roll":roll, "distance":round(dist_m,2), "face_score":face_score})

@app.route('/mark-absent', methods=['POST'])
def mark_absent():
    if not session.get('teacher'): return jsonify({"msg":"Teacher login chahiye"})
    sid = get_current_session()
    if not sid:
        return jsonify({"msg": "Pehle QR Generate karo!"})
    conn = sqlite3.connect(DB); c = conn.cursor()
    c.execute("SELECT name, roll FROM students WHERE roll NOT IN (SELECT roll FROM attendance WHERE session_id=?)", (sid,))
    absent_list = c.fetchall()
    now = datetime.now()
    for name, roll in absent_list:
        c.execute("INSERT INTO attendance (name,roll,date,time,face_score,distance,status,session_id) VALUES (?,?,?,?,?,?,?,?)",
                  (name, roll, now.strftime("%Y-%m-%d"), now.strftime("%H:%M:%S"), 0, 0, "Absent", sid))
    conn.commit(); conn.close()
    conn = sqlite3.connect(DB); df = pd.read_sql_query("SELECT * FROM attendance", conn); conn.close()
    df.to_excel(EXCEL, index=False)
    return jsonify({"msg": f"{len(absent_list)} student Absent mark ho gaye!"})

@app.route('/api/students')
def api_students():
    conn=sqlite3.connect(DB); conn.row_factory=sqlite3.Row
    rows=conn.execute("SELECT name, roll, branch, year, email, face_path FROM students ORDER BY name").fetchall(); conn.close()
    return jsonify([dict(r) for r in rows])

@app.route('/known_faces/<path:filename>')
def serve_face(filename):
    return send_file(os.path.join('known_faces', filename))

@app.route('/delete-student/<roll>', methods=['POST'])
def delete_student(roll):
    if not session.get('teacher'): return jsonify({"msg":"Teacher login chahiye"})
    conn=sqlite3.connect(DB); c=conn.cursor()
    c.execute("DELETE FROM students WHERE roll=?", (roll,))
    c.execute("DELETE FROM attendance WHERE roll=?", (roll,))
    conn.commit(); conn.close()
    return jsonify({"msg": f"Roll {roll} delete ho gaya!"})

@app.route('/api/attendance')
def api_att():
    conn=sqlite3.connect(DB); conn.row_factory=sqlite3.Row
    rows=conn.execute("SELECT * FROM attendance ORDER BY id DESC").fetchall(); conn.close()
    return jsonify([dict(r) for r in rows])

@app.route('/export')
def export():
    conn=sqlite3.connect(DB); df=pd.read_sql_query("SELECT * FROM attendance", conn); conn.close()
    df.to_excel(EXCEL, index=False)
    return send_file(EXCEL, as_attachment=True)

if __name__=='__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)

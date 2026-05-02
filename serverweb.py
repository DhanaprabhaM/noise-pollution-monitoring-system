from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
import sqlite3
from datetime import datetime
from collections import deque

app = Flask(__name__)
CORS(app)

# ---------- DATABASE INITIALIZATION ----------
def init_db():
    conn = sqlite3.connect('noise_data.db')
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS noise_readings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    location TEXT,
                    noise_level REAL,
                    latitude REAL,
                    longitude REAL,
                    status TEXT,
                    timestamp TEXT
                )''')
    conn.commit()
    conn.close()

init_db()

# ---------- MEMORY STORAGE FOR LIVE DATA ----------
noise_data = deque(maxlen=100)
alert_data = deque(maxlen=50)

print("\n" + "="*60)
print("🚀 Server Starting - Memory storage initialized")
print(f"📊 Current records in memory: {len(noise_data)}")
print("="*60 + "\n")

# -----------------------------------------------
# ROOT UI
# -----------------------------------------------
@app.route('/')
def home():
    return render_template('index.html')

# -----------------------------------------------
# GET DATA - Returns from Memory
# -----------------------------------------------
@app.route('/get_data', methods=['GET'])
def get_data():
    """Return data from memory storage"""
    data_list = list(noise_data)
    print(f"\n📊 GET /get_data called")
    print(f"   Returning {len(data_list)} records from memory")
    if len(data_list) > 0:
        print(f"   Latest record: {data_list[-1]}")
    else:
        print(f"   ⚠️ Memory is EMPTY!")
    return jsonify(data_list)

# -----------------------------------------------
# ADD DATA - Receives from server.py
# -----------------------------------------------
@app.route('/api/add_data', methods=['POST'])
def api_add_data():
    """Receive data from server.py forwarding"""
    print("\n" + "="*60)
    print("📥 POST /api/add_data called")
    
    try:
        data = request.get_json()
        print(f"📦 Received data: {data}")
        
        # Validate data
        if not data:
            print("❌ No data in request!")
            return jsonify({"error": "No data provided"}), 400
        
        # Add timestamp if not present
        if 'timestamp' not in data:
            data['timestamp'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            print(f"⏰ Added timestamp: {data['timestamp']}")
        
        # Ensure status is set
        if 'status' not in data:
            noise_level = float(data.get('noise_level', 0))
            data['status'] = "Alert 🚨" if noise_level > 70 else "Normal"
            print(f"🏷️ Added status: {data['status']}")
        
        # Store in memory
        noise_data.append(data)
        print(f"✅ Stored in memory! Total records now: {len(noise_data)}")
        
        # Track alerts
        if float(data.get("noise_level", 0)) > 70:
            alert_data.append(data)
            print(f"🚨 Alert tracked! Total alerts: {len(alert_data)}")
        
        # Also save to database
        try:
            conn = sqlite3.connect('noise_data.db')
            c = conn.cursor()
            c.execute("INSERT INTO noise_readings (location, noise_level, latitude, longitude, status, timestamp) VALUES (?, ?, ?, ?, ?, ?)",
                      (data.get('location', 'Unknown'),
                       data.get('noise_level', 0),
                       data.get('latitude', 0),
                       data.get('longitude', 0),
                       data.get('status', 'Normal'),
                       data.get('timestamp')))
            conn.commit()
            conn.close()
            print(f"💾 Also saved to database")
        except Exception as db_error:
            print(f"⚠️ Database save error: {db_error}")
        
        print("="*60 + "\n")
        return jsonify({
            "message": "Data stored successfully", 
            "total_records": len(noise_data),
            "data_received": data
        })
        
    except Exception as e:
        print(f"❌ ERROR in api_add_data: {e}")
        print(f"   Request data: {request.data}")
        print("="*60 + "\n")
        return jsonify({"error": str(e)}), 500

# -----------------------------------------------
# LEGACY ENDPOINTS
# -----------------------------------------------
@app.route('/add_noise', methods=['POST'])
def add_noise():
    """Legacy endpoint - also stores to memory"""
    data = request.get_json()
    location = data.get('location')
    noise_level = data.get('noise_level')
    latitude = data.get('latitude')
    longitude = data.get('longitude')
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    status = "Normal"
    if noise_level > 70:
        status = "Alert 🚨"

    # Save to database
    conn = sqlite3.connect('noise_data.db')
    c = conn.cursor()
    c.execute("INSERT INTO noise_readings (location, noise_level, latitude, longitude, status, timestamp) VALUES (?, ?, ?, ?, ?, ?)",
              (location, noise_level, latitude, longitude, status, timestamp))
    conn.commit()
    conn.close()
    
    # ALSO save to memory
    data['timestamp'] = timestamp
    data['status'] = status
    noise_data.append(data)
    
    print(f"✅ add_noise: Stored {noise_level} dB. Total: {len(noise_data)}")

    return jsonify({"message": "Noise data added successfully", "status": status})

# -----------------------------------------------
# API ENDPOINTS
# -----------------------------------------------
@app.route('/api/get_all_data')
def api_get_all_data():
    return jsonify(list(noise_data))

@app.route('/api/get_alerts')
def api_get_alerts():
    return jsonify(list(alert_data))

@app.route('/api/get_stats')
def api_get_stats():
    return jsonify({
        "total_records": len(noise_data),
        "alerts": len(alert_data),
        "last_reading": noise_data[-1] if noise_data else None
    })

@app.route('/api/test')
def api_test():
    return jsonify({
        "status": "API Online", 
        "version": "merged backend with debug",
        "records_in_memory": len(noise_data),
        "alerts": len(alert_data),
        "latest_record": noise_data[-1] if noise_data else None
    })

# -----------------------------------------------
# MANUAL TEST ENDPOINT
# -----------------------------------------------
@app.route('/api/test_add', methods=['GET'])
def test_add():
    """Manual test endpoint - add fake data"""
    import random
    
    test_data = {
        "location": "Test Location",
        "noise_level": round(random.uniform(50, 85), 2),
        "latitude": 11.1271,
        "longitude": 78.6569,
        "status": "Test Alert 🚨",
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    
    noise_data.append(test_data)
    print(f"🧪 Test data added! Total: {len(noise_data)}")
    
    return jsonify({
        "message": "Test data added",
        "data": test_data,
        "total_records": len(noise_data)
    })

# -----------------------------------------------
# START SERVER
# -----------------------------------------------
if __name__ == '__main__':
    print("\n" + "="*60)
    print("🌐 Noise Monitoring Flask Server (DEBUG MODE)")
    print("="*60)
    print("✅ Server starting on port 8000")
    print("📊 Endpoints:")
    print("   - GET  /get_data           (Returns memory data)")
    print("   - POST /api/add_data       (Receives from server.py)")
    print("   - GET  /api/test           (Test + show stats)")
    print("   - GET  /api/test_add       (Add fake data for testing)")
    print("="*60 + "\n")
    
    app.run(host='0.0.0.0', port=8000, debug=True)
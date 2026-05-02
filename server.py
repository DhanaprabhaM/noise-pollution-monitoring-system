# (Full file content — only parse_sensor_data and handle_regular_data were modified)
"""
Urban Noise Pollution Monitoring Server
Receives data from ESP32 sensors and manages alerts/reports
Integrated with email notifications, petition generation, and reverse geocoding

Requirements:
pip install pandas requests

Run in VS Code:
python server.py
"""

import socket
import smtplib
import csv
import threading
import json
import os
import re
import requests
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication
from datetime import datetime, timedelta
from pathlib import Path
import time
from collections import defaultdict

# -----------------------------
# EMAIL CONFIGURATION
# -----------------------------
EMAIL_ADDRESS = "senders email"
EMAIL_PASSWORD = "password"   # Gmail app password

POLICE_EMAILS = ["policestationmail"]
COLLECTOR_EMAIL = ["collectormail"]

# Flask server configuration
FLASK_SERVER_URL = "http://127.0.0.1:8000/api/add_data"

# -----------------------------
# SYSTEM CONFIGURATION
# -----------------------------
HOST = '0.0.0.0'  # Listen on all network interfaces
PORT = 8080
DATA_DIR = 'noise_data'
ALERTS_DIR = 'alerts'
REPORTS_DIR = 'reports'
LOG_FILE = "noise_log.csv"

# Threshold settings
THRESHOLD_DB_DAY = 55
THRESHOLD_DB_NIGHT = 45
ESCALATION_HOURS = 48  # 48 hours for E-Petition as per abstract

# Alert limiting - max alerts per location per day
MAX_ALERTS_PER_LOCATION_PER_DAY = 2
LOCATION_RADIUS_METERS = 100  # Consider same location if within 100m

# Create directories
Path(DATA_DIR).mkdir(exist_ok=True)
Path(ALERTS_DIR).mkdir(exist_ok=True)
Path(REPORTS_DIR).mkdir(exist_ok=True)

# Global storage
active_sensors = {}
violation_history = {}
daily_alert_tracker = defaultdict(lambda: {'count': 0, 'date': None, 'locations': []})

# -----------------------------
# REVERSE GEOCODING API
# -----------------------------
def get_location_name(lat, lon):
    """
    Get human-readable location name from coordinates using Nominatim API
    """
    try:
        # Using OpenStreetMap Nominatim API (free, no API key needed)
        url = f"https://nominatim.openstreetmap.org/reverse"
        params = {
            'lat': lat,
            'lon': lon,
            'format': 'json',
            'zoom': 18,
            'addressdetails': 1
        }
        headers = {
            'User-Agent': 'UrbanNoiseMonitoringSystem/1.0'
        }
        
        response = requests.get(url, params=params, headers=headers, timeout=10)
        
        if response.status_code == 200:
            data = response.json()
            
            # Build a readable address
            address = data.get('address', {})
            
            # Try to get the most relevant location info
            location_parts = []
            
            # Add road/street
            if address.get('road'):
                location_parts.append(address['road'])
            
            # Add neighborhood/suburb
            if address.get('neighbourhood'):
                location_parts.append(address['neighbourhood'])
            elif address.get('suburb'):
                location_parts.append(address['suburb'])
            
            # Add city/town
            if address.get('city'):
                location_parts.append(address['city'])
            elif address.get('town'):
                location_parts.append(address['town'])
            elif address.get('village'):
                location_parts.append(address['village'])
            
            # Add state
            if address.get('state'):
                location_parts.append(address['state'])
            
            # Add postcode if available
            if address.get('postcode'):
                location_parts.append(address['postcode'])
            
            if location_parts:
                location_name = ", ".join(location_parts)
                print(f"📍 Location resolved: {location_name}")
                return location_name
            else:
                return data.get('display_name', f"Lat: {lat}, Lon: {lon}")
        else:
            print(f"⚠️ Geocoding API returned status {response.status_code}")
            return f"Lat: {lat}, Lon: {lon}"
            
    except requests.Timeout:
        print("⚠️ Geocoding request timed out")
        return f"Lat: {lat}, Lon: {lon}"
    except Exception as e:
        print(f"⚠️ Geocoding error: {e}")
        return f"Lat: {lat}, Lon: {lon}"

def calculate_distance(lat1, lon1, lat2, lon2):
    """
    Calculate distance between two coordinates in meters using Haversine formula
    """
    from math import radians, cos, sin, asin, sqrt
    
    # Convert to radians
    lat1, lon1, lat2, lon2 = map(radians, [float(lat1), float(lon1), float(lat2), float(lon2)])
    
    # Haversine formula
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlon/2)**2
    c = 2 * asin(sqrt(a))
    
    # Radius of earth in meters
    r = 6371000
    
    return c * r

def is_same_location(lat1, lon1, lat2, lon2, radius=LOCATION_RADIUS_METERS):
    """
    Check if two coordinates are within specified radius (same location)
    """
    distance = calculate_distance(lat1, lon1, lat2, lon2)
    return distance <= radius

def should_send_alert(lat, lon):
    today = datetime.now().date()
    location_key = f"{lat}_{lon}"
    
    # Reset counter if new day
    if daily_alert_tracker[location_key]['date'] != today:
        daily_alert_tracker[location_key] = {
            'count': 0,
            'date': today,
            'locations': []
        }

    # Check previous locations in same 100m radius
    for prev_lat, prev_lon in daily_alert_tracker[location_key]['locations']:
        if is_same_location(lat, lon, prev_lat, prev_lon):
            current_count = daily_alert_tracker[location_key]['count']
            if current_count >= MAX_ALERTS_PER_LOCATION_PER_DAY:
                return False, f"Daily limit reached ({current_count}/{MAX_ALERTS_PER_LOCATION_PER_DAY})", current_count
    
    # Allowed to send
    current_count = daily_alert_tracker[location_key]['count']
    return True, "OK", current_count


def forward_to_flask(parsed_data):
    """Forward parsed data to Flask server for dashboard"""
    try:
        # Convert to dashboard format
        sound_db = parsed_data.get('SoundDb', '0')
        try:
            sound_db_float = float(sound_db)
        except:
            sound_db_float = 0.0
            
        lat = parsed_data.get('Lat', '0')
        lon = parsed_data.get('Lon', '0')
        
        payload = {
            "location": parsed_data.get('sensor_id', 'Sensor Node'),
            "noise_level": sound_db_float,
            "latitude": float(lat) if lat != 'Unknown' else 11.1271,
            "longitude": float(lon) if lon != 'Unknown' else 78.6569,
            "status": "Alert 🚨" if sound_db_float > THRESHOLD_DB_DAY else "Normal",
            "timestamp": parsed_data.get('timestamp', datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
        }
        
        response = requests.post(FLASK_SERVER_URL, json=payload, timeout=2)
        
        if response.status_code == 200:
            result = response.json()
            print(f"   ✅ Forwarded to dashboard (Total: {result.get('total_records', '?')} records)")
        else:
            print(f"   ⚠️ Dashboard forward failed: {response.status_code}")
            
    except requests.exceptions.ConnectionError:
        print(f"   ⚠️ Dashboard server not reachable")
    except Exception as e:
        print(f"   ⚠️ Forward error: {e}")
        
    
    # Check if this location already has alerts today
    for prev_lat, prev_lon in daily_alert_tracker[location_key]['locations']:
        if is_same_location(lat, lon, prev_lat, prev_lon):
            current_count = daily_alert_tracker[location_key]['count']
            if current_count >= MAX_ALERTS_PER_LOCATION_PER_DAY:
                return False, f"Daily limit reached ({current_count}/{MAX_ALERTS_PER_LOCATION_PER_DAY})", current_count
    
    # Can send alert
    return True, "OK", daily_alert_tracker[location_key]['count']

def record_alert_sent(lat, lon):
    """
    Record that an alert was sent for this location
    """
    today = datetime.now().date()
    location_key = f"{lat}_{lon}"
    
    if daily_alert_tracker[location_key]['date'] != today:
        daily_alert_tracker[location_key] = {
            'count': 1,
            'date': today,
            'locations': [(lat, lon)]
        }
    else:
        daily_alert_tracker[location_key]['count'] += 1
        daily_alert_tracker[location_key]['locations'].append((lat, lon))

# -----------------------------
# EMAIL FUNCTIONS
# -----------------------------
def send_email(receiver_list, subject, body, attachment=None):
    """Send email with optional attachment"""
    msg = MIMEMultipart()
    msg["From"] = EMAIL_ADDRESS
    msg["To"] = ", ".join(receiver_list)
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain"))

    if attachment and os.path.exists(attachment):
        with open(attachment, "rb") as f:
            part = MIMEApplication(f.read(), Name=os.path.basename(attachment))
        part['Content-Disposition'] = f'attachment; filename="{os.path.basename(attachment)}"'
        msg.attach(part)

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(EMAIL_ADDRESS, EMAIL_PASSWORD)
            server.send_message(msg)
        print(f"✅ Email sent to {receiver_list}")
        return True
    except Exception as e:
        print(f"❌ Email send failed: {e}")
        return False

# -----------------------------
# PETITION GENERATION (Your format)
# -----------------------------
def generate_petition(location_name, lat, lon, max_db, violation_count, duration_hours):
    """Generate petition in your exact format"""
    filename = os.path.join(REPORTS_DIR, f"petition_{location_name.replace(' ', '_').replace(',', '')}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt")
    
    petition = f"""
To,
The Collector,
District Administration Office

Subject: Petition Regarding Noise Pollution at {location_name}

Respected Sir/Madam,

Our smart monitoring system has continuously recorded noise levels exceeding {THRESHOLD_DB_DAY} dB
at {location_name} (Latitude: {lat}, Longitude: {lon}) for over {duration_hours} hours.

Monitoring Details:
- Maximum Sound Level Recorded: {max_db} dB
- Total Violation Events: {violation_count}
- Duration: {duration_hours} hours (48+ hours threshold exceeded)
- Location Coordinates: {lat}, {lon}
- Location Address: {location_name}

Impact on the public:
- Residents report sleep disturbance and stress.
- Elderly and children are highly affected.
- WHO standards for safe noise levels are violated.
- Prolonged exposure causing cardiovascular complications.

Regulatory Standards Violated:
- Indian Standard (Residential Day): 55 dB
- Indian Standard (Residential Night): 45 dB
- WHO Safe Limit: 65 dB

We kindly request urgent intervention to enforce noise control regulations and take appropriate
administrative action against the violators.

Sincerely,
Urban Noise Monitoring System
Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
"""
    
    with open(filename, "w") as f:
        f.write(petition)
    
    print(f"📄 Petition file created: {filename}")
    return filename

class NoiseMonitoringServer:
    def __init__(self, host, port):
        self.host = host
        self.port = port
        self.server_socket = None
        self.running = False
        
    def start(self):
        """Start the server"""
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        
        try:
            self.server_socket.bind((self.host, self.port))
            self.server_socket.listen(5)
            self.running = True
            
            print("╔════════════════════════════════════════════════════════╗")
            print("║  Urban Noise Pollution Monitoring Server              ║")
            print("║  With Email Alerts & E-Petition System                ║")
            print("║  + Reverse Geocoding & Alert Rate Limiting            ║")
            print("╚════════════════════════════════════════════════════════╝")
            print(f"\n✅ Server started on {self.host}:{self.port}")
            print(f"📁 Data directory: {os.path.abspath(DATA_DIR)}")
            print(f"🚨 Alerts directory: {os.path.abspath(ALERTS_DIR)}")
            print(f"📋 Reports directory: {os.path.abspath(REPORTS_DIR)}")
            print(f"📧 Email notifications enabled")
            print(f"   Police: {', '.join(POLICE_EMAILS)}")
            print(f"   Collector: {COLLECTOR_EMAIL}")
            print(f"📍 Reverse geocoding: Enabled (OpenStreetMap)")
            print(f"⚠️  Alert limiting: {MAX_ALERTS_PER_LOCATION_PER_DAY} alerts per location per day")
            print(f"📏 Location radius: {LOCATION_RADIUS_METERS}m")
            print("\n⏳ Waiting for sensor connections...\n")
            print("=" * 60)
            
            while self.running:
                try:
                    client_socket, address = self.server_socket.accept()
                    print(f"\n📡 New connection from {address[0]}:{address[1]}")
                    
                    # Handle each client in a separate thread
                    client_thread = threading.Thread(
                        target=self.handle_client,
                        args=(client_socket, address)
                    )
                    client_thread.daemon = True
                    client_thread.start()
                    
                except Exception as e:
                    print(f"❌ Error accepting connection: {e}")
                    
        except Exception as e:
            print(f"❌ Server error: {e}")
        finally:
            self.stop()
    
    def handle_client(self, client_socket, address):
        """Handle individual client connection"""
        sensor_id = f"{address[0]}:{address[1]}"
        active_sensors[sensor_id] = {
            'last_seen': datetime.now(),
            'address': address,
            'violation_start': None,
            'max_db': 0,
            'violation_count': 0
        }
        
        try:
            while self.running:
                data = client_socket.recv(1024).decode('utf-8').strip()
                
                if not data:
                    break
                
                # Update last seen time
                active_sensors[sensor_id]['last_seen'] = datetime.now()
                
                # Process the received data
                self.process_data(data, sensor_id)
                
        except Exception as e:
            print(f"❌ Error with client {sensor_id}: {e}")
        finally:
            print(f"\n📴 Client disconnected: {sensor_id}")
            if sensor_id in active_sensors:
                del active_sensors[sensor_id]
            client_socket.close()
    
    def process_data(self, data, sensor_id):
        """Process incoming data from sensor"""
        try:
            # Log all data
            with open(LOG_FILE, "a", newline="") as f:
                writer = csv.writer(f)
                writer.writerow([datetime.now(), sensor_id, data])
            
            # Parse the data
            parsed_data = self.parse_sensor_data(data)
            parsed_data['sensor_id'] = sensor_id
            parsed_data['timestamp'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            
            # Route based on message type
            msg_type = parsed_data.get('type', 'DATA')
            
            if msg_type == 'DATA':
                self.handle_regular_data(parsed_data)
            elif msg_type == 'ALERT':
                self.handle_alert(parsed_data)
            elif msg_type == 'EPETITION':
                self.handle_epetition(parsed_data)
            
        except Exception as e:
            print(f"❌ Error processing data: {e}")
            print(f"   Raw data: {data}")
    
    def parse_sensor_data(self, data):
        """Parse sensor data string into dictionary"""
        result = {}
        
        # Check message type
        if data.startswith('DATA|'):
            result['type'] = 'DATA'
            data = data[5:]
        elif data.startswith('ALERT|'):
            result['type'] = 'ALERT'
            data = data[6:]
        elif data.startswith('EPETITION|'):
            result['type'] = 'EPETITION'
            data = data[10:]
        else:
            result['type'] = 'DATA'
        
        # --- Robust key=value parsing: accept both '|' and spaces as separators ---
        # Use a regex to find key=value pairs anywhere (handles "SoundDb=30.00 Lat=... Lon=..." and "k=v|k2=v2")
        # This preserves non-numeric values as strings.
        try:
            # Replace pipe separators with spaces to unify
            normalized = data.replace('|', ' ')
            # Regex finds key=value where key is word chars and value is any sequence not containing space
            pairs = re.findall(r'([A-Za-z0-9_]+)=([^\s]+)', normalized)
            for key, value in pairs:
                result[key] = value
        except Exception as e:
            # Fallback: previous simple parser (split by '|') if regex fails for some reason
            pairs = data.split('|')
            for pair in pairs:
                if '=' in pair:
                    key, value = pair.split('=', 1)
                    result[key] = value
        
        return result
    
    def handle_regular_data(self, data):
        """Handle regular sensor data"""
        # Robust parsing for SoundDb: accept strings like "30.00" or "30.00dB" etc.
        raw_db = data.get('SoundDb', 0)
        sound_db = 0.0
        try:
            # If it's already numeric-string like "30.00", convert directly
            sound_db = float(raw_db)
        except Exception:
            # Try to extract numeric portion
            m = re.search(r'([-+]?\d+(\.\d+)?)', str(raw_db))
            if m:
                try:
                    sound_db = float(m.group(1))
                except:
                    sound_db = 0.0
            else:
                sound_db = 0.0
        
        lat = data.get('Lat', 'Unknown')
        lon = data.get('Lon', 'Unknown')
        sensor_id = data.get('sensor_id', 'Unknown')
        
        print(f"📊 [{data['timestamp']}] Sensor: {sensor_id}")
        print(f"   🔊 Sound: {sound_db} dB | 📍 Location: {lat}, {lon}")
        
        # Save to CSV
        self.save_to_csv(data)

        forward_to_flask(data)
        
        # Check if threshold exceeded
        if sound_db >= THRESHOLD_DB_DAY:
            if sensor_id in active_sensors:
                if active_sensors[sensor_id]['violation_start'] is None:
                    active_sensors[sensor_id]['violation_start'] = datetime.now()
                
                # Update max dB
                if sound_db > active_sensors[sensor_id]['max_db']:
                    active_sensors[sensor_id]['max_db'] = sound_db
                
                active_sensors[sensor_id]['violation_count'] += 1
        else:
            # Reset if sound is back to normal
            if sensor_id in active_sensors:
                active_sensors[sensor_id]['violation_start'] = None
                active_sensors[sensor_id]['violation_count'] = 0
    
    def handle_alert(self, data):
        """Handle threshold violation alert - Send email to police (with rate limiting)"""
        sound_db = data.get('SoundDb', 'N/A')
        threshold = data.get('Threshold', 'N/A')
        lat = data.get('Lat', 'Unknown')
        lon = data.get('Lon', 'Unknown')
        sensor_id = data.get('sensor_id', 'Unknown')
        
        print("\n" + "=" * 60)
        print("🚨 THRESHOLD VIOLATION ALERT!")
        print("=" * 60)
        print(f"⏰ Time: {data['timestamp']}")
        print(f"📍 Location: {lat}, {lon}")
        print(f"🔊 Sound Level: {sound_db} dB (Threshold: {threshold} dB)")
        print(f"📡 Sensor ID: {sensor_id}")
        
        # Get human-readable location name
        print(f"🔍 Getting location name...")
        location_name = get_location_name(lat, lon)
        
        # Check if we should send alert (rate limiting)
        should_send, reason, current_count = should_send_alert(lat, lon)
        
        if should_send:
            print(f"✅ Alert #{current_count + 1}/{MAX_ALERTS_PER_LOCATION_PER_DAY} for this location today")
            print("=" * 60 + "\n")
            
            # Save alert
            self.save_alert(data, location_name)
            
            # Send email to police
            email_body = f"""🚨 Noise Pollution Alert

High noise level detected exceeding regulatory limits.

Details:
- Sound Level: {sound_db} dB
- Threshold: {threshold} dB
- Location: {location_name}
- Coordinates: Latitude {lat}, Longitude {lon}
- Sensor ID: {sensor_id}
- Time: {data['timestamp']}

Alert Count for this location today: {current_count + 1}/{MAX_ALERTS_PER_LOCATION_PER_DAY}

Immediate patrol and inspection recommended.

- Urban Noise Monitoring System
"""
            
            send_email(
                POLICE_EMAILS,
                f"🚨 Noise Alert #{current_count + 1} - {sound_db} dB at {location_name}",
                email_body
            )
            
            # Record that alert was sent
            record_alert_sent(lat, lon)
            
        else:
            print(f"⚠️  Alert NOT sent: {reason}")
            print(f"   (This prevents spam - location has {current_count} alerts today)")
            print("=" * 60 + "\n")
            
            # Still save the violation to file for records
            self.save_alert(data, location_name, sent=False)
    
    def handle_epetition(self, data):
        """Handle E-Petition generation (48 hour violation) - Send to Collector"""
        max_db = data.get('MaxDb', 'N/A')
        violation_count = data.get('ViolationCount', 'N/A')
        lat = data.get('Lat', 'Unknown')
        lon = data.get('Lon', 'Unknown')
        sensor_id = data.get('sensor_id', 'Unknown')
        duration = data.get('Duration', '48hours')
        
        print("\n" + "!" * 60)
        print("📋 E-PETITION GENERATED - 48 HOUR VIOLATION!")
        print("!" * 60)
        print(f"⏰ Time: {data['timestamp']}")
        print(f"📍 Location: {lat}, {lon}")
        print(f"🔊 Maximum dB: {max_db} dB")
        print(f"📊 Total Violations: {violation_count}")
        print(f"⏱️  Duration: {duration}")
        print(f"📡 Sensor ID: {sensor_id}")
        
        # Get human-readable location name
        print(f"🔍 Getting location name...")
        location_name = get_location_name(lat, lon)
        print("!" * 60 + "\n")
        
        # Generate petition file
        petition_file = generate_petition(
            location_name, 
            lat, 
            lon, 
            max_db, 
            violation_count,
            48  # 48 hours
        )
        
        # Send email to District Collector with petition attachment
        email_body = f"""📋 E-Petition: Persistent Noise Pollution Violation

Dear District Collector,

This is an automated petition generated after 48 hours of continuous noise pollution violations
at the following location.

Violation Summary:
- Location: {location_name}
- Coordinates: Latitude {lat}, Longitude {lon}
- Maximum Sound Level: {max_db} dB
- Total Violation Events: {violation_count}
- Duration: 48+ hours
- Sensor ID: {sensor_id}

The attached petition contains full details and requests immediate administrative intervention.

This situation requires urgent attention as per environmental regulations and public health concerns.

Regards,
Urban Noise Monitoring System
Generated: {data['timestamp']}
"""
        
        send_email(
            [COLLECTOR_EMAIL],
            f"E-Petition: 48-Hour Noise Violation at {location_name}",
            email_body,
            attachment=petition_file
        )
    
    def save_to_csv(self, data):
        """Save data to CSV file"""
        today = datetime.now().strftime('%Y-%m-%d')
        filename = os.path.join(DATA_DIR, f'noise_data_{today}.csv')
        
        # Check if file exists to write header
        file_exists = os.path.isfile(filename)
        
        with open(filename, 'a', newline='') as f:
            writer = csv.writer(f)
            
            if not file_exists:
                # Write header
                writer.writerow(['Timestamp', 'Sensor_ID', 'Sound_dB', 
                               'Latitude', 'Longitude', 'Satellites'])
            
            # Write data
            writer.writerow([
                data.get('timestamp', ''),
                data.get('sensor_id', ''),
                data.get('SoundDb', ''),
                data.get('Lat', ''),
                data.get('Lon', ''),
                data.get('Satellites', '')
            ])
    
    def save_alert(self, data, location_name, sent=True):
        """Save alert to file"""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = os.path.join(ALERTS_DIR, f'alert_{timestamp}.txt')
        
        with open(filename, 'w') as f:
            f.write("=" * 60 + "\n")
            f.write("NOISE POLLUTION THRESHOLD VIOLATION ALERT\n")
            f.write("=" * 60 + "\n\n")
            f.write(f"Alert Time: {data.get('timestamp', 'N/A')}\n")
            f.write(f"Sensor ID: {data.get('sensor_id', 'N/A')}\n")
            f.write(f"Location Name: {location_name}\n")
            f.write(f"Coordinates: {data.get('Lat', 'N/A')}, {data.get('Lon', 'N/A')}\n")
            f.write(f"Sound Level: {data.get('SoundDb', 'N/A')} dB\n")
            f.write(f"Threshold: {data.get('Threshold', 'N/A')} dB\n")
            f.write(f"Violation Type: {data.get('Type', 'Threshold Violation')}\n\n")
            
            if sent:
                f.write("Email Notification Sent To:\n")
                f.write(f"  - Police: {', '.join(POLICE_EMAILS)}\n\n")
            else:
                f.write("⚠️ Email NOT sent (Daily limit reached for this location)\n\n")
            
            f.write("Recommended Actions:\n")
            f.write("1. Dispatch patrol to location\n")
            f.write("2. Identify noise source\n")
            f.write("3. Issue warning/citation if necessary\n")
            f.write("4. Monitor for continued violations\n")
        
        print(f"💾 Alert saved: {filename}")
    
    def stop(self):
        """Stop the server"""
        self.running = False
        if self.server_socket:
            self.server_socket.close()
        print("\n❌ Server stopped")

def display_statistics():
    """Display server statistics periodically"""
    while True:
        time.sleep(30)  # Every 30 seconds
        
        if active_sensors:
            print("\n" + "─" * 60)
            print(f"📊 Active Sensors: {len(active_sensors)}")
            for sensor_id, info in active_sensors.items():
                print(f"   └─ {sensor_id}")
                print(f"      Last seen: {info['last_seen'].strftime('%H:%M:%S')}")
                if info['violation_start']:
                    duration = (datetime.now() - info['violation_start']).total_seconds() / 3600
                    print(f"      ⚠️  Violation duration: {duration:.1f} hours")
                    print(f"      Max dB: {info['max_db']:.1f} dB")
                    print(f"      Violation count: {info['violation_count']}")
            
            # Show daily alert counts
            today = datetime.now().date()
            print(f"\n📧 Alert Summary for {today}:")
            for location_key, tracker in daily_alert_tracker.items():
                if tracker['date'] == today and tracker['count'] > 0:
                    print(f"   └─ Location {location_key}: {tracker['count']} alerts sent")
            
            print("─" * 60 + "\n")

def main():
    """Main server entry point"""
    # Create log file with header if it doesn't exist
    if not os.path.exists(LOG_FILE):
        with open(LOG_FILE, 'w', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['Timestamp', 'Sensor_ID', 'Raw_Data'])
    
    server = NoiseMonitoringServer(HOST, PORT)
    
    # Start statistics display in separate thread
    stats_thread = threading.Thread(target=display_statistics)
    stats_thread.daemon = True
    stats_thread.start()
    
    try:
        server.start()
    except KeyboardInterrupt:
        print("\n\n⏹️  Shutting down server...")
        server.stop()

if __name__ == "__main__":
    main()

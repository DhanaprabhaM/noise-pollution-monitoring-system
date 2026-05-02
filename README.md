STEPS TO RUN:
Project Overview
Your system consists of:
1.	ESP32 (Arduino) - Collects noise data from MAX9814 microphone and GPS
2.	Python Server - Receives data and sends email alerts
3.	Flask Web Server - Provides a dashboard interface
4.	HTML Dashboard - Visualizes the data
?? Part 1: Setting Up Python Server in VS Code
Step 1: Install Python Dependencies
Open VS Code terminal and run:
bash
pip install flask flask-cors pandas requests
Step 2: Choose Which Server to Run
You have TWO server files:
Option A: server.py (Port 8080)
•	Full-featured with email alerts, petitions, reverse geocoding
•	Uses socket connections (matches your Arduino code)
•	Recommended for complete functionality
Option B: serverweb.py (Port 8000)
•	Simpler REST API with Flask
•	Includes web dashboard
•	Good for testing
Step 3: Update Configuration
For server.py, edit these lines (around line 15):
python
# Update with your network info
HOST = '0.0.0.0'  # Keep this
PORT = 8080       # Keep this

# Update email if you want alerts
EMAIL_ADDRESS = "your-email@gmail.com"
EMAIL_PASSWORD = "your-app-password"  # Get from Gmail settings
For serverweb.py, no changes needed initially.
Step 4: Run the Server
Option A - Run server.py:
bash
python server.py
Option B - Run serverweb.py:
bash
python serverweb.py
You should see startup messages indicating the server is running.
?? Part 2: Setting Up Arduino IDE
Step 1: Install Required Libraries
In Arduino IDE, go to Tools ? Manage Libraries and install:
•	TinyGPSPlus (by Mikal Hart)
Step 2: Configure Your ESP32 Code
Open Project_noise.ino and update these critical lines (around line 12):
cpp
const char* ssid = "YOUR_WIFI_NAME";           // ? Change this
const char* password = "YOUR_WIFI_PASSWORD";    // ? Change this
const char* host = "YOUR_COMPUTER_IP";          // ? Change this
const uint16_t port = 8080;                     // Keep this
Step 3: Find Your Computer's IP Address
On Windows:
bash
ipconfig
Look for "IPv4 Address" (e.g., 192.168.1.100)
On Mac/Linux:
bash
ifconfig

Look for "inet" address

**Important:** Use your **local network IP** (not 127.0.0.1), something like `192.168.x.x` or `10.x.x.x`

### Step 4: Connect Hardware

**ESP32 Connections:**

MAX9814 Microphone:
- VCC ? 3.3V
- GND ? GND
- OUT ? GPIO 35

NEO-6M GPS:
- VCC ? 5V (or 3.3V)
- GND ? GND
- TX ? GPIO 16 (RX on ESP32)
- RX ? GPIO 17 (TX on ESP32)
Step 5: Upload to ESP32
1.	Select Tools ? Board ? ESP32 Dev Module
2.	Select correct Port
3.	Click Upload button
4.	Open Serial Monitor (Tools ? Serial Monitor, 115200 baud)
?? Part 3: Running the Dashboard
Option 1: Using serverweb.py Dashboard
1.	Run serverweb.py
2.	Create a templates folder in your project directory
3.	Move dashboard.html to templates/index.html
4.	Open browser: http://localhost:8000
Option 2: Using dashboard.html directly
1.	Update the fetch URLs in dashboard.html (lines ~285, ~315, ~340):
javascript
// Change from:
const response = await fetch("http://127.0.0.1:8000/get_data");

// To (if using server.py):
const response = await fetch("http://127.0.0.1:8080/api/get_all_data");
2.	Open dashboard.html directly in a browser
?? Quick Start Guide
Recommended Setup:
1.	Start Python Server:
bash
   python server.py
2.	Upload Arduino Code: 
o	Update WiFi credentials and server IP
o	Upload to ESP32
o	Check Serial Monitor for connection status
3.	View Dashboard: 
o	Open dashboard.html in browser
o	OR navigate to http://localhost:8000 if using serverweb.py

?? Troubleshooting
ESP32 Issues:
"WiFi failed to connect"
•	Double-check SSID and password
•	Ensure 2.4GHz WiFi (ESP32 doesn't support 5GHz)
"Server connection failed"
•	Verify server IP address is correct
•	Check firewall isn't blocking port 8080
•	Ensure both devices are on same network
"GPS not getting fix"
•	GPS needs clear sky view
•	Can take 30+ seconds for first fix
•	Check TX/RX connections aren't swapped
Python Server Issues:
"Address already in use"
bash
# Find and kill process on port
# Windows:
netstat -ano | findstr :8080
taskkill /PID <process_id> /F

# Mac/Linux:
lsof -ti:8080 | xargs kill -9
"Module not found"
bash
pip install flask flask-cors pandas requests
Dashboard Issues:
"Unable to fetch data"
•	Check server is running
•	Verify fetch URLs match your server port
•	Open browser console (F12) to see errors
?? Testing Without Hardware
You can test the system without ESP32:
python
# test_send_data.py
import socket
import time

HOST = '127.0.0.1'
PORT = 8080

client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
client.connect((HOST, PORT))

# Send test data
test_data = "DATA|SoundDb=75.50|Lat=11.1271|Lon=78.6569|Satellites=5|Time=1000\n"
client.send(test_data.encode())

time.sleep(1)

# Send test alert
alert_data = "ALERT|Event=ThresholdExceeded|SoundDb=80.00|Limit=55.00|Lat=11.1271|Lon=78.6569|Timestamp=1000\n"
client.send(alert_data.encode())

client.close()
Run: python test_send_data.py

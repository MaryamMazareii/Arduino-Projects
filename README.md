# People Counter

Real-time bidirectional people counting system using an ESP32-CAM and a CPU-based server running YOLOv8n detection with SORT tracking.

## Architecture

```
ESP32-CAM (snapshot server)  --->  Python Server (detection + tracking + counting)
       |                                    |
   PIR sensor                        occupancy_log.csv
   (wake trigger)                    (timestamped events)
```

**Pipeline:**
1. ESP32-CAM captures JPEG snapshots on demand via HTTP
2. Server fetches frames at a configurable interval (default 2 FPS)
3. YOLOv8n detects people in each frame (320x240 input)
4. SORT tracker associates detections across frames
5. Line-crossing logic counts entries/exits
6. Events are logged to CSV with timestamps

## Why YOLOv8n?

| Criteria | YOLOv8n | OpenCV HOG+SVM | MobileNet-SSD |
|----------|---------|----------------|---------------|
| CPU inference (320x240) | ~50-80ms | ~30ms | ~60ms |
| Person detection accuracy | High | Low (misses many) | Medium |
| Handles occlusion | Good | Poor | Moderate |
| Model size | 6MB | Built-in | 23MB |
| Setup complexity | `pip install` | Manual | Manual ONNX |

**YOLOv8n wins** because:
- At 320x240 input, inference takes **50-80ms on CPU** — fast enough for 2 FPS snapshot mode
- Far more accurate than HOG (which misses people at angles or partial views)
- The `ultralytics` package handles all optimization internally (auto ONNX export, threading)
- Nano variant is specifically designed for edge/CPU deployment
- Single-class filtering (`person` only) makes it even faster

## Requirements

- Python 3.8+
- A machine with any modern CPU (no GPU needed)
- ESP32-CAM on the same network

## Setup

### 1. Flash the ESP32-CAM

Open `esp32_cam/esp32_cam_snapshot.ino` in Arduino IDE:
1. Set your WiFi credentials (`ssid` and `password`)
2. Select board: "AI Thinker ESP32-CAM"
3. Upload
4. Open Serial Monitor at 115200 baud to see the assigned IP address

### 2. Install Python dependencies

```bash
pip install -r requirements.txt
```

On first run, YOLOv8n weights (`yolov8n.pt`, ~6MB) will be downloaded automatically.

### 3. Configure

Edit `config.py`:

```python
ESP32_IP = "192.168.1.100"  # Set to your ESP32-CAM's IP
```

Key settings to adjust:

| Setting | Default | Description |
|---------|---------|-------------|
| `ESP32_IP` | `192.168.1.100` | ESP32-CAM IP on your network |
| `CAPTURE_INTERVAL` | `0.5` | Seconds between frames (lower = more CPU) |
| `CONFIDENCE_THRESHOLD` | `0.4` | Detection confidence (lower = more detections, more false positives) |
| `LINE_POSITION` | `0.5` | Counting line position (0.0=top, 1.0=bottom) |
| `LINE_DIRECTION_NORMAL` | `True` | True: top-to-bottom=entry. False: inverted |
| `SIMULATE_PIR` | `False` | Set True for testing without PIR sensor |
| `SHOW_DISPLAY` | `False` | Set True to show live visualization (debugging) |

### 4. Run

```bash
python main.py
```

The system will:
- Print entry/exit events to console
- Log all events to `occupancy_log.csv`
- Run until you press `Ctrl+C`

For debugging with a visual display:
```bash
# Temporarily enable display in config.py or:
python -c "
import config
config.SHOW_DISPLAY = True
from main import main
main()
"
```

## Querying Historical Data

Use `query_log.py` to look up past occupancy:

```bash
# Occupancy at a specific time
python query_log.py at "2024-03-15 14:30:00"

# Peak occupancy in a time range
python query_log.py peak "2024-03-15 08:00:00" "2024-03-15 18:00:00"

# Today's summary
python query_log.py summary

# Summary for a specific date
python query_log.py summary "2024-03-15"

# All events in a time range
python query_log.py events "2024-03-15 08:00:00" "2024-03-15 12:00:00"
```

## Log Format

`occupancy_log.csv`:
```
timestamp,current_occupancy,event_type,direction
2024-03-15T10:23:45,3,entry,in
2024-03-15T10:24:12,2,exit,out
```

## Mounting the Camera

Position the ESP32-CAM looking **downward** at the entrance/doorway so people walk **through** the frame vertically (top to bottom or bottom to top). The counting line is horizontal at 50% frame height by default.

```
     Camera (ceiling/top of door frame)
         |
         v
  +--------------+
  |   OUTSIDE    |  <- people appear here first (entry)
  |              |
  |---LINE-------|  <- crossing this = counted
  |              |
  |   INSIDE     |  <- people exit this way
  +--------------+
```

If your camera orientation is inverted, set `LINE_DIRECTION_NORMAL = False`.

## Troubleshooting

| Problem | Solution |
|---------|----------|
| "Connection failed" | Check ESP32-CAM IP, ensure same network |
| Low detection accuracy | Increase `CONFIDENCE_THRESHOLD` or improve lighting |
| Double counting | Increase `MAX_DISAPPEARED` (tracks persist longer) |
| Missed crossings | Decrease `CAPTURE_INTERVAL` (more frames per second) |
| High CPU usage | Increase `CAPTURE_INTERVAL` or reduce `TARGET_WIDTH`/`TARGET_HEIGHT` |
| System stays IDLE | Set `SIMULATE_PIR = True` to bypass PIR sensor |

## File Structure

```
people counter/
├── main.py              # Main application loop
├── config.py            # All configuration in one place
├── tracker.py           # SORT-style object tracker
├── occupancy_log.py     # CSV logger with query support
├── query_log.py         # CLI tool to query historical data
├── requirements.txt     # Python dependencies
├── esp32_cam/
│   └── esp32_cam_snapshot.ino  # ESP32-CAM firmware
└── occupancy_log.csv    # Generated at runtime
```

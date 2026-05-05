"""Configuration for People Counter System."""

# ===== ESP32-CAM Connection =====
ESP32_IP = "192.168.1.100"  # Change to your ESP32-CAM IP
CAPTURE_URL = f"http://{ESP32_IP}/capture"
STATUS_URL = f"http://{ESP32_IP}/status"
PIR_URL = f"http://{ESP32_IP}/pir"

# ===== Capture Settings =====
CAPTURE_INTERVAL = 0.5  # Seconds between capture requests (2 FPS)
REQUEST_TIMEOUT = 3     # HTTP request timeout in seconds

# ===== Detection Settings =====
YOLO_MODEL = "yolov8n.pt"       # YOLOv8 nano - best speed/accuracy for CPU
CONFIDENCE_THRESHOLD = 0.4      # Min confidence for person detection
PERSON_CLASS_ID = 0             # COCO class ID for 'person'

# ===== Image Processing =====
TARGET_WIDTH = 320              # Resize width for processing (0 = no resize)
TARGET_HEIGHT = 240             # Resize height for processing (0 = no resize)

# ===== Counting Line =====
# Line position as fraction of frame height (0.0 = top, 1.0 = bottom)
LINE_POSITION = 0.5
# Direction: objects moving from top to bottom = "in", bottom to top = "out"
# Set to False to invert direction interpretation
LINE_DIRECTION_NORMAL = True

# ===== Tracker Settings =====
MAX_DISAPPEARED = 15    # Frames before dropping a tracked object
MAX_DISTANCE = 80       # Max pixel distance for association
IOU_THRESHOLD = 0.3     # Min IoU for matching detections to tracks

# ===== PIR Sensor / Activation =====
USE_PIR_SENSOR = True           # Use PIR sensor for activation
COOLDOWN_SECONDS = 60           # Seconds to stay active after last motion
SIMULATE_PIR = False            # Simulate PIR as always active (for testing)

# ===== Logging =====
LOG_FILE = "occupancy_log.csv"

# ===== Visualization =====
SHOW_DISPLAY = False            # Show OpenCV window (set True only for debugging)
DISPLAY_WIDTH = 640             # Display window width
DISPLAY_HEIGHT = 480            # Display window height

"""
People Counter - Main Application
Real-time bidirectional people counting using ESP32-CAM snapshots,
YOLOv8n detection, and SORT tracking with line-crossing logic.
"""

import cv2
import numpy as np
import requests
import time
import signal
import sys
from datetime import datetime
from ultralytics import YOLO

from config import (
    CAPTURE_URL, STATUS_URL, PIR_URL,
    CAPTURE_INTERVAL, REQUEST_TIMEOUT,
    YOLO_MODEL, CONFIDENCE_THRESHOLD, PERSON_CLASS_ID,
    TARGET_WIDTH, TARGET_HEIGHT,
    LINE_POSITION, LINE_DIRECTION_NORMAL,
    MAX_DISAPPEARED, MAX_DISTANCE, IOU_THRESHOLD,
    USE_PIR_SENSOR, COOLDOWN_SECONDS, SIMULATE_PIR,
    LOG_FILE,
    SHOW_DISPLAY, DISPLAY_WIDTH, DISPLAY_HEIGHT,
)
from tracker import SORTTracker
from occupancy_log import OccupancyLogger


class PeopleCounter:
    """Main people counting system."""

    def __init__(self):
        # Detection model
        print("[INIT] Loading YOLOv8n model...")
        self.model = YOLO(YOLO_MODEL)
        print("[INIT] Model loaded.")

        # Tracker
        self.tracker = SORTTracker(
            max_disappeared=MAX_DISAPPEARED,
            max_distance=MAX_DISTANCE,
            iou_threshold=IOU_THRESHOLD,
        )

        # Counting state
        self.occupancy = 0
        self.total_in = 0
        self.total_out = 0
        self.line_y = None  # Set on first frame based on image size

        # Logger
        self.logger = OccupancyLogger(LOG_FILE)

        # Activation state (PIR)
        self.system_active = True if SIMULATE_PIR else False
        self.last_motion_time = time.time() if SIMULATE_PIR else 0

        # HTTP session (connection pooling)
        self.session = requests.Session()
        self.session.headers.update({"Connection": "keep-alive"})

        # Stats
        self.frame_count = 0
        self.last_capture_time = 0

        # Shutdown flag
        self._running = True

    def fetch_image(self):
        """Fetch snapshot from ESP32-CAM."""
        try:
            response = self.session.get(CAPTURE_URL, timeout=REQUEST_TIMEOUT)
            if response.status_code == 200:
                img_array = np.frombuffer(response.content, dtype=np.uint8)
                frame = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
                return frame
            else:
                print(f"[ERROR] HTTP {response.status_code} from ESP32-CAM")
                return None
        except requests.exceptions.RequestException as e:
            print(f"[ERROR] Connection failed: {e}")
            return None

    def check_pir_status(self):
        """Check PIR sensor state from ESP32-CAM."""
        if SIMULATE_PIR:
            self.system_active = True
            return True

        if not USE_PIR_SENSOR:
            self.system_active = True
            return True

        try:
            response = self.session.get(PIR_URL, timeout=1)
            if response.status_code == 200:
                data = response.json()
                if data.get("motion", False):
                    self.last_motion_time = time.time()
                    self.system_active = True
                    return True
        except requests.exceptions.RequestException:
            pass

        # Check cooldown
        elapsed = time.time() - self.last_motion_time
        if elapsed < COOLDOWN_SECONDS:
            self.system_active = True
            return True

        self.system_active = False
        return False

    def preprocess_image(self, frame):
        """Preprocess image: resize to target dimensions."""
        if TARGET_WIDTH > 0 and TARGET_HEIGHT > 0:
            frame = cv2.resize(frame, (TARGET_WIDTH, TARGET_HEIGHT))

        # Set line position based on frame height
        if self.line_y is None:
            self.line_y = int(frame.shape[0] * LINE_POSITION)

        return frame

    def detect_persons(self, frame):
        """Run YOLOv8n detection, return person bboxes."""
        results = self.model(
            frame,
            conf=CONFIDENCE_THRESHOLD,
            classes=[PERSON_CLASS_ID],
            verbose=False,
        )

        detections = []
        for result in results:
            for box in result.boxes:
                x1, y1, x2, y2 = box.xyxy[0].cpu().numpy()
                detections.append([int(x1), int(y1), int(x2), int(y2)])

        return detections

    def process_crossings(self, active_tracks):
        """Check for line crossings and update occupancy."""
        for track_id, bbox, centroid, direction in active_tracks:
            track = self.tracker.get_track(track_id)
            if track is None or track.counted:
                continue

            # Need at least a few frames of history
            if len(track.centroids_history) < 3:
                continue

            cy = centroid[1]
            prev_cy = track.centroids_history[-3][1]

            # Check if crossed the line
            crossed_down = prev_cy < self.line_y and cy >= self.line_y
            crossed_up = prev_cy > self.line_y and cy <= self.line_y

            if crossed_down:
                if LINE_DIRECTION_NORMAL:
                    self.occupancy += 1
                    self.total_in += 1
                    self.tracker.mark_counted(track_id)
                    self.logger.log_event(self.occupancy, "entry", "in")
                    print(f"[EVENT] Entry detected (ID:{track_id}) | "
                          f"Occupancy: {self.occupancy}")
                else:
                    self.occupancy = max(0, self.occupancy - 1)
                    self.total_out += 1
                    self.tracker.mark_counted(track_id)
                    self.logger.log_event(self.occupancy, "exit", "out")
                    print(f"[EVENT] Exit detected (ID:{track_id}) | "
                          f"Occupancy: {self.occupancy}")

            elif crossed_up:
                if LINE_DIRECTION_NORMAL:
                    self.occupancy = max(0, self.occupancy - 1)
                    self.total_out += 1
                    self.tracker.mark_counted(track_id)
                    self.logger.log_event(self.occupancy, "exit", "out")
                    print(f"[EVENT] Exit detected (ID:{track_id}) | "
                          f"Occupancy: {self.occupancy}")
                else:
                    self.occupancy += 1
                    self.total_in += 1
                    self.tracker.mark_counted(track_id)
                    self.logger.log_event(self.occupancy, "entry", "in")
                    print(f"[EVENT] Entry detected (ID:{track_id}) | "
                          f"Occupancy: {self.occupancy}")

    def draw_visualization(self, frame, active_tracks):
        """Draw tracking visualization on frame."""
        display = cv2.resize(frame, (DISPLAY_WIDTH, DISPLAY_HEIGHT))
        scale_x = DISPLAY_WIDTH / frame.shape[1]
        scale_y = DISPLAY_HEIGHT / frame.shape[0]
        line_y_display = int(self.line_y * scale_y)

        # Draw counting line
        cv2.line(display, (0, line_y_display),
                 (DISPLAY_WIDTH, line_y_display), (0, 255, 255), 2)

        # Direction labels
        cv2.putText(display, "IN (outside)", (10, line_y_display - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
        cv2.putText(display, "OUT (inside)", (10, line_y_display + 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1)

        # Draw tracked objects
        for track_id, bbox, centroid, direction in active_tracks:
            x1 = int(bbox[0] * scale_x)
            y1 = int(bbox[1] * scale_y)
            x2 = int(bbox[2] * scale_x)
            y2 = int(bbox[3] * scale_y)
            cx = int(centroid[0] * scale_x)
            cy = int(centroid[1] * scale_y)

            track = self.tracker.get_track(track_id)
            color = (255, 100, 0) if (track and track.counted) else (0, 255, 0)

            cv2.rectangle(display, (x1, y1), (x2, y2), color, 2)
            cv2.circle(display, (cx, cy), 4, color, -1)
            cv2.putText(display, f"ID:{track_id}",
                        (x1, y1 - 5), cv2.FONT_HERSHEY_SIMPLEX,
                        0.4, color, 1)

            if track and len(track.centroids_history) > 1:
                prev = track.centroids_history[-2]
                px = int(prev[0] * scale_x)
                py = int(prev[1] * scale_y)
                cv2.arrowedLine(display, (px, py), (cx, cy),
                                (255, 255, 0), 1, tipLength=0.3)

        # Stats overlay
        stats_bg = display.copy()
        cv2.rectangle(stats_bg, (0, 0), (250, 100), (0, 0, 0), -1)
        display = cv2.addWeighted(display, 0.7, stats_bg, 0.3, 0)

        cv2.putText(display, f"Occupancy: {self.occupancy}",
                    (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        cv2.putText(display, f"In: {self.total_in} | Out: {self.total_out}",
                    (10, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1)

        status_text = "ACTIVE" if self.system_active else "IDLE"
        status_color = (0, 255, 0) if self.system_active else (0, 0, 255)
        cv2.putText(display, f"System: {status_text}",
                    (10, 75), cv2.FONT_HERSHEY_SIMPLEX, 0.5, status_color, 1)

        timestamp = datetime.now().strftime("%H:%M:%S")
        cv2.putText(display, timestamp, (10, 95),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (150, 150, 150), 1)

        return display

    def shutdown(self):
        """Clean shutdown."""
        self._running = False
        print("\n[SHUTDOWN] Cleaning up...")
        self.logger.close()
        self.session.close()
        if SHOW_DISPLAY:
            cv2.destroyAllWindows()
        print(f"[FINAL] Occupancy: {self.occupancy} | "
              f"Total In: {self.total_in} | Total Out: {self.total_out}")

    def run(self):
        """Main processing loop."""
        print("=" * 50)
        print("  PEOPLE COUNTER SYSTEM")
        print("=" * 50)
        print(f"  ESP32-CAM: {CAPTURE_URL}")
        print(f"  Capture interval: {CAPTURE_INTERVAL}s")
        print(f"  PIR sensor: {'Simulated' if SIMULATE_PIR else 'Enabled' if USE_PIR_SENSOR else 'Disabled'}")
        print(f"  Display: {'On' if SHOW_DISPLAY else 'Off (headless)'}")
        print(f"  Log file: {LOG_FILE}")
        print("=" * 50)
        print("[RUNNING] Press Ctrl+C to quit\n")

        while self._running:
            current_time = time.time()

            # Check PIR activation
            if self.frame_count % 10 == 0:
                self.check_pir_status()

            if not self.system_active:
                if SHOW_DISPLAY:
                    idle_frame = np.zeros(
                        (DISPLAY_HEIGHT, DISPLAY_WIDTH, 3), dtype=np.uint8
                    )
                    cv2.putText(idle_frame, "SYSTEM IDLE",
                                (DISPLAY_WIDTH // 2 - 100, DISPLAY_HEIGHT // 2),
                                cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 255), 2)
                    cv2.putText(idle_frame, "Waiting for motion...",
                                (DISPLAY_WIDTH // 2 - 120, DISPLAY_HEIGHT // 2 + 40),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (150, 150, 150), 1)
                    cv2.imshow("People Counter", idle_frame)
                    key = cv2.waitKey(500) & 0xFF
                    if key == ord("q"):
                        break
                else:
                    time.sleep(0.5)
                continue

            # Rate limiting - skip if not enough time has elapsed
            elapsed = current_time - self.last_capture_time
            if elapsed < CAPTURE_INTERVAL:
                if SHOW_DISPLAY:
                    key = cv2.waitKey(10) & 0xFF
                    if key == ord("q"):
                        break
                    elif key == ord("r"):
                        self.occupancy = 0
                        self.total_in = 0
                        self.total_out = 0
                        print("[RESET] Counters reset to zero")
                else:
                    time.sleep(0.01)
                continue

            self.last_capture_time = current_time

            # Fetch image from ESP32-CAM
            frame = self.fetch_image()
            if frame is None:
                time.sleep(0.5)
                continue

            self.frame_count += 1

            # Preprocess
            frame = self.preprocess_image(frame)

            # Detect persons
            detections = self.detect_persons(frame)

            # Update tracker
            active_tracks = self.tracker.update(detections)

            # Process line crossings
            self.process_crossings(active_tracks)

            # Visualization (only if display is enabled)
            if SHOW_DISPLAY:
                display = self.draw_visualization(frame, active_tracks)
                cv2.imshow("People Counter", display)
                key = cv2.waitKey(1) & 0xFF
                if key == ord("q"):
                    break
                elif key == ord("r"):
                    self.occupancy = 0
                    self.total_in = 0
                    self.total_out = 0
                    print("[RESET] Counters reset to zero")

        self.shutdown()


def main():
    counter = PeopleCounter()

    # Graceful shutdown on SIGINT/SIGTERM
    def signal_handler(sig, frame):
        counter.shutdown()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    counter.run()


if __name__ == "__main__":
    main()

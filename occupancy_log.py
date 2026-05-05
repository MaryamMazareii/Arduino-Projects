"""
Occupancy logging and querying system.
Append-only CSV log with time-series query support.
Uses buffered writes to avoid opening/closing the file on every event.
"""

import csv
import os
import threading
from datetime import datetime


class OccupancyLogger:
    """Append-only event logger for occupancy tracking."""

    def __init__(self, log_file="occupancy_log.csv"):
        self.log_file = log_file
        self._lock = threading.Lock()
        self._file_handle = None
        self._writer = None
        self._ensure_file()

    def _ensure_file(self):
        """Create log file with header if it doesn't exist, then open for appending."""
        if not os.path.exists(self.log_file):
            with open(self.log_file, "w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow([
                    "timestamp", "current_occupancy", "event_type", "direction"
                ])
        self._file_handle = open(self.log_file, "a", newline="")
        self._writer = csv.writer(self._file_handle)

    def log_event(self, occupancy, event_type, direction):
        """
        Log an occupancy event.

        Args:
            occupancy: Current occupancy count after event
            event_type: 'entry', 'exit', or 'update'
            direction: 'in', 'out', or 'none'
        """
        timestamp = datetime.now().isoformat(timespec="seconds")
        with self._lock:
            self._writer.writerow([timestamp, occupancy, event_type, direction])
            self._file_handle.flush()

    def close(self):
        """Close the file handle cleanly."""
        with self._lock:
            if self._file_handle and not self._file_handle.closed:
                self._file_handle.flush()
                self._file_handle.close()
                self._file_handle = None

    def get_occupancy_at(self, query_time):
        """
        Get occupancy at a specific time.
        Returns the most recent occupancy value at or before query_time.
        """
        occupancy = 0
        try:
            with open(self.log_file, "r") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    row_time = datetime.fromisoformat(row["timestamp"])
                    if row_time <= query_time:
                        occupancy = int(row["current_occupancy"])
                    else:
                        break
        except (FileNotFoundError, ValueError):
            pass
        return occupancy

    def get_peak_occupancy(self, start_time, end_time):
        """
        Get peak occupancy in a time range.

        Returns:
            tuple: (peak_occupancy, peak_time) or (0, None)
        """
        peak = 0
        peak_time = None
        try:
            with open(self.log_file, "r") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    row_time = datetime.fromisoformat(row["timestamp"])
                    if start_time <= row_time <= end_time:
                        occ = int(row["current_occupancy"])
                        if occ > peak:
                            peak = occ
                            peak_time = row_time
        except (FileNotFoundError, ValueError):
            pass
        return peak, peak_time

    def get_events_in_range(self, start_time, end_time):
        """
        Get all events in a time range.

        Returns:
            list of dicts with event data
        """
        events = []
        try:
            with open(self.log_file, "r") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    row_time = datetime.fromisoformat(row["timestamp"])
                    if start_time <= row_time <= end_time:
                        events.append({
                            "timestamp": row_time,
                            "occupancy": int(row["current_occupancy"]),
                            "event_type": row["event_type"],
                            "direction": row["direction"]
                        })
        except (FileNotFoundError, ValueError):
            pass
        return events

    def get_daily_summary(self, date=None):
        """
        Get summary for a specific day.

        Args:
            date: datetime.date object (defaults to today)

        Returns:
            dict with summary stats
        """
        if date is None:
            date = datetime.now().date()

        start = datetime.combine(date, datetime.min.time())
        end = datetime.combine(date, datetime.max.time())

        events = self.get_events_in_range(start, end)
        if not events:
            return {"date": date, "entries": 0, "exits": 0, "peak": 0}

        entries = sum(1 for e in events if e["event_type"] == "entry")
        exits = sum(1 for e in events if e["event_type"] == "exit")
        peak = max(e["occupancy"] for e in events) if events else 0

        return {
            "date": date,
            "entries": entries,
            "exits": exits,
            "peak": peak,
            "total_events": len(events)
        }

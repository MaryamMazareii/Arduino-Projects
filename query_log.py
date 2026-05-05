"""
Occupancy Log Query Tool.
Query historical occupancy data from the command line.

Usage:
    python query_log.py at "2024-01-15 10:00:00"
    python query_log.py peak "2024-01-15 08:00:00" "2024-01-15 18:00:00"
    python query_log.py summary
    python query_log.py summary "2024-01-15"
    python query_log.py events "2024-01-15 08:00:00" "2024-01-15 18:00:00"
"""

import sys
from datetime import datetime, date
from occupancy_log import OccupancyLogger
from config import LOG_FILE


def parse_datetime(s):
    """Parse datetime string in common formats."""
    formats = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d",
    ]
    for fmt in formats:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError(f"Cannot parse datetime: {s}")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return

    logger = OccupancyLogger(LOG_FILE)
    command = sys.argv[1].lower()

    if command == "at":
        if len(sys.argv) < 3:
            print("Usage: python query_log.py at \"YYYY-MM-DD HH:MM:SS\"")
            return
        query_time = parse_datetime(sys.argv[2])
        occupancy = logger.get_occupancy_at(query_time)
        print(f"Occupancy at {query_time}: {occupancy} people")

    elif command == "peak":
        if len(sys.argv) < 4:
            print("Usage: python query_log.py peak \"START\" \"END\"")
            return
        start = parse_datetime(sys.argv[2])
        end = parse_datetime(sys.argv[3])
        peak, peak_time = logger.get_peak_occupancy(start, end)
        if peak_time:
            print(f"Peak occupancy: {peak} people at {peak_time}")
        else:
            print("No data in the specified range.")

    elif command == "summary":
        if len(sys.argv) >= 3:
            target_date = parse_datetime(sys.argv[2]).date()
        else:
            target_date = date.today()
        summary = logger.get_daily_summary(target_date)
        print(f"Daily Summary for {summary['date']}:")
        print(f"  Total entries: {summary['entries']}")
        print(f"  Total exits:   {summary['exits']}")
        print(f"  Peak occupancy: {summary['peak']}")
        if "total_events" in summary:
            print(f"  Total events:  {summary['total_events']}")

    elif command == "events":
        if len(sys.argv) < 4:
            print("Usage: python query_log.py events \"START\" \"END\"")
            return
        start = parse_datetime(sys.argv[2])
        end = parse_datetime(sys.argv[3])
        events = logger.get_events_in_range(start, end)
        if not events:
            print("No events in the specified range.")
            return
        print(f"{'Timestamp':<22} {'Occupancy':<10} {'Event':<8} {'Direction'}")
        print("-" * 55)
        for e in events:
            print(f"{str(e['timestamp']):<22} {e['occupancy']:<10} "
                  f"{e['event_type']:<8} {e['direction']}")

    else:
        print(f"Unknown command: {command}")
        print(__doc__)


if __name__ == "__main__":
    main()

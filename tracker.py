"""
Centroid-based object tracker with direction tracking.
Simplified SORT-style tracker optimized for snapshot-based processing.
Uses IoU + centroid distance for association (no Kalman filter needed
for low-FPS snapshot mode).
"""

import numpy as np
from scipy.optimize import linear_sum_assignment
from collections import OrderedDict


class Track:
    """Single tracked object."""

    def __init__(self, track_id, bbox, centroid):
        self.id = track_id
        self.bbox = bbox
        self.centroid = centroid
        self.centroids_history = [centroid]
        self.disappeared = 0
        self.counted = False

    @property
    def direction(self):
        """Compute vertical movement direction from history."""
        if len(self.centroids_history) < 2:
            return 0
        recent = self.centroids_history[-5:]
        if len(recent) < 2:
            return 0
        dy = recent[-1][1] - recent[0][1]
        return dy


class SORTTracker:
    """
    Simple Online Realtime Tracker.
    Uses IoU and centroid distance for frame-to-frame association.
    Optimized for snapshot-based (low FPS) processing.
    """

    def __init__(self, max_disappeared=15, max_distance=80, iou_threshold=0.3):
        self.next_id = 0
        self.tracks = OrderedDict()
        self.max_disappeared = max_disappeared
        self.max_distance = max_distance
        self.iou_threshold = iou_threshold

    def _compute_iou(self, box1, box2):
        """Compute IoU between two bboxes [x1, y1, x2, y2]."""
        x1 = max(box1[0], box2[0])
        y1 = max(box1[1], box2[1])
        x2 = min(box1[2], box2[2])
        y2 = min(box1[3], box2[3])

        inter = max(0, x2 - x1) * max(0, y2 - y1)
        area1 = (box1[2] - box1[0]) * (box1[3] - box1[1])
        area2 = (box2[2] - box2[0]) * (box2[3] - box2[1])
        union = area1 + area2 - inter

        return inter / union if union > 0 else 0

    def _compute_centroid(self, bbox):
        """Get centroid from bbox [x1, y1, x2, y2]."""
        cx = (bbox[0] + bbox[2]) / 2
        cy = (bbox[1] + bbox[3]) / 2
        return (cx, cy)

    def _compute_cost_matrix(self, detections):
        """Compute cost matrix combining centroid distance and IoU."""
        track_ids = list(self.tracks.keys())
        n_tracks = len(track_ids)
        n_dets = len(detections)

        cost_matrix = np.full((n_tracks, n_dets), 1e5)

        # Pre-compute detection centroids
        det_centroids = [self._compute_centroid(d) for d in detections]

        for i, tid in enumerate(track_ids):
            track = self.tracks[tid]
            for j, det in enumerate(detections):
                det_centroid = det_centroids[j]

                # Centroid distance
                dx = track.centroid[0] - det_centroid[0]
                dy = track.centroid[1] - det_centroid[1]
                dist = np.sqrt(dx * dx + dy * dy)

                # Skip if too far (avoids unnecessary IoU computation)
                if dist >= self.max_distance:
                    continue

                # IoU score (inverted for cost)
                iou = self._compute_iou(track.bbox, det)

                # Combined cost: distance weighted, with IoU bonus
                cost_matrix[i, j] = dist * (1 - iou)

        return cost_matrix, track_ids

    def update(self, detections):
        """
        Update tracker with new detections.

        Args:
            detections: List of bboxes [[x1, y1, x2, y2], ...]

        Returns:
            List of (track_id, bbox, centroid, direction) for active tracks
        """
        # No existing tracks - register all detections
        if len(self.tracks) == 0:
            for det in detections:
                self._register(det)
            return self._get_active_tracks()

        # No detections - mark all as disappeared
        if len(detections) == 0:
            disappeared_ids = []
            for tid in list(self.tracks.keys()):
                self.tracks[tid].disappeared += 1
                if self.tracks[tid].disappeared > self.max_disappeared:
                    disappeared_ids.append(tid)
            for tid in disappeared_ids:
                del self.tracks[tid]
            return self._get_active_tracks()

        # Compute cost matrix and solve assignment
        cost_matrix, track_ids = self._compute_cost_matrix(detections)

        row_indices, col_indices = linear_sum_assignment(cost_matrix)

        assigned_tracks = set()
        assigned_dets = set()

        for row, col in zip(row_indices, col_indices):
            if cost_matrix[row, col] < self.max_distance:
                tid = track_ids[row]
                det = detections[col]
                centroid = self._compute_centroid(det)

                self.tracks[tid].bbox = det
                self.tracks[tid].centroid = centroid
                self.tracks[tid].centroids_history.append(centroid)
                self.tracks[tid].disappeared = 0

                # Keep history bounded (slice instead of reassignment)
                if len(self.tracks[tid].centroids_history) > 30:
                    self.tracks[tid].centroids_history = \
                        self.tracks[tid].centroids_history[-20:]

                assigned_tracks.add(row)
                assigned_dets.add(col)

        # Handle unassigned tracks
        for i in range(len(track_ids)):
            if i not in assigned_tracks:
                tid = track_ids[i]
                self.tracks[tid].disappeared += 1
                if self.tracks[tid].disappeared > self.max_disappeared:
                    del self.tracks[tid]

        # Register unassigned detections as new tracks
        for j in range(len(detections)):
            if j not in assigned_dets:
                self._register(detections[j])

        return self._get_active_tracks()

    def _register(self, bbox):
        """Register a new track."""
        centroid = self._compute_centroid(bbox)
        self.tracks[self.next_id] = Track(self.next_id, bbox, centroid)
        self.next_id += 1

    def _get_active_tracks(self):
        """Return list of active track info."""
        results = []
        for tid, track in self.tracks.items():
            if track.disappeared == 0:
                results.append((tid, track.bbox, track.centroid, track.direction))
        return results

    def get_track(self, track_id):
        """Get track object by ID."""
        return self.tracks.get(track_id)

    def mark_counted(self, track_id):
        """Mark a track as having been counted."""
        if track_id in self.tracks:
            self.tracks[track_id].counted = True

    def is_counted(self, track_id):
        """Check if a track has been counted."""
        if track_id in self.tracks:
            return self.tracks[track_id].counted
        return True  # Default to True for unknown tracks (safe)

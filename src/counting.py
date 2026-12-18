"""
A LineCrossingCounter instance monitors one counting line. 

For each frame, a LineCrossingCounter instance receives the tracked detections 
to keep track of which side of the line each vehicle is on. It records a crossing 
when a vehicle moves to the other side and remains there. Create one counter per 
line or build them all from a clip's config with `build_counters()`.
"""

from .config import CLASS_MAP, COOLDOWN_S, DIR_LABELS, to_frames
from .geometry import anchor_point, make_zone, point_in_zone, side_of_line


class LineCrossingCounter:
    """
    Counts vehicles crossing a single counting line. 
    
    Only vehicles whose anchor point is within the line's counting zone are 
    considered for counting. A vehicle that appears on the other side of the 
    line (from a previous side) starts a pending crossing, which is only 
    confirmed once it has been seen on that side at `hys_n` times. A confirmed 
    crossing is counted unless that same vehicle was already counted within 
    the last `cooldown` number of frames.

    Args:
        line_id (str): Name of the line, such as "incoming" or "outgoing".
        line (list[list[int]]): The line as [[x1, y1], [x2, y2]] in pixels,
                                drawn left to right.
        zone (list[list[int]]): The counting zone's corners as [x, y] points
                                in pixels, listed in order around its edge.
        dir_labels (dict): Direction label for each side a vehicle arrives on.
                           Defaults to DIR_LABELS.
        cooldown (int): Number of frames during which a vehicle that was just 
                        counted cannot be counted again.
        hys_n (int): Number of sightings on the new side needed to confirm a crossing. 
                     `hys_n=1` confirms it on the first sighting on the new side.

    Attributes:
        confirmed_sides (dict): The side each vehicle is confirmed to be on.
        counts (dict): Number of crossings recorded per direction label.
        crossings (list[dict]): One record per counted crossing, with the line 
                                ID, vehicle ID, actual crossing frame, confirmed 
                                crossing frame, direction and class. Refer to 
                                `to_events()` for the full event format.
    """

    def __init__(self, line_id, line, 
                 zone, dir_labels=DIR_LABELS,
                 cooldown=30, hys_n=1):

        (x1, _), (x2, _) = line
        if x1 >= x2:
            raise ValueError(f"Line '{line_id}' must be drawn left to right: {line}")
        if len(zone) < 3:
            raise ValueError(f"Zone for line '{line_id}' needs at least 3 points")
        if hys_n < 1:
            raise ValueError("hys_n must be at least 1")

        self.line_id = line_id
        self.line = line
        self.zone_points = zone
        self.zone = make_zone(zone)
        self.dir_labels = dir_labels
        self.cooldown = cooldown
        self.hys_n = hys_n

        self.confirmed_sides = {}  # track ID -> side it is confirmed to be on
        self.pending = {}          # track ID -> crossing waiting to be confirmed
        self.last_crossed = {}     # track ID -> frame of its last counted crossing
        self.counts = {dir_labels["positive"]: 0, dir_labels["negative"]: 0}
        self.crossings = []
        self.outcomes = []         # NEW: every confirmed crossing, counted or denied

    def contains(self, point):
        """True if an anchor point is inside this line's counting zone or on its edge."""
        return point_in_zone(point, self.zone)

    def update(self, tracked_detections, frame_number):
        """
        Process one frame of tracked detections.

        Call it once per frame, in the right frame order.

        Args:
            tracked_detections (list[dict]): The frame's detections, each with `box`, 
                                             `conf_score`, `cls_id` and `track_id`.
            frame_number (int): Index of the current frame.
        """
        for detection in tracked_detections:

            # Only vehicles inside this line's counting zone are considered
            anchor = anchor_point(detection["box"]) 
            if not self.contains(anchor):
                continue

            # Determine the anchor point's side via cross-product
            side = side_of_line(anchor, self.line)
            track_id = int(detection["track_id"])

            # A new vehicle so its current side becomes its confirmed side
            if track_id not in self.confirmed_sides:
                self.confirmed_sides[track_id] = side
                continue

            # Still on its confirmed side so cancel any pending crossing
            if side == self.confirmed_sides[track_id]:
                self.pending.pop(track_id, None)
                continue

            # New side. Start a pending crossing or add a sighting to it
            if track_id not in self.pending:
                self.pending[track_id] = {"flip_frame": frame_number,
                                          "flip_cls": int(detection["cls_id"]),
                                          "count": 0,
                                          "trail": []}      
            self.pending[track_id]["count"] += 1
            self.pending[track_id]["trail"].append(anchor)  

            # Not seen on the new side hys_n times yet so wait for more sightings
            if self.pending[track_id]["count"] < self.hys_n:
                continue

            # Crossing confirmed. The vehicle is now on the new side,
            # whether or not the cooldown allows it be counted
            pending = self.pending.pop(track_id)
            flip_frame = pending["flip_frame"]
            self.confirmed_sides[track_id] = side

            # Decide whether it is counted, then record the outcome either way
            counted = (track_id not in self.last_crossed or 
                       flip_frame - self.last_crossed[track_id] > self.cooldown)

            self.outcomes.append({"vehicle_id": track_id,
                                  "flip_frame": flip_frame,
                                  "confirmed_frame": frame_number,
                                  "counted": counted,
                                  "trail": pending["trail"]})  # Anchor point trail

            # Skip the count if this vehicle was counted within the cooldown
            if not counted:
                continue

            # Count it dated at the frame where the crossing started
            self.last_crossed[track_id] = flip_frame
            direction = self.dir_labels[side]
            self.counts[direction] += 1
            self.crossings.append({"line_id": self.line_id,
                                   "vehicle_id": track_id,
                                   "flip_frame": flip_frame,
                                   "confirmed_frame": frame_number,
                                   "direction": direction,
                                   "class": CLASS_MAP[pending["flip_cls"]]})


def build_counters(clip_cfg, fps):
    """
    Create one counter per line from a clip's config. 
    
    Each line's config entry needs `line` and `counting_zone`. 
    `hys_n=1` and `directions=DIR_LABELS` serve as defaults. 
    The cooldown is determined based on the clip's frame rate, 
    so it always lasts `COOLDOWN_S` seconds.

    Args:
        clip_cfg (dict): The clip's entry in the counting lines config, using
                         the line ID as key for the specific lines.
        fps (float): The clip's frame rate.

    Returns:
        list[LineCrossingCounter]: One counter per line, in config order.
    """
    return [LineCrossingCounter(line_id=line_id,
                                line=line_cfg["line"],
                                zone=line_cfg["counting_zone"],
                                dir_labels=line_cfg.get("directions", DIR_LABELS),
                                cooldown=to_frames(COOLDOWN_S, fps),
                                hys_n=line_cfg.get("hys_n", 1)) 
                            for line_id, line_cfg in clip_cfg.items()]


def to_events(counters, source_video, fps):
    """
    Turn the counters' crossings into events.

    Args:
        counters (list[LineCrossingCounter]): The clip's counters.
        source_video (str): The clip's filename.
        fps (float): The clip's frame rate used for timestamps.

    Returns:
        list[dict]: One event per crossing, ordered by frame number.
    """
    events = [{"source_video": source_video,
               "line_id": c["line_id"],
               "vehicle_id": c["vehicle_id"],
               "frame_number": c["flip_frame"],
               "timestamp": c["flip_frame"] / fps,
               "direction": c["direction"],
               "class": c["class"]}
              for counter in counters for c in counter.crossings]
    return sorted(events, key=lambda e: e["frame_number"])


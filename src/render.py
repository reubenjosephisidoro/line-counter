"""
For drawing counting details and elements on video frames. 

Drawn details include the counting lines, each detection's box and label, 
and the overlay that shows each line's running counts. All functions draw 
on the frame in place. Detections whose anchor point is outside every 
counting zone are drawn as thin gray boxes without any label, since they 
cannot be counted on any line. Line and box thickness, text size, and 
spacing are set based on 1080p but scaled to each frame's resolution, 
so drawings look the same on 720p, 1080p, and 4K clips.
"""

import cv2
from .config import CLASS_MAP, to_frames
from .geometry import anchor_point

# Box color for each class, in BGR
BOX_COLORS = {2: (255, 255, 255),   # car (white)
              3: (255, 200, 100),   # motorcycle (light blue)
              5: (203, 192, 255),   # bus (pink)
              7: (0, 255, 255)}     # truck (yellow)

LINE_COLOR = (210, 210, 210)           # light gray counting line
OUTLINE_COLOR = (0, 0, 0)              # black border around the lines and dots
OUT_OF_ZONE_COLOR = (160, 160, 160)    # gray for boxes outside counting zones
BOX_TEXT_COLOR = (0, 0, 0)          # black for labels on each box
COUNT_TEXT_COLOR = (255, 255, 255)  # white for the count panel
SIDE_SYMBOLS = {"positive": "+", "negative": "-"}
FONT = cv2.FONT_HERSHEY_SIMPLEX
LABEL_STYLES = ("long", "short", None) # allowed values for `label`

# Anchor dot colors. Green and red are also the line's flashing colors
NEUTRAL_COLOR = (255, 255, 255)     # white - no crossing in progress
PENDING_COLOR = (0, 165, 255)       # orange - crossed, waiting for hys_n sightings
COUNTED_COLOR = (0, 200, 0)         # green - crossing confirmed and counted
DENIED_COLOR = (0, 0, 255)          # red - crossing confirmed but blocked by the cooldown

# How long (in seconds) the line flashes after a crossing is confirmed
FLASH_S = 0.3

# How long (in seconds) a vehicle's anchor dot stays green or red after confirmation
OUTCOME_S = 1.2

# Brightness of the video behind the count panel, from 0 to 1.
# Every pixel in the panel behind the counts is multiplied by this number.
# 0.45 keeps 45% of the brightness so that part of the image stays visible but dimmed.
PANEL_BRIGHTNESS = 0.45


def _style(frame):
    """
    Return line and box widths, text sizes, and spacing 
    scaled to the frame's resolution.
    """
    s = min(frame.shape[:2]) / 1080    # 1.0 at 1080p, 0.67 at 720p, 2.0 at 4K
    line = max(1, round(2 * s))
    outline = max(1, round(1 * s))
    return {"line": line,
            "line_flash": 2 * line,
            "line_outline": outline,    # black border on each side of the line
            "box": max(1, round(2 * s)),
            "box_out": max(1, round(1 * s)),
            "label_scale": 0.4 * s,
            "label_thick": max(1, round(1 * s)),
            "label_pad": max(2, round(3 * s)),
            "dot": max(2, round(5 * s)),         # radius of the detection's anchor point
            "trail_dot": max(1, round(3 * s)),   # radius of each trail anchor point
            "dot_outline": max(1, round(1 * s)), # black border around every dot
            "count_scale": 0.7 * s,
            "count_thick": max(1, round(2 * s)),
            "count_pad": max(4, round(12 * s)),
            "count_gap": max(4, round(12 * s)),
            "count_margin": max(4, round(18 * s)),
            "legend_scale": 0.5 * s,
            "legend_thick": max(1, round(1 * s)),
            "legend_dot": max(2, round(5 * s))}  # radius of the color samples 


def _format_clock(frame_number, fps):
    """Return the video time at a frame as "h:mm:ss.s", such as "0:01:23.4"."""
    tenths = round(frame_number / fps * 10)
    hours, rem = divmod(tenths, 36000)    
    minutes, rem = divmod(rem, 600)      
    seconds, tenth = divmod(rem, 10)
    return f"{hours}:{minutes:02d}:{seconds:02d}.{tenth}"


def _draw_dot(frame, point, radius, outline, color):
    """Draw a filled dot with a thin black border."""
    center = (int(point[0]), int(point[1]))
    cv2.circle(frame, center, radius + outline, OUTLINE_COLOR, -1, cv2.LINE_AA)
    cv2.circle(frame, center, radius, color, -1, cv2.LINE_AA)


def draw_lines(frame, counters, frame_number, fps):
    """
    Draw each counter's counting line, which highlights/flashes after a confirmed crossing.

    Each line is light gray with a black outline. For `FLASH_S` seconds after
    a crossing on that line is confirmed, its light gray center turns green 
    (counted) or red (denied by the cooldown) and the line is drawn twice as thick. 
    If several crossings happen in `FLASH_S` time, the color will be determined by 
    the latest crossing. If two crossings are confirmed on the same frame, 
    green (confirmed crossing) always wins.

    Args:
        frame (numpy.ndarray): The frame to draw on, in BGR.
        counters (list[LineCrossingCounter]): The clip's counters.
        frame_number (int): Index of the current frame.
        fps (float): The clip's frame rate, used to turn `FLASH_S` into frames.
    """
    st = _style(frame)
    flash_frames = to_frames(FLASH_S, fps)

    for counter in counters:
        (x1, y1), (x2, y2) = counter.line
        p1, p2 = (int(x1), int(y1)), (int(x2), int(y2))

        # Find the latest crossing confirmed within flash_frame. 
        # Outcomes are recorded in frame order, so search from the 
        # newest and stop once they are too old.
        flash_color = None
        latest = None
        for outcome in reversed(counter.outcomes):  # Just for confirmed tracks
            confirmed = outcome["confirmed_frame"]
            if frame_number - confirmed >= flash_frames:
                break
            if latest is None:
                latest = confirmed
            if confirmed < latest:
                break
            # If same frame as the latest, green wins over red
            if outcome["counted"]:
                flash_color = COUNTED_COLOR
            elif flash_color is None:
                flash_color = DENIED_COLOR

        color = flash_color if flash_color is not None else LINE_COLOR
        thick = st["line_flash"] if flash_color is not None else st["line"]

        # Black outline first, then the colored line on top of it
        cv2.line(frame, p1, p2, OUTLINE_COLOR, thick + 2 * st["line_outline"], cv2.LINE_AA)
        cv2.line(frame, p1, p2, color, thick, cv2.LINE_AA)


def draw_label(frame, counters, 
               detection, color,
               track_id=True, 
               cls_label=True, 
               conf_score=True,
               line_ids=None):
    """
    Draw a box's label from the chosen details on a filled background.

    Args:
        frame (numpy.ndarray): The BGR frame to draw on.
        counters (list[LineCrossingCounter]): The clip's counters.
        detection (dict): The detection, with "box", "cls_id", "track_id",
                          and "conf_score".
        color (tuple[int, int, int]): The label background's color in BGR.
        track_id (bool): Show the track ID.
        cls_label (bool): Show the class name.
        conf_score (bool): Show the confidence score.
        line_ids (list[str]): The lines whose confirmed side is to be shown, such 
                              as ["incoming", "outgoing"]. None shows no sides.
    """
    st = _style(frame)
    labels = []

    tid = int(detection["track_id"])
    if track_id: labels.append(f"ID:{tid}")  
    if cls_label: labels.append(f"{CLASS_MAP[int(detection['cls_id'])]}") 
    if conf_score: labels.append(f"{detection['conf_score']:.2f}")

    if line_ids: 
        if len(line_ids) > len(counters):
            raise ValueError("`len(line_ids)` cannot exceed the number of counters.")
        
        # Confirmed side of each line, such as "inc:+, out:N/A"
        sides = ", ".join(
            f"{counter.line_id[0:3]}:"
            f"{SIDE_SYMBOLS.get(counter.confirmed_sides.get(tid), 'N/A')}"
            for counter in counters if counter.line_id in line_ids)

        labels.append(sides)

    label = ", ".join(labels)

    scale, thick, pad = st["label_scale"], st["label_thick"], st["label_pad"]
    (tw, th), baseline = cv2.getTextSize(label, FONT, scale, thick)
    x1, y1 = int(detection["box"][0]), int(detection["box"][1])
    top = max(y1 - th - baseline - 2 * pad, 0)

    cv2.rectangle(frame, (x1, top),
                  (x1 + tw + 2 * pad, top + th + baseline + 2 * pad), color, -1)
    cv2.putText(frame, label, (x1 + pad, top + pad + th),
                FONT, scale, BOX_TEXT_COLOR, thick, cv2.LINE_AA)


def draw_detection(frame, detection, counters, dot_color=NEUTRAL_COLOR, label="long"):
    """
    Draw one detection's box and its label and anchor dot if it is inside a counting zone.

    A detection inside at least one counting zone is drawn a box in its 
    class's color with a label (set by `label`) that can consist of its 
    track ID, class, confidence score, and confirmed side of each line. 
    A detection outside every zone is drawn a thin gray box only.

    Args:
        frame (numpy.ndarray): The BGR frame to draw on.
        detection (dict): The detection, with "box", "cls_id", "track_id",
                          and "conf_score".
        counters (list[LineCrossingCounter]): The clip's counters.
        dot_color (tuple[int, int, int]): The anchor dot's color in BGR, set
                                          by the crossing's state. It defaults
                                          to `NEUTRAL_COLOR`.
        label (str): "long" (track ID, class, confidence score, and each
                    line's side), "short" (track ID and each line's side),
                    or None for no label. Defaults to "long".  
    """
    st = _style(frame)
    x1, y1, x2, y2 = [int(v) for v in detection["box"]]

    # A thin gray box is drawn without labels and anchor dots
    # for detections that are outside of every counting zone    
    anchor = anchor_point(detection["box"])
    if not any(counter.contains(anchor) for counter in counters):
        cv2.rectangle(frame, (x1, y1), (x2, y2), OUT_OF_ZONE_COLOR, st["box_out"])
        return

    cls_id = int(detection["cls_id"])
    color = BOX_COLORS[cls_id]
    cv2.rectangle(frame, (x1, y1), (x2, y2), color, st["box"])

    # The anchor dot is a black circle with the colored dot overlaid, 
    # so it shows as a dot with a thin black border
    _draw_dot(frame, anchor, st["dot"], st["dot_outline"], dot_color)

    line_ids = [counter.line_id for counter in counters]

    if label not in LABEL_STYLES:
        raise ValueError(f"label must be 'short', 'long', or None, not {label!r}")

    if label == "short":
        draw_label(frame, counters, detection, color,  
                cls_label=False, conf_score=False, line_ids=line_ids)
    elif label == "long": 
        draw_label(frame, counters, detection, color, line_ids=line_ids)


def draw_counts(frame, counters, frame_number, fps):
    """
    Draw the count panel in the top-left corner.

    The panel has three parts, top to bottom:
        - the video time and frame number, such as "0:01:23.4  |  FRAME 2085"
        - one row per line with its total and its count in each direction
        - a legend for the dot colors, in smaller text

    The rows are drawn on a semi-transparent black panel, so the road still
    shows through behind the text.

    Args:
        frame (numpy.ndarray): The frame to draw on, in BGR.
        counters (list[LineCrossingCounter]): The clip's counters.
        frame_number (int): Index of the current frame.
        fps (float): The clip's frame rate, used for the video time.
    """
    st = _style(frame)
    scale, thick = st["count_scale"], st["count_thick"]
    pad, gap, margin = st["count_pad"], st["count_gap"], st["count_margin"]

    # The text rows starting with the clock then one row per line
    rows = [f"{_format_clock(frame_number, fps)}  |  FRAME {frame_number}"]
    for counter in counters:
        parts = []
        for side in ("negative", "positive"):
            label = counter.dir_labels[side]
            parts.append(f"{label.replace(' --> ', '->')}: {counter.counts[label]}")
        total = sum(counter.counts.values())
        rows.append(f"{counter.line_id.upper()} TOTAL: {total} | " + ", ".join(parts))

    sizes = [cv2.getTextSize(t, FONT, scale, thick)[0] for t in rows]
    row_h = max(h for _, h in sizes)

    # Draw the legend as the last row in the counting panel
    legend = [("pending", PENDING_COLOR),
              ("counted", COUNTED_COLOR),
              ("denied", DENIED_COLOR)]
    l_scale, l_thick, r = st["legend_scale"], st["legend_thick"], st["legend_dot"]
    l_sizes = [cv2.getTextSize(word, FONT, l_scale, l_thick)[0] for word, _ in legend]
    l_h = max(max(h for _, h in l_sizes), 2*r)
    item_gap = r        # the space between a dot and its word
    group_gap = 3 * r   # the space between the legend items
    legend_w = (sum(2*r + item_gap + w for w, _ in l_sizes)
                + group_gap * (len(legend) - 1))

    # Determine panel size, which is fitted to the widest 
    # and highest row with padding and gaps between items
    width = max(max(w for w, _ in sizes), legend_w) + 2 * pad
    height = (2 * pad + len(rows) * row_h + (len(rows) - 1) * gap
              + gap + l_h)

    # Darken the panel area instead of painting it opaque black
    panel = frame[margin:margin + height, margin:margin + width]
    panel[:] = (panel * PANEL_BRIGHTNESS).astype(frame.dtype)

    # Clock and count rows
    for i, text in enumerate(rows):
        y = margin + pad + row_h + i * (row_h + gap)
        cv2.putText(frame, text, (margin + pad, y), FONT, scale,
                    COUNT_TEXT_COLOR, thick, cv2.LINE_AA)

    # For the legend line below the last row
    legend_top = margin + pad + len(rows) * row_h + len(rows) * gap
    center_y = legend_top + l_h // 2
    x = margin + pad
    for (word, color), (w, h) in zip(legend, l_sizes):
        cv2.circle(frame, (x + r, center_y), r + st["dot_outline"],
                   OUTLINE_COLOR, -1, cv2.LINE_AA)
        cv2.circle(frame, (x + r, center_y), r, color, -1, cv2.LINE_AA)
        x += 2 * r + item_gap
        cv2.putText(frame, word, (x, center_y + h // 2), FONT, l_scale,
                    COUNT_TEXT_COLOR, l_thick, cv2.LINE_AA)
        x += w + group_gap


class DebugOverlay:
    """
    Handle all drawing for each frame of a single clip.

    This includes each crossing's state. Each vehicle inside a counting zone 
    is drawn an anchor dot whose color shows its crossing state:
        - white (neutral): no crossing in progress
        - orange (pending): crossed and awaiting `hys_n` sightings, leaving one
          orange trail dot per sighting
        - green (counted) or red (denied by the cooldown): Occurs for `OUTCOME_S`
          seconds after confirmation, while the vehicle leaves a trail of
          dots in that color. The orange trail stays visible until then

    A vehicle's dot and trails are drawn only on frames where it is detected.
    If a vehicle has states existing on more than one line, the most recent one 
    is considered. Create one `DebugOverlay` per clip, after the counters, and 
    call `draw()` on every frame after the counters have been updated for that
    frame. The counters stop recording a vehicle's positions once its crossing is
    confirmed, so `DebugOverlay` records them for itself for the next `OUTCOME_S`
    seconds so it can draw the green or red trail. 
    
    Args:
        counters (list[LineCrossingCounter]): The clip's counters.
        fps (float): The clip's frame rate, used to convert durations into no. 
                     of frames.
        label (str): The box label style passed to `draw_detection()`:
                    "long", "short", or None. Defaults to "long".
    """

    def __init__(self, counters, fps, label="long"):
        if label not in LABEL_STYLES:
            raise ValueError(f"label must be 'short', 'long', or None, not {label!r}")
        
        self.counters = counters
        self.fps = fps
        self.label = label
        self.outcome_frames = to_frames(OUTCOME_S, fps)
        self.seen = [0] * len(counters)  # outcomes already picked up per counter

        # (counter index, track ID) -> outcome and later positions
        self.recent_outcomes = {}  

    def _add_new_outcomes(self):
        """Start tracking every new outcome recorded since the last frame."""
        for i, counter in enumerate(self.counters):
            for outcome in counter.outcomes[self.seen[i]:]:

                # A newer outcome for the same vehicle replaces the previous one
                self.recent_outcomes[(i, outcome["vehicle_id"])] = {"outcome": outcome,
                                                                    "points": []}
            self.seen[i] = len(counter.outcomes)

    def _states(self, i, counter, track_id):
        """Return this vehicle's states on one line, as (frame, rank, color, trails)."""
        states = []
        pending = counter.pending.get(track_id)
        recent = self.recent_outcomes.get((i, track_id)) 

        if recent is not None:
            outcome = recent["outcome"]
            # The vehicle crossed back after this outcome was confirmed, so the new
            # pending crossing replaces it and the old green or red trail is dropped
            if pending is not None and pending["flip_frame"] > outcome["confirmed_frame"]:
                del self.recent_outcomes[(i, track_id)]
            else:
                color = COUNTED_COLOR if outcome["counted"] else DENIED_COLOR

                # Rank handles ties when two different states share the same frame
                # 2=counted (green), 1=denied (red), 0=pending (orange)
                # Higher rank wins, so green takes precedence over red and orange
                rank = 2 if outcome["counted"] else 1   # green wins a same-frame tie
                trails = [(outcome["trail"], PENDING_COLOR), (recent["points"], color)]
                states.append((outcome["confirmed_frame"], rank, color, trails))

        if pending is not None:
            states.append((pending["flip_frame"], 0, PENDING_COLOR,
                           [(pending["trail"], PENDING_COLOR)]))
        return states

    def draw(self, frame, detections, frame_number):
        """
        For a single frame, draw the counting lines, boxes, dots, trails, and count panel.

        Args:
            frame (numpy.ndarray): The frame to draw on, in BGR.
            detections (list[dict]): The frame's tracked detections.
            frame_number (int): Index of the current frame.
        """
        st = _style(frame)
        self._add_new_outcomes()

        # Drop outcomes whose green or red time is over
        for key in [k for k, recent in self.recent_outcomes.items()
                    if frame_number - recent["outcome"]["confirmed_frame"] >= self.outcome_frames]:
            del self.recent_outcomes[key]

        draw_lines(frame, self.counters, frame_number, self.fps)

        # Determine each detected vehicle's dot color and trails
        dots = []
        for detection in detections:
            track_id = int(detection["track_id"])
            anchor = anchor_point(detection["box"])
            in_zone = any(c.contains(anchor) for c in self.counters)

            # If this vehicle had a crossing confirmed less than `OUTCOME_S`
            # seconds ago (on any line), add its current position to that
            # crossing's green or red trail. Skip the confirmation frame itself,
            # since that position is already the last dot of the orange trail.
            if in_zone:
                for i in range(len(self.counters)):
                    after = self.recent_outcomes.get((i, track_id))
                    if after is not None and frame_number > after["outcome"]["confirmed_frame"]:
                        after["points"].append(anchor)

            states = []
            for i, counter in enumerate(self.counters):
                states += self._states(i, counter, track_id)

            color, trails = NEUTRAL_COLOR, []
            if states:
                _, _, color, trails = max(states, key=lambda s: (s[0], s[1]))
            dots.append((detection, color, trails))

        # Draw trails first, so boxes and dots are drawn on top of them
        for _, _, trails in dots:
            for points, color in trails:
                for point in points:
                    _draw_dot(frame, point, st["trail_dot"], st["dot_outline"], color)

        for detection, color, _ in dots:
            draw_detection(frame, detection, self.counters, dot_color=color, label=self.label)

        draw_counts(frame, self.counters, frame_number, self.fps)
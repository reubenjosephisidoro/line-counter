"""
Tools for studying and analyzing the results of a clip run. 

This module contains three functionalities:
    - FrameLogger, which records every detection on every 
      frame into a table
    - crossing_runs(), which uses that table to measure how 
      many frames each vehicle was seen on the new side of 
      a line after crossing it
    - get_scores() computes the net count error 
      and gross error rate, which are the metrics used to 
      ascertain performance
Note that using these tools does not change the counts. 
The counters still give the same events whether or not they
are used.
"""

import warnings
import pandas as pd

from .geometry import anchor_point, point_in_zone


class FrameLogger:
    """
    Records every tracked detection on every frame for later results analyis.
    
    An instance is used for studying the results of a run after it finishes. 
    Each row of the resulting table holds the frame number, track ID, box 
    coordinates, box area, anchor point, and the vehicle's confirmed side 
    of each line. A side is "N/A" if that line's counter has never seen the 
    vehicle inside its counting zone. Call `.log()` after the counters have 
    been updated for the frame, so the sides recorded are the ones the 
    counters reflect at the end of that frame.

    Args:
        counters (list[LineCrossingCounter]): The clip's counters. Each gets
                                              its own side column, named after 
                                              its line ID.
    """

    def __init__(self, counters):
        self.counters = counters
        self.side_cols = [counter.line_id for counter in counters]
        self.rows = []

    def log(self, frame_number, detection):
        """
        Add one row for one detection.

        Args:
            frame_number (int): Index of the current frame.
            detection (dict): The detection, with "box" and "track_id".
        """
        track_id = int(detection["track_id"])
        box = detection["box"]
        area = (box[2] - box[0]) * (box[3] - box[1])
        anchor = anchor_point(box)

        sides = [counter.confirmed_sides.get(track_id, "N/A")
                 if counter.contains(anchor) else "N/A"
                 for counter in self.counters]

        self.rows.append([frame_number, track_id, box, area,
                          anchor_point, *sides])

    def to_dataframe(self):
        """
        Return every logged row (detection) as a DataFrame.

        Returns:
            pandas.DataFrame: One row per detection per frame, with columns
                              "frame_n", "track_id", "box (xyxy)", "box area",
                              "anchor (xy)", and one side column per line.
        """
        columns = ["frame_n", "track_id", "box (xyxy)", "box area",
                   "anchor (xy)", *self.side_cols]
        return pd.DataFrame(self.rows, columns=columns)


def crossing_runs(log_df, line_id, side="positive"):
    """
    Measure how long vehicles stay on one side of a line after crossing it.

    A "run" is a vehicle's sightings on the same side of the line, in succession. 
    It ends only when the vehicle is seen on the other side. Frames where the 
    vehicle is not seen don't end a run, so "count" (sightings) can be lower than 
    "span" (frames from first to last sighting).     
    
    Only runs that begin with a crossing are kept. A run begins with a crossing 
    when the vehicle's sighting just before the crossing was on the other side 
    of the line. A vehicle's first run on the previous side is skipped, because 
    it first appeared already on that side and did not cross to get there. 
    
    The lowest "count" among real crossings is M, which will serve as the ceiling 
    for `hys_n` on this line. Use `hys_n=1` on this line, so the side changes on 
    the exact frame the vehicle crosses.

    Args:
        log_df (pandas.DataFrame): The log from `FrameLogger.to_dataframe()`.
        line_id (str): The line to measure, such as "incoming".
        side (str): "positive" or "negative", the side the vehicle crosses.

    Returns:
        pandas.DataFrame: One row per crossing, sorted by "count" from
                          lowest to highest, with:
                          - "track_id"
                          - "count": number of frames the vehicle was seen
                            on `side`
                          - "first_frm" and "last_frm", the first and last 
                            frame sighting
                          - "span": frames from first to last sighting, 
                            including frames where the vehicle was not seen
                          - "contiguous": True if the vehicle was seen on
                            every frame of the span ("count" equals "span")
    """
    other = "negative" if side == "positive" else "positive"

    # Remove rows (representing tracks) that was never seen by this line's 
    # counter ("N/A"), then sort so each track's rows are in frame order
    df = log_df.loc[log_df[line_id] != "N/A", ["track_id", "frame_n", line_id]]
    df = df.sort_values(["track_id", "frame_n"])

    # Within each track, give every run of same-side rows its own number
    prev = df.groupby("track_id")[line_id].shift()
    run = (df[line_id] != prev).groupby(df["track_id"]).cumsum()
    df = df.assign(prev=prev, run=run)

    # Keep only runs on `side` that came directly from the opposite side
    starts = df.loc[(df[line_id] == side) & (df["prev"] == other),
                    ["track_id", "run"]]
    runs = df.merge(starts, on=["track_id", "run"])

    summary = runs.groupby(["track_id", "run"]).agg(
        count=("frame_n", "size"),
        first_frm=("frame_n", "min"),
        last_frm=("frame_n", "max"),
    ).reset_index()

    summary["span"] = summary["last_frm"] - summary["first_frm"] + 1
    summary["contiguous"] = summary["count"] == summary["span"]
    return summary.drop(columns="run").sort_values("count")


def get_scores(line_ids, true_totals, sys_totals, phantoms, misses):
    """
    Compute the accuracy scores for each line and for the whole clip.

    Net count error is |system total - true total| / true total. Gross error
    rate is (misses + phantoms) / true total. A "total" row adds up all
    lines to score the clip as a whole. Every line should satisfy 
    "system total - true total = phantoms - misses". If a line does not satisfy 
    this, it might be that some phantom or miss was not found, and a warning 
    appears with the name of the concerned line.

    Args:
        line_ids (list[str]): The line IDs, such as ["incoming", "outgoing"].
        true_totals (list[int]): Hand-counted crossings for each line.
        sys_totals (list[int]): Crossings the system counted for each line.
        phantoms (list[int]): Counted crossings that was not valid crossings, per line.
        misses (list[int]): Real crossings the system did not count, per line.

    Returns:
        pandas.DataFrame: One row per line ID plus a "total" row, with the four
                          inputs and "net_count_err" and "gross_error_rate" 
                          as fractions (rounded to 3 decimals so 0.05 = 5%).
    """
    df = pd.DataFrame({"true_total": true_totals,
                       "sys_total": sys_totals,
                       "phantoms": phantoms,
                       "misses": misses},
                      index=line_ids)
    df.loc["total"] = df.sum()

    # The tally only adds up if every phantom and every miss was found
    off = (df["sys_total"] - df["true_total"]) != (df["phantoms"] - df["misses"])
    if off.any():
        warnings.warn(
            f"The tally does not add up for: {list(df.index[off])}. "
            f"For each of these, system total - true total should equal "
            f"phantoms - misses. Recheck the hand count or "
            f"check for phantoms or misses that were missed or counted twice.")

    error = df["sys_total"] - df["true_total"]
    df["net_count_err"] = (error.abs() / df["true_total"]).round(3)
    df["gross_error_rate"] = ((df["misses"] + df["phantoms"]) / df["true_total"]).round(3)
    return df
"""
Helper functions for determining a vehicle's position relative to lines and zones.

They calculate a vehicle's anchor point (the point that represents its position
for counting), which side of a counting line it is on, and whether it is inside
a counting zone. This module is shared by `counting`, `render`, and `analysis`.

Conventions:
- Points are (x, y) in pixels, with y increasing downward (image coordinates).
- A counting line is two points [[x1, y1], [x2, y2]], always drawn left to right.
- A counting zone is a polygon provided as a list of [x, y] coordinates listed in 
  an order based around the polygon's edge.
"""

import cv2
import numpy as np


def anchor_point(box):
    """
    Determine the point that represents a vehicle's position.
    
    The anchor point is the middle of the bottom edge of a vehicle's box. The bottom 
    edge of a detection box is the part of the box closest to the road surface, and 
    its middle gives a single point to test against the counting line and zone.

    Args: 
        box (list[float]): The box as [x1, y1, x2, y2] in pixels.

    Returns:
        tuple[float, float]: The anchor point as (x, y) unrounded.
    """
    return ((box[0] + box[2]) / 2, box[3])


def side_of_line(point, line):
    """
    Determine which side of a counting line a point is on. 
    
    It uses the sign of the cross product between the line (from its first 
    end coordinate to its second end coordinate) and the anchor point. 
    The line is treated as infinite, so a cross-product is still computed for 
    an anchor point even if it is beyond either of the line's end. The counting 
    zone/s, which is defined in `make_zone`, decides which points will be 
    considered for a cross-product, and thus will get a sign.

    Args:
        point (tuple[float, float]): The point as (x, y).
        line (list[list[int]]): The line as [[x1, y1], [x2, y2]], drawn left 
                                to right.

    Returns:
        str: "positive" if the cross product is above zero, else "negative".
              With a line drawn left to right (as per the project's convention) 
             "positive" is below the line and "negative" is above it (or on it).
    """
    (x1, y1), (x2, y2) = line
    px, py = point
    cross_product = (x2 - x1) * (py - y1) - (y2 - y1) * (px - x1)
    return "positive" if cross_product > 0 else "negative"


def make_zone(points):
    """
    Convert a counting zone's points into the array OpenCV expects.

    Done once when a counter is created, not on every check.

    Args:
        points (list[list[int]]): The counting zone's corners as a list of 
                                  [x, y] points arranged in the order around 
                                  the zone's edge.

    Returns:
        numpy.ndarray: The zone as an int32 ndarray of shape (n, 2), which is
                       what `cv2.pointPolygonTest` expects in `point_in_zone`.
    """
    return np.array(points, dtype=np.int32)


def point_in_zone(point, zone):
    """
    Return True if a point is inside a counting zone or on its edge.

    Args:
        point (tuple[float, float]): The point as (x, y).
        zone (numpy.ndarray): The zone as returned by `make_zone()`.

    Returns:
        bool: True if the point is inside the zone or on its edge, else False.
    """
    return cv2.pointPolygonTest(zone, point, False) >= 0


def scale_line(line, k, anchor="mid"):
    """
    Lengthen (k > 1) or shorten (k < 1) a line without changing its angle.

    One point stays fixed (set by `anchor`), and the ends move straight along 
    the line, away from the fixed point to lengthen the line or toward it to 
    shorten the line. In geometry this is called a dilation.

    Args:
        line (list[list[int]]): The line as [[x1, y1], [x2, y2]].
        k (float): How many times longer the line becomes (1.2 makes it 20% longer).
        anchor (str): Which point stays fixed. "mid" keeps the midpoint fixed and 
                      moves both ends, "start" keeps the first (left) point fixed, 
                      and "end" keeps the second (right) point fixed.

    Returns:
        list[list[int]]: The new line as [[x1, y1], [x2, y2]], rounded to whole pixels.
    """

    (x1, y1), (x2, y2) = line
    if anchor == "mid":
        fx, fy = (x1 + x2) / 2, (y1 + y2) / 2
    elif anchor == "start":
        fx, fy = x1, y1
    elif anchor == "end":
        fx, fy = x2, y2
    else:
        raise ValueError("anchor must be 'mid', 'start', or 'end'")

    # Dilation formula
    return [[round(fx + k * (x1 - fx)), round(fy + k * (y1 - fy))],
            [round(fx + k * (x2 - fx)), round(fy + k * (y2 - fy))]]
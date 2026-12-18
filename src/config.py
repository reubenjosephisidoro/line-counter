"""
Constants and helpers used project-wide for reading configuration files.

Settings that do not change between clips (class names, direction labels,
the time the cooldown covers) are found here. Settings that change per clip
(counting lines, counting zones, hys_n) are placed in the YAML config files.
"""

import yaml

# COCO class IDs and their names that the detector keeps
CLASS_MAP = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}

# The direction a crossing is labelled with, keyed by the side the vehicle
# arrives on. Side A is always the positive side of a line drawn left to right
# while Side B is the negative side.
DIR_LABELS = {"negative": "A --> B", "positive": "B --> A"}

# How long the cooldown lasts in seconds. 
# This is 30 frames at 25 fps.
COOLDOWN_S = 1.2


def to_frames(seconds, fps):
    """
    Convert a duration into a whole number of frames for a given frame rate.

    Args:
        seconds (float): The duration in seconds.
        fps (float): The clip's frame rate.

    Returns:
        int: The number of frames that cover that duration.
    """
    return round(seconds * fps)


def load_yaml(path):
    """
    Load a YAML configuration file.

    Args:
        path (str): Path to the file.

    Returns:
        dict: The file's contents.
    """
    with open(path) as f:
        return yaml.safe_load(f)
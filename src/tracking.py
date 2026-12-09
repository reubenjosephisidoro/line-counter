"""
Detection and tracking with an Ultralytics YOLO model. `track_vehicles()` 
runs the detector and the tracker on one frame and returns plain dicts, 
so the rest of the system never touches Ultralytics objects. The tracker 
maintains its state inside the model between calls to `track_vehicles()` 
and each clip needs a fresh model from `load_model()`.
"""

from ultralytics import YOLO
from .config import CLASS_MAP

# The COCO classes the detector keeps (car, motorcycle, bus, and truck)
VEHICLE_CLASSES = list(CLASS_MAP)


def load_model(weights="yolov8m.pt"):
    """
    Load a fresh YOLO model for every clip. 

    Args:
        weights (str): Path/name of the model weights.

    Returns:
        ultralytics.YOLO: The loaded model.
    """
    return YOLO(weights)


def tracker_file_for_fps(fps, tracker_files):
    """
    Choose the tracker config file that matches a clip's frame rate. Each 
    file sets `track_buffer` for one frame rate (25, 30, and 60), so it 
    always covers the same time in seconds. The frame rate is rounded, so 
    a 29.97fps clip uses the 30fps file and a 59.94fps uses the 60fps file.

    Args:
        fps (float): The clip's frame rate.
        tracker_files (dict): Tracker config path for each frame rate, such 
                              as {25: "...", 30: "...", 60: "..."}.

    Returns:
        str: Path to the tracker config file.

    Raises:
        KeyError: If there is no file for this frame rate, so the clip is
                  never run with a buffer made for that rate.
    """
    rate = round(fps)
    if rate not in tracker_files:
        raise KeyError(f"No tracker config for {fps} fps. "
                       f"Add one for {rate} fps to the tracker files.")
    return tracker_files[rate]


def _to_dicts(result, with_ids):
    """Convert one frame's YOLO result into one dict per box."""
    boxes = result.boxes
    detections = []
    for i in range(len(boxes)):
        detection = {"box": boxes.xyxy[i].tolist(),
                     "conf_score": boxes.conf[i].item(),
                     "cls_id": int(boxes.cls[i].item())}
        if with_ids:
            detection["track_id"] = int(boxes.id[i].item())
        detections.append(detection)
    return detections


def track_vehicles(frame, model, tracker_file, conf=0.25, agnostic_nms=True):
    """
    Detect and track the vehicles in one frame. Call it on consecutive 
    frames of a clip with the same model and tracker file, so track IDs 
    carry over from frame to frame.

    Args:
        frame (numpy.ndarray): One video frame in BGR, as OpenCV reads it.
        model (ultralytics.YOLO): A model from load_model().
        tracker_file (str): Path to the tracker config file.
        conf (float): Boxes scoring below this are discarded.
        agnostic_nms (bool): If True, overlapping boxes suppress each other
                             across classes. One vehicle cannot keep two 
                             boxes with the same or different labels.

    Returns:
        tuple[list[dict], list[Results]]: A pair (detections, results).
                                          `detections` is a list of dicts, 
                                          one per tracked vehicle, with "box" 
                                          ([x1, y1, x2, y2] in pixels), 
                                          "conf_score", "cls_id" and "track_id". 
                                          It is empty when no vehicle is tracked 
                                          in the frame. `results` is the raw 
                                          Ultralytics output, kept for drawing 
                                          with its own `.plot()`.
    """
    results = model.track(frame,
                          classes=VEHICLE_CLASSES,
                          conf=conf,
                          agnostic_nms=agnostic_nms,
                          persist=True,
                          tracker=tracker_file,
                          verbose=False)

    # A frame with boxes but no tracked IDs does not have 
    # any tracks for counting so return an empty list
    if results[0].boxes.id is None:
        return [], results

    return _to_dicts(results[0], with_ids=True), results


def detect_vehicles(frame, model, conf=0.25, agnostic_nms=True):
    """
    Detect the vehicles in one frame, without tracking.

    Args:
        frame (numpy.ndarray): One video frame in BGR, as OpenCV reads it.
        model (ultralytics.YOLO): A loaded model.
        conf (float): Boxes scoring below this are suppressed.
        agnostic_nms (bool): If True, overlapping boxes suppress each other
                             across classes.

    Returns:
        list[dict]: One dict per detected vehicle, with "box", "conf_score",
                    and "cls_id".
    """
    results = model.predict(frame,
                            classes=VEHICLE_CLASSES,
                            conf=conf,
                            agnostic_nms=agnostic_nms,
                            verbose=False)
    
    return _to_dicts(results[0], with_ids=False)
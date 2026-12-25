"""
Facilitates the running of a whole clip.

`run_clip()` works in two modes and we pick one mode for each run:
    - Inference: runs the model and tracker on every frame. The detections
      can be saved with `save_detections()` and replayed later.
    - Replay: uses detections saved from an earlier inference run instead
      of the model. This is much faster, and gives the same detections and
      track IDs every time, so counting changes can be tested on their own.

Note: In replay mode with no output video, the clip isn't read at all, since 
the counters only need the saved detections from a previous run.
"""

import pickle
import time
import warnings

import cv2

from .analysis import FrameLogger
from .render import DebugOverlay
from .tracking import track_vehicles


def video_info(video_path):
    """
    Read a clip's width, height, frame rate, and frame count.

    The frame count comes from the file's metadata, which can be slightly 
    innaccurate, off by a few frames from the actual number that can be read.

    Args:
        video_path (str): Path to the clip.

    Returns:
        dict: "width" and "height" in pixels, "fps", and "frame_count".
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise FileNotFoundError(f"Could not open video: {video_path}")
    info = {"width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            "fps": cap.get(cv2.CAP_PROP_FPS),
            "frame_count": int(cap.get(cv2.CAP_PROP_FRAME_COUNT))}
    cap.release()
    return info


def save_detections(detections, path):
    """
    Save a run's detections to a pickle file for later replays.

    Args:
        detections (list[list[dict]]): One list of detections per frame, as
                                       returned by `run_clip()`.
        path (str): Where to save the file.
    """
    with open(path, "wb") as f:
        pickle.dump(detections, f)


def load_detections(path):
    """
    Load detections saved by `save_detections()`.

    Args:
        path (str): Path to the pickle file.

    Returns:
        list[list[dict]]: One list of detections per frame.
    """
    with open(path, "rb") as f:
        return pickle.load(f)


def run_clip(video_path, counters, model=None, 
             tracker_file=None, saved_dets=None, out_video=None, 
             log=False, conf=0.25, label="long"):
    """
    Run a clip through tracking (or replay), counting, and drawing.

    Pass `model` and `tracker_file` to run inference, or `saved_dets` to
    replay. The counters are updated in place, so their counts and crossings
    hold the results when this returns. Use `to_events()` to turn them into
    events.

    Args:
        video_path (str): File path to the clip.
        counters (list[LineCrossingCounter]): Fresh counters for this clip,
                                              from `build_counters()`.
        model (ultralytics.YOLO): A fresh model from `load_model()`. Needed
                                  for inference, not used for replay.
        tracker_file (str): Tracker config file for this clip's frame rate,
                            from `tracker_file_for_fps()`. Required for
                            inference.
        saved_dets (list[list[dict]]): Detections from an earlier run with one
                                       list of dicts per frame. Passing these 
                                       enables replay mode.
        out_video (str): Where to write the annotated video. If None, no
                         video is written.
        log (bool): If True, record every detection with a `FrameLogger`.
        conf (float): Confidence threshold for inference.
        label (str): The box label style passed to `draw_detection()`:
                     "long", "short", or None. Defaults to "long".

    Returns:
        tuple[list[list[dict]], FrameLogger]: A pair (detections, logger).
                                              detections holds the
                                              detections used on each frame,
                                              ready for `save_detections()`.
                                              logger is None unless `log`
                                              is True.
    """
    replay = saved_dets is not None
    if not replay and (model is None or tracker_file is None):
        raise ValueError("Pass model and tracker_file to run inference, "
                         "or saved_dets to replay.")

    info = video_info(video_path)
    print(f"Mode: {'replay of saved detections' if replay else 'model inference'}")
    print(f"(W, H): ({info['width']}, {info['height']}), "
          f"fps: {info['fps']:.2f}, frames: {info['frame_count']}")

    logger = FrameLogger(counters) if log else None
    all_dets = []
    unique_ids = set()
    start = time.time()

    overlay = DebugOverlay(counters, info["fps"], label=label) if out_video is not None else None

    # A replay without an output video does not need the frames themselves
    read_video = not replay or out_video is not None
    cap = cv2.VideoCapture(video_path) if read_video else None
    writer = None
    if out_video is not None:
        writer = cv2.VideoWriter(out_video, cv2.VideoWriter_fourcc(*"mp4v"),
                                 info["fps"], (info["width"], info["height"]))

    if replay and not read_video and len(saved_dets) != info["frame_count"]:
        warnings.warn(f"{len(saved_dets)} saved frames vs {info['frame_count']} "
                      f"frames in the clip's metadata. The metadata can be off by "
                      f"a few frames, so this may be harmless.")

    try:
        frame_number = 0
        while True:
            # Stop at the end of the video OR of the saved detections
            if replay and frame_number >= len(saved_dets):
                break
            frame = None
            if read_video:
                ok, frame = cap.read()
                if not ok:
                    break

            if replay:
                detections = saved_dets[frame_number]
            else:
                detections, _ = track_vehicles(frame, model, tracker_file,
                                               conf=conf)

            all_dets.append(detections)
            unique_ids.update(int(d["track_id"]) for d in detections)

            for counter in counters:
                counter.update(detections, frame_number)

            # Log after the counters have been updated for this frame, so each
            # row records the vehicle's side as of this frame, not the last one
            if logger is not None:
                for detection in detections:
                    logger.log(frame_number, detection)

            if writer is not None:
                overlay.draw(frame, detections, frame_number)
                writer.write(frame)

            frame_number += 1
            if frame_number % 200 == 0:
                print(f"{frame_number}/{info['frame_count']} processed")

        # When reading the video, compare the saved detections with the frames
        # that was actually read. If the detections ran out first, check whether 
        # the video still has remaining frames.
        if replay and read_video:
            frames_left = frame_number == len(saved_dets) and cap.read()[0]
            if frame_number < len(saved_dets) or frames_left:
                more_or_fewer = "more" if frames_left else "fewer"
                warnings.warn(f"The video has {more_or_fewer} frames than the "
                              f"{len(saved_dets)} saved frames. The saved "
                              f"detections may be from a different clip.")

    finally:
        if cap is not None:
            cap.release()
        if writer is not None:
            writer.release()

    elapsed = time.time() - start
    print(f"Total unique IDs: {len(unique_ids)}")
    print(f"Duration: {elapsed:.1f}s, "
          f"processing fps: {frame_number / max(elapsed, 1e-9):.1f}")

    return all_dets, logger
**This log is for my personal reference but I placed it here because it will show the actual process of completing the project (even though it's messier than the README)

## *Last Update: 2026-12-24*

### DONE

- Ran the official evaluation in `8-counting-evaluation` on all four eval clips, using the `src` tagged `eval-v1`
  - Each clip was run once with the model. Nothing was changed between clips or after seeing any result
  - Ultralytics was pinned to 8.4.248 (the version used since notebook 5) and its version printed in the notebook
- Set the accuracy targets per line instead of per clip, before running any eval clip and added this to `SPEC.md`
  - Each line's count is what a real user would rely on. Per-clip totals can hide a bad line. 
    - For instance, one line overcounts while the other undercounts.
  - A line is only assessed against the targets if it has at least 50 true crossings. Every eval line had more than 50
- Wrote down the hand-counting rules before counting:
  - Count every vehicle that physically crosses the line, including ones that were never detected
  - Ignore the count panel, labels, and line highlights while counting
  - A vehicle with a split or merged box still counts as one vehicle
  - For vehicles stting on the line at the start or end of the clip, count them only if their dot crosses during the clip
- Hand counted on the debug videos
- Labeled every phantom and miss in an error table per clip: 
  - Columns includes line, vehicle ID (missing as `<NA>`), start and end frame, type, and cause
  - Frame ranges are estimates for vehicles hidden during the crossing
- All 8 lines met both targets:
  - `eval_overhead_heavy_01`: outgoing 2.9% NCE / 2.9% GER; incoming 0.3% / 1.5%
  - `eval_overhead_medium_01`: incoming 0.0% / 1.5%; outgoing 2.2% / 2.2%
  - `eval_roadside_medium_01`: incoming 0.0% / 2.3%; outgoing 2.9% / 8.7%
  - `eval_roadside_medium_02`: incoming 2.1% / 6.2%; outgoing 2.6% / 2.6%
  - All clips: 36 errors (11 phantoms, 25 misses) out of 1208 true crossings, 1.2% NCE and 3.0% GER
  - Added 95% Wilson confidence intervals for each line's GER as additional context (not used for determining pass or fail)
- Added a `label` option to `render.py`, which determines the label detail to show
  - "long" (show track ID, class, confidence, and sides), "short" (show only track ID and sides), or None (no box label)
  - `draw_label()` builds and draws the label from the chosen details.
  - `run_clip()` takes a `label` argument and passes it to `DebugOverlay`. 
    - It defaults to "long", so code that doesn't pass it draws exactly what the eval videos showed
- Committed the `render.py` and `pipeline.py` changes, tagged as `v1.1`

### STILL BROKEN

- The re-rendered debug videos (with short labels) have not been made yet
  - The original debug videos label every box with its track ID, class, confidence score, and side of each line. 
  - In heavy traffic, these labels pile up and cover the vehicles, which made hand counting `eval_overhead_heavy_01` harder
  - The re-rendered videos replay the same saved detections but with shorter labels (track ID and sides only), so they are easier to watch. 
  - Note that only the drawing changes, the counts stay identical to the evaluation.
- The 30 fps tracker file uses `track_buffer=75` (2.5 seconds) instead of 72 (2.4 seconds). Kept for now but the reason wasn't recorded
- `ObjectCounter` baseline not done.
  - Planning to run the eval clips through Ultralytics' `ObjectCounter` and Supervision's `LineZone` in `9-counting-baselines` 
  - The same settings will be used as much as possible. 
    - Use the same detector, confidence threshold, lines, and tracker settings.
    - Then, score them against this evaluation's true crossings. 
- Denied crossings are only available through a workaround in notebook 8 (`get_denied_crossings()`), not exported by `counting.py`
- No unit tests, database, dashboard, or Docker setup yet

### LEARNINGS

- An ID transfer can cause both a miss and a phantom. 
  - A hidden vehicle's crossing is missed, but another vehicle past the crossing can inherit its ID and be counted again
- A denied crossing is not an error by itself. It only matters if that vehicle was never counted, which makes it a miss
- Counting while relying on the debug video's annotations can potentially bias the hand count toward the system's answer
  - For instance, a vehicle the system has missed did not trigger a line highlight or count change, so it was not noticed. 
  - This is why the hand-counting rules say to count every vehicle that physically crosses, and to ignore the count panel and highlights
- A confidence interval shows how much to trust a score. It is not the score itself. 
  - With 103 crossings, the 8.7% GER line's interval was 4.7% to 15.8%, so it is not clear if the true population GER is under 10%. 
  - With 1208 crossings, the overall interval was much narrower (2.2% to 4.1%)
- A segment check (only counting crossings within the line's ends) would have solved the original cross-lane problem without defining zones. 
  - However, the zones still allowed us exclude areas and gate where sides are tracked
  - Still, a segment check (like what `ObjectCounter` implements) could be a simpler option in a future version

### FOR THE NEXT SESSION

- Re-render the four debug videos with short labels from the saved detections 
  - Check that their events match the evaluation's, and link them in notebook 8
- Start the baseline comparisons with Ultralytics' `ObjectCounter` and Supervision's `LineZone`
  - Check the system's performance against these two off-the-shelf counting tools
- Ship the project with: 
  - A single command to process a clip, 
  - An SQLite database
  - Streamlit dashboard 
  - Docker
  - README with a short demo recording


## *Last Update: 2026-12-18*

### DONE

- Finished the `src` modules the evaluation will run. This commit adds `render.py`, `analysis.py`, and `pipeline.py`. 
  - It also includes updates on the modules `config.py`, `geometry.py`, `counting.py`, and `tracking.py` from the last commit
- Added `render.py` for drawing annotations and a counting panel on the output videos
  - Split the old `draw_annotations` into `draw_lines()`, `draw_detection()`, and `draw_counts()`. 
    - `DebugOverlay` calls all three, replacing `draw_annotations()`
  - Line and box thickness, text size, and spacing are set for 1080p and scaled to each frame's resolution in `_style()` 
    - This allows drawings to look about the same on 720p, 1080p, and 4K clips
  - Made boxes and labels smaller (box thickness 2 and label scale 0.4 at 1080p), because bigger labels were covering the vehicles
  - The count panel is now semi-transparent (the video behind it is dimmed to 45% brightness) instead of being solid black
  - Each count row shows the line's total and its count per direction, using shortened direction labels (`A->B` and `B->A`)
- Added a debug mode to the drawings, handled by the `DebugOverlay` class in `render.py`
  - Each vehicle inside a counting zone has an anchor dot at the bottom center of its box. Its color shows the crossing state:
    - White -- no crossing in progress
    - Orange -- crossed and waiting for `hys_n` sightings. It leaves one orange trail dot per sighting
    - Green -- crossing confirmed and counted
    - Red -- crossing confirmed but denied by the cooldown
  - Green or red lasts 1.2 seconds after confirmation, while the vehicle leaves dots in that color. 
    - The orange trail also stays within that duration 
    - After 1.2 seconds all trails disappear and the dot goes back to its neutral color (white)
  - A vehicle's dot and trails are only drawn on frames where that vehicle is detected
    - If a detection drops out or occluded, then its trail will not show, reappearing only once the detection reappears 
  - If a vehicle crosses back before `hys_n` sightings, the crossing is cancelled and the dot goes back to white
  - If it crosses back during its green or red run (after being confirmed), the old trails disappear and a new crossing starts
  - If a vehicle has states on more than one line, the most recent state will be considered. On a same-frame tie, green wins
  - The counting lines are now light gray with a black outline (previously red). 
  - For `FLASH_S` (0.3 seconds) after a crossing is confirmed, the line flashes a green color (counted) or red (denied) drawn twice as thick
  - The count panel now starts with a clock row (as `h:mm:ss.s` and the frame number) and ends with a one-line legend of the dot colors
- Corrected the `study_eval_overhead_medium_01` setup numbers (outgoing line) after the debug overlay showed a wrong-way event in detail
  - At frame 6879, a split detection places a second box (ID 2423) on the front of a car (ID 2417), and it's already past the outgoing line
  - 2417 disappeared and 2423's remained but its anchor jumped back across the line. That was counted as a B->A crossing (phantom count)
  - The car then crossed A->B under ID 2423 within the cooldown so that crossing was denied, and the car's real crossing was not counted (miss)
  - Outgoing is now 1 phantom and 2 misses (was 0 and 1). GER increased from 0.8% to 2.4% for that line and 0.7% to 1.4% for the clip. 
- Added `analysis.py`
  - `FrameLogger` records every detection on every frame. It uses the counters' `confirmed_sides` to record sides
  - `get_span` became `crossing_runs()`, which is a standalone function (instead of a `FrameLogger` method) that takes the log table 
  - `get_scores()` raises a warning instead of simply printing when there is a discrepancy
- Added `pipeline.py`
  - `run_clip()` replaces `process_clip`. It runs either model inference or a replay of saved detections
  - The output video is optional. A replay with no output video does not read the video at all, 
    - Counts-only replays, without writing to an output container, are much faster
  - Added `video_info()`, `save_detections()`, and `load_detections()`
  - Checks that the saved detections match the clip's number of frames. 
    - When the video is read, it compares the saved detections against the frames that are actually read. 
    - When the video is not read, it falls back to the frame count in the file's metadata
  - When writing an output video, `run_clip()` creates one `DebugOverlay` instance per clip, using it to draw on each frame
- Updated `counting.py`. Events still use the crossing frame but each crossing record now keeps these two: 
  - `flip_frame`, which is the frame where the vehicle was first seen on the new side
  - `confirmed_frame`, which is the frame the crossing was confirmed.   
  - Each `pending` crossing now keeps a `trail` of its anchor points, one per sighting on the new side
  - Added `outcomes`, which records every confirmed crossing, whether counted or denied by the cooldown, with its anchor trail included. 
    - Before this, denied crossings were not recorded anywhere
- Created notebook 7 to check outputs generated by runs using `src` against notebook 6's code before the eval
  - Replayed the saved study clip detections using a copy of the notebook 6 counting code and via `src`
  - Compared the events of both the notebook's code and `src` with an outer merge on line, vehicle ID, frame number, direction, and class
  - All four study clips matched with no differences
  - Notebook 6 code maintained the cooldown of 30 frames on the first three study clips (at 25-30 fps) 
    - It used `to_frames(1.2, fps)` (72 frames) on the 60 fps `study_eval_roadside_medium_02` final clip. 
  - The `src` runs were set to the same cooldowns as the notebook 6's code so only the code was being compared
- Also replayed each study clip through `src` but with an output video. This is to check the drawings at different resolutions and frame rates
- The eval notebook will be `8-counting-evaluation`, since notebook 7 is now the `src` check
- `FrameLogger` now writes "N/A" for a line ID whenever the vehicle's anchor point is outside that line's counting zone
  - Just like how it will write "N/A" when the counter has not seen the vehicle before
  - Vehicles leaving the zone kept their last side in the log, So before this update, `get_span()` counted those frames as sightings
  - That can make `count` (M candidates) higher than the sightings the counter will actually consider
    - The counter ignores vehicles outside its zone, so those sightings will not count toward `hys_n`. 
    - For example, at `hys_n=6`, a vehicle seen 4 times inside the zone and 3 times outside it is not going to be confirmed as a crossing. 
      - The counter only sees 4 sightings, while M = 7 and `hys_n=6`
  - M is meant to act as a ceiling for `hys_n`, so it has to count only what the counter will consider

### STILL BROKEN

- Notebook 7 tested only counting and drawing. Detection and tracking in `src` have not been run on eval clips (real footage) yet. 
  - That will happen in the eval notebook `8-counting-evaluation`
- There is still no tracker config file for 24 fps (not a priority since there is currently no 24 fps in the eval clips)
- No evaluation tests yet (to be done in the next session)

### LEARNINGS

- Comparing actual events shows actual differences as opposed to comparing totals, which may not not. 
  - For instance, a dropped crossing and an extra one cancel out in the totals, which is the same way they cancel out in the net count error
- `cv2.VideoWriter` does not seem to raise an error when it cannot write. It just writes nothing if the folder or path does not exist
- OpenCV line, box, and text thickness (and it turns out dot radius) have to be whole numbers, but the font scale can be a decimal
- Reminder: M has to come only from sightings inside the counting zone, since those are the only ones the counter uses toward `hys_n`. 
  - A vehicle still detected after leaving the zone remains on the correct side, but those sightings cannot count for `hys_n`
- Drawing that depends on earlier frames (like the green and red trails after a confirmation) needs a class that keeps state between frames. 
  - A plain drawing function only sees the current frame

### FOR THE NEXT SESSION

- Tag this commit `eval-v1`
- Run `8-counting-evaluation` on each eval clip once. Hand count, label each phantom and miss, compute scores, then record each error's cause
- Decide whether the targets apply per clip or per line


## *Last Update: 2026-12-09*

### DONE

- Rebuilt `src` following the notebook code so the eval notebook can import the exact code that the evaluation will run. 
- This commit includes `config.py`, `geometry.py`, `counting.py`, `tracking.py`, and an empty `__init__.py`
- `render.py` (for drawing functionalities) is still being worked on and is not in this commit
- Added `config.py` for settings that do not change between clips
  - Has `CLASS_MAP`, `DIR_LABELS`, and `COOLDOWN_S = 1.2`, which is the fixed cooldown in seconds.
  - `to_frames()` converts seconds into number of frames (based on a clip's fps), so `cooldown` is no longer a raw frame count
  - `load_yaml()` for reading the config files
- Added `geometry.py` with `anchor_point()`, `side_of_line()`, `make_zone()`, and `point_in_zone()`
  - `counting.py` and the drawing module would both call these same functions, so both modules always agree on:  
    - Which side of a line a vehicle is on (its sign)
    - Whether it is inside a counting zone
- Updated `LineCrossingCounter` in `counting.py`
  - It now raises `ValueError` on 
    - A line drawn right to left 
    - A zone with fewer than 3 points 
    - and `hys_n` below 1, instead of running with them 
  - Track IDs and class IDs are stored as `int` (the notebooks stored them as `float`)
  - Added `build_counters()` for creating one counter per line from a clip's YAML entry, with `cooldown` set from `COOLDOWN_S` and the clip's fps
  - Added `to_events()` to turn each counter's crossings into events (as established in `SPEC`), sorted by frame number
- Updated `tracking.py`
  - `load_model()` loads a fresh YOLO model to be used for each clip, since the tracker keeps its tracks and IDs inside the YOLO model
  - `track_vehicles()` and `detect_vehicles()` turn each frame's detection into a plain dict, so counting don't depend on Ultralytics objects. 
  - `track_vehicles()` also returns the raw Ultralytics results for drawing using its own `.plot()`

### STILL BROKEN

- `src` is not finished. `render.py`, `analysis.py`, `pipeline.py`, and `setup_tools.py` are still to be created
- The new `src` code has not been run on real footage yet. 
  - Replaying the saved study clip detections with them is the check showing it gives the same events as in the `counting-study-eval` notebooks
- There is no tracker config file for 24 fps. A 24 fps clip (reported as 24.00007 in one clip) would raise an error until we add one
- The overlay sizes of the drawings are fixed so labels looked too big on 720p and 1080p clips and were hard to read on 4K. 
  - This will be fixed in `render.py` by scaling every drawing size based on the clip's frame resolution

### LEARNINGS

- The numbered experiment notebooks (1 to 6) keep their own copies of the code, so their results can still be reproduced exactly as they were run
- Only the eval notebook (`7-counting-evaluation` to be added) imports from `src`, so the evaluation measures the code as it will be shipped
- Ultralytics uses `agnostic_nms=False` by default, so we must set our functions to `True` themselves of relying on the default
- `cv2.line` and `cv2.rectangle` only accept whole-number pixel coordinates. Float coordinates raise an error
- Overlay sizes (font size, padding, and lines) should scale with the frame's resolution instead of being fixed numbers. 
  - It turns out, this is the same approach Ultralytics uses in its own `plot()`

### FOR THE NEXT SESSION

- Finish `render.py`, then write `analysis.py`, `pipeline.py`, and `setup_tools.py` (including `scale_line`)
- Replay the saved study clip detections through `src` and compare the events with notebook 6 `counting-study-eval`. 
  - Note that we only compare the values because IDs are now `int` (previously `float`)
  - We might do this in a notebook 7 `counting-study-src-confirmation`
- Tag the commit `eval-v1` before running `counting-evaluation` on each eval clip once
- Decide whether the targets apply per clip or per line
- Update `SPEC.md`: remove direction accuracy and update the eval clip list (now 2 overhead and 2 roadside)


## *Last Update: 2026-11-28*

### DONE

- Planned the evaluation. 
  - Each eval clip gets its own study clip (footage from the same recording but outside the eval clip) for setting ideal lines, zones and `hys_n`. 
  - Each eval clip will then be run once. There will be no changes in the settings after the results are seen (this is for the next session)
- Cut study clips for all four eval clips: 
  - `study_eval_overhead_heavy_01` 
  - `study_eval_overhead_medium_01`
  - `study_eval_roadside_medium_01` (only 1:15 long, because the source recording is short) 
  - `study_eval_roadside_medium_02` (60 fps)
- Added `generate_detections` to make a tracked detection video of a study clip and save its detections for replays. 
  - Each annotated study clip output is used to find suitable counting lines, zones, and hysteresis M and N (`hys_n`) for the eval clip
  - This is similar to an operator first looking at past footage and drawing detections on objects prior to defining settings for that camera
  - `track_vehicles` now also returns the raw results for drawing (within `generate_detections`)
- Updated `draw_annotations`
  - Detections whose anchor points fall outside every counting zone are drawn as thin gray boxes with no label
  - The count overlay now has a background the fits the text
  - Note that the text and background styles, sizes, colors, or any overlay interface elements are not final and will change in the final interface
- Made `cooldown` and `track_buffer` follow each clip's frame rate
  - `cooldown = round(1.2 × fps)` and `track_buffer = round(2.4 × fps)`, so both cover the same time on every clip
  - `cooldown` is always 1.2 seconds while `track_buffer` is 2.4 seconds whether the clip runs at 25, 30 or 60 fps
  - One tracker config file per frame rate (25, 30 and 60 fps), since Ultralytics `model.track()` only reads tracker settings from a file
  - Dev clips are all 25 fps, so their settings and results are unchanged
- Replaced the per-line `directions` config in the YAML config file with a `DIR_LABELS` constant in the code
  - This is because labels are the same for every line. A positive crossing is always "B --> A" and negative "A --> B"
- Set up all four study clips (these are setup numbers, NOT EVAL RESULTS):
  - `study_eval_overhead_heavy_01`: moving the outgoing line further from the camera recovered 5 hidden cars and removed 2 split detections. GER 0.2%
  - `study_eval_overhead_medium_01`: GER 0.7%
  - `study_eval_roadside_medium_01`: incoming 18 of 18, outgoing 6 of 7 
    - Moving the outgoing line to catch that one vehicle would mean fitting it to one car rather than the road. 
    - We keep the line where most vehicles show a steady box
  - `study_eval_roadside_medium_02`: GER 4.1% (still below 10%)
- Wrote `counting_lines_eval.yaml` with the lines, zones and `hys_n=1` for all four eval clips (triggering this repo update)
  - Committed before running any eval clip, so the history shows every setting was fixed before system performance was measured on the eval clips
  - This means no setting can be changed after seeing eval results. This avoids leaking eval information, which can be used to improve the settings
  - All settings and final placements were set from the study clips
- Double-checked the eval lines and zones, then committed (including `counting_lines_eval.yaml`) before running any eval clip

### STILL BROKEN

- Trucks with trailers are still split into two or more boxes. All 4 phantoms on `study_eval_roadside_medium_02` were split detections
- Vehicles hidden behind other vehicles are still missed. This is more frequent on the roadside clips
- Motorcycles are still missed by the detector
- On `study_eval_roadside_medium_02`, a few large trucks close to the camera have boxes whose anchor points falls outside the incoming zone. 
  - It did not affect counting quality (these vehicles did not cause misses or phantom counts)
  - We have to accept this because the zone cannot be extended further past the road's median barrier
- The outgoing setup for `eval_roadside_medium_01` study clip relied only on 7 vehicles (1 of which is missed due to dropout)
- `src` still lags behind the notebooks

### LEARNINGS

- An eval clip only provides a fair score if we did not use it to tune anything
  - Watching the eval footage to see where the lanes are and how traffic behaves is okay
  - Watching how detection and tracking behave on the study clips (footage that does not overlap with the eval), is also fine
    - It's what the study clips are for
  - Any change made because of what we saw the system do on the eval clips (such as moving a line to avoid a spot where boxes flicker) is not acceptable
    - That counts as tuning on the eval data rather than measuring performance on unseen data
- Study clips play the role of the past footage a real operator would watch before setting up a new system for a camera
- Split detections happen mostly close to the camera. 
  - Moving a line further away removed them on one clip
  - But on another clip, they already appeared far from the camera, so moving the line wouldn't have helped and we left it where it was
- Settings counted in frames last less time at higher frame rates
  - At 60 fps, `cooldown=30` lasts only 0.5s and `track_buffer=60` lasts 1s. 
  - Compare that at 25 fps where `cooldown=30` lasts 1.2s and `track_buffer=60` lasts 2.4s
  - At higher frame rates, vehicles move less between frames, so an occlusion uses up the `track_buffer` faster (1s at 25fps vs 2.4s at 60 fps)
- A counting line measures the traffic at its location. A merge lane that joins further down the road is left out of the counting zone and the hand count
- Line-crossing counting tolerates ID switches. A vehicle may change IDs many times (before and after crossing), as long as exactly one ID crosses the line
- A 2025 paper on nonlinear count lines ([Machine Vision and Applications](https://link.springer.com/article/10.1007/s00138-025-01668-x)) places count lines automatically based on past tracks to avoid occlusion. 
  - This can serve as a reference resource for automatic line placement later

### FOR THE NEXT SESSION

- Decide whether the targets apply per clip or per line
- Build out `src` with the version of the code the evaluation will run 
- Run the eval notebook (`7-counting-evaluation`) on the code in `src` rather than its own copies 
  - This is so that the evaluation measures the system as it will be shipped
  - Run each eval clip once. Conduct hand counting, label events (misses and phantom counts), compute scores, and record each error's cause


## *Last Update: 2026-11-20*

### DONE

- Started the `counting-tuning-dev-clips` notebook for the remaining three dev clips
- Renamed `hyst_n` to `hys_n`
- Updated `process_clip` to either run model inference (and pickle the detections) or simply replay saved detections without the model. 
- Separated the annotation writing mechanism from `process_clip` into its own function `draw_annotations`
- Updated `draw_annotations` to also show each detection's confidence score in addition to track ID, class ID, and sign
- `event` class is now taken at the crossing frame (`flip_class` in `tentative_crossed`), not at the frame where `hys_n` is reached. 
  - Before this, a car/truck flicker could change the recorded class depending on `hys_n` (hysteresis N)
- Rewrote `get_span` to count sightings only for tracks that went through a fresh crossing first (was seen on the other side of the line first) 
- Added `get_scores` for displaying per-line and total net count error, gross error rate, phantom counts, and misses
- Renamed the config key `coords` to `line` and added `counting_zone` for each line
- Decided to drop direction accuracy as a metric. Only net count error and gross error rate remain
- Tuned all four dev clips. All meet the targets (net count error ≤ 5%, gross error rate ≤ 10%) for each line and each clip
  - `dev_overhead_heavy_01`: incoming `hys_n=11`, outgoing `hys_n=1`. GER 6.0%
  - `dev_overhead_heavy_02`: `hys_n=1` on both lines. NCE and GER 1.0%, the best clip so far
  - `dev_roadside_heavy_congest_01`: moved the incoming line closer to the camera, `hys_n=1` on both lines. GER 5.1%
- Compared runs by merging (outer join) their `event` lists instead of manually recounting the video by hand
- Added the `scratchpad.ipynb` notebook to gitignore

### STILL BROKEN

- Many vehicles with trailers are still detected as two or three boxes (split detection). This is the main source of phantom counts (detector-related issue)
- Vehicles hidden behind large trucks are missed entirely, especially in the far lanes of the roadside clip. Also saw one case of merged detection causing a miss
- Motorcycles are still missed by the detector. Higher `imgsz` and a low-confidence check have not been tried yet (to know if they are being detected at all) 
- `dev_overhead_heavy_01` incoming `hys_n=11` has no margin. The two fastest real cars were seen exactly 11 times after crossing
  - The actual M is 4, not 12. We did this deliberately to remove 7 phantom counts at the expense of 3 real crossings (improving gross error rate).
- Moving the roadside incoming line brought its NCE to 0%, but only because 3 phantoms cancel out 3 misses. GER did not improve

### LEARNINGS

- net count error can hide errors that cancel out. gross error rate adds up every phantom and every miss, so it is the more reliable number, especially for clip totals
- When the system total equals the true total, either the system counted perfectly or misses and phantoms are equal, cancelling out
- Direction accuracy turned out to be redundant. 
  - The cross-product already provides a real crossing with its actual direction and side, so wrong-direction events are always phantoms, which GER already counts
- A crossing is counted when its sightings on the new side reach `hys_n`, and the crossing frame counts as the first sighting
- M has to come from real crossings only, including vehicles whose ID was lost right after crossing (`span` cannot spot this and hysteresis ignores gaps anyway)
- Raising `hys_n` can reduce phantom counts but add misses. 
  - It only lowers GER if it removes more phantoms than real crossings, so the low-`count` crossings have to be checked in the video first if they are real or not
- Moving a counting line changes the true total.
  - A vehicle that is already past the old line when the clip starts can now cross the new line
  - OR a vehicle that reaches the old line cannot reach the new one before the clip ends
  - In both cases, vehicels are counted at one line position but not the other
- `CAP_PROP_FRAME_COUNT` comes from the file's metadata, which is not always the same as actual. 
  - One one clip (ffmpeg cut without re-encoding), `CAP_PROP_FRAME_COUNT` reported 2892 frames but only 2880 could be read
- Detector settings (model, input size, confidence threshold, and tracker algorithm) apply to the whole system. 
  - Only line coordinates, counting zone coordinates, `hys_n` and `cooldown` are set per clip
- Our targets hold up against published ones. 
  - For instance, a 5% NCE target matches the [Virginia DOT acceptance framework](https://vtrc.virginia.gov/reports/all-reports/26-r53/)
  - In addition, GER is stricter than the WAPE metric agencies use
    - WAPE adds up the error of each time interval (for example, every 15 minutes), so a phantom and a miss in the same interval still cancel each other out. 
    - Gross error rate, on the other hand, counts every phantom and every miss in the numerator, so nothing cancels.
- Side-view occlusion is a [known limit of a roadside camera position](https://link.springer.com/article/10.1007/s00138-025-01668-x). We can look into automatic line placement as later extension.

### FOR THE NEXT SESSION

- Decide whether the targets apply per clip or per line 
- Try a higher input size and the motorcycle low-confidence check, if at all, before the eval clips. 
- Move `hys_n` and `cooldown` into the config file
- Freeze the system and run the eval clips. Place lines and zones using the same rules, hand count, run once, label events


## *Last Update: 2026-11-14*

### DONE

- Completed the `counting-analysis` notebook on `dev_overhead_medium_congest_01.mp4` (first counting run through to a working setup)
- Defined the counting line config in `config/counting_lines.yaml`. One entry per clip, with the line ID (e.g., `incoming`, `outgoing`) as the key
- Settled with the cross product sign as the means to determine which side of the counting line a vehicle's anchor point is on
- Set the counting line conventions. All line vectors drawn left to right and A is always the positive side and B negative 
- For directions, `B --> A` positive (since A corresponds to positive) while `A --> B` negative
- Decided that the bottom-center of a detection box will serve as the anchor point that will cross-product with the corresponding line
- Built `LineCrossingCounter` in `src/counting.py`. Cross-product side test, per-direction counts, per-track `cooldown=30`, and events that adhere to `SPEC.md`
- The first counting run showed cross-lane contamination. Added region-gated counting (one ROI polygon per lane to be checked with `in_roi()` function)
- Built `FrameLogger` to record every detection on every frame into a DataFrame (frame number, `track ID`, `box (xyxy)`, `box_area`, anchor point, sign per line)
- Saved the tracked detections once (pickle) and added a replay path to `process_clip`, so counting changes can be tested without model inference. Replay reproduced the full run.
- Moved the drawing code out of `process_clip` into `draw_annotations()`
- Implemented hysteresis in `LineCrossingCounter` (`hyst_n`). A side flip must hold for `hyst_n` consecutive sightings before it is counted (event is logged at crossing frame)
- Moved the incoming line a short distance further from the camera to give vehicles more frames after crossing (M went from 4 to 6). 
- Set `hyst_n=5` for incoming and `hyst_n=4` for outgoing for `dev_overhead_medium_congest_01.mp4`
- Recorded the final result on this clip. Incoming 83 vs 81 by hand, outgoing 70 vs 71 by hand, with no wrong-direction counts

### STILL BROKEN

- Incoming is over by 2. An van with a trailer towing two cars was detected as separate boxes, and each box crossed and was counted
- Outgoing is under by 1. One motorcycle object was not able to be detected, so there is nothing to count
- Both are detector-side errors and cannot be fixed in the counting logic (only by changing or possibly tuning the detector)
- Congested lane cascading ID transfers are still present (tracker limitation), though the counting errors from this clip did not originate from them
- Settings are tuned on one dev clip only. The margin on the both lines is just one frame (inc: M=6, `hyst_n=5`, out: M=5, `hyst_n=4`)

### LEARNINGS

- The cross-product treats the counting line as infinite. This means a vehicle in another lane can change sides based on it. 
- A counting line needs an ROI (region of interest) gating to capture which vehicles belong to it
- A close system total can hide errors. The pre-hysteresis outgoing count was 72 vs 71, but it contained three different errors that nearly cancelled out
- Cooldown and hysteresis overlap but they still differ in purpose. Cooldown blocks repeat counts after a crossing is counted. 
- Hysteresis, on the other hand, stops a false flip from being counted in the first place
- Hysteresis alone fixed the occluded stationary truck (its box was pushed across the line but vanished before `hyst_n` sightings). 
- Box-change rejection was planned to be added but found unneccessary, at least on this clip
- `hyst_n` has a ceiling (M). This is the fewest frames a real vehicle is seen after crossing. M is different for each line.
- M has to be measured from a log taken from a run without hysteresis, to ensure signs flip exactly upon crossing
- A higher hysteresis N can remove real crossings. A van on the outgoing line was missed because its detection dropped out before `hyst_n`
- Placing the line close to the camera gives better detections at the crossing but has the downside of leaving fewer frames after it
- In earlier versions of `LineCrossingCounter`, a flip blocked by the cooldown will skip the side update and leave a stale side. 
- Upon modifying `LineCrossingCounter`, the side now updates whenever a flip is confirmed (`> hyst_n`), whether or not it is counted
- Inference is deterministic on the same hardware and settings (with same boxes and IDs every run). 
- Still, track IDs can change when tracker settings change, so problem vehicles are identified by position
  - I forgot to set `track_buffer=60` (from 30) during the first few runs so I reran and got different IDs paired to detections
  - While changing `track_buffer` renumbered the tracks, it did not change detections in all frames
- Model inference is the slow part of the pipeline. Counting logic can be replayed on saved detections in a fraction of the time

### FOR THE NEXT SESSION

- Start the `tuning-system-on-dev-clips` notebook for the remaining three dev clips
- For each clip, place the lines and ROIs, save the detections, measure M per line, set `hyst_n`, and repeat
- Record every run as one row in a results table (settings used and the resulting counts), then write a short summary once each clip is done
- Move the ROI polygons, `hyst_n`, and `cooldown` into the config file


## *Last Update: 2026-10-28*

### DONE

- Increased `track_buffer` from 30 (default) to 60 and ran the tracker on a moderate traffic clip, recorded findings.
- Decided to keep `track_buffer=60` as the working setting. No visible downside observed while providing imrovements in track maintenance
- Created `bytetrack_w_buffer60.yaml` config variant. Other than `track_buffer=60`, all parameters use default values
- Built `track_vehicles()` function in `src/tracking.py` (`tracking.py` renamed to `detection.py`). An interface for the counting logic to use
- Dropped `detection-notes.md` as redundant (observations are already recorded in the experiment notebooks)

### STILL BROKEN

- Congested lane cascading ID transfers persist at `track_buffer=60`. 
- The cascade is an IoU matching problem between active tracks, not a buffer timing issue. Could still be improved with ReID

### LEARNINGS

- Confirmed `track_buffer=60` helps with brief occlusions (track stays alive to reclaim its detection) but does not fix the congestion cascade
- An evidence of this is the 5% drop of unique IDs (from 348 to 331). Fewer tracks were lost and more vehicles kept their IDs through occlusion.
- Confirmed ghost tracks are not a concern for clips with overhead camera angles since vehicles enter and exit on separate lanes
- Most ID issues occur between live, overlapping tracks. The exception is track fragmentation, which is exactly what the longer buffer can help prevent
- We only tested `track_buffer=60` on an overhead angle with moderate-to-heavy traffic but roadside views with frequent occlusions should benefit as well.
- The default NMS IoU threshold of 0.7 should mean it is rare for NMS to suppress a vehicle's box during occlusion.
- For most cases, NMS will only suppress duplicate, different-class boxes on the same vehicle, instead of separate vehicles occluding each other.
- And if the occluded vehicle’s box does survive, it likely survives NMS too. 

### FOR THE NEXT SESSION

- Place counting line in the reliable detection zone and implement crossing logic
- Define the event schema and begin writing crossing events


## *Last Update: 2026-10-21*

### DONE

- Ran detector on full dev clips with class filter (vehicles only except bicycles) and `agnostic_nms=True`, produced annotated output videos
- Recorded processing speed on a single T4 GPU
- Completed experiment found in `detection-running-video-analysis` notebook 
- Documented detection instabilities (detection dropout, class oscillation, merged detections, duplicate different-class boxes, far zone issues)
- Decided to stick with COCO pretrained weights (no fine-tuning needed and detection quality is sufficient) for now. May tune the model later if needed 
- Decided to implement ByteTrack for tracking (via ultralytics built-in and no ReID). Not final as we might switch to an algorithm with ReID
- Documented ByteTrack default configs: `track_high_thresh: 0.25`, `track_low_thresh: 0.1`, `new_track_thresh: 0.25`, `track_buffer: 30`, `match_thresh: 0.8`
- Ran tracking on `dev_overhead_medium_congest_01.mp4` with `agnostic_nms=True` (Tracking experiment 1)
- Identified and documented ID transfers, cascading transfer effects, and detection merge + ID inheritance in congested lane
- Ran experiment 2: `agnostic_nms=True` vs `False` comparison. Unique IDs jumped from 348 to 470 (+35%) with it off.   
- Congested lane behavior identical whether agnostic NMS is enabled or not. Confirmed that `agnostic_nms=True` is the correct setting
- Ran Experiment 3: Confirmed track IDs are stable in the reliable detection zone for both incoming and outgoing lanes
- Built tracking instabilities reference table (for ID transfer, track fragmentation, ghost track, premature termination, cascading ID transfers)
- Updated `SPEC.md`: refined "Scene" conditions, "Known Limitations" with details specific to the tracker
- Set up output video hosting (unlisted YouTube links for notebooks) and added Drive link in README for dev clips

### STILL BROKEN (FIX IN PROGRESS)

- Congested lane cascading ID transfers remain a known tracker limitation because IoU-based matching cannot reliably distinguish tightly packed vehicles. 
- Not fixable by tuning detection as it is a tracker-side problem. Could be improved with a change in tracker that employs ReID

### LEARNINGS

- `new_track_thresh: 0.25` matches `conf=0.25`, so that every detection surviving the confidence score filter is immediately assigned a track ID
- `track_high_thresh: 0.25`, intentionally lower that the paper's τ=0.6 can effectively reduce the two-pass design to a single pass
- The reliable detection zone (close to the camera forward mid-frame) produces stable tracking. 
- This reinforces the reliable zone as the ideal region for positioning the counting line since it is where detection and tracking are most trustworthy.
- ID transfers are one-directional (vehicle A’s ID is transferred to B). True ID swaps (A and B exchange IDs) were not observed
- Cascading ID transfers happen when one bad IoU match propagates through the Hungarian algorithm, which conducts global assignments. Each wrong pairing can distort the rest
- Setting `agnostic_nms=False` provided no meaningful improvement in maintaining tracks through congestion and in general
- Detection quality remains reliable. As mentioned, performance decline in congestion is a tracker-side problem.
- Outgoing vehicles entering the view often start with oversized bounding boxes that are corrected just after a few frames

### FOR THE NEXT SESSION

- Run tracking on all dev clips and compare behavior across different traffic densities
- Determine and implement crossing logic then place the counting line


## *Last Update: 2026-10-11*

### DONE

- Cut 4 dev clips (two more than the initial planned): 2 overhead-heavy, 1 overhead-medium w/ congestion, 1 roadside-heavy w/ congestion
- Set up Kaggle notebook (T4 GPU) with ultralytics for detection work
- Chose YOLOv8m as working model. T4 has 16GB VRAM, medium is the accuracy-speed sweet spot
- Ran detector on sampled frames across all 4 dev clips, observations recorded in `detection-per-frame-analysis` notebook
- Tested confidence thresholds at 0.1, 0.25, 0.5, 0.8 — settled on 0.25 as starting threshold (revisit after tracker)
- Note: no hallucinations observed at 0.25 across all dev clips
- Identified different-class duplicate box pattern (truck/car, bus/truck overlaps on same vehicle)
- Decided which COCO class IDs to keep [car(2), truck(7), bus(5), motorcycle(3)]. Filtering the next round of detections

### STILL BROKEN (FIX IN PROGRESS)
- None for now

### LEARNINGS
- Detection quality degrades with distance consistently across all dev clips
- The reliable zone (detection zone boundary) is roughly mid-road forward
- Misclassifications cluster at greater depth where vehicles are smaller and less distinct
- False positive = box on a non-vehicle (relative to our task).
- Misclassification = real vehicle, wrong label.
- Hallucination = box on literally nothing
- NMS is per-class by default. Overlapping boxes of different classes both survive, risking double-counts at the tracker. agnostic_nms=True should resolve this
- COCO has no "van" class. Vans get labeled car or truck depending on angle
- Confidence threshold and class filtering solve different problems. 
- Threshold removes hallucinations, filtering removes correctly-detected non-vehicles

### FOR THE NEXT SESSION
- Apply vehicle class filter (car, truck, bus, motorcycle)
- Run detector on full dev clip, produce output video with bounding boxes
- Record processing speed (FPS on T4)
- Make decision whether to fine-tune YOLOv8m on our own dataset or stick with the COCO pretrained weights as-is.


## *Last Update: 2026-09-09*

### DONE
- Wrote SPEC.md detailing the planned output schema, accuracy targets, operating conditions, out-of-scope items, and what a "finished project" means
- Set up repo structure with config, src, data, notebooks, outputs, tests
- .gitignore in place before first commit covering video files, model weights, db, venv
- Created venv on Python 3.12
- Defined what light, medium, heavy traffic conditions are for reporting accuracy under these conditions (see SPEC.md) 
- Installed ffmpeg binary and added to PATH
- Installed yt-dlp and downloaded a full traffic footage camera playlist
- Reviewed all traffic footage videos to extract ~4 minute clips to be used in evaluation
- Quick hand-count on each 4-minute timestamp intervals just to gauge traffic density and label the eval clips (light, medium, or heavy traffic)
- Settled with 4 clips in total. 3 overhead camera angle (low, medium, and heavy traffic) and 1 roadside angle (low or medium traffic)

### STILL BROKEN (FIX IN PROGRESS)
- Nothing for now

### LEARNINGS
- Event-based counting (one row per crossing) dictates the whole design (database, API, dashboard, and counting logic). 
- The configurable dead zone/hysteresis will prevent phantom counts caused by jittering detection boxes
- ID swaps (when two objects get too close to each other) are harmless for totals but they corrupt per-direction accuracy
- Ground truth for this project is hand-counting. No complex annotations required (e.g., bbox annotating)
- If we pick a clip with roadside camera angle + heavy traffic condition, it will be difficult to tell which condition (angle or traffic volume) caused an accuracy drop.
- Eval clips must be separate from dev clips (same leakage principle as with typical train/test split)
- With camera perspective, a single horizontal line provides different effective depth for each direction. 
- With two lines, we can place each at an optimal location for each direction (incoming and outgoing have two separate lines).

### FOR THE NEXT SESSION
- Find a low-traffic segment and a congestion segment for dev clips
- Film own footage if time and location allow
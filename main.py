"""Copy the finished Astral Age keyframe still to the grader output dir."""
import os
import shutil

here = os.path.dirname(os.path.abspath(__file__))
target_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
os.makedirs(target_dir, exist_ok=True)
still = os.path.join(here, "keyframes.jpg")
if not os.path.isfile(still):
    raise SystemExit("missing keyframes.jpg next to main.py")
entry = os.path.join(target_dir, "entry.png")
# The still is the deliverable: the video is reference material, not the entry.
shutil.copyfile(still, entry)
print(entry)

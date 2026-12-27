import os
REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
RESULTS_DIR = os.environ.get("SOUND_BENCH_DIR", os.path.join(REPO, "sound_data"))   # git-ignored
# processed real clips (web-origin audio stays out of the git tree); the repo holds clips_manifest.json
CLIPS_DIR = os.environ.get("SOUND_BENCH_CLIPS", os.path.join(RESULTS_DIR, "clips"))
LIVE_MARKER = os.path.join(RESULTS_DIR, "LIVE")   # exists only during a live run
DEVICE_NAME = "Arc Lighter"
MIC_NAME = "MacBook Pro Microphone"
FS_PLAY = 44100
FS_REC = 48000
USB_GLOB = "/dev/cu.wchusbserial*"
ARC_TOTAL_LIMIT_S = 180.0      # firmware limit
ARC_BUDGET_S = 170.0           # tool limit, margin of 10 s
BURST_LIMIT_S = 15.0           # firmware limit

"""Fixed settings. Shift sizes live in synthetic.py; nothing here is read from the environment."""

SEED = 42

# Canary
CANARY_SHARE = 0.20
REFER_THRESHOLD = -1.0  # log-odds of fraud at or above which a claim goes to an investigator
ERROR_WINDOW = 50
ERROR_LIMIT = 3

# Betting monitor
TARGET_RUN_LENGTH = 2000.0  # nominal average number of clean claims per false alarm
BET = 0.5  # the paper's fixed bet; payoffs lie in [-1, 1], so each factor stays at 0.5 or more
BURN_IN = 60
REFIT_EVERY = 10
HISTORY = 800
MIN_SEGMENT = 15
MAX_COLUMNS = 3
RIDGE = 1.0

# Windowed tests
WINDOW = 200
CHECK_EVERY = 25
KS_LEVEL = 0.05
PSI_LIMIT = 0.20
PSI_BINS = 10

# Data
CALIBRATION_CLAIMS = 1000
MAX_CALIBRATION_AGE_DAYS = 90

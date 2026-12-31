"""Fixed settings. Nothing here is read from the environment."""

SEED = 42

# Cache
DIMENSIONS = 256
FIXED_THRESHOLD = 0.90
ADMIT_BELOW = 0.90  # a confirmed answer is stored again only if the note adds some variety

# Error budget: wrong cached answers as a share of all requests
BUDGET = 0.02

# Controller, values from the paper's Table 4
BINS = 48
BINS_PER_DECADE = 12
LOWEST_EXPONENT = -4
CONTROL_EVERY = 100
AUDIT_RATE = 0.2
TARGET_SHARE = 0.75
BOUND_WIDTH = 1.5
PRIOR_STRENGTH = 4.0
MAX_OPENING_STEP = 3
RECENCY = 3000.0
LEDGER_HORIZON = 1500.0
LEDGER_CLIP = (0.25, 1.0)
SCALE_CLIP = (0.2, 50.0)
REFIT_GROWTH = 0.1

# Error curves. The paper gives no values for these; the first two were picked on validation streams.
MIN_CURVE_LABELS = 15
CURVE_PESSIMISM = 0.0  # standard errors
CURVE_LABELS = 200
POOLED_LABELS = 3000
CURVE_RIDGE = 0.05
# The per-query arm has no controller behind it, so its curves stay cautious.
PER_QUERY_MIN_LABELS = 5
PER_QUERY_PESSIMISM = 1.0

# Pipeline
CODER_ATTEMPTS = 2
CODER_ERROR_RATE = 0.015
MAX_NOTE_CHARS = 2000

# Unit economics. The price is an assumption used only to turn tokens into money.
PRICE_PER_1K_TOKENS = 0.01
PROMPT_OVERHEAD_TOKENS = 600  # instructions and code list sent with every note
BURN_WINDOW = 500
BURN_ALERT = 1.0

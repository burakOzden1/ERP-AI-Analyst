"""ERP AI Analyst: synthetic ERP data, star schema, analysis and AI-written reports."""

import os

__version__ = "0.1.0"

# The math libraries reserve memory for every CPU core as soon as they are imported: 1.5 GB on a
# 22-core PC, against 0.3 GB with two threads and the same run time. Must be set before numpy loads.
for _name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ.setdefault(_name, "2")

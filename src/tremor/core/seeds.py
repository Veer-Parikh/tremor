"""Deterministic seeding (N2). Call once per entry point."""

from __future__ import annotations

import os
import random

import numpy as np


def set_global_seed(seed: int) -> np.random.Generator:
    """Seed stdlib + numpy and return a Generator to pass explicitly to code that needs one."""
    os.environ["PYTHONHASHSEED"] = str(seed)
    random.seed(seed)
    np.random.seed(seed)  # legacy global state, for third-party libs that still use it
    return np.random.default_rng(seed)

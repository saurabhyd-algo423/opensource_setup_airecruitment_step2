"""
Evaluation-specific tuning knobs that don't belong in the global config.py
(they only affect the LLM calls made during scoring, not the shared client
itself). Same env vars, same defaults as before.
"""
import os

TEMPERATURE = float(os.getenv("TEMPERATURE", 0.7))
MAX_TOKENS  = int(os.getenv("MAX_TOKENS", 2000))
PDF_OUTPUT_DIR = os.getenv("PDF_OUTPUT_DIR", "reports")

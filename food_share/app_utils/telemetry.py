# app_utils/telemetry.py
import logging

def setup_telemetry():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )

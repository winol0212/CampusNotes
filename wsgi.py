"""Production entry point (e.g. Render): initialise the demo DB, then serve."""
from app import app, init_db

init_db()

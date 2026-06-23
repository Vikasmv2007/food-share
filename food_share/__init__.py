# food_share/__init__.py
from google.adk.apps import App
from .agent import root_agent

app = App(name="food_share", root_agent=root_agent)

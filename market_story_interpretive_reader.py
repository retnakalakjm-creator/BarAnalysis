"""Opt-in presentation adapter for the accepted MP-03 narrative."""
import market_story_interpretive as narrative


def install_interpretive_reader(flask_app):
    """Install before serving. Does not change capture, storage or engine rules."""
    flask_app.extensions["story_presentation"] = (
        narrative.render, narrative.validate, narrative.VERSION)

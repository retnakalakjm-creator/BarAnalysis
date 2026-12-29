"""Explicit opt-in adapter for MP-05."""
import market_story_structured as story


def install_structured_reader(app):
    app.extensions["story_presentation"] = (story.render, story.validate, story.VERSION)
    app.extensions["story_interpretation"] = lambda f, v: story.interpret(f, v, replay_verified=True)

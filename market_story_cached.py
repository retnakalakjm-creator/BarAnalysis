"""Opt-in Market Story adapter. No changes to the default reader or engine rules."""
from verified_state_reuse import get_state_on


def capture_story_cached(connection, symbol, cutoff, cache_path):
    """Use the same read snapshot for the fingerprint, metrics and audit."""
    import app as application

    _, events, _, _ = get_state_on(connection, cache_path, symbol, cutoff)
    facts = application.compute(symbol, cutoff, db=connection)
    facts["story_evidence"] = application.story_evidence(
        symbol, cutoff, facts, db=connection, lifecycle_events=events)
    return facts


def install_verified_reader(flask_app, cache_path):
    """Install before serving requests. The caller supplies a dedicated sidecar."""
    get_db, _ = flask_app.extensions["grounded_capture"]

    def capture(connection, symbol, cutoff):
        return capture_story_cached(connection, symbol, cutoff, cache_path)

    flask_app.extensions["grounded_capture"] = (get_db, capture)

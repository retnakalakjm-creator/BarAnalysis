"""Test-only structured provider replies; never contact a provider."""
def text(value):
    return value + ' Test-only complete fixture.' * 8

def reply(value):
    return ('groq', {'choices': [{'message': {'content': text(value)}, 'finish_reason': 'stop'}], 'usage': {}})

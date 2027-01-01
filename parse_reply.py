"""Strict response parser from the original backend."""
import json

def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError('Duplicate JSON field')
    return data


def _nonfinite(token):
    raise ValueError('Non-finite numeric constant')


def _load(raw):
    return json.loads(raw, object_pairs_hook=_unique, parse_constant=_nonfinite)


def parse_reply(raw):
    """Return the literal string. The caller determines which choices the menu admits."""
    if isinstance(raw, str):
        try:
            obj = _load(raw)
        except (ValueError, RecursionError):
            return None
        if isinstance(obj, dict) and set(obj) == {'choice'} and isinstance(obj['choice'], str):
            return obj['choice']
    return None

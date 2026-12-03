import os
from calc import add


def test_add():
    assert add(1, 2) == 3

def test_env_is_scrubbed():
    assert 'LLM_API_KEY' not in os.environ
    assert 'DATABASE_URL' not in os.environ

"""Explicit additive initialization. Never migrate, reset, or import legacy reports."""
from .models import EvaluationBase


def initialize(engine):
    EvaluationBase.metadata.create_all(engine)


def main():
    from ..db import engine
    initialize(engine)
    print("Agent evaluation tables initialized; existing tables and records unchanged")


if __name__ == "__main__":
    main()

"""Adapter expected by the upstream simulator runner."""
from src.logistics.agents import Controller


class KovaiAgent:
    def __init__(self, tools=None):
        self.name = "Kovai logistics controller"
        self.controller = Controller(tools)

    def decide(self, state):
        return self.controller.tick(state)

    def close(self):
        self.controller.close()

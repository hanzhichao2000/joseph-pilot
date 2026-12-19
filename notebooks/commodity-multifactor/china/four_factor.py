"""Weekly side selection. Each instance trades one physical leg."""

import itertools

import pandas as pd
from factors import basket
from fixed_leg import FixedLeg


class FourFactor(FixedLeg):
    def __init__(self, primary_instrument, k):
        super().__init__(primary_instrument, 1)
        self.k = k
        self.weight = 0.0

    def plan(self, sessions, warmup):
        super().plan(sessions, warmup)
        self.reviews = {
            d.isoformat()
            for d, n in itertools.pairwise(sessions)
            if d.isocalendar()[:2] != n.isocalendar()[:2]
        }

    def signal(self, rows):
        row = rows[-1]
        if row["day"] in self.reviews:
            frame = pd.DataFrame([dict(item) for item in row["extra"]["panel"]]).set_index(
                "contract"
            )
            ranks = basket(frame, self.k)
            side = ranks.at[self.primary_instrument, "side"]
            self.weight = {"LONG": 1.0, "SHORT": -1.0, "FLAT": 0.0}[side]
        return self.weight, {"review": row["day"] in self.reviews}


STRATEGIES = {"FourFactor": FourFactor}

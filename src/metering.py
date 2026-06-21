import dataclasses
import random
import time
from blessed import Terminal
from collections.abc import Generator
from datetime import datetime, timedelta
from typing import Any, Optional

from simulation import Simulation


def get_point_generator() -> Generator[int]:
    """
    Get a point generator.
    """
    current_value = None
    def f():
        nonlocal current_value
        while True:
            if current_value is None:
                current_value = random.randint(2, 8)
            elif current_value == 9:
                current_value = current_value - random.randint(0, 1)
            elif current_value == 0:
                current_value = current_value + random.randint(0, 1)
            elif current_value < 10:
                current_value = current_value + random.randint(-1, 1)
            else:
                current_value = random.randint(2, 8)
            yield current_value
    return f()


class BaseMeter:
    """A simple meter."""
    history: list[tuple[Any, int]] = []
    KW_RATE = 0.8
    KW_RATE_R = 1.2

    def __init__(self, name, slaves=None):
        """Initialize."""
        self.name = name
        self.history: list[tuple[datetime, int]] = []

    def add_point(self, t: datetime, v: int):
        self.history.append((t, v))
        if len(self.history) > 400:
            del self.history[:30]


class ClientMeter(BaseMeter):
    """A client meter."""

    def __init__(self, name, slaves=None):
        """Initialize."""
        super().__init__(name)
        self.window_total = 0
        self.expenses: list[float] = [0]
        self.expenses_c1: list[float] = [0]
        self.expenses_c2: list[float] = [0]
        self.ratchet_val: Optional[tuple[datetime, float]] = None
        self.old_ratchet = None

    def update_totals(self, window):
        self.window_total = sum([c[1] for c in self.history[-1 * window:]])
        self.old_ratchet = self.ratchet_val
        self.ratchet_val = max([c for c in self.history[-1 * 3 * window:]], key=lambda x: x[1])
        if self.history[-1][0].day != 1:
            return
        cost1 = self.window_total * self.KW_RATE
        cost2 = self.ratchet_val[1] * self.KW_RATE_R
        self.expenses_c1.append(cost1)
        self.expenses_c2.append(cost2)
        self.expenses.append(cost1 + cost2)

    def draw(self, window: int):
        history_length: int = len(self.history)
        lanes = [{k: ' ' for k in range(20)} for _ in range(history_length)]
        for idx, history_point in enumerate(self.history):
            day_value = history_point[1]
            height = int(day_value / 3)
            if day_value % 3 == 0:
                lanes[idx][height] = '_'
            elif day_value % 3 == 1:
                lanes[idx][height] = '─'
            elif day_value % 3 == 2:
                lanes[idx][height] = '‾'
        strings = []
        for k in range(8):
            strings.append(''.join([lanes[l_idx][k] for l_idx in range(history_length - window, history_length)]))
        cost1 = self.window_total*self.KW_RATE
        cost2 = self.ratchet_val[1]*self.KW_RATE_R if self.ratchet_val else 0
        return ('\n'.join(reversed(strings)) + '\n' 
        + ''.join(['=']*(window-10))
        + f'Costs: [kwd] ${cost1:.1f}\t[kw-Max] ${cost2:.1f}  [Live]: {self.history[-1][1]:2} [Total]: {self.expenses[-1]:.1f}' + '\n')


class MasterMeter(ClientMeter):
    """
    Keeps an expense factor for each client meter.

    The expense factor is used for charging clients a proportional amount when there is a spike in demand.
    """

    def __init__(self, *args, **kwargs):
        self.clients = kwargs.pop('clients')
        self.expense_factors = []
        super().__init__(*args, **kwargs)

    def update_totals(self, window):
        super().update_totals(window)
        self.update_expense_factors()

    def update_expense_factors(self):
        """
        Update expense factors if there is a new ratchet max.
        :return:
        """
        if self.old_ratchet is not None and self.old_ratchet[0] == self.ratchet_val[0]:
            return

        day_idx = 0

        # Get the ratchet_val date as an offset.
        for i, h in enumerate(self.clients[0].history):
            if self.clients[0].history[i][0] == self.ratchet_val[0]:
                day_idx = i
                break
        # Get the metered value for all meters at that date.
        self.expense_factors = [
            round(float(m.history[day_idx][1]) / float(self.ratchet_val[1]), 2)
            for m in self.clients
        ]


@dataclasses.dataclass
class AccountManager:
    """
    Container for the company balance, master meter, and client meters.
    """
    company_balance: float
    master: MasterMeter
    meters: list[ClientMeter]
    bill_expenses_1 = 0
    bill_expenses_2 = 0

    def __post_init__(self):
        self.bill_expenses_1 = 0
        self.bill_expenses_2 = 0

    def charge_accounts(self):
        """
        Sum up the latest expenses from client meters and add them to company_balance.
        """
        self.bill_expenses_1 = sum([m.expenses_c1[-1] for m in self.meters])
        self.bill_expenses_2 = sum(
            [self.master.ratchet_val[1] * self.master.expense_factors[i] * self.master.KW_RATE_R
             for i, _ in enumerate(self.meters)]
        )
        self.company_balance += self.bill_expenses_1 + self.bill_expenses_2 - self.master.expenses[-1]


if __name__ == '__main__':
    meters = [ClientMeter(f'meter{x}') for x in range(3)]
    master_meter = MasterMeter('masterMeter', clients=meters)
    generators = [get_point_generator() for _ in meters]

    t = datetime.now()
    for i, m in enumerate(meters):
        for day in range(30):
            m.add_point(t + timedelta(days=day + 1), next(generators[i]))

    for i in range(len(meters[0].history)):
        master_meter.add_point(
            meters[0].history[i][0],
            sum(m.history[i][1] for m in meters),
        )

    window = 20
    account_manager = AccountManager(100, master_meter, meters)
    term = Terminal()
    sim = Simulation(account_manager, generators, window)

    FRAME_TIME = 1 / 30

    with term.fullscreen(), term.hidden_cursor():
        last_time = time.monotonic()
        while True:
            now = time.monotonic()
            sim.update(now - last_time)
            last_time = now
            sim.draw(term)
            time.sleep(max(0, FRAME_TIME - (time.monotonic() - now)))

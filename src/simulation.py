from datetime import timedelta
from blessed import Terminal


POINT_INTERVAL = 0.5


class Simulation:

    def __init__(self, account_manager, generators, window):
        self.account_manager = account_manager
        self.generators = generators
        self.window = window
        self._accumulator = 0.0

    def update(self, dt: float):
        self._accumulator += dt
        if self._accumulator < POINT_INTERVAL:
            return
        self._accumulator -= POINT_INTERVAL
        meters = self.account_manager.meters
        master = self.account_manager.master
        new_day = meters[0].history[-1][0] + timedelta(days=1)
        for i, m in enumerate(meters):
            m.add_point(new_day, next(self.generators[i]))
            m.update_totals(self.window)
        current_date = meters[0].history[-1][0]
        master.add_point(current_date, sum(m.history[-1][1] for m in meters))
        master.update_totals(self.window)
        if master.history[-1][0].day == 2:
            self.account_manager.charge_accounts()

    def draw(self, term: Terminal):
        meters = self.account_manager.meters
        master = self.account_manager.master
        am = self.account_manager
        row = 0
        for meter in meters + [master]:
            for line in meter.draw(self.window).splitlines():
                print(term.move(row, 0) + term.clear_eol + line)
                row += 1
        current_date = master.history[-1][0].strftime('%Y/%m/%d')
        aggregate = sum(m.expenses[-1] for m in meters)
        for line in [
            '\t' * 7 + f'   [Total]: {aggregate:.1f} (agg cost to tenants)',
            '\t' * 7 + f'   [Total]: {am.bill_expenses_1 + am.bill_expenses_2:.1f} (new cost to tenants)',
            '\t' * 5 + f'[Balance ({current_date})]: {am.company_balance:.1f}',
        ]:
            print(term.move(row, 0) + term.clear_eol + line)
            row += 1
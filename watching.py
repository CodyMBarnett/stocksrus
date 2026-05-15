from nicegui import ui
import pandas as pd


class Selector:
    num_watching = 0

    def __init__(self, ticker='AAPL', user = None, refresh_func = None, graph_func = None):
        self.graph_func = graph_func
        self.ticker = ticker
        self.user = user
        self.offset = Selector.num_watching   # assign current position
        Selector.num_watching += 50          # increment for next instance (preset to 50, change later)
        self.refresh = refresh_func

    def render(self):
        with ui.row().classes('w-full items-center justify-between gap-0'):
            ui.label(self.ticker).classes(
                'text-green text-lg px-4 py-1'
            )

            with ui.row().classes('gap-2'):
                ui.button(
                    'Graph',
                    on_click=lambda: self.apply_graph(self.ticker, self.user)
                ).classes('bg-black text-green text-sm px-3 py-1')

                ui.button(
                    'X',
                    on_click=lambda: self.remove_from_list(self.ticker, self.user)
                ).classes('bg-black text-green text-sm px-3 py-1')

    def apply_graph(self, ticker = 'BRK-B', current_user = 'TA1'):
        if self.graph_func:
            self.graph_func(self.ticker)

    def remove_from_list(self, ticker = 'AAPL', current_user = 'TA1'):
        init_file = pd.read_csv('watchlist.csv')

        new_file = init_file[~((init_file['UserName'] == current_user) & (init_file['CompanyName'] == ticker))]
        new_file.to_csv('watchlist.csv', index=False)

        if self.refresh:
            self.refresh()


if '__main__' == __name__:
    watch1 = Selector()
    watch1.remove_from_list(ticker='BKR-B', current_user = 'TA1')
    ui.run(reload=False)
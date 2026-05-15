from nicegui import ui
import pandas as pd
import yfinance as yf

#Anticipated format
#AAPL   $192.30     +0.65%  ↑
#TSLA   $168.90     -1.80%  ↓


class WatchlistItem:
    def __init__(self, ticker, user=None, refresh_func=None, current_value='0', percent_change='0', growth_status=None):
        self.status = growth_status
        self.per_change = percent_change
        self.value = current_value
        self.ticker = ticker
        self.user = user
        self.refresh = refresh_func


    def remove_from_list(self, ticker='AAPL', current_user='TA1'):
        init_file = pd.read_csv('watchlist.csv')

        new_file = init_file[~((init_file['UserName'] == current_user) & (init_file['CompanyName'] == ticker))]
        new_file.to_csv('watchlist.csv', index=False)

        if self.refresh:
            self.refresh()

    def render(self):
        self.fetch_data()

        color_class = 'text-green' if self.status == "↑" else 'text-red'

        with ui.grid(columns=5).classes('gap-2 items-center'):
            ui.label(self.ticker).classes(f'{color_class} text-lg px-4 py-2')
            ui.label(self.value).classes(f'{color_class} text-lg px-4 py-2')
            ui.label(self.per_change).classes(f'{color_class} text-lg px-4 py-2')
            ui.label(self.status).classes(f'{color_class} text-lg px-2')

            ui.button(
                '✕',
                on_click=lambda: self.remove_from_list(self.ticker, self.user)
            ).classes('bg-black text-white text-lg rounded-lg px-2 py-2')

    def fetch_data(self):

        stock = yf.Ticker(self.ticker)
        hist = stock.history(period="2d")

        if len(hist) >= 2:
            prev = hist['Close'].iloc[-2]
            curr = hist['Close'].iloc[-1]

            change = ((curr - prev) / prev) * 100

            self.value = f"${curr:.2f}"
            self.per_change = f"{change:+.2f}%"
            self.status = "↑" if change >= 0 else "↓"
        else:
            self.value = "N/A"
            self.per_change = "0.00%"
            self.status = "-"

if __name__ == '__main__':
    watchlist = WatchlistItem('AAPL')
    watchlist.render()
    ui.run(reload=False)
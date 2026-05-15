import csv
from pathlib import Path
from nicegui import ui
from nicegui import app
import plotly.graph_objects as go
import pandas as pd
from file_updator import make_data_csv
import yfinance as yf
from watching import Selector
from watchlist_objects import WatchlistItem
from ai_page_prompts import get_ai_report
from nicegui import run


# core variables
current_account = None
last_page = '/'
active_graphs = []
current_interval = '1d'
default_stock = 'BRK-B'
current_time_interval = '1d'


# core functions
def switch_graph_ticker(new_ticker):
    global active_graphs

    for g in active_graphs:
        g['ticker'] = new_ticker

        # regenerate CSV
        make_data_csv(ticker=new_ticker, stock_period=g['time'])

        # reload data
        times = []
        prices = []

        with open(f"{new_ticker}_{g['time']}_graph_data.csv", 'r') as file:
            reader = csv.DictReader(file)
            for row in reader:
                times.append(row['Date'])
                prices.append(float(row['Close']))

        # update graph — use categorical x-axis to prevent Plotly from
        # drawing connection lines across overnight/weekend gaps
        g['fig'].data[0].x = times
        g['fig'].data[0].y = prices
        color = get_color(prices, new_ticker, g['time'])
        g['fig'].data[0].line.color = color
        g['fig'].update_layout(
            title=dict(
                text=f"{g['ticker']} {g['time'].upper()} Stock Price"
            )
        )
        g['plot'].update()


def get_color(prices, ticker, time):
    if len(prices) < 2:
        return 'green'

    if time == '1d':
        stock = yf.Ticker(ticker)

        hist = stock.history(period="2d")
        previous_close = hist['Close'].iloc[-2]

        # Get current/live price
        current_price = stock.fast_info.get('last_price', prices[-1])

        return 'green' if current_price >= previous_close else 'red'

    return 'green' if prices[-1] >= prices[0] else 'red'


@ui.refreshable
def graph_selector_ui():
    for ticker in read_watchlist():
        w = Selector(ticker, current_account, graph_selector_ui.refresh, switch_graph_ticker)
        w.render()

@ui.refreshable
def watchlist_ui():
    for ticker in read_watchlist():
        item = WatchlistItem(
            ticker=ticker,
            user=current_account,
            refresh_func=watchlist_ui.refresh
        )
        item.render()

def update_graph_time(new_time):
    new_time = new_time.lower()
    global current_interval
    current_interval = new_time

    for g in active_graphs:
        g['time'] = new_time

        # regenerate CSV for this graph
        make_data_csv(ticker=g['ticker'], stock_period=new_time)

        # reload data (same logic as auto_update)
        times = []
        prices = []

        with open(f"{g['ticker']}_{g['time']}_graph_data.csv", 'r') as file:
            reader = csv.DictReader(file)
            for row in reader:
                times.append(row['Date'])
                prices.append(float(row['Close']))

        # update graph data — categorical x keeps sessions visually separate
        g['fig'].data[0].x = times
        g['fig'].data[0].y = prices
        color = get_color(prices, g['ticker'], new_time)
        g['fig'].data[0].line.color = color
        g['fig'].update_layout(
            title=dict(
                text=f"{g['ticker']} {g['time'].upper()} Stock Price"
            )
        )
        # force UI refresh
        g['plot'].update()

    try:
        watchlist_ui.refresh()
    except Exception:
        pass


def read_watchlist():
    data = []
    with open('watchlist.csv', mode='r') as file:
        reader = csv.DictReader(file)

        for row in reader:
            if row['UserName'] == current_account:
                data.append(row['CompanyName'])

    return data


def ticker_exists(ticker):
    try:
        stock = yf.Ticker(ticker)
        data = stock.history(period="1d")
        return not data.empty
    except Exception:
        return False


def generate_login_file():
    with open('login_data.csv', mode='w', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(['LastName', 'FirstName', 'UserName', 'Password'])


def generate_watchlist_file():
    with open('watchlist.csv', mode='w', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(['UserName', 'CompanyName'])


def generate_stocks_file():
    with open('stock_data.csv', mode='w', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(['Name', 'Price'])


def append_login_file(last_name, first_name, username, password):
    with open('login_data.csv', mode='a', newline='') as file:
        writer = csv.writer(file)
        writer.writerow([last_name, first_name, username, password])


def append_watchlist_file(company):
    username = current_account
    # Check if already exists
    with open('watchlist.csv', mode='r') as file:
        reader = csv.reader(file)
        next(reader)
        for row in reader:
            if row[0] == username and row[1].lower() == company.lower():
                return  # already exists, add a kick clause

    # Append if not found
    with open('watchlist.csv', mode='a', newline='') as file:
        writer = csv.writer(file)
        writer.writerow([username, company])

def public_ui():
    ui.add_head_html('<style>body { background-color: #234422; margin:0; }</style>')
    ui.image('StocksRUs.png').style('width: 300px; height: 100px;')

def touch_up():
    ui.add_head_html('<style>body { background-color: #234422; }</style>')


    with ui.row().classes('w-full items-center justify-between bg-black px-4 py-2'):

        # LEFT: logo
        ui.image('StocksRUs.png').style('width: 160px; height: 50px;')

        # CENTER: navigation
        with ui.row().classes('gap-4'):
            custom_button('Graphs', on_click=lambda: ui.navigate.to('/post_login'))
            custom_button('Watchlist', on_click=lambda: ui.navigate.to('/watchlist_page'))
            custom_button('AI', on_click=lambda: ui.navigate.to('/ai_page'))
            custom_button('About', on_click=lambda: ui.navigate.to('/info'))

        # RIGHT: account controls
        custom_button('Logout', on_click=logout)
        custom_button('⚙', on_click=lambda: ui.navigate.to('/settings'))


def dark_mode(value):
    ui.dark_mode = value
    # Issues with dark mode not overriding custom background, work around later


def logout():
    global current_account
    current_account = None
    ui.navigate.to('/')


def custom_button(text, on_click=None):  # replacement for ui.button, offers a preset style guide
    return ui.button(text, on_click=on_click).classes('bg-black text-green text-lg rounded-lg px-4 py-2')


def custom_graph(height, width, ticker=default_stock, time='1d'):
    times = []
    prices = []

    # Ensure the CSV exists and is up to date before reading
    make_data_csv(ticker=ticker, stock_period=time)

    with open(f'{ticker}_{time}_graph_data.csv', 'r') as file:
        reader = csv.DictReader(file)

        for row in reader:
            times.append(row['Date'])
            prices.append(float(row['Close']))

    # NOW safe to use prices
    if len(prices) < 2:
        color = 'green'
    elif time == '1D':
        stock = yf.Ticker(ticker)
        hist = stock.history(period="2d")

        yesterday_close = hist['Close'].iloc[-2]
        latest_price = hist['Close'].iloc[-1]

        color = 'green' if latest_price >= yesterday_close else 'red'
    else:
        color = 'green' if prices[-1] >= prices[0] else 'red'

    fig = go.Figure(go.Scatter(
        x=times,
        y=prices,
        line=dict(color=color)
    ))

    fig.update_layout(
        title=dict(
            text=f'{ticker} {time.upper()} Stock Price',
            font=dict(size=18, color='rgb(146, 220, 229)'),
            x=0.5
        ),

        margin=dict(l=0, r=0, t=40, b=0),

        paper_bgcolor='black',
        plot_bgcolor='black',

        font=dict(color='green'),

        xaxis=dict(
            type='category',  # <-- key fix: treat timestamps as categories,
            #     not a continuous timescale, so no gaps
            #     are rendered between trading sessions
            gridcolor='gray',
            tickfont=dict(color='green'),
            nticks=6,  # keep the x-axis labels readable/uncluttered
        ),
        yaxis=dict(
            gridcolor='gray',
            tickfont=dict(color='green')
        ),

        xaxis_title='Time',
        yaxis_title='Price ($)'
    )

    plot = ui.plotly(fig).classes(f'w-{width} h-{height}')

    active_graphs.append({'fig': fig, 'plot': plot, 'ticker': ticker, 'time': time})
    return fig, plot


def ticker_display(ticker):
    data = pd.read_csv(f'stock_data.csv')
    last_row = data.iloc[-1]
    print(last_row)
    ui.markdown(f'{ticker}: {last_row}').style(f'')


def auto_update():
    for g in active_graphs:
        make_data_csv(ticker=g['ticker'], stock_period=g['time'])

        times = []
        prices = []

        with open(f"{g['ticker']}_{g['time']}_graph_data.csv", 'r') as file:
            reader = csv.DictReader(file)
            for row in reader:
                times.append(row['Date'])
                prices.append(float(row['Close']))

        color = get_color(prices, g['ticker'], g['time'])

        g['fig'].data[0].x = times
        g['fig'].data[0].y = prices
        g['fig'].data[0].line.color = color

        g['plot'].update()

    try:
        watchlist_ui.refresh()
    except Exception:
        pass


def graph_selector():
    with ui.row().classes('gap-2'):
        custom_button('1D', on_click=lambda: update_graph_time('1d'))
        custom_button('5D', on_click=lambda: update_graph_time('5d'))
        custom_button('1MO', on_click=lambda: update_graph_time('1mo'))
        custom_button('3MO', on_click=lambda: update_graph_time('3mo'))
        custom_button('6MO', on_click=lambda: update_graph_time('6mo'))
        custom_button('1YR', on_click=lambda: update_graph_time('1y'))


def add_to_watchlist(ticker):
    ticker = (ticker or '').strip().upper()

    if not ticker:
        ui.notify('Please enter a ticker', color='red')
        return

    if not ticker_exists(ticker):
        ui.notify('Invalid ticker', color='red')
        return

    append_watchlist_file(ticker)
    ui.notify(f'{ticker} added to watchlist!', color='green')


# pages
@ui.page('/')
def home():
    public_ui()
    ui.markdown(
        """
    **Our mission** is to design and code a program to benefit society when planning
    investments, understanding the economy, and dealing with finance, and
    possibly prevent another great depression 🫡
    """
    ).style(
        "background-color: black; color: rgb(146, 220, 229); padding: 10px; "
        "border-radius: 5px; font-family: sans-serif; font-size: 20px;"
    )
    custom_button(text='Create login information', on_click=lambda: ui.navigate.to('/create_login'))
    custom_button('Login in', on_click=lambda: ui.navigate.to('/login'))


@ui.page('/create_login')
def generate_login():
    global last_page
    last_page = '/create_login'
    public_ui()
    first_name = ui.input(label='First name', placeholder='start typing')
    last_name = ui.input(label='Last name', placeholder='start typing')
    username = ui.input(label='Username', placeholder='start typing')
    password = ui.input(label='Password', placeholder='start typing')
    confirm_password = ui.input(
        label='Confirm password', placeholder='start typing',
        validation={'Reenter your password': lambda confirmation: password.value == confirmation}
    )

    def finish():
        if confirm_password.value == password.value:
            append_login_file(last_name.value, first_name.value, username.value, password.value)
            ui.navigate.to('/')
        else:
            ui.notify('Passwords do not match', color='red')

    custom_button('Confirm login information', finish)
    custom_button(text='Cancel', on_click=lambda: ui.navigate.to('/'))


@ui.page('/login')
def login():
    global last_page
    last_page = '/login'
    public_ui()
    username = ui.input(label='Username', placeholder='Enter username')
    password = ui.input(label='Password', placeholder='Enter password')

    def finish():
        success = False
        with open('login_data.csv', mode='r') as file:
            reader = csv.DictReader(file)
            for row in reader:
                if row['UserName'] == username.value and row['Password'] == password.value:
                    success = True
                    break

        if success:
            global current_account
            current_account = username.value

            ui.navigate.to('/post_login')
            ui.notify('Login successful!', color='green')
        else:
            ui.notify('Invalid username or password', color='red')

    custom_button('Login', finish)


@ui.page('/post_login')
def post_login():
    touch_up()

    with ui.row().classes('w-full no-wrap items-start'):

        # LEFT PANEL (WATCHLIST)
        with ui.column().classes('w-4/11 min-w-[250px]'):
            with ui.element('div').classes(
                'bg-black rounded-lg p-3 h-[80vh] flex flex-col'
            ):
                ui.label('Watchlist:').style(
                    'color: rgb(146, 220, 229); font-size: 18px;'
                )
                watchlist_ui()

        # CENTER PANEL (GRAPH)
        with ui.column().classes('w-1/2 items-center'):
            custom_graph('67', '120')
            graph_selector()

        # RIGHT PANEL (SELECTOR)
        with ui.column().classes('w-1/4 min-w-[250px]'):
            with ui.element('div').classes(
                'bg-black rounded-lg p-3 h-[80vh] flex flex-col'
            ):
                ui.label('Companies:').style(
                    'color: rgb(146, 220, 229); font-size: 18px;'
                )
                graph_selector_ui()
@ui.page('/watchlist_page')
def watchlist_page():
    global last_page
    last_page = '/watchlist_page'
    touch_up()
    ui.label('Watchlist page')
    company_name = ui.input(
        label='Ticker',
        placeholder='Enter company name'
    )
    custom_button(
        text='Add to watchlist',
        on_click=lambda: add_to_watchlist(company_name.value)
    )
    with ui.element('div').style(
            'width: 475px; height: 560px; background-color: black; '
            'position: fixed; right: 0; top: 60%; transform: translateY(-50%); '
            'padding: 15px; z-index: 10; overflow-y: auto;'
    ):
        ui.label('Watchlist:').style('color: rgb(146, 220, 229); font-size: 18px;')
        watchlist_ui()

@ui.page('/ai_page')
def ai_page():

    global last_page
    last_page = '/ai_page'

    touch_up()

    report = get_ai_report(current_account)

    with ui.column().classes('w-full p-4'):

        ui.markdown(report).style("""
            background-color: black;
            color: rgb(146, 220, 229);
            padding: 20px;
            border-radius: 10px;
            font-size: 18px;
        """)


@ui.page('/settings')
def settings():
    global last_page
    touch_up()
    ui.label('Settings')
    custom_button('Dark', on_click=lambda: dark_mode(True))
    custom_button('Light', on_click=lambda: dark_mode(False))


@ui.page('/info')
def info():
    touch_up()
    back_R = '\u1d19'

    with ui.row().classes('w-full items-start justify-between'):

        # LEFT SIDE (text)
        with ui.column().classes('w-1/2'):
            ui.markdown(
                f"""
<b>Stocks <span style="font-size: 1.5em;">{back_R}</span> Us</b> was created by Tom A. (2009) and Cody B. (2009) at the conclusion of an intense 3-trimester coding for object oriented programming course...

The program features sophisticated methods by which investors and connoisseurs of the Stock Market can immerse themselves in live statistics... For complaints regarding the app, please reach out to these fine young developers. 
                """
            ).style(
                "background-color: black; color: rgb(146, 220, 229); "
                "padding: 15px; border-radius: 5px; font-family: sans-serif; font-size: 20px;"
            )

        # RIGHT SIDE (images)
        with ui.column().classes('w-1/2 items-center justify-center'):
            with ui.row().classes('gap-4'):
                ui.image('https://bbk12e1-cdn.myschoolcdn.com/ftpimages/888/user/large_user_4739243_343.jpg?resize=200,200').classes('w-32 rounded-lg')
                ui.image('https://bbk12e1-cdn.myschoolcdn.com/ftpimages/888/user/large_user_5267063_105.jpg?resize=200,200').classes('w-32 rounded-lg')

# background timer (important)
app.timer(5.0, auto_update)

if __name__ == '__main__':
    if not Path('login_data.csv').exists():
        generate_login_file()
    if not Path('stock_data.csv').exists():
        generate_stocks_file()
    if not Path('watchlist.csv').exists():
        generate_watchlist_file()
    ui.run(reload=False)

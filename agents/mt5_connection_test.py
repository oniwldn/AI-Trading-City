"""
AI TRADING CITY
MT5 CONNECTION TEST V2

Purpose:
    Connect to the currently open MetaTrader 5 terminal,
    identify Pepperstone's NAS100 symbol,
    and retrieve its current market data.

IMPORTANT:
    READ-ONLY.
    This script does NOT place, modify, or close trades.
"""

import MetaTrader5 as mt5


SYMBOL = "NAS100.a"


print("=" * 70)
print("AI TRADING CITY - MT5 CONNECTION TEST V2")
print("=" * 70)

print()
print("Connecting to MT5...")

if not mt5.initialize():

    print("❌ MT5 CONNECTION FAILED")
    print(f"Error: {mt5.last_error()}")
    raise SystemExit(1)

print("✅ MT5 CONNECTION SUCCESSFUL")


# ---------------------------------------------------------
# TERMINAL
# ---------------------------------------------------------

print()
print("-" * 70)
print("MT5 TERMINAL")
print("-" * 70)

terminal = mt5.terminal_info()

if terminal is None:

    print("❌ Could not read terminal information.")

else:

    print(f"Connected:       {terminal.connected}")
    print(f"Trade allowed:   {terminal.trade_allowed}")
    print(f"Python API off:  {terminal.tradeapi_disabled}")
    print(f"Company:         {terminal.company}")
    print(f"Terminal:        {terminal.name}")
    print(f"Build:           {terminal.build}")


# ---------------------------------------------------------
# ACCOUNT
# ---------------------------------------------------------

print()
print("-" * 70)
print("ACCOUNT")
print("-" * 70)

account = mt5.account_info()

if account is None:

    print("❌ Could not read account information.")

else:

    print(f"Login:           {account.login}")
    print(f"Server:          {account.server}")
    print(f"Company:         {account.company}")
    print(f"Currency:        {account.currency}")
    print(f"Balance:         {account.balance:.2f}")
    print(f"Equity:          {account.equity:.2f}")
    print(f"Trade allowed:   {account.trade_allowed}")


# ---------------------------------------------------------
# NAS100 SYMBOL
# ---------------------------------------------------------

print()
print("-" * 70)
print("NAS100 SYMBOL")
print("-" * 70)

print(f"Requested symbol: {SYMBOL}")

symbol_info = mt5.symbol_info(SYMBOL)

if symbol_info is None:

    print()
    print("❌ NAS100 symbol could not be found.")
    print(f"MT5 Error: {mt5.last_error()}")

    mt5.shutdown()
    raise SystemExit(1)


print()
print("✅ NAS100 SYMBOL FOUND")

print(f"Name:             {symbol_info.name}")
print(f"Description:      {symbol_info.description}")
print(f"Path:             {symbol_info.path}")
print(f"Visible:          {symbol_info.visible}")
print(f"Selected:         {symbol_info.select}")
print(f"Digits:           {symbol_info.digits}")
print(f"Point:            {symbol_info.point}")
print(f"Contract size:    {symbol_info.trade_contract_size}")
print(f"Minimum volume:   {symbol_info.volume_min}")
print(f"Maximum volume:   {symbol_info.volume_max}")
print(f"Volume step:      {symbol_info.volume_step}")


# ---------------------------------------------------------
# MAKE SURE SYMBOL IS SELECTED
# ---------------------------------------------------------

print()
print("-" * 70)
print("MARKET WATCH")
print("-" * 70)

selected = mt5.symbol_select(SYMBOL, True)

if not selected:

    print(f"❌ Could not select {SYMBOL}")
    print(f"MT5 Error: {mt5.last_error()}")

    mt5.shutdown()
    raise SystemExit(1)

print(f"✅ {SYMBOL} selected")


# ---------------------------------------------------------
# CURRENT TICK
# ---------------------------------------------------------

print()
print("-" * 70)
print("CURRENT NAS100 MARKET DATA")
print("-" * 70)

tick = mt5.symbol_info_tick(SYMBOL)

if tick is None:

    print("❌ Could not retrieve current tick.")
    print(f"MT5 Error: {mt5.last_error()}")

else:

    print()
    print(f"Symbol:           {SYMBOL}")
    print(f"Bid:              {tick.bid}")
    print(f"Ask:              {tick.ask}")
    print(f"Spread:            {tick.ask - tick.bid}")
    print(f"Last:              {tick.last}")
    print(f"Tick time:         {tick.time}")
    print(f"Tick time (ms):    {tick.time_msc}")


# ---------------------------------------------------------
# FINISH
# ---------------------------------------------------------

print()
print("=" * 70)
print("MT5 NAS100 CONNECTION TEST COMPLETE")
print("=" * 70)

print()
print("The Cathedral successfully connected to Pepperstone MT5.")
print("The Cathedral has NOT placed any trades.")
print("This test was READ-ONLY.")

mt5.shutdown()
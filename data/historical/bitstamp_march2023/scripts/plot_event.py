"""Optional visualization. Requires matplotlib; download/clean/verify use stdlib only."""
import csv
from datetime import datetime
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

ROOT=Path(__file__).resolve().parents[1]


def main():
    with (ROOT/'clean/model_input_event_2023_03_09_to_16.csv').open(encoding='utf-8') as f:
        rows=list(csv.DictReader(f))
    dates=[datetime.fromisoformat(r['timestamp_utc'].replace('Z','+00:00')) for r in rows]
    pc=[float(r['price_usdc_usd']) for r in rows]
    pt=[float(r['price_usdt_usd']) for r in rows]
    q=[float(r['q_usdt_per_usdc']) for r in rows]
    fig,ax=plt.subplots(2,1,figsize=(11,7),sharex=True)
    ax[0].plot(dates,pc,lw=1,label='USDC/USD',color='#2563eb')
    ax[0].plot(dates,pt,lw=1,label='USDT/USD',color='#d97706')
    ax[0].axhline(1,color='gray',lw=.8,ls=':')
    ax[0].set_ylabel('USD per token');ax[0].legend(loc='lower right')
    ax[1].plot(dates,q,lw=1,label='USDC/USD divided by USDT/USD',color='#111827')
    ax[1].axhline(.98,color='#b91c1c',ls='--',lw=.8,label='1 - delta_on (2%)')
    ax[1].axhline(.995,color='#7c3aed',ls=':',lw=.8,label='1 - delta_off (0.5%)')
    ax[1].set_ylabel('USDT per USDC');ax[1].legend(loc='lower right',fontsize=8)
    ax[1].xaxis.set_major_locator(mdates.DayLocator())
    ax[1].xaxis.set_major_formatter(mdates.DateFormatter('%d Mar'))
    ax[1].set_xlabel('2023 - UTC; candle close available at minute end')
    for a in ax:
        a.grid(alpha=.2)
    fig.suptitle('Observed Bitstamp minute closes: 9-15 March 2023')
    fig.text(.01,.012,'Source: Bitstamp public OHLC API. Source-provided zero-volume candles retained; no local interpolation.',fontsize=8)
    fig.tight_layout(rect=(0,.035,1,.96))
    fig.savefig(ROOT/'reports/event_prices_2023_03.png',dpi=170)
    plt.close(fig)


if __name__=='__main__':
    main()

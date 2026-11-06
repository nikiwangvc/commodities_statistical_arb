"""Gold strategy with isolated native CAD accounting and USD risk sizing."""
from unittest.mock import patch
import pandas as pd
from nautilus_trader.model.currencies import USD, CAD
from nautilus_trader.model.identifiers import Venue
from nautilus_trader.model.enums import OrderSide
from research.gc_gc2_report_replication.strategy import WFABacktestStrategy as GoldStrategy
from src.engine.data.math_utils import dollar_neutral_qty
import src.strategies.base.signals as signals


class RSZWStrategy(GoldStrategy):
    def __init__(self, config, fx):
        super().__init__(config)
        self.fx = fx
        self.risk_audit = []
        self.daily_native = []
        self.events = []

    def rate(self):
        date = str(pd.Timestamp(self.cache.bar(self._bar_type_a).ts_event,unit='ns',tz='UTC').date())
        return float(self.fx.loc[date,'rate'])

    def native_nav(self):
        account = self.portfolio.account(Venue('SIM'))
        if account is None:
            return self.config.initial_cash, 0.0
        balances = account.balances_total()
        unrealized = self.portfolio.unrealized_pnls(Venue('SIM')) or {}
        totals = []
        for currency in (USD,CAD):
            totals.append(float(balances[currency]) if currency in balances else 0.0)
            totals[-1] += float(unrealized[currency]) if currency in unrealized else 0.0
        return tuple(totals)

    def _get_nav(self):
        usd,cad = self.native_nav()
        return usd + cad*self.rate()

    def _execute_signal(self,z,price_a,price_b,nav,date_val):
        rate = self.rate()
        def converted(**kwargs):
            kwargs['mult_a'] *= rate
            result = dollar_neutral_qty(**kwargs)
            self.risk_audit.append({'date':str(date_val),'nav_usd':nav,'cadusd':rate,
                'beta':self._is_beta,'sigma':self._is_sigma,'price_rs_cad':price_a,
                'price_zw_cents':price_b,'qty_rs_unrounded':result[0], 'qty_zw_unrounded':result[1],
                'qty_rs':round(result[0]),'qty_zw':round(result[1])})
            return result
        with patch.object(signals,'dollar_neutral_qty',converted):
            return super()._execute_signal(z,price_a,price_b,nav,date_val)

    def on_order_filled(self,event):
        super().on_order_filled(event)
        self.events.append({'fill_ns':int(event.ts_event),'source_date':str(pd.Timestamp(
            self.cache.bar(self._bar_type_a).ts_event,unit='ns',tz='UTC').date()),
            'symbol':str(event.instrument_id).split('.')[0],
            'order_id':str(event.client_order_id), 'side':str(event.order_side),
            'signed_qty':float(event.last_qty)*(1 if event.order_side==OrderSide.BUY else -1),
            'price':float(event.last_px),'fee_native':float(event.commission),
            'fee_usd':float(event.commission)*(self.rate() if str(event.instrument_id).startswith('RS.') else 1),
            'cadusd':self.rate()})

    def _on_bar_processed(self,price_a,price_b,date_val):
        super()._on_bar_processed(price_a,price_b,date_val)
        usd,cad = self.native_nav()
        self.daily_native.append({'date':str(date_val),'usd_native_equity':usd,
            'cad_native_equity':cad,'cadusd':self.rate(),'equity':usd+cad*self.rate()})

    def on_stop(self):
        for order,decision in self._pending_native_orders:
            self.timing_expired_orders.append({'client_order_id':str(order.client_order_id),**decision})
        self._pending_native_orders=[]

    def export_timing_audit(self,output_dir):
        super().export_timing_audit(output_dir)
        from pathlib import Path
        out=Path(output_dir)
        pd.DataFrame(self.risk_audit).to_csv(out/'risk_sizing_audit.csv',index=False)
        pd.DataFrame(self.daily_native).to_csv(out/'daily_native_equity.csv',index=False)
        pd.DataFrame(self.events,columns=['fill_ns','source_date','symbol','order_id','side','signed_qty','price','fee_native','fee_usd','cadusd']).to_csv(out/'fill_events.csv',index=False)

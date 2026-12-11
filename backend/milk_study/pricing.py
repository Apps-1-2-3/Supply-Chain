"""Expiry-aware scenario optimizer. Parameters are supplied, NOT learned expiry effects."""
import math
from typing import Literal
from pydantic import BaseModel, Field, ConfigDict, model_validator
from .customer_demand import demand_at_price, learned_evidence

class PricingScenario(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    stock_litres:float=Field(80,ge=0,le=100000)
    pack_size_ml:Literal[500,1000]=1000
    expiry_hours:float=Field(5,ge=0,le=168)
    mrp:float=Field(60,gt=0,le=10000)
    cost:float=Field(38,ge=0,le=10000)
    disposal:float=Field(8,ge=0,le=10000)
    baseline_lph:float=Field(1,ge=0,le=100000)
    elasticity:float=Field(1.5,ge=0,le=5)
    freshness_floor:float=Field(.2,ge=0,le=1)
    freshness_reference_hours:float=Field(48,gt=0,le=720)
    minimum_multiplier:float=Field(.5,ge=.1,le=1)
    demand_mode:Literal['learned','assumption']='learned'

    @model_validator(mode='after')
    def check_learned_horizon(self):
        if self.demand_mode=='learned' and self.expiry_hours>72:
            raise ValueError('Learned near-expiry demand is scoped to the observed 0–3-day group (at most 72 hours).')
        pack_litres=self.pack_size_ml/1000
        if not math.isclose(self.stock_litres/pack_litres,round(self.stock_litres/pack_litres),abs_tol=1e-8,rel_tol=0):
            raise ValueError('Stock must contain a whole number of the selected milk packets.')
        if self.mrp*pack_litres<1 or not math.isclose(self.mrp*pack_litres,round(self.mrp*pack_litres),abs_tol=1e-8,rel_tol=0):
            raise ValueError('Regular price per packet must be a whole rupee amount of at least ₹1.')
        return self

def integrated_freshness(hours,reference,floor):
    """Integral of floor + (1-floor)*min(remaining_hours/reference,1) to expiry."""
    x=min(hours,reference)
    return floor*x+(1-floor)*x*x/(2*reference)+max(0,hours-reference)

def optimize_scenario(s:PricingScenario):
    opportunity=integrated_freshness(s.expiry_hours,s.freshness_reference_hours,s.freshness_floor)
    pack_litres=s.pack_size_ml/1000
    stock_packs=round(s.stock_litres/pack_litres)
    def point(price,volume_factor=1):
        evidence={}
        if s.demand_mode=='learned':
            demand,evidence=demand_at_price(price,s.mrp,s.expiry_hours,s.baseline_lph)
            demand*=volume_factor
        else:
            demand=s.baseline_lph*opportunity*(price/s.mrp)**(-s.elasticity)*volume_factor
        # Keep the continuous ML expectation, but plan sales only in complete packets.
        demand_packs=math.floor(demand/pack_litres+1e-9)
        sold_packs=min(stock_packs,demand_packs)
        waste_packs=stock_packs-sold_packs
        sold=sold_packs*pack_litres
        wasted=waste_packs*pack_litres
        revenue=price*sold
        disposal=s.disposal*wasted
        procurement=s.cost*s.stock_litres
        profit=revenue-procurement-disposal
        return {'price':price,'price_per_pack':round(price*pack_litres),
                'demand_packs':demand_packs,'sold_packs':sold_packs,'waste_packs':waste_packs,
                'demand_litres':demand,'sold_litres':sold,'waste_litres':wasted,
                'revenue':revenue,'procurement_cost':procurement,'disposal_cost':disposal,
                'expired_stock_cost':s.cost*wasted,'profit':profit,
                'cash_recovered':revenue-disposal,
                'demand_coverage_pct':min(100,demand_packs/max(stock_packs,1)*100),**evidence}
    baseline=point(s.mrp)
    regular_pack_price=round(s.mrp*pack_litres)
    minimum_pack_price=math.ceil(regular_pack_price*s.minimum_multiplier)
    pack_prices=sorted({round(minimum_pack_price+(regular_pack_price-minimum_pack_price)*i/24) for i in range(25)})
    prices=[p/pack_litres for p in pack_prices]
    curve=[]
    for price in prices:
        row=point(price)
        low,high=point(price,.75),point(price,1.25)
        row.update(gain_vs_full_price=row['profit']-baseline['profit'],
                   sensitivity_profit_low=low['profit'],sensitivity_profit_high=high['profit'])
        curve.append(row)
    eligible=[p for p in curve if p.get('within_observed_price_support',True)]
    best=max(eligible or curve,key=lambda p:(p['profit'],p['price']))
    result={'mode':'Assumption-based retailer scenario; not an empirically validated milk pricing forecast',
            'inputs':s.model_dump(),'curve':curve,'best':best,'full_price':baseline,
            'recommendation_price':best['price'] if s.expiry_hours>0 and s.stock_litres>0 and s.baseline_lph>0 else None,
            'sensitivity_note':'±25% demand scenarios, not statistical confidence intervals.',
            'formula':'D(p,H) = baseline_lph × integral_0^H freshness(r) dr × (p/MRP)^(-elasticity); sold=packet_litres×min(stock_packets,floor(D/packet_litres)); profit=p×sold − cost×initial_stock − disposal×unsold',
            'assumptions':['Price elasticity and freshness response are user-supplied, not fitted from observed expiry-price-sales records.',
                'The selected price is held constant until this batch expires; recompute when conditions change.',
                'Baseline rate is litres per calendar hour, averaged over open and closed hours. No intraday trading calendar is modeled.',
                'INR costs and litres are retailer scenario inputs; no conversion of US transaction prices into Indian retail prices is assumed.',
                'Procurement is already sunk for the current batch. Its value affects total profit but not which candidate price wins.',
                'The optimum is only within the displayed allowed prices and the specified demand model. Results are estimates, not guaranteed sales.']}
    assert all(math.isfinite(p['profit']) for p in curve)
    if s.demand_mode=='learned':
        result.update(mode='Learned milk sales response with retailer calibration; exploratory, not a local demand guarantee',
            demand_evidence=learned_evidence(),
            formula='D = retailer normal_litres_per_hour × hours × exp(learned near-expiry coefficient) × (price/MRP)^(learned log-price coefficient). Sold=packet_litres×min(stock_packets,floor(D/packet_litres)); profit=price×sold − cost×initial_stock − disposal×unsold.',
            assumptions=learned_evidence()['limitations']+[
                'Study normal price $2.59 per container maps to your MRP by relative price ratio, not currency conversion.',
                'Sub-day volume is prorated at a constant rate; four/five-hour demand timing is not learned from daily records.',
                'Only prices within the near-expiry training support are eligible for recommendation. Other displayed points are marked extrapolation.',
                'Auction willingness-to-pay is separate supporting evidence and is not a second demand multiplier.',
                'Procurement applies to all starting stock. Local costs, sales rate, and demand sensitivity ranges are scenario inputs.'])
    result['formula'] += ' Packet sales=min(stock packets, floor(D / packet litres)); all financials use these complete-packet sales.'
    result['assumptions'].append('The continuous demand forecast is rounded down to complete 500 ml or 1 litre packets for planning. Candidate selling prices are whole rupees per packet; fewer than 25 distinct prices may be available.')
    return result

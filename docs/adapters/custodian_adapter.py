"""Offline snapshot normalization into the actual PRL schema-3.0 contract.

Documented-shape fixtures only; no provider connection, credentials, tax advice,
integration-time claim or inclusion in an already released wheel is established.
Missing facts remain HOLD. Numeric values must be exact strings/Decimal/integers;
use parse_exact_json for vendor JSON instead of first parsing through floats.
"""
from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction
import csv
import hashlib
import importlib
import io
import json
from pathlib import Path
import re
import sys

SCHEMA_SOURCES = {
    'plaid':'https://plaid.com/docs/api/products/investments/',
    'snaptrade_positions':'https://docs.snaptrade.com/reference/Account%20Information/AccountInformation_getAllAccountPositions',
    'snaptrade_balances':'https://docs.snaptrade.com/reference/Account%20Information/AccountInformation_getAccountBalancesV2',
    'snaptrade_legacy':'https://docs.snaptrade.com/reference/Account%20Information/AccountInformation_getUserHoldings',
}
CATEGORIES={'taxable','tax_deferred','tax_exempt'}
CLASSES={'equity','technology_equity','bond','cash','tbill','other'}
CSV_FIELDS=('account_id','account_category','currency','lot_id','ticker','asset_class','shares','price','cost_basis_per_share','acquired_at','holding_period')


class AdapterHold(ValueError):
    def __init__(self, field, reason='MISSING_OR_UNSUPPORTED_FIELD'):
        self.field,self.reason=field,reason


def parse_exact_json(raw):
    if not isinstance(raw,(str,bytes)) or len(raw)>4194304: raise AdapterHold('payload','INPUT_BOUND')
    def pairs(rows):
        out={}
        for k,v in rows:
            if k in out: raise AdapterHold('payload','DUPLICATE_JSON_KEY')
            out[k]=v
        return out
    def bad(_): raise AdapterHold('payload','NONFINITE_NUMBER')
    return json.loads(raw,parse_float=Decimal,parse_constant=bad,object_pairs_hook=pairs)


def _need(obj,key,path):
    if type(obj) is not dict or key not in obj or obj[key] is None or obj[key]=='': raise AdapterHold(path+'.'+key)
    return obj[key]


def _rows(value,path,maximum=10000,empty=False):
    if type(value) is not list or not (0 if empty else 1)<=len(value)<=maximum: raise AdapterHold(path,'BOUNDED_NONEMPTY_LIST_REQUIRED')
    return value


def _id(value,path,maximum=64):
    if not isinstance(value,str) or not 1<=len(value)<=maximum or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]*',value): raise AdapterHold(path,'UNSUPPORTED_IDENTIFIER')
    return value


def _number(value,path,positive=False):
    if type(value) not in (str,int,Decimal): raise AdapterHold(path,'EXACT_NUMBER_REQUIRED_NO_FLOATS_OR_DEFAULTS')
    if isinstance(value,Decimal):
        if not value.is_finite() or len(value.as_tuple().digits)>36 or not -16<=value.as_tuple().exponent<=18: raise AdapterHold(path,'NUMERIC_BOUND')
        text=format(value,'f')
    else: text=str(value)
    if not re.fullmatch(r'(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,16})?',text): raise AdapterHold(path,'NONNEGATIVE_PLAIN_EXACT_NUMBER_REQUIRED')
    result=Fraction(text)
    if positive and not result: raise AdapterHold(path,'POSITIVE_NUMBER_REQUIRED')
    return result


def _text(value,path):
    scaled=value*100000000
    if value<0 or scaled.denominator!=1 or value>=10**18: raise AdapterHold(path,'NOT_EXACTLY_REPRESENTABLE_IN_V3_EIGHT_DECIMALS')
    n=scaled.numerator;whole,part=divmod(n,100000000)
    return str(whole)+(('.'+str(part).zfill(8).rstrip('0')) if part else '')


def _currency(value,base,path):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Z]{3}',value) or value!=base: raise AdapterHold(path,'SINGLE_EXPLICIT_CURRENCY_REQUIRED_NO_FX')
    return value


def _date(value,as_of,path):
    if not isinstance(value,str) or not 10<=len(value)<=40: raise AdapterHold(path,'EXPLICIT_ACQUISITION_DATE_REQUIRED')
    try:
        if len(value)==10: observed=date.fromisoformat(value)
        else:
            parsed=datetime.fromisoformat(value)
            if parsed.tzinfo is None: raise ValueError()
            observed=parsed.date()
        if observed>as_of: raise ValueError()
    except ValueError: raise AdapterHold(path,'INVALID_OR_FUTURE_ACQUISITION_DATE') from None
    return value


def _declarations(value):
    if type(value) is not dict or value.get('complete') is not True: raise AdapterHold('declarations.complete','EXPLICIT_COMPLETE_SNAPSHOT_DECLARATION_REQUIRED')
    base=_need(value,'valuation_currency','declarations');_currency(base,base,'declarations.valuation_currency')
    as_of=date.fromisoformat(_need(value,'as_of','declarations'))
    accounts=_need(value,'accounts','declarations')
    if type(accounts) is not dict or not 1<=len(accounts)<=1000: raise AdapterHold('declarations.accounts')
    for aid,category in accounts.items():
        _id(aid,'declarations.account_id')
        if category not in CATEGORIES: raise AdapterHold('declarations.accounts.category','EXPLICIT_ACCOUNT_TAX_CATEGORY_REQUIRED')
    return base,as_of,accounts


def _period(declarations,aid,lot_id,path):
    try: value=declarations['holding_periods'][aid][lot_id]
    except (KeyError,TypeError): raise AdapterHold(path+'.holding_period','EXPLICIT_HOLDING_PERIOD_DECLARATION_REQUIRED') from None
    if value not in ('long_term','short_term'): raise AdapterHold(path+'.holding_period')
    return value


def _asset(declarations,security_id,path):
    try: value=declarations['asset_classes'][security_id]
    except (KeyError,TypeError): raise AdapterHold(path+'.asset_class','EXPLICIT_ASSET_CLASS_REQUIRED') from None
    if value not in CLASSES: raise AdapterHold(path+'.asset_class')
    return value


def _lot(aid,category,currency,lot_id,ticker,asset,quantity,price,basis,acquired,period,*,provider_security_id=None):
    row={'account_id':aid,'account_category':category,'currency':currency,'lot_id':lot_id,'ticker':ticker,
        'asset_class':asset,'shares':_text(quantity,'lot.shares'),'price':_text(price,'lot.price'),
        'cost_basis_per_share':_text(basis,'lot.cost_basis_per_share'),'acquired_at':acquired,'holding_period':period}
    if provider_security_id is not None: row['provider_security_id']=provider_security_id
    return row


def _validated(request):
    package_root=Path(__file__).resolve().parents[1]/'PRL-HQ/components/risk_component'
    sys.path.insert(0,str(package_root))
    try: module=importlib.import_module('prl_risk_component.v3')
    finally: sys.path.remove(str(package_root))
    # The existing released implementation itself must accept the exact result.
    module.analyze_v3(request)


def _finish(records,declarations,cap,totals,source,*,provider=None):
    base,as_of,categories=_declarations(declarations)
    cap=_number(cap,'max_non_cash_weight')
    if cap>1: raise AdapterHold('max_non_cash_weight','CAP_OUT_OF_RANGE')
    grouped={aid:[] for aid in categories};observed={aid:Fraction(0) for aid in categories};provenance=[]
    ticker_identities={};identity_tickers={}
    for i,row in enumerate(_rows(records,'records')):
        path='records['+str(i)+']'
        aid=_id(_need(row,'account_id',path),path+'.account_id')
        if aid not in categories or row.get('account_category')!=categories[aid]: raise AdapterHold(path+'.account_category','ACCOUNT_DECLARATION_MISMATCH')
        currency=_currency(_need(row,'currency',path),base,path+'.currency')
        lot_id=_id(_need(row,'lot_id',path),path+'.lot_id');ticker=_id(_need(row,'ticker',path),path+'.ticker',32)
        asset=_need(row,'asset_class',path)
        if asset not in CLASSES: raise AdapterHold(path+'.asset_class')
        # v3 groups the entire household by strip().upper() ticker. Preserve
        # opaque provider IDs without case folding and check before that lossy
        # projection. A collision is ambiguous, not proof of different assets.
        normalized_ticker=ticker.strip().upper();security_id=None
        if provider is not None:
            if asset!='cash' or row.get('provider_security_id') is not None:
                security_id=_id(_need(row,'provider_security_id',path),path+'.provider_security_id')
            if asset!='cash':
                previous=ticker_identities.setdefault(normalized_ticker,security_id)
                if previous!=security_id:
                    raise AdapterHold(path+'.provider_security_id','AMBIGUOUS_PROVIDER_SECURITY_IDENTITIES_FOR_TICKER')
                previous_ticker=identity_tickers.setdefault(security_id,normalized_ticker)
                if previous_ticker!=normalized_ticker:
                    raise AdapterHold(path+'.ticker','INCONSISTENT_TICKERS_FOR_PROVIDER_SECURITY_ID')
        qty=_number(_need(row,'shares',path),path+'.shares',True);price=_number(_need(row,'price',path),path+'.price',True)
        basis=_number(_need(row,'cost_basis_per_share',path),path+'.cost_basis_per_share')
        period=_need(row,'holding_period',path)
        if asset=='cash':
            if period!='not_applicable': raise AdapterHold(path+'.holding_period')
            acquired=row.get('acquired_at') or None
            if acquired is not None: _date(acquired,as_of,path+'.acquired_at')
        else:
            if period not in ('long_term','short_term'): raise AdapterHold(path+'.holding_period')
            acquired=_date(_need(row,'acquired_at',path),as_of,path+'.acquired_at')
        grouped[aid].append({'lot_id':lot_id,'ticker':ticker,'asset_class':asset,'shares':_text(qty,path+'.shares'),
            'price':_text(price,path+'.price'),'cost_basis_per_share':_text(basis,path+'.cost_basis_per_share'),'holding_period':period})
        observed[aid]+=qty*price
        identity_basis=('declared_currency_cash' if asset=='cash' else
                        'provider_snapshot_identifier' if provider is not None else 'caller_canonical_ticker_assumption')
        provenance.append({'account_id':aid,'lot_id':lot_id,'currency':currency,'acquired_at':acquired,
            'cost_basis_total_exact':str(qty*basis),'market_value_exact':str(qty*price),
            'normalized_ticker':normalized_ticker,'identity_basis':identity_basis,
            'provider_namespace':provider,'provider_security_id':security_id})
    if type(totals) is not dict or set(totals)!=set(categories): raise AdapterHold('account_totals','COMPLETE_ACCOUNT_TOTAL_RECONCILIATION_REQUIRED')
    for aid in categories:
        if not grouped[aid]: raise AdapterHold('accounts.lots','EMPTY_ACCOUNT_UNREPRESENTABLE_IN_V3')
        if observed[aid]!=_number(totals[aid],'account_totals'): raise AdapterHold('account_totals','POSITIONS_AND_CASH_DO_NOT_RECONCILE')
    request={'schema_version':'3.0','accounts':[{'account_id':aid,'category':categories[aid],'lots':grouped[aid]} for aid in categories],
             'max_non_cash_weight':_text(cap,'max_non_cash_weight')}
    try: _validated(request)
    except (ValueError,ImportError,AttributeError): raise AdapterHold('request','ACTUAL_V3_CONTRACT_REJECTED_OR_UNAVAILABLE') from None
    return {'status':'READY','request':request,'required_missing_fields':[], 'source_adapter':source,
        'provenance':{'valuation_currency':base,'as_of':as_of.isoformat(),'lots':provenance,
                      'account_totals_exact':{a:str(v) for a,v in observed.items()},'classifications':'explicit caller declarations',
                      'security_identity':{'mode':'within_provider_snapshot' if provider is not None else 'caller_canonical_ticker_assumption',
                          'provider_namespace':provider,'ticker_normalization':'strip().upper()',
                          'cross_provider_identity_resolution':False,
                          'assumption':'Each normalized non-cash ticker denotes one security across all supplied accounts; explicit rows require caller-resolved canonical tickers.'}},
        'validated_contract':'3.0','live_provider_integration_verified':False,'included_in_existing_released_wheel':False,
        'scope':'Exact snapshot normalization tested with documented-shape synthetic fixtures; no provider connection, FX, date-to-tax-period inference, tax advice or freshness guarantee.'}


def _hold(source,operation):
    try: return operation()
    except AdapterHold as exc: field,reason=exc.field,exc.reason
    except (ValueError,TypeError,KeyError,OverflowError,RecursionError,UnicodeError,csv.Error): field,reason='payload','MALFORMED_OR_UNSUPPORTED_INPUT'
    return {'status':'HOLD','request':None,'source_adapter':source,'required_missing_fields':[field],
            'reason':reason,'live_provider_integration_verified':False,'included_in_existing_released_wheel':False}


def normalize_custodian_records(records,*,declarations,max_non_cash_weight):
    return _hold('explicit_custodian_lot_rows',lambda:_finish(records,declarations,max_non_cash_weight,
        _need(declarations,'account_totals','declarations'),'explicit_custodian_lot_rows'))


def normalize_custodian_csv(text,*,declarations,max_non_cash_weight):
    def run():
        if not isinstance(text,str) or len(text)>4194304: raise AdapterHold('csv','INPUT_BOUND')
        reader=csv.DictReader(io.StringIO(text))
        if reader.fieldnames is None or tuple(reader.fieldnames)!=CSV_FIELDS: raise AdapterHold('csv.header','EXACT_DOCUMENTED_COLUMNS_REQUIRED')
        rows=[]
        for row in reader:
            if None in row or any(v is None for v in row.values()) or len(rows)>=10000: raise AdapterHold('csv.rows','ROW_SHAPE_OR_BOUND')
            rows.append(row)
        return _finish(rows,declarations,max_non_cash_weight,_need(declarations,'account_totals','declarations'),'explicit_custodian_csv')
    return _hold('explicit_custodian_csv',run)


def normalize_plaid_investments_payload(payload,*,declarations,max_non_cash_weight):
    def run():
        base,as_of,categories=_declarations(declarations);accounts={};securities={};records=[];totals={}
        for account in _rows(_need(payload,'accounts','payload'),'accounts',1000):
            aid=_id(_need(account,'account_id','account'),'account.account_id')
            if aid in accounts: raise AdapterHold('accounts','DUPLICATE_ACCOUNT')
            accounts[aid]=account
            balance=_need(account,'balances','account');_currency(_need(balance,'iso_currency_code','balances'),base,'balances.iso_currency_code')
            totals[aid]=_need(balance,'current','balances')
        if set(accounts)!=set(categories): raise AdapterHold('declarations.accounts','EXACT_ACCOUNT_COVERAGE_REQUIRED')
        for security in _rows(_need(payload,'securities','payload'),'securities'):
            sid=_id(_need(security,'security_id','security'),'security.security_id')
            if sid in securities: raise AdapterHold('securities','DUPLICATE_SECURITY')
            securities[sid]=security
        seen=set()
        for i,holding in enumerate(_rows(_need(payload,'holdings','payload'),'holdings')):
            path='holdings['+str(i)+']';aid=_need(holding,'account_id',path);sid=_need(holding,'security_id',path)
            if aid not in accounts or sid not in securities or (aid,sid) in seen: raise AdapterHold(path,'UNKNOWN_OR_DUPLICATE_HOLDING')
            seen.add((aid,sid));sec=securities[sid];asset=_asset(declarations,sid,path)
            if sec.get('type') in ('derivative','option'): raise AdapterHold(path,'DERIVATIVE_MULTIPLIER_NOT_SUPPORTED')
            ticker=_id(_need(sec,'ticker_symbol','security'),'security.ticker_symbol',32)
            _currency(_need(holding,'iso_currency_code',path),base,path+'.iso_currency_code')
            if sec.get('iso_currency_code') is not None: _currency(sec['iso_currency_code'],base,'security.iso_currency_code')
            qty=_number(_need(holding,'quantity',path),path+'.quantity',True);price=_number(_need(holding,'institution_price',path),path+'.institution_price',True)
            value=_number(_need(holding,'institution_value',path),path+'.institution_value')
            if qty*price!=value: raise AdapterHold(path,'HOLDING_PRICE_QUANTITY_VALUE_MISMATCH')
            if asset=='cash':
                if len(records)>=10000: raise AdapterHold('lots','TOTAL_LOT_BOUND')
                if sec.get('type')!='cash' or price!=1: raise AdapterHold(path,'CASH_EQUIVALENT_IS_NOT_AUTOMATICALLY_CURRENCY_CASH')
                records.append(_lot(aid,categories[aid],base,'CASH-'+str(i),ticker,'cash',qty,price,Fraction(1),None,'not_applicable',provider_security_id=sid));continue
            lot_qty=Fraction(0);lot_basis=Fraction(0)
            for j,raw in enumerate(_rows(_need(holding,'tax_lots',path),path+'.tax_lots')):
                lp=path+'.tax_lots['+str(j)+']'
                if len(records)>=10000: raise AdapterHold('lots','TOTAL_LOT_BOUND')
                lid=_id(_need(raw,'institution_lot_id',lp),lp+'.institution_lot_id')
                acquired=_date(_need(raw,'original_purchase_datetime',lp),as_of,lp+'.original_purchase_datetime')
                if _need(raw,'position_type',lp)!='LONG': raise AdapterHold(lp,'SHORT_OR_UNKNOWN_LOT_POSITION')
                quantity=_number(_need(raw,'quantity',lp),lp+'.quantity',True);basis=_number(_need(raw,'cost_basis',lp),lp+'.cost_basis')
                if raw.get('current_value') is not None and _number(raw['current_value'],path+'.lot.current_value')!=quantity*price: raise AdapterHold(path,'LOT_MARKET_VALUE_MISMATCH')
                records.append(_lot(aid,categories[aid],base,lid,ticker,asset,quantity,price,basis/quantity,acquired,_period(declarations,aid,lid,path),provider_security_id=sid))
                lot_qty+=quantity;lot_basis+=basis
            if lot_qty!=qty: raise AdapterHold(path+'.tax_lots','LOT_QUANTITY_COVERAGE_MISMATCH')
            if holding.get('cost_basis') is not None and _number(holding['cost_basis'],path+'.cost_basis')!=lot_basis: raise AdapterHold(path,'AGGREGATE_BASIS_MISMATCH')
        return _finish(records,declarations,max_non_cash_weight,totals,'plaid_investments_holdings_get',provider='plaid')
    return _hold('plaid_investments_holdings_get',run)


def normalize_snaptrade_holdings_payload(payload,*,declarations,max_non_cash_weight):
    """Combine explicit account_id + current positions/all and balances/v2 responses.

    The deprecated accountHoldings shape is intentionally not interpreted.
    Cash-equivalent positions overlap reported cash and therefore remain HOLD
    until a separately reconciled explicit custody-row input is supplied.
    """
    def run():
        base,as_of,categories=_declarations(declarations);records=[];totals={};seen=set()
        for block in _rows(payload,'account_snapshots',1000):
            aid=_id(_need(block,'account_id','snapshot'),'snapshot.account_id')
            if aid not in categories or aid in seen: raise AdapterHold('account_snapshots','UNKNOWN_OR_DUPLICATE_ACCOUNT')
            seen.add(aid);balances=_need(block,'balances','snapshot');positions=_need(block,'positions','snapshot')
            if type(balances) is not dict: raise AdapterHold('snapshot.balances','OBJECT_REQUIRED')
            if type(positions) is not dict: raise AdapterHold('snapshot.positions','OBJECT_REQUIRED')
            if balances.get('account_id')!=aid or balances.get('cash_or_margin')!='cash' or balances.get('margin') is not None: raise AdapterHold('balances','ACCOUNT_MISMATCH_OR_MARGIN_UNSUPPORTED')
            total=_need(balances,'net_value','balances');_currency(_need(total,'currency','net_value'),base,'net_value.currency');totals[aid]=_need(total,'amount','net_value')
            for kind,obj in (('positions',positions),('balances',balances)):
                freshness=_need(obj,'data_freshness',kind);_date(_need(freshness,'as_of',kind+'.data_freshness'),as_of,kind+'.data_freshness.as_of')
            cash_seen=set()
            for cash in _rows(_need(balances,'cash','balances'),'balances.cash',20,True):
                currency=_currency(_need(cash,'currency','cash'),base,'cash.currency')
                if currency in cash_seen: raise AdapterHold('balances.cash','DUPLICATE_CASH_CURRENCY')
                cash_seen.add(currency);amount=_number(_need(cash,'amount','cash'),'cash.amount')
                if amount and len(records)>=10000: raise AdapterHold('lots','TOTAL_LOT_BOUND')
                if amount: records.append(_lot(aid,categories[aid],currency,'CASH-'+currency,'CASH:'+currency,'cash',amount,Fraction(1),Fraction(1),None,'not_applicable'))
            instrument_seen=set()
            for pos in _rows(_need(positions,'results','positions'),'positions.results',10000,True):
                instrument=_need(pos,'instrument','position');sid=_id(_need(instrument,'id','instrument'),'instrument.id')
                if sid in instrument_seen: raise AdapterHold('positions','DUPLICATE_INSTRUMENT')
                instrument_seen.add(sid)
                if instrument.get('kind') not in {'stock','preferred_stock','adr','etf','mutualfund','cef','bond','crypto','other'}: raise AdapterHold('instrument.kind','UNSUPPORTED_INSTRUMENT')
                if pos.get('cash_equivalent') is not False: raise AdapterHold('position.cash_equivalent','CASH_OVERLAP_REQUIRES_EXPLICIT_RECONCILIATION')
                _currency(_need(pos,'currency','position'),base,'position.currency')
                if instrument.get('currency') is not None: _currency(instrument['currency'],base,'instrument.currency')
                ticker=_id(_need(instrument,'symbol','instrument'),'instrument.symbol',32);asset=_asset(declarations,sid,'position')
                if asset=='cash': raise AdapterHold('position.asset_class','SECURITY_NOT_AUTOMATIC_CASH')
                qty=_number(_need(pos,'units','position'),'position.units',True);price=_number(_need(pos,'price','position'),'position.price',True)
                lot_qty=Fraction(0);lot_basis=Fraction(0)
                for raw in _rows(_need(pos,'tax_lots','position'),'position.tax_lots'):
                    if len(records)>=10000: raise AdapterHold('lots','TOTAL_LOT_BOUND')
                    lid=_id(_need(raw,'lot_id','tax_lot'),'tax_lot.lot_id');acquired=_date(_need(raw,'original_purchase_date','tax_lot'),as_of,'tax_lot.original_purchase_date')
                    if _need(raw,'position_type','tax_lot')!='LONG': raise AdapterHold('tax_lot.position_type','SHORT_OR_UNKNOWN_LOT_POSITION')
                    quantity=_number(_need(raw,'quantity','tax_lot'),'tax_lot.quantity',True);basis=_number(_need(raw,'cost_basis','tax_lot'),'tax_lot.cost_basis')
                    if raw.get('current_value') is not None and _number(raw['current_value'],'tax_lot.current_value')!=quantity*price: raise AdapterHold('tax_lot.current_value','LOT_MARKET_VALUE_MISMATCH')
                    records.append(_lot(aid,categories[aid],base,lid,ticker,asset,quantity,price,basis/quantity,acquired,_period(declarations,aid,lid,'tax_lot'),provider_security_id=sid))
                    lot_qty+=quantity;lot_basis+=basis
                if lot_qty!=qty: raise AdapterHold('position.tax_lots','LOT_QUANTITY_COVERAGE_MISMATCH')
                if pos.get('cost_basis') is not None and _number(pos['cost_basis'],'position.cost_basis')*qty!=lot_basis: raise AdapterHold('position.cost_basis','AVERAGE_BASIS_AND_LOTS_MISMATCH')
        if seen!=set(categories): raise AdapterHold('account_snapshots','EXACT_ACCOUNT_COVERAGE_REQUIRED')
        return _finish(records,declarations,max_non_cash_weight,totals,'snaptrade_positions_all_and_balances_v2',provider='snaptrade')
    return _hold('snaptrade_positions_all_and_balances_v2',run)

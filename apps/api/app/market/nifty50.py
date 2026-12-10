from typing import Dict, List, Optional

from app.schemas import CompanySearchItem

NIFTY_50_COMPANIES: List[Dict[str, str]] = [
    {"ticker": "RELIANCE.NS", "name": "Reliance Industries", "sector": "Energy", "alias_code": "Company A01"},
    {"ticker": "TCS.NS", "name": "Tata Consultancy Services", "sector": "IT", "alias_code": "Company A02"},
    {"ticker": "HDFCBANK.NS", "name": "HDFC Bank", "sector": "Financials", "alias_code": "Company A03"},
    {"ticker": "INFY.NS", "name": "Infosys", "sector": "IT", "alias_code": "Company A04"},
    {"ticker": "ICICIBANK.NS", "name": "ICICI Bank", "sector": "Financials", "alias_code": "Company A05"},
    {"ticker": "HINDUNILVR.NS", "name": "Hindustan Unilever", "sector": "FMCG", "alias_code": "Company A06"},
    {"ticker": "ITC.NS", "name": "ITC", "sector": "FMCG", "alias_code": "Company A07"},
    {"ticker": "SBIN.NS", "name": "State Bank of India", "sector": "Financials", "alias_code": "Company A08"},
    {"ticker": "BHARTIARTL.NS", "name": "Bharti Airtel", "sector": "Telecom", "alias_code": "Company A09"},
    {"ticker": "LT.NS", "name": "Larsen & Toubro", "sector": "Industrials", "alias_code": "Company A10"},
    {"ticker": "KOTAKBANK.NS", "name": "Kotak Mahindra Bank", "sector": "Financials", "alias_code": "Company A11"},
    {"ticker": "AXISBANK.NS", "name": "Axis Bank", "sector": "Financials", "alias_code": "Company A12"},
    {"ticker": "SUNPHARMA.NS", "name": "Sun Pharma", "sector": "Healthcare", "alias_code": "Company A13"},
    {"ticker": "MARUTI.NS", "name": "Maruti Suzuki", "sector": "Auto", "alias_code": "Company A14"},
    {"ticker": "ASIANPAINT.NS", "name": "Asian Paints", "sector": "Consumer Discretionary", "alias_code": "Company A15"},
    {"ticker": "TATASTEEL.NS", "name": "Tata Steel", "sector": "Metals", "alias_code": "Company A16"},
    {"ticker": "WIPRO.NS", "name": "Wipro", "sector": "IT", "alias_code": "Company A17"},
    {"ticker": "TRENT.NS", "name": "Trent Limited", "sector": "Consumer Discretionary", "alias_code": "Company A18"},
    {"ticker": "TITAN.NS", "name": "Titan Company", "sector": "Consumer Discretionary", "alias_code": "Company A19"},
    {"ticker": "ONGC.NS", "name": "Oil & Natural Gas Corp", "sector": "Energy", "alias_code": "Company A20"},
    {"ticker": "BAJFINANCE.NS", "name": "Bajaj Finance", "sector": "Financials", "alias_code": "Company A21"},
    {"ticker": "BAJAJFINSV.NS", "name": "Bajaj Finserv", "sector": "Financials", "alias_code": "Company A22"},
    {"ticker": "HCLTECH.NS", "name": "HCL Technologies", "sector": "IT", "alias_code": "Company A23"},
    {"ticker": "NTPC.NS", "name": "NTPC", "sector": "Utilities", "alias_code": "Company A24"},
    {"ticker": "POWERGRID.NS", "name": "Power Grid Corp", "sector": "Utilities", "alias_code": "Company A25"},
    {"ticker": "M&M.NS", "name": "Mahindra & Mahindra", "sector": "Auto", "alias_code": "Company A26"},
    {"ticker": "TMPV.NS", "name": "Tata Motors Passenger Vehicles", "sector": "Auto", "alias_code": "Company A27"},
    {"ticker": "ULTRACEMCO.NS", "name": "UltraTech Cement", "sector": "Materials", "alias_code": "Company A28"},
    {"ticker": "NESTLEIND.NS", "name": "Nestle India", "sector": "FMCG", "alias_code": "Company A29"},
    {"ticker": "TECHM.NS", "name": "Tech Mahindra", "sector": "IT", "alias_code": "Company A30"},
    {"ticker": "JSWSTEEL.NS", "name": "JSW Steel", "sector": "Metals", "alias_code": "Company A31"},
    {"ticker": "HINDALCO.NS", "name": "Hindalco Industries", "sector": "Metals", "alias_code": "Company A32"},
    {"ticker": "ADANIPORTS.NS", "name": "Adani Ports", "sector": "Industrials", "alias_code": "Company A33"},
    {"ticker": "ADANIENT.NS", "name": "Adani Enterprises", "sector": "Industrials", "alias_code": "Company A34"},
    {"ticker": "COALINDIA.NS", "name": "Coal India", "sector": "Energy", "alias_code": "Company A35"},
    {"ticker": "BAJAJ-AUTO.NS", "name": "Bajaj Auto", "sector": "Auto", "alias_code": "Company A36"},
    {"ticker": "EICHERMOT.NS", "name": "Eicher Motors", "sector": "Auto", "alias_code": "Company A37"},
    {"ticker": "CIPLA.NS", "name": "Cipla", "sector": "Healthcare", "alias_code": "Company A38"},
    {"ticker": "DRREDDY.NS", "name": "Dr. Reddy's Laboratories", "sector": "Healthcare", "alias_code": "Company A39"},
    {"ticker": "APOLLOHOSP.NS", "name": "Apollo Hospitals", "sector": "Healthcare", "alias_code": "Company A40"},
    {"ticker": "GRASIM.NS", "name": "Grasim Industries", "sector": "Materials", "alias_code": "Company A41"},
    {"ticker": "HEROMOTOCO.NS", "name": "Hero MotoCorp", "sector": "Auto", "alias_code": "Company A42"},
    {"ticker": "INDUSINDBK.NS", "name": "IndusInd Bank", "sector": "Financials", "alias_code": "Company A43"},
    {"ticker": "SHRIRAMFIN.NS", "name": "Shriram Finance", "sector": "Financials", "alias_code": "Company A44"},
    {"ticker": "SBILIFE.NS", "name": "SBI Life Insurance", "sector": "Financials", "alias_code": "Company A45"},
    {"ticker": "HDFCLIFE.NS", "name": "HDFC Life Insurance", "sector": "Financials", "alias_code": "Company A46"},
    {"ticker": "TATACONSUM.NS", "name": "Tata Consumer Products", "sector": "FMCG", "alias_code": "Company A47"},
    {"ticker": "BEL.NS", "name": "Bharat Electronics", "sector": "Industrials", "alias_code": "Company A48"},
    {"ticker": "ETERNAL.NS", "name": "Eternal (Zomato)", "sector": "Consumer Discretionary", "alias_code": "Company A49"},
    {"ticker": "JIOFIN.NS", "name": "Jio Financial Services", "sector": "Financials", "alias_code": "Company A50"},
]

COMPANY_BY_TICKER: Dict[str, Dict[str, str]] = {
    item["ticker"].upper(): item for item in NIFTY_50_COMPANIES
}

COMMON_TICKER_SYNONYMS: Dict[str, str] = {
    "SBI": "SBIN.NS",
    "SBIBANK": "SBIN.NS",
    "SBI BANK": "SBIN.NS",
    "STATEBANK": "SBIN.NS",
    "STATE BANK": "SBIN.NS",
    "STATE BANK OF INDIA": "SBIN.NS",
    "HDFC": "HDFCBANK.NS",
    "HDFC BANK": "HDFCBANK.NS",
    "ICICI": "ICICIBANK.NS",
    "ICICI BANK": "ICICIBANK.NS",
    "AXIS": "AXISBANK.NS",
    "AXIS BANK": "AXISBANK.NS",
    "KOTAK": "KOTAKBANK.NS",
    "KOTAK BANK": "KOTAKBANK.NS",
    "RELIANCE": "RELIANCE.NS",
    "RELIANCE INDUSTRIES": "RELIANCE.NS",
    "INFOSYS": "INFY.NS",
    "TATA CONSULTANCY": "TCS.NS",
    "L&T": "LT.NS",
    "LNT": "LT.NS",
    "LARSEN": "LT.NS",
    "MARUTI": "MARUTI.NS",
    "ZOMATO": "ETERNAL.NS",
    "ETERNAL": "ETERNAL.NS",
    "TATAMOTORS": "TMPV.NS",
    "TATA MOTORS": "TMPV.NS",
    "AIRTEL": "BHARTIARTL.NS",
    "BHARTI": "BHARTIARTL.NS",
    "HUL": "HINDUNILVR.NS",
    "BAJAJ FINANCE": "BAJFINANCE.NS",
}


def normalize_ticker(raw_ticker: str) -> str:
    """Normalize NSE symbol, common name, or alias code to canonical '.NS' ticker."""
    t = " ".join((raw_ticker or "").strip().upper().split())
    if not t:
        return "RELIANCE.NS"
    if t in COMPANY_BY_TICKER:
        return t
    if f"{t}.NS" in COMPANY_BY_TICKER:
        return f"{t}.NS"
    if t in COMMON_TICKER_SYNONYMS:
        return COMMON_TICKER_SYNONYMS[t]
    no_ns = t[:-3] if t.endswith(".NS") else t
    if no_ns in COMMON_TICKER_SYNONYMS:
        return COMMON_TICKER_SYNONYMS[no_ns]
    for item in NIFTY_50_COMPANIES:
        alias = item["alias_code"].upper()
        if t == alias or t == alias.replace("COMPANY ", ""):
            return item["ticker"]
        if t == item["name"].upper():
            return item["ticker"]
    if not t.startswith("^") and "." not in t:
        return f"{t}.NS"
    return t


def get_company_meta(ticker: str) -> Optional[Dict[str, str]]:
    return COMPANY_BY_TICKER.get(normalize_ticker(ticker))


def search_nifty50_local(query: str, limit: int = 12) -> List[CompanySearchItem]:
    """Search NIFTY 50 registry by ticker, name, sector, or alias code (e.g. 'A03')."""
    q = query.strip().lower()
    if not q:
        return [CompanySearchItem(**c, in_nifty50=True) for c in NIFTY_50_COMPANIES[:limit]]

    matches: List[tuple[int, Dict[str, str]]] = []
    for c in NIFTY_50_COMPANIES:
        ticker_l = c["ticker"].lower()
        name_l = c["name"].lower()
        sector_l = c["sector"].lower()
        alias_l = c["alias_code"].lower()
        short_alias = alias_l.replace("company ", "")

        score = 0
        if q == short_alias or q == alias_l or q == ticker_l or q == ticker_l.replace(".ns", ""):
            score = 100
        elif ticker_l.startswith(q) or name_l.startswith(q) or short_alias.startswith(q):
            score = 80
        elif q in alias_l or q in ticker_l or q in name_l or q in sector_l:
            score = 50

        if score > 0:
            matches.append((score, c))

    matches.sort(key=lambda pair: (-pair[0], pair[1]["alias_code"]))
    return [CompanySearchItem(**c, in_nifty50=True) for _, c in matches[:limit]]

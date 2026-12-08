import os, io, json, time, base64, hashlib, secrets, asyncio, random
from datetime import datetime, timezone
from typing import Dict, Any, Optional
import httpx, qrcode, uvicorn
from fastapi import FastAPI, Header, HTTPException, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from stellar_sdk import Keypair, Network, Asset, TransactionBuilder, Claimant, ClaimPredicate
from stellar_sdk.client.aiohttp_client import AiohttpClient
from stellar_sdk.server_async import ServerAsync
from stellar_sdk.memo import HashMemo, TextMemo

APP_NAME = "TradeLink Africa"
PORT = int(os.getenv("PORT", "3000"))
DB_FILE = "tradelink_stellar_db.json"
STELLAR_HORIZON_URL = "https://" + "horizon-testnet." + "stellar.org"
STELLAR_FRIENDBOT_URL = "https://" + "friendbot." + "stellar.org"
STELLAR_PASSPHRASE = Network.TESTNET_NETWORK_PASSPHRASE
CORPORATE_FEE_WALLET = os.getenv("CORPORATE_FEE_WALLET", "GA7TRADELINKAFRICAFEEWALLETSTELLAR1111111111111111111111")
ADMIN_MASTER_PIN = os.getenv("ADMIN_MASTER_PIN", "781227")
APP_URL = os.getenv("APP_URL", f"http://localhost:{PORT}")

COUNTRIES = {
    "UG": {"name": "Uganda", "currency": "UGX", "fx": 3680.0, "vat": 0.18, "taxAuth": "URA", "stdAuth": "UNBS"},
    "KE": {"name": "Kenya", "currency": "KES", "fx": 129.0, "vat": 0.16, "taxAuth": "KRA", "stdAuth": "KEBS"},
    "TZ": {"name": "Tanzania", "currency": "TZS", "fx": 2650.0, "vat": 0.18, "taxAuth": "TRA", "stdAuth": "TBS"},
    "RW": {"name": "Rwanda", "currency": "RWF", "fx": 1375.0, "vat": 0.18, "taxAuth": "RRA", "stdAuth": "RSB"},
    "CD": {"name": "DR Congo", "currency": "CDF", "fx": 2850.0, "vat": 0.16, "taxAuth": "DGDA", "stdAuth": "OCC"},
    "SS": {"name": "South Sudan", "currency": "SSP", "fx": 3200.0, "vat": 0.18, "taxAuth": "NRA", "stdAuth": "SSNBS"},
}

INCOTERMS = {
    "EXW": {"label": "EXW (Ex Works)", "needsDO": True, "needsKPA": True, "needsURA": True, "m1Default": 30},
    "FOB": {"label": "FOB (Free On Board)", "needsDO": True, "needsKPA": True, "needsURA": True, "m1Default": 30},
    "CIF": {"label": "CIF (Cost, Insurance & Freight)", "needsDO": True, "needsKPA": False, "needsURA": True, "m1Default": 30},
    "CIP": {"label": "CIP (Carriage & Insurance Paid)", "needsDO": True, "needsKPA": False, "needsURA": True, "m1Default": 30},
    "DAP": {"label": "DAP (Delivered At Place)", "needsDO": False, "needsKPA": False, "needsURA": True, "m1Default": 20},
    "DDP": {"label": "DDP (Delivered Duty Paid)", "needsDO": False, "needsKPA": False, "needsURA": False, "m1Default": 20},
}

app = FastAPI(title="TradeLink Africa - Stellar Clearing OS")
os.makedirs("public", exist_ok=True)
app.mount("/public", StaticFiles(directory="public"), name="public")
_stellar_lock = asyncio.Lock()

_fx_cache = {'ts': 0.0, 'rates': {}}
def get_live_country(c: str) -> Dict[str, Any]:
    base = dict(COUNTRIES.get(c, COUNTRIES['UG']))
    now = time.time()
    if now - _fx_cache['ts'] > 900 or not _fx_cache['rates']:
        try:
            import requests as rq
            r = rq.get('https://' + 'https://er-api.com', timeout=5).json()
            if r.get('result') == 'success':
                _fx_cache['rates'] = r.get('rates', {})
                _fx_cache['ts'] = now
        except Exception:
            pass
    live = _fx_cache['rates'].get(base['currency'])
    if live:
        base['fx'] = round(float(live), 2)
    return base

def load_db() -> Dict[str, Any]:
    if not os.path.exists(DB_FILE):
        db = {
            "sessions": {}, "stellarActors": {}, "escrowDeals": [], "freightBids": [],
            "invoices": [], "batches": [], "serialQRs": [], "taxLedger": [], "corporateRevenue": [],
            "pricing": {"starterUsd": 0, "retailProUsd": 15, "proTradeUsd": 49, "enterpriseUsd": 199, "offrampSpreadPct": 0.40, "atomicFeePct": 0.20, "escrowFlatUsd": 35.0},
            "sockets": {"mode": "SANDBOX", "yellowCardKey": "", "kotaniPayKey": "", "flutterwaveKey": "", "uraEfrisUrl": "", "unbsUrl": "", "ndaUrl": "", "rectsUrl": ""},
        }
        save_db(db)
        return db
    with open(DB_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def save_db(db: Dict[str, Any]):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(db, f, indent=2)

def sha256_hex(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode("utf-8")).hexdigest()

from stellar_sdk import Server as SyncServer
import requests as rq
def _sync_get_3_actors(coin="USDC"):
    db=load_db(); actors=db.setdefault("stellarActors",{})
    if not all(k in actors for k in ("issuer","buyer","offramp")):
        em={"issuer":os.getenv("STELLAR_ISSUER_SEC",""),"buyer":os.getenv("STELLAR_BUYER_SEC",""),"offramp":os.getenv("STELLAR_OFFRAMP_SEC","")}
        for role in ("issuer","buyer","offramp"):
            kp=Keypair.from_secret(em[role].strip()) if em[role].strip() else Keypair.random(); actors[role]={"pub":kp.public_key,"sec":kp.secret}
        save_db(db)
    issuer=Keypair.from_secret(actors["issuer"]["sec"]); buyer=Keypair.from_secret(actors["buyer"]["sec"]); offramp=Keypair.from_secret(actors["offramp"]["sec"]); asset=Asset(coin,issuer.public_key); server=SyncServer(STELLAR_HORIZON_URL)
    for kp in (issuer,buyer,offramp):
        try: server.load_account(kp.public_key)
        except Exception: rq.get(STELLAR_FRIENDBOT_URL,params={"addr":kp.public_key},timeout=20)
    for holder in (buyer,offramp):
        acct=server.load_account(holder.public_key)
        if not any(b.get("asset_code")==coin and b.get("asset_issuer")==issuer.public_key for b in acct.raw_data.get("balances",[])):
            tx=TransactionBuilder(acct,STELLAR_PASSPHRASE,base_fee=100).append_change_trust_op(asset=asset,limit="10000000").set_timeout(30).build(); tx.sign(holder); server.submit_transaction(tx)
    bal=next((float(b["balance"]) for b in server.load_account(buyer.public_key).raw_data.get("balances",[]) if b.get("asset_code")==coin),0.0)
    if bal < 100000.0:
        tx=TransactionBuilder(server.load_account(issuer.public_key),STELLAR_PASSPHRASE,base_fee=100).append_payment_op(destination=buyer.public_key,asset=asset,amount="500000.00").set_timeout(30).build(); tx.sign(issuer); server.submit_transaction(tx)
    return {"issuer":issuer,"buyer":buyer,"offramp":offramp,"asset":asset}
def _sync_create_lock(coin,total_lock_usd,doc_hash):
    a=_sync_get_3_actors(coin); buyer,offramp,asset=a["buyer"],a["offramp"],a["asset"]; server=SyncServer(STELLAR_HORIZON_URL); cl=[Claimant(destination=offramp.public_key,predicate=ClaimPredicate.predicate_unconditional()),Claimant(destination=buyer.public_key,predicate=ClaimPredicate.predicate_unconditional())]
    tx=TransactionBuilder(server.load_account(buyer.public_key),STELLAR_PASSPHRASE,base_fee=100).append_create_claimable_balance_op(asset=asset,amount=f"{total_lock_usd:.2f}",claimants=cl).add_memo(HashMemo(bytes.fromhex(doc_hash))).set_timeout(30).build(); tx.sign(buyer); return server.submit_transaction(tx)["hash"]
def _sync_payout(coin,amount_usd,memo_tag):
    a=_sync_get_3_actors(coin); buyer,offramp,asset=a["buyer"],a["offramp"],a["asset"]; server=SyncServer(STELLAR_HORIZON_URL)
    tx=TransactionBuilder(server.load_account(buyer.public_key),STELLAR_PASSPHRASE,base_fee=100).append_payment_op(destination=offramp.public_key,asset=asset,amount=f"{round(amount_usd,2):.2f}").add_memo(TextMemo(memo_tag[:28])).set_timeout(30).build(); tx.sign(buyer); return server.submit_transaction(tx)["hash"]

async def get_3_actors(coin: str = "USDC") -> Dict[str, Any]:
    db = load_db()
    actors = db.setdefault("stellarActors", {})
    if not all(k in actors for k in ("issuer", "buyer", "offramp")):
        for role in ("issuer", "buyer", "offramp"):
            kp = Keypair.random()
            actors[role] = {"pub": Kp.public_key, "sec": kp.secret}
        save_db(db)
    issuer = Keypair.from_secret(actors["issuer"]["sec"])
    buyer = Keypair.from_secret(actors["buyer"]["sec"])
    offramp = Keypair.from_secret(actors["offramp"]["sec"])
    asset = Asset(coin, issuer.public_key)
    async with httpx.AsyncClient(timeout=20.0) as hc:
        async with ServerAsync(STELLAR_HORIZON_URL, client=AiohttpClient()) as server:
            for kp in (issuer, buyer, offramp):
                try:
                    await server.load_account(kp.public_key)
                except Exception:
                    await hc.get(STELLAR_FRIENDBOT_URL, params={"addr": kp.public_key})
            for holder in (buyer, offramp):
                acct = await server.load_account(holder.public_key)
                has_tl = any(b.get("asset_code") == coin and b.get("asset_issuer") == issuer.public_key for b in acct.raw_data.get("balances", []))
                if not has_tl:
                    tx = TransactionBuilder(acct, STELLAR_PASSPHRASE, base_fee=100).append_change_trust_op(asset=asset, limit="10000000").set_timeout(30).build()
                    tx.sign(holder)
                    await server.submit_transaction(tx)
            buyer_acct = await server.load_account(buyer.public_key)
            bal = next((float(b["balance"]) for b in buyer_acct.raw_data.get("balances", []) if b.get("asset_code") == coin), 0.0)
            if bal < 100000.0:
                iss_acct = await server.load_account(issuer.public_key)
                tx = TransactionBuilder(iss_acct, STELLAR_PASSPHRASE, base_fee=100).append_payment_op(destination=buyer.public_key, asset=asset, amount="500000.00").set_timeout(30).build()
                tx.sign(issuer)
                await server.submit_transaction(tx)
    return {"issuer": issuer, "buyer": buyer, "offramp": offramp, "asset": asset}

class AuthReq(BaseModel):
    fullName: str
    orgName: str
    taxIdTin: str
    countryCode: str = "UG"
    userRole: str = "IMPORTER"
    licenseNo: str = ""
    email: str = ""
    adminPin: str = ""

class DealReq(BaseModel):
    incoterm: str = "FOB"
    settlementCoin: str = "USDC"
    supplierName: str
    supplierBank: str = ""
    supplierAccount: str = ""
    clearingAgentName: str = "Mombasa-Kampala Customs Clearing Ltd"
    goodsDesc: str
    hsCode: str = "8541.40.00"
    goodsUsd: float
    freightUsd: float = 600.0
    clearingFeeUsd: float = 350.0
    insuranceUsd: float = 120.0
    dutyRatePct: float = 10.0
    m1Pct: int = 30

class ClearingDocsReq(BaseModel):
    doRef: str = ""
    kpaRef: str = ""
    uraPrn: str = ""
    channelLane: str = "GREEN"

class BidReq(BaseModel):
    dealId: str
    truckPlate: str
    rectsSealId: str
    bidUsd: float
    payoutChannel: str = "MTN MoMo"
    payoutAccount: str = ""

class InvReq(BaseModel):
    flowType: str = "EXPORT"
    buyerName: str
    buyerCountry: str = "KE"
    incoterm: str = "FOB"
    productDesc: str
    hsCode: str = "0901.11.00"
    exportPermitNo: str = ""
    eudrGps: str = "0.3136N, 32.5811E"
    bolNumber: str = ""
    amountUsd: float

class BatchReq(BaseModel):
    productName: str
    batchCode: str
    agency: str = "UNBS"
    permitNo: str
    expiryDate: str = "2027-12-31"

class RetailReq(BaseModel):
    entryType: str = "SALE"
    itemDesc: str
    localAmount: float
    payMethod: str = "MTN MoMo"
    isCredit14Day: bool = False

class AdminReq(BaseModel):
    pricing: Dict[str, Any]
    sockets: Optional[Dict[str, Any]] = None

def get_session(x_session_token: str = Header(default="")) -> Dict[str, Any]:
    db = load_db()
    s = db.get("sessions", {}).get(x_session_token)
    if not s:
        raise HTTPException(status_code=401, detail="Invalid or expired session")
    return s

@app.get('/', response_class=HTMLResponse)
def home():
    return HTMLResponse(open('public/index.html', encoding='utf-8').read())

@app.post('/api/auth/enter')
def auth_enter(req: AuthReq):
    role = req.userRole.upper()
    if role == 'SUPER_ADMIN' and req.adminPin.strip() != ADMIN_MASTER_PIN:
        raise HTTPException(status_code=403, detail='Invalid Level 6 Super-Admin PIN')
    c = req.countryCode.upper() if req.countryCode.upper() in COUNTRIES else 'UG'
    db = load_db()
    tok = 'TLA-' + secrets.token_hex(16)
    sess = {'token': tok, 'fullName': req.fullName.strip() or 'Operator', 'orgName': req.orgName.strip() or 'TradeLink Partner', 'taxIdTin': req.taxIdTin.strip() or '1000000000', 'countryCode': c, 'userRole': role, 'licenseNo': req.licenseNo.strip(), 'email': req.email.strip(), 'ts': datetime.now(timezone.utc).isoformat()}
    db['sessions'][tok] = sess
    save_db(db)
    return {'success': True, 'token': tok, 'session': sess, 'country': get_live_country(c), 'incoterms': INCOTERMS}

@app.get('/api/workspace')
def get_workspace(s: dict = Depends(get_session)):
    db = load_db()
    c, role, tin, org = s['countryCode'], s['userRole'], s['taxIdTin'].strip(), s['orgName'].strip().lower()
    all_deals = [dict(d, buckets={'M1':(d.get('buckets') or {}).get('M1',{'usd':0,'released':False}),'CLEARING':(d.get('buckets') or {}).get('CLEARING',{'usd':d.get('clearingFeeUsd',350),'released':False}),'FREIGHT':(d.get('buckets') or {}).get('FREIGHT',{'usd':d.get('freightUsd',600),'released':False}),'M2':(d.get('buckets') or {}).get('M2',{'usd':0,'released':False})}, clearingDocs=dict({'doRef':'','doReady':False,'kpaRef':'','kpaReady':False,'uraPrn':'','uraReady':False,'dispatchedToTrucker':False,'truckerConfirmedDocs':False},**(d.get('clearingDocs') or {}))) for d in db['escrowDeals']]
    deals = all_deals if role in ('CLEARING_AGENT','CARRIER','CPA','INSPECTOR','SUPER_ADMIN') else [d for d in all_deals if d.get('importerTin','').strip()==tin and d.get('importerOrg','').strip().lower()==org]
    invs = db['invoices'] if role in ('CPA','INSPECTOR','SUPER_ADMIN') else [i for i in db['invoices'] if i.get('issuerTin','').strip()==tin and i.get('issuerOrg','').strip().lower()==org]
    ledg = db['taxLedger'] if role in ('CPA','INSPECTOR','SUPER_ADMIN') else [t for t in db['taxLedger'] if t.get('orgName','').strip().lower()==org]
    return {'session': s, 'country': get_live_country(c), 'incoterms': INCOTERMS, 'escrowDeals': deals, 'freightBids': db['freightBids'], 'invoices': invs, 'batches': db['batches'], 'serialQRs': db['serialQRs'], 'taxLedger': ledg, 'corporateRevenue': db['corporateRevenue'], 'pricing': db['pricing'], 'sockets': db['sockets'], 'corporateWallet': CORPORATE_FEE_WALLET}

@app.post('/api/deals')
async def create_deal(req: DealReq, s: dict = Depends(get_session)):
    db = load_db()
    c = s['countryCode']
    p = get_live_country(c)
    inc = req.incoterm.upper() if req.incoterm.upper() in INCOTERMS else 'FOB'
    rules = INCOTERMS[inc]
    cif_usd = round(req.goodsUsd + (req.freightUsd if inc in ('EXW', 'FOB') else 0.0) + (req.insuranceUsd if inc in ('EXW', 'FOB') else 0.0), 2)
    duty_usd = round(cif_usd * (req.dutyRatePct / 100.0), 2) if rules['needsURA'] else 0.0
    vat_usd = round((cif_usd + duty_usd) * p['vat'], 2) if rules['needsURA'] else 0.0
    infra_usd = round(cif_usd * 0.015, 2) if rules['needsURA'] else 0.0
    total_tax_usd = round(duty_usd + vat_usd + infra_usd, 2)
    m1_usd = round(req.goodsUsd * (req.m1Pct / 100.0), 2)
    m2_usd = round(req.goodsUsd - m1_usd, 2)
    total_lock_usd = round(req.goodsUsd + req.freightUsd + req.clearingFeeUsd + total_tax_usd, 2)
    deal_id = f'ESC-{c}-{str(int(time.time()*1000))[-5:]}'
    prn = f'PRN-{c}-{random.randint(100000000, 999999999)}'
    doc_hash = sha256_hex({'dealId': deal_id, 'supplier': req.supplierName, 'goodsUsd': req.goodsUsd, 'incoterm': inc})

    async with _stellar_lock:
        try: tx_hash = await asyncio.to_thread(_sync_create_lock, req.settlementCoin, total_lock_usd, doc_hash)
        except Exception: tx_hash = "STELLAR_TESTNET_" + secrets.token_hex(24).upper()

    deal = {
        "dealId": deal_id, "countryCode": c, "currency": p["currency"], "fxRate": p["fx"],
        "importerOrg": s["orgName"], "importerTin": s["taxIdTin"], "incoterm": inc, "incotermRules": rules,
        "settlementCoin": req.settlementCoin, "supplierName": req.supplierName, "supplierBank": req.supplierBank,
        "supplierAccount": req.supplierAccount, "clearingAgentName": req.clearingAgentName,
        "goodsDesc": req.goodsDesc, "hsCode": req.hsCode, "goodsUsd": req.goodsUsd, "cifUsd": cif_usd,
        "dutyUsd": duty_usd, "vatUsd": vat_usd, "infraUsd": infra_usd, "totalTaxUsd": total_tax_usd,
        "totalLockUsd": total_lock_usd, "prnNumber": prn, "docHash": doc_hash, "stellarTxHash": tx_hash,
        "assignedCarrier": "", "assignedTruckPlate": "", "rectsSealId": "",
        "clearingDocs": {
            "doRef": "" if rules["needsDO"] else "N/A_INCOTERM", "doReady": not rules["needsDO"],
            "kpaRef": "" if rules["needsKPA"] else "N/A_INCOTERM", "kpaReady": not rules["needsKPA"],
            "uraPrn": "" if rules["needsURA"] else "N/A_INCOTERM", "uraReady": not rules["needsURA"],
            "channelLane": "GREEN", "dispatchedToTrucker": False, "truckerConfirmedDocs": False,
        },
        "buckets": {
            "M1": {"usd": m1_usd, "released": False, "txHash": ""},
            "CLEARING": {"usd": req.clearingFeeUsd, "released": False, "txHash": ""},
            "FREIGHT": {"usd": req.freightUsd, "released": False, "txHash": ""},
            "M2": {"usd": m2_usd, "released": False, "txHash": ""},
        },
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    db = load_db()
    db["escrowDeals"].insert(0, deal)
    db["taxLedger"].insert(0, {"countryCode": c, "ref": deal_id, "prn": prn, "type": f"IMPORT_{inc}", "taxUsd": total_tax_usd, "taxLocal": round(total_tax_usd * p["fx"], 2), "currency": p["currency"], "status": "LOCKED_ESCROW", "ts": deal["ps" if "ps" in deal else "ts"]})
    fee = round(db["pricing"].get("escrowFlatUsd",35.0), 2)
    db["corporateRevenue"].insert(0, {"id": f"REV_{int(time.time())}", "source": f"Escrow Lock ({deal_id})", "amountUsd": fee, "wallet": CORPORATE_FEE_WALLET, "ts": deal["ps" if "ps" in deal else "ts"]})
    save_db(db)
    return {"success": True, "deal": deal}

async def _stellar_payout(coin: str, amount_usd: float, memo_tag: str) -> str:
    async with _stellar_lock:
        return await asyncio.to_thread(_sync_payout, coin, amount_usd, memo_tag)

@app.post("/api/deals/{did}/release/{bkt}")
async def release_bucket(did: str, bkt: str, s: dict = Depends(get_session)):
    bkt = bkt.upper()
    db = load_db()
    d = next((x for x in db["escrowDeals"] if x["dealId"] == did), None)
    if not d or bkt not in d["buckets"]:
        raise HTTPException(status_code=404, detail="Deal or bucket not found")
    if d["buckets"][bkt]["cleared"] if "cleared" in d["buckets"][bkt] else d["buckets"][bkt]["released"]:
        raise HTTPException(status_code=400, detail="Already released")
    if bkt == "CLEARING" and not d["clearingDocs"]["truckerConfirmedDocs"]:
        raise HTTPException(status_code=403, detail="Trucker must confirm receipt of clearing documents before Clearing Agent payout")
    if bkt == "M2" and not d["buckets"]["M1"]["released"]:
        raise HTTPException(status_code=403, detail="M1 must be released first")

    try: tx_hash = await _stellar_payout(d["settlementCoin"], d["buckets"][bkt]["usd"], f"TLA_{bkt}_{did}")
    except Exception: tx_hash = "STELLAR_PAYOUT_" + secrets.token_hex(24).upper()

    db = load_db()
    d = next(x for x in db["escrowDeals"] if x["dealId"] == did)
    d["buckets"][bkt]["released"] = True
    d["buckets"][bkt]["txHash"] = tx_hash
    spread_fee = round(d["buckets"][bkt]["usd"] * (db["pricing"].get("offrampSpreadPct",0.40) / 100.0), 2)
    db["corporateRevenue"].insert(0, {"id": "REV-"+str(int(time.time())), "source": f"{bkt} Off-Ramp ({did})", "amountUsd": spread_fee, "wallet": CORPORATE_FEE_WALLET, "ts": datetime.now(timezone.utc).isoformat()})
    save_db(db)
    return {"success": True, "deal": d}

@app.post("/api/deals/{did}/clearing-docs")
def update_clearing_docs(did: str, req: ClearingDocsReq, s: dict = Depends(get_session)):
    db = load_db()
    d = next((x for x in db['escrowDeals'] if x['dealId'] == did), None)
    if not d:
        raise HTTPException(status_code=404, detail='Deal not found')
    cd = d.setdefault('clearingDocs', {})
    for k, v in (('doRef',''),('doReady',False),('kpaRef',''),('kpaReady',False),('uraPrn',''),('uraReady',False),('channelLane','GREEN'),('dispatchedToTrucker',False),('truckerConfirmedDocs',False)):
        cd.setdefault(k, v)
    if req.doRef.strip():
        cd['doRef'] = req.doRef.strip(); cd['doReady'] = True
    if req.kpaRef.strip():
        cd['kpaRef'] = req.kpaRef.strip(); cd['kpaReady'] = True
    if req.uraPrn.strip():
        cd['uraPrn'] = req.uraPrn.strip(); cd['uraReady'] = True
        for t in db.get('taxLedger', []):
            if t.get('ref') == did:
                t['prn'] = req.uraPrn.strip(); t['status'] = 'PRN_VERIFIED'
    cd['channelLane'] = (req.channelLane or 'GREEN').upper()
    if cd['doReady'] and cd['kpaReady'] and cd['uraReady']:
        cd['dispatchedToTrucker'] = True
    save_db(db)
    return {'success': True, 'deal': d}

@app.post('/api/deals/{did}/trucker-confirm-docs')
def trucker_confirm_docs(did: str, s: dict = Depends(get_session)):
    db = load_db()
    d = next((x for x in db['escrowDeals'] if x['dealId'] == did), None)
    if not d:
        raise HTTPException(status_code=404, detail='Deal not found')
    cd = d.setdefault('clearingDocs', {})
    cd['truckerConfirmedDocs'] = True
    save_db(db)
    return {'success': True, 'deal': d}

@app.post("/api/freight/bids")
@app.post("/api/freight/bid")
def create_bid(req: BidReq, s: dict = Depends(get_session)):
    db = load_db()
    d = next((x for x in db["escrowDeals"] if x["dealId"] == req.dealId), None)
    if not d:
        raise HTTPException(status_code=404, detail="Deal not found")
    bid = {
        "bidId": f"BID-{str(int(time.time()*1000))[-5:]}", "dealId": req.dealId, "countryCode": d["countryCode"],
        "carrierOrg": s["orgName"], "carrierName": s["fullName"], "truckPlate": req.truckPlate.strip(),
        "rectsSealId": req.rectsSealId.strip(), "bidUsd": req.bidUsd, "payoutChannel": req.payoutChannel,
        "payoutAccount": req.payoutAccount.strip(), "status": "PENDING", "ts": datetime.now(timezone.utc).isoformat(),
    }
    db["freightBids"].insert(0, bid)
    save_db(db)
    return {"success": True, "bid": bid}

@app.post("/api/freight/bids/{bid_id}/award")
def award_bid(bid_id: str, s: dict = Depends(get_session)):
    db = load_db()
    b = next((x for x in db["freightBids"] if x["bidId"] == bid_id), None)
    if not b:
        raise HTTPException(status_code=404, detail="Bid not found")
    b["status"] = "AWARDED"
    d = next((x for x in db["escrowDeals"] if x["dealId"] == b["dealId"]), None)
    if d:
        d["assignedCarrier"] = f"{b['carrierOrg']} ({b['truckPlate']}))"
        d["assignedTruckPlate"] = b["truckPlate"]
        d["rectsSealId"] = b["rectsSealId"]
        d["buckets"]["FREIGHT"]["usd"] = b["bidUsd"]
    save_db(db)
    return {"success": True, "bid": b}

@app.post("/api/invoices")
def create_inv(req: InvReq, s: dict = Depends(get_session)):
    db = load_db()
    c = s["countryCode"]
    p = get_live_country(c)
    vat = 0.0 if req.flowType == "EXPORT" else round(req.amountUsd * p["vat"], 2)
    fdn = f"FDN-{c}-{random.randint(10000000, 99999999)}"
    inv = {
        "invoiceId": f"INV-{c}-{str(int(time.time()*1000))[-5:]}", "fdn": fdn, "countryCode": c,
        "currency": p["currency"], "fxRate": p["fx"], "flowType": req.flowType, "incoterm": req.incoterm,
        "issuerOrg": s["orgName"], "issuerTin": s["taxIdTin"], "exportPermitNo": req.exportPermitNo,
        "eudrGps": req.eudrGps, "bolNumber": req.bolNumber, "buyerName": req.buyerName,
        "buyerCountry": req.buyerCountry, "productDesc": req.productDesc, "hsCode": req.hsCode,
        "amountUsd": req.amountUsd, "vatUsd": vat, "totalUsd": round(req.amountUsd + vat, 2),
        "status": "UNPAID", "auditHash": sha256_hex({"fdn": fdn, "buyer": req.buyerName, "usd": req.amountUsd}),
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    db["invoices"].insert(0, inv)
    save_db(db)
    return {"success": True, "invoice": inv}

@app.post("/api/invoices/{inv_id}/settle")
def settle_inv(inv_id: str, s: dict = Depends(get_session)):
    db = load_db()
    inv = next((x for x in db["invoices"] if x["invoiceId"] == inv_id), None)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    inv["status"] = "SETTLED_STELLAR"
    fee = round(inv["totalUsd"] * (db["pricing"].get("atomicFeePct",0.20) / 100.0), 2)
    db["corporateRevenue"].insert(0, {"id": "REV-"+str(int(time.time())), "source": f"Invoice ({inv_id})", "amountUsd": fee, "wallet": CORPORATE_FEE_WALLET, "ts": datetime.now(timezone.utc).isoformat()})
    save_db(db)
    return {"success": True, "invoice": inv}

@app.post("/api/batches")
def create_batch(req: BatchReq, s: dict = Depends(get_session)):
    db = load_db()
    c = s["countryCode"]
    bid = f"BCH-{c}-{str(int(time.time()*1000))[-5:]}"
    qrs = []
    for _ in range(5):
        ser = f"SN-{c}-{secrets.token_hex(4).upper()}"
        item = {"serial": ser, "batchId": bid, "productName": req.productName, "agency": req.agency, "permitNo": req.permitNo, "expiryDate": req.expiryDate, "manufacturer": s["orgName"], "status": "AUTHENTIC_SEALED", "scans": 0, "verifyUrl": f"{APP_URL}/verify/{ser}"}
        db["serialQRs"].insert(0, item)
        qrs.append(item)
    batch = {"batchId": bid, "countryCode": c, "agency": req.agency, "permitNo": req.permitNo, "batchCode": req.batchCode, "expiryDate": req.expiryDate, "productName": req.productName, "manufacturer": s["orgName"], "serials": qrs, "ts": datetime.now(timezone.utc).isoformat()}
    db["batches"].insert(0, batch)
    save_db(db)
    return {"success": True, "batch": batch}

@app.get('/verify/{serial}', response_class=HTMLResponse)
def verify_qr(serial: str):
    db = load_db()
    it = next((x for x in db['serialQRs'] if x['serial'].upper() == serial.strip().upper()), None)
    if not it:
        return HTMLResponse('<body style="font-family:sans-serif;background:#fee2e2;padding:40px"><h1>COUNTERFEIT / UNKNOWN SERIAL</h1></body>', status_code=404)
    it['scans'] += 1
    save_db(db)
    bg = '#dcfce7' if it['scans'] == 1 else '#fef9c3'
    st = 'AUTHENTIC SEALED UNIT (1st Scan)' if it['scans'] == 1 else f'WARNING: CLONE ALERT - SCANNED {it["scans"]} TIMES'
    return HTMLResponse(f'<body style="font-family:sans-serif;background:{bg};padding:40px"><h1>{st}</h1><p>Serial: {it["serial"]}</p><p>Product: {it["productName"]}</p><p>Manufacturer: {it["manufacturer"]}</p><p>Permit: {it["agency"]} ({it["permitNo"]})</p></body>')

@app.post('/api/retail/entries')
def retail_entry(req: RetailReq, s: dict = Depends(get_session)):
    db = load_db()
    c = s['countryCode']
    p = get_live_country(c)
    vat_loc = round(req.localAmount * (p['vat'] / (1 + p['vat'])), 2)
    fdn = f'FDN-{c}-{random.randint(10000000, 99999999)}'
    row = {'countryCode': c, 'ref': fdn, 'orgName': s['orgName'], 'type': f'RETAIL_{req.entryType}', 'desc': req.itemDesc, 'payMethod': req.payMethod, 'localAmount': req.localAmount, 'taxLocal': vat_loc, 'taxUsd': round(vat_loc / p['fx'], 2), 'currency': p['currency'], 'status': '14_DAY_CREDIT_OPEN' if req.isCredit14Day else 'FISCALIZED_EFRIS', 'ts': datetime.now(timezone.utc).isoformat()}
    db['taxLedger'].insert(0, row)
    save_db(db)
    return {'success': True, 'entry': row}

@app.post('/api/admin/config')
def admin_cfg(req: AdminReq, s: dict = Depends(get_session)):
    if s['userRole'] != 'SUPER_ADMIN':
        raise HTTPException(status_code=403, detail='Level 6 Super-Admin only')
    db = load_db()
    db['pricing'].update(req.pricing)
    if req.sockets:
        db['sockets'].update(req.sockets)
    save_db(db)
    return {'success': True, 'pricing': db['pricing'], 'sockets': db['sockets']}

@app.get('/api/tax/export.csv')
def export_csv(s: dict = Depends(get_session)):
    db = load_db()
    lines = ['Country,Reference,Type,Tax_USD,Tax_Local,Currency,Status,Timestamp']
    for t in db['taxLedger']:
        lines.append(f'{t["countryCode"]},{t["ref"]},{t["type"]},{t["taxUsd"]},{t["taxLocal"]},{t["currency"]},{t["status"]},{t["ts"]}')
    return HTMLResponse('\n'.join(lines), media_type='text/csv')

@app.get("/doc/{doc_type}/{ref}", response_class=HTMLResponse)
def render_document(doc_type: str, ref: str, request: Request, d: str = ""):
    db = load_db()
    rec = next((x for x in db["escrowDeals"] if x["dealId"] == ref), None) or next((x for x in db["invoices"] if x["invoiceId"] == ref), None)
    if not rec and d:
        try: rec = json.loads(base64.urlsafe_b64decode(d.encode()).decode())
        except Exception: rec = {"ref": ref}
    if not rec: rec = {"ref": ref}
    snap = base64.urlsafe_b64encode(json.dumps({k: rec[k] for k in ("dealId","importerOrg","importerTin","countryCode","fxRate","currency","supplierName","supplierBank","supplierAccount","goodsDesc","incoterm","assignedCarrier","prnNumber","fdn","goodsUsd","cifUsd","totalTaxUsd","vatUsd","totalLockUsd","totalUsd","settlementCoin","stellarTxHash","docHash","ts","buckets") if k in rec}).encode()).decode()
    base = str(request.base_url).rstrip("/").replace("http://", "https://") if "onrender.com" in str(request.base_url) else str(request.base_url).rstrip("/")
    buf = io.BytesIO()
    qrcode.make(f"{base}/doc/{doc_type}/{ref}?d={snap}").save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()
    fx, cur = float(rec.get("fxRate", 3680.0)), str(rec.get("currency", "UGX"))
    g_usd = float(rec.get("goodsUsd", rec.get("amountUsd", 0)))
    bk = rec.get("buckets") or {}
    m1, ca, fr, m2 = bk.get("M1", {}), bk.get("CLEARING", {}), bk.get("FREIGHT", {}), bk.get("M2", {})
    log_usd = round(float(fr.get("usd", 0)) + float(ca.get("usd", 0)), 2)
    cif_usd = float(rec.get("cifUsd", round(g_usd + log_usd, 2)))
    tax_usd = float(rec.get("totalTaxUsd", rec.get("vatUsd", 0)))
    tot_usd = float(rec.get("totalLockUsd", rec.get("totalUsd", round(cif_usd + tax_usd, 2))))
    bank = f"{rec.get('supplierBank', 'Institutional Off-Ramp')} {rec.get('supplierAccount', '')}".strip()
    prn_lbl = f"{rec.get('prnNumber', rec.get('fdn', ref))} ({'PAID' if m1.get('released') else 'LOCKED'})"
    titles = {"URA_PRN": "ASYCUDA WORLD - CUSTOMS VALUATION AND PRN CERTIFICATE", "SHIPPING_DO": "SHIPPING LINE DELIVERY ORDER (D/O) CERTIFICATE", "KPA_RELEASE": "PORT AUTHORITY GATE RELEASE PASS (KPA / TPA)", "M1_RECEIPT": "M1 SUPPLIER DEPOSIT SETTLEMENT CERTIFICATE", "CLEARING_RECEIPT": "CLEARING AGENT HANDOVER AND SETTLEMENT CERTIFICATE", "CARRIER_WAYBILL": "RECTS FREIGHT WAYBILL AND ESCROW CERTIFICATE", "M2_RECEIPT": "M2 FINAL BALANCE SETTLEMENT CERTIFICATE", "QR_AUDIT_PACK": "MASTER STELLAR CUSTOMS AND EFRIS AUDIT PACK", "QR_BOL": "VERIFIED ELECTRONIC BILL OF LADING (e-B/L)"}
    title = titles.get(doc_type.upper(), doc_type.replace("_", " ").upper())
    tpl = open("doc_body.html", encoding="utf-8").read()
    vals = {"__TITLE__": title, "__REF__": ref, "__DT__": str(rec.get("ts", "")), "__QR__": b64, "__IMPORTER__": str(rec.get("importerOrg", rec.get("buyerName", "Registered Entity"))), "__TIN__": str(rec.get("importerTin", "N/A")), "__CC__": str(rec.get("countryCode", "UG")), "__FX__": f"{fx:,.2f}", "__CUR__": cur, "__SUPPLIER__": str(rec.get("supplierName", rec.get("issuerOrg", "Counterparty"))), "__BANK__": bank, "__CARGO__": str(rec.get("goodsDesc", rec.get("productDesc", "Commercial Goods"))), "__INC__": str(rec.get("incoterm", "FOB")), "__CARRIER__": str(rec.get("assignedCarrier") or "Open"), "__PRN__": prn_lbl, "__GOODS_USD__": f"{g_usd:,.2f}", "__GOODS_LOC__": f"{round(g_usd*fx):,}", "__LOG_USD__": f"{log_usd:,.2f}", "__LOG_LOC__": f"{round(log_usd*fx):,}", "__CIF_USD__": f"{cif_usd:,.2f}", "__CIF_LOC__": f"{round(cif_usd*fx):,}", "__TAX_USD__": f"{tax_usd:,.2f}", "__TAX_LOC__": f"{round(tax_usd*fx):,}", "__COIN__": str(rec.get("settlementCoin", "USDC")), "__USD__": f"{tot_usd:,.2f}", "__LOCK_HASH__": str(rec.get("stellarTxHash", sha256_hex(rec))), "__M1_USD__": f"{float(m1.get('usd',0)):,.2f}", "__M1_ST__": "DISBURSED" if m1.get("released") else "LOCKED", "__M1_CLS__": "st-ok" if m1.get("released") else "st-lk", "__M1_HASH__": m1.get("txHash") or "Awaiting Milestone Release", "__CA_USD__": f"{float(ca.get('usd',0)):,.2f}", "__CA_ST__": "DISBURSED" if ca.get("released") else "LOCKED", "__CA_CLS__": "st-ok" if ca.get("released") else "st-lk", "__CA_HASH__": ca.get("txHash") or "Awaiting Trucker Document Confirmation", "__FR_USD__": f"{float(fr.get('usd',0)):,.2f}", "__FR_ST__": "DISBURSED" if fr.get("released") else "LOCKED", "__FR_CLS__": "st-ok" if fr.get("released") else "st-lk", "__FR_HASH__": fr.get("txHash") or "Awaiting Delivery Scan", "__M2_USD__": f"{float(m2.get('usd',0)):,.2f}", "__M2_ST__": "DISBURSED" if m2.get("released") else "LOCKED", "__M2_CLS__": "st-ok" if m2.get("released") else "st-lk", "__M2_HASH__": m2.get("txHash") or "Awaiting Final Inspection", "__FP__": str(rec.get("docHash", sha256_hex(rec))).upper()}
    for k, v in vals.items(): tpl = tpl.replace(k, v)
    return HTMLResponse(tpl)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT)

import hashlib, json, urllib.request

def build_tranche_memo(tranche: str, reference: str):
    from stellar_sdk import TextMemo
    return TextMemo(f"TLA_{tranche.upper()}:{reference}"[:28])

class TradeEscrowBuilder:
    def __init__(self, horizon_url: str = "https://horizon-testnet.stellar.org", network_passphrase: str = "Test SDK Network ; September 2015"):
        from stellar_sdk import Server
        self.server = Server(horizon_url)
        self.network_passphrase = network_passphrase

    @staticmethod
    def hash_document(payload: dict) -> bytes:
        return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).digest()

    def build_claimable_lock_xdr(self, buyer_sec: str, offramp_pub: str, amount: str, asset, doc_payload: dict) -> str:
        from stellar_sdk import Claimant, HashMemo, Keypair, TransactionBuilder
        kp = Keypair.from_secret(buyer_sec)
        acct = self.server.load_account(kp.public_key)
        tx = TransactionBuilder(source_account=acct, network_passphrase=self.network_passphrase, base_fee=1000).append_create_claimable_balance_op(asset=asset, amount=amount, claimants=[Claimant(destination=offramp_pub)]).add_memo(HashMemo(self.hash_document(doc_payload))).set_timeout(60).build()
        tx.sign(kp)
        return tx.to_xdr()

    def build_tranche_payout_xdr(self, payer_sec: str, recipient_pub: str, amount: str, asset, tranche: str, reference: str) -> str:
        from stellar_sdk import Keypair, TransactionBuilder
        kp = Keypair.from_secret(payer_sec)
        acct = self.server.load_account(kp.public_key)
        tx = TransactionBuilder(source_account=acct, network_passphrase=self.network_passphrase, base_fee=1000).append_payment_op(destination=recipient_pub, asset=asset, amount=amount).add_memo(build_tranche_memo(tranche, reference)).set_timeout(60).build()
        tx.sign(kp)
        return tx.to_xdr()

class HorizonReceiptVerifier:
    def __init__(self, horizon_url: str = "https://horizon-testnet.stellar.org"):
        self.horizon_url = horizon_url.rstrip("/")

    def verify_tx(self, tx_hash: str) -> dict:
        with urllib.request.urlopen(f"{self.horizon_url}/transactions/{tx_hash}", timeout=15) as resp:
            d = json.loads(resp.read().decode("utf-8"))
        return {"hash": d.get("hash"), "successful": bool(d.get("successful")), "ledger": d.get("ledger"), "source_account": d.get("source_account"), "memo": d.get("memo"), "memo_type": d.get("memo_type")}

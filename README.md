# TradeLink Africa
### Non-Custodial Cross-Border Trade Clearing, Anti-Counterfeit Passports & Regulatory Tax OS on the Stellar Network

**Live Prototype:** [https://tradelink-africa.onrender.com](https://tradelink-africa.onrender.com)  
**Target Markets:** Uganda (UGX), Kenya (KES), Tanzania (TZS), Rwanda (RWF), DR Congo (CDF), South Sudan (SSP)

---

## 1. Executive Summary
**TradeLink Africa** solves three critical bottlenecks in East African and cross-border emerging-market trade without exposing everyday merchants, clearing agents, factories, or truckers to blockchain complexity:

1. **Eliminating Cross-Border Supplier Fraud & SWIFT Delays:** Importers (e.g., Kikuubo/Kampala traders) and Agro-Exporters (coffee, cocoa, pharma) settle in familiar USD and local fiat (`UGX`/`KES`/`TZS`/`RWF`) via licensed regional off-ramps, while the **Stellar Network (`USDC` / `RLUSD` + Claimable Balances)** silently locks and releases funds across **Incoterm-Aware Milestone Tranches (`M1` Factory Deposit, `Clearing Agent` Port Handover, `RECTS` Freight Carrier, `M2` Final Delivery)**.
2. **Automating Tax & Customs Compliance (URA EFRIS, ASYCUDA World, KPA, UNBS, NDA, UCDA):** Every trade lock, clearing handover, and export invoice locks the live exchange rate, generates EFRIS Fiscal Document Numbers (`FDN`) and Customs Payment Registration Numbers (`PRN`), and outputs **scannable QR-stamped official compliance certificates** linked directly to verifiable Stellar transaction hashes—preventing arbitrary customs valuation uplifts.
3. **Serialized Anti-Counterfeit QR Passports & SME Credit Underwriting:** Manufacturers mint tamper-evident serialized QR codes per batch (`UNBS` / `NDA` / `UCDA`). Consumers and border inspectors verify authenticity with any smartphone camera (`AUTHENTIC SEALED UNIT` vs. `CLONE ALERT`), while retail shops build tamper-proof trading ledgers to unlock bank/SACCO credit.

---

## 2. Live Verified Stellar Testnet Proof
Our live deployment connects directly to the **Stellar Testnet (`https://stellar.org`)** and produces verifiable on-ledger transactions with SHA-256 document hash memos (`HashMemo`) and tranche settlement tags (`TLA_M1`, `TLA_CLEARING`, `TLA_FREIGHT`, `TLA_M2`):

* **Live Escrow Lock (`CreateClaimableBalance` — `$198,125.36 USDC`):**  
  `ed490f46b95f49330640110997704b1649509231d06f9e38e205bce53eb1c930`  
  [View on Stellar Expert (Testnet)](https://stellar.expert/explorer/testnet/tx/ed490f46b95f49330640110997704b1649509231d06f9e38e205bce53eb1c930)
* **M1 Factory Deposit Payout (`Payment` — `$45,000.00 USDC`):**  
  `ef9a6874a65ba3eb751deadbefd6ae204682ae5628c446dab781b8fa64bd285c`  
  [View on Stellar Expert (Testnet)](https://stellar.expert/explorer/testnet/tx/ef9a6874a65ba3eb751deadbefd6ae204682ae5628c446dab781b8fa64bd285c)
* **Clearing Agent Port Handover Payout (`Payment` — `$350.00 USDC`):**  
  `464a3bbbec9b45d2b8a729ed3378cd7b77f7acb93c26c2c88eb89e306adb36428`  
  [View on Stellar Expert (Testnet)](https://stellar.expert/explorer/testnet/tx/)
* **Carrier Freight Settlement (`Payment` — `$600.00 USDC`):**  
  `c8269d0852185acb7608b1ec4cb1b2f4ec5f3c6e7b1912525653fd9428878ca4`  
  [View on Stellar Expert (Testnet)](https://stellar.expert/explorer/testnet/tx/c8269d0852185acb7608b1ec4cb1b2f4ec5f3c6e7b1912525653fd9428878ca4)
* **M2 Final Balance Payout (`Payment` — `$105,000.00 USDC`):**  
  `47b14b76df3ed9ce714b6c7c61f21d4b34c7590a9a0949dcc9a7057c4f7419a2`  
  [View on Stellar Expert (Testnet)](https://stellar.expert/explorer/testnet/tx/47b14b76df3ed9ce714b6c7c61f21d4b34c7590a9a0949dcc9a7057c4f7419a2)

---

## 3. Non-Custodial Architecture & Custody Disclosure
TradeLink Africa is engineered strictly as a **non-custodial trade compliance and clearing orchestrator**:

* **Zero Fiat Custody:** Customer fiat (`UGX`/`KES`/`TZS`/`RWF`) never enters TradeLink Africa's bank accounts. Payments route directly between buyers and licensed regional Payment Service Providers / Off-Ramps (Yellow Card, Kotani Pay, Flutterwave) configured via the Level 6 API Socket Manager (`/api/admin/config`).
* **Zero Key Custody in Production:** Once live off-ramp API credentials are connected in production, all liquidity conversion and Stellar transaction signing occur exclusively inside the licensed off-ramp partners' regulated vaults. TradeLink Africa executes read-only Horizon receipt verification, generates QR-stamped regulatory documents, and collects flat SaaS/escrow software fees (`$15`–`$199/mo`, `$35/escrow`).
* **Live Sandbox Relayer Mode:** In this public Testnet MVP, an isolated Friendbot-funded sandbox relayer (`_sync_get_3_actors` in `main.py` using `ChangeTrust` and `CreateClaimableBalance`) simulates the off-ramp liquidity partner so sandbox users and grant evaluators can execute end-to-end 4-tranche escrow locks and `USDC` milestone payouts in one click without installing browser wallet extensions.

---

## 4. Role-Isolated Multi-User Workspace
Signing in strictly isolates records by TIN/Company and dynamically adapts the workspace, forms, and printable QR documents to each ecosystem participant:

| Role | Tailored Workspace & Capabilities |
| :--- | :--- |
| **Importer (`IMPORTER`)** | Locks Incoterm-aware split escrows (`EXW` / `FOB` / `CIF` / `CIP` / `DAP` / `DDP`), triggers `M1`, `Clearing Agent`, `Carrier`, and `M2` payouts, and downloads 9 QR-stamped Customs Valuation & Settlement Certificates. |
| **Exporter (`EXPORTER`)** | Issues zero-rated EFRIS export invoices with EUDR farm GPS coordinates and UCDA/MAAIF permits, routing buyer settlements automatically via off-ramp (no manual bank entry or withdrawal step). |
| **Clearing & Forwarding Agent (`CLEARING_AGENT`)** | Files Shipping Line Delivery Orders (`D/O`), KPA Gate Passes, and URA/KRA ASYCUDA PRNs per Incoterm and dispatches verified release bundles to the assigned trucker. |
| **Freight Trucker (`CARRIER`)** | Views open cross-border loads, submits bids with Truck Plate, RECTS Electronic Cargo Seal ID, and Mobile Money/Bank payout details, and confirms cargo document handover to unlock Clearing Agent settlement. |
| **Domestic Factory (`FACTORY`)** | Issues local 18% VAT EFRIS invoices with instant Factory Gate Dispatch Passes and mints serialized anti-counterfeit unit & master carton QR codes (`UNBS` / `NDA`). |
| **Wholesaler / Distributor (`WHOLESALER`)** | Logs deductible stock intake and tracks 14-day retailer BNPL credit installments. |
| **Retail Shop / Pharmacy (`RETAIL`)** | Scans incoming cartons to reject counterfeits, logs daily Cash/MoMo sales, and generates a QR-stamped **6-Month Bank-Verified SME Credit Passport**. |
| **External CPA (`CPA`)** | Read-only reconciled local-currency tax ledger with live FX rates for 1-click CSV export and VAT/Income Tax filing. |
| **Government Inspector (`INSPECTOR` — URA / UNBS / NDA / FIA)** | Read-only surveillance dashboard for cross-border customs valuations, EFRIS export ledgers, active permits, and live counterfeit clone alerts. |
| **Platform Owner (`SUPER_ADMIN`)** | PIN-protected Level 6 console to configure SaaS pricing tiers, off-ramp spreads, and live API sockets for Off-Ramps, URA EFRIS, ASYCUDA/RECTS, and UNBS/NDA. |

---

## 5. Open-Source Ecosystem Contribution (MIT License)
As part of our open-source ecosystem contribution, we maintain **`stellar-offramp-trade-escrow`** (MIT Licensed) within this repository, providing:
1. **Standardized 4-Tranche Trade Escrow & Off-Ramp Memo Builder:** Deterministic SHA-256 `HashMemo` document anchoring and `TextMemo` schemas (`TLA_M1`, `TLA_CLEARING`, `TLA_FREIGHT`, `TLA_M2`) for cross-border B2B bank routing.
2. **Non-Custodial Horizon Receipt Verifier:** Read-only `CreateClaimableBalance` and `Payment` validator for payment orchestrators.
3. **3-Actor Stellar Testnet Issuer Harness:** Automated Testnet issuer + `ChangeTrust` setup utility for stablecoin integration testing.

---

## 6. Local Setup & Deployment
```bash
git clone https://github.com
cd tradelink-africa
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 3000
```

### Environment Variables
* `PORT`: Server port (default `3000`)
* `APP_URL`: Public base URL for scannable QR verification links (`https://tradelink-africa.onrender.com`)
* `ADMIN_MASTER_PIN`: Master PIN for Level 6 Owner Console
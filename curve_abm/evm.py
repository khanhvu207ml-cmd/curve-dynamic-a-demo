"""Local-only signed Anvil transactions, deterministic role accounts, and receipts."""
from contextlib import AbstractContextManager
import json
from pathlib import Path
import socket
import subprocess
import time
from web3 import Web3
from web3.exceptions import TimeExhausted
from .journal import TxJournal, PendingTransaction, FAILED

ROOT=Path(__file__).resolve().parents[1]
MNEMONIC="test test test test test test test test test test test junk"  # public development wallets


class LocalChain(AbstractContextManager):
    def __enter__(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1",0))
            port=s.getsockname()[1]
        command=["node",str(ROOT/"node_modules/@foundry-rs/anvil/bin.mjs"),"--host","127.0.0.1",
            "--port",str(port),"--chain-id","31337","--hardfork","cancun","--silent",
            "--mnemonic",MNEMONIC,"--accounts","32"]
        self.process=subprocess.Popen(command,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        self.w3=Web3(Web3.HTTPProvider(f"http://127.0.0.1:{port}",request_kwargs={"timeout":30}))
        for _ in range(150):
            if self.w3.is_connected():
                break
            if self.process.poll() is not None:
                raise RuntimeError(self.process.stderr.read().decode())
            time.sleep(.05)
        else:
            self.process.terminate()
            raise RuntimeError("Anvil startup timeout")
        if self.w3.eth.chain_id!=31337:
            raise RuntimeError("This runner is restricted to local chain 31337")
        self.w3.eth.account.enable_unaudited_hdwallet_features()
        self.accounts=[self.w3.eth.account.from_mnemonic(MNEMONIC,account_path=f"m/44'/60'/0'/0/{i}") for i in range(32)]
        self.receipts=[]
        self.journal=TxJournal()
        return self

    def __exit__(self,*args):
        self.process.terminate()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        if self.process.stderr:
            self.process.stderr.close()

    def artifact(self,name):
        return json.loads((ROOT/"build"/f"{name}.json").read_text(encoding='utf-8'))

    def send(self,fn,account=0,expect_revert=False,wait_timeout=30,label=None,event_id=None):
        """Sign, submit and journal a transaction.

        No receipt within wait_timeout -> the journal entry stays PENDING and
        PendingTransaction stops the caller; the transaction is never resent here (B12).
        """
        signer=self.accounts[account]
        tx=fn.build_transaction({"from":signer.address,
            "nonce":self.w3.eth.get_transaction_count(signer.address,"pending"),
            "gas":8_000_000,"gasPrice":self.w3.eth.gas_price,"chainId":31337})
        signed=signer.sign_transaction(tx)
        tx_hash=self.w3.eth.send_raw_transaction(signed.raw_transaction)
        entry=self.journal.submit(tx_hash.to_0x_hex(),signer.address,event_id=event_id,label=label)
        try:
            receipt=self.w3.eth.wait_for_transaction_receipt(tx_hash,timeout=wait_timeout,poll_latency=.01)
        except TimeExhausted:
            raise PendingTransaction(entry) from None
        return self._settle(entry,receipt,expect_revert)

    def settle_pending(self,entry,expect_revert=False):
        """Reconcile a PENDING entry from its now-mined receipt (no resend)."""
        receipt=self.w3.eth.get_transaction_receipt(entry["transaction_hash"])
        return self._settle(entry,receipt,expect_revert)

    def _settle(self,entry,receipt,expect_revert):
        self.journal.settle(entry,receipt)
        self.receipts.append({"transaction_hash":entry["transaction_hash"],"from":entry["from"],
            "to":receipt["to"],"status":receipt["status"],"gas_used":receipt["gasUsed"],
            "block_number":receipt["blockNumber"],"contract_address":receipt["contractAddress"]})
        if (entry["status"]==FAILED)!=expect_revert:
            raise AssertionError(f"Unexpected transaction status: {self.receipts[-1]}")
        return receipt

    def deploy(self,name,*args,account=0):
        artifact=self.artifact(name)
        factory=self.w3.eth.contract(abi=artifact["abi"],bytecode=artifact["bytecode"])
        receipt=self.send(factory.constructor(*args),account)
        contract=self.w3.eth.contract(address=receipt["contractAddress"],abi=artifact["abi"])
        assert self.w3.eth.get_code(contract.address)
        return contract

    def tokens(self,decimals=(6,6)):
        return [self.deploy("MockStablecoin","Mock "+name,name,dec,500_000_000*10**dec,
            self.accounts[0].address) for name,dec in zip(("USDC","USDT"),decimals)]

    def deploy_pool(self,tokens,a=100*10**18,fee=4_000_000,admin=0,mult=10**10,v2=False):
        return self.deploy("ResearchPool",[t.address for t in tokens],a,fee,admin,mult,v2)

    def init_pool(self,pool,tokens,amounts=(10**12,10**12),trader=3):
        for token in tokens:
            self.send(token.functions.approve(pool.address,2**256-1))
            self.send(token.functions.transfer(self.accounts[trader].address,10**12))
            self.send(token.functions.approve(pool.address,2**256-1),trader)
        self.send(pool.functions.initializeLiquidity(*amounts))

    def deadline(self):
        return self.w3.eth.get_block("latest")["timestamp"]+3600

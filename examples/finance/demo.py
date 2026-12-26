"""A pretend bank. All state lives in a fresh temporary directory."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agentshield import ToolCall
from agentshield.policy import load
from agentshield.reports import make_report, verify_report


def main():
    with TemporaryDirectory() as folder:
        policy = load(Path(__file__).with_name("policy.toml"), Path(folder) / "demo.db")
        for invoice in ("INV-1", "UNKNOWN-1", "UNKNOWN-2"):
            args = dict(invoice=invoice, account="ACC-1001", amount_cents=1250000)
            decision = policy.kernel.execute(ToolCall("pay_invoice", args), lambda **kw: "simulated")
            print(invoice, decision.verdict, decision.reason, decision.detail)
        report = make_report(policy.open_lane.snapshots(), [policy.kernel.audit.entries])
        print(verify_report(report))


if __name__ == "__main__":
    main()

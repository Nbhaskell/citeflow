"""TRD section 10: no code path sends email, pays or posts. The package imports no mail-sending
or payment library, and none is a dependency."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = {
    # sending mail
    "smtplib", "sendgrid", "mailgun", "postmarker", "yagmail", "boto3", "botocore",
    # payments and banking
    "stripe", "paypalrestsdk", "braintree", "square", "squareup", "plaid", "dwolla",
    "adyen", "gocardless_pro", "wise", "moov",
}  # fmt: skip


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
    return found


def test_the_package_imports_no_mail_or_payment_library() -> None:
    files = sorted((ROOT / "citeflow").rglob("*.py"))
    assert files
    for path in files:
        assert not imported_modules(path) & FORBIDDEN, path.relative_to(ROOT)


def test_no_mail_or_payment_library_is_a_dependency() -> None:
    for name in ["requirements.txt", "requirements-dev.txt"]:
        for line in (ROOT / name).read_text(encoding="utf-8").splitlines():
            package = line.split("==")[0].split(";")[0].strip().lower().replace("_", "-")
            assert package not in FORBIDDEN, (name, package)


def test_the_check_sees_a_forbidden_import(tmp_path: Path) -> None:
    sample = tmp_path / "sample.py"
    sample.write_text("import smtplib\nfrom stripe.api import Charge\n", encoding="utf-8")
    assert imported_modules(sample) & FORBIDDEN == {"smtplib", "stripe"}

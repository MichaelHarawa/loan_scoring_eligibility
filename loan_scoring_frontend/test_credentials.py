from __future__ import annotations

# Demo login users for local testing only.
# In production, integrate with SSO/LDAP/IAM and do not keep local credential stores.
TEST_USERS = {
    "loan_officer": {
        "full_name": "Loan Officer (Demo)",
        "role": "Credit Analyst",
        "password_hash": "pbkdf2:sha256:260000$qvlMqZu72Vq1rOsj$36b0427299431d573921a164857d34275a16e36aae2fe585fa5185366aa108dd",
    },
    "branch_manager": {
        "full_name": "Branch Manager (Demo)",
        "role": "Decision Manager",
        "password_hash": "pbkdf2:sha256:260000$gL79MF69SJgyXz4R$26d480adb1c0cf83a9d420008f0137b2cf8c0084dbf39760cf4c87857527428e",
    },
}
